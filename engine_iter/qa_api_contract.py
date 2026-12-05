# -*- coding: utf-8 -*-
"""C104-ITER 接口 API 契约测试：真实本地 HTTP 的 6 类响应矩阵（零第三方依赖）。

不 monkey-patch：用标准库 http.server.ThreadingHTTPServer 在 127.0.0.1 随机端口
起假服务，经 token_length_guide._post_json（内部走 safe_url.safe_urlopen）打真实 HTTP。
矩阵：200 正常、400、500、超时、非法 JSON、空 body；三个端点全覆盖。
失败语义：API 层抛明确 GuideError，上游 token_length_guide.run 据此落 NOT_RUN，
绝不静默 PASS。fixture 结束校验无活跃 handler / 服务线程 / 端口残留。

运行：python -m pytest qa_api_contract.py -q
"""
from __future__ import unicode_literals

import http.server
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import safe_url  # noqa: E402
import token_length_guide  # noqa: E402

ENDPOINTS = ("/v1/completions", "/api/tokenize", "/api/detokenize")
OK_BODIES = {
    "/v1/completions": b'{"choices":[{"text":"OK"}],"usage":{"prompt_tokens":1,"completion_tokens":1}}',
    "/api/tokenize": b'{"tokens":[42]}',
    "/api/detokenize": b'{"text":"OK","content":"OK"}',
}
TIMEOUT_MODE = "timeout"
TIMEOUT_CLIENT_SEC = 0.08
TIMEOUT_HOLD_SEC = 0.30


class _Handler(http.server.BaseHTTPRequestHandler):
    """按 query.mode 返回 6 类响应；所有写操作都吞掉客户端提前断开。"""

    protocol_version = "HTTP/1.0"
    server_version = "qa-api-contract/1.0"

    def log_message(self, fmt, *args):
        return  # 静默访问日志，避免污染 pytest 输出

    def do_POST(self):
        state = self.server.qa_state
        with state["lock"]:
            state["active"] += 1
            state["hits"].append(self.path)
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                self.rfile.read(length)
            parsed = urllib.parse.urlsplit(self.path)
            mode = (urllib.parse.parse_qs(parsed.query).get("mode") or ["ok"])[0]
            path = parsed.path
            if path not in OK_BODIES:
                self._reply(404, b'{"error":"not found"}')
                return
            if mode == TIMEOUT_MODE:
                time.sleep(TIMEOUT_HOLD_SEC)
                self._reply(200, b'{"late":true}')
                return
            if mode == "http400":
                self._reply(400, b'{"error":"bad request"}')
                return
            if mode == "http500":
                self._reply(500, b'{"error":"server error"}')
                return
            if mode == "badjson":
                self._reply(200, b"{not json")
                return
            if mode == "empty":
                self._reply(200, b"")
                return
            self._reply(200, OK_BODIES[path])
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            with state["lock"]:
                state["active"] -= 1

    def _reply(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        """C104-ITER：只静默客户端提前断开；真异常仍走 socketserver 默认打印。

        超时用例中客户端已 timeout 退出，服务端稍后写回会触发
        ConnectionAbortedError/BrokenPipeError/ConnectionResetError。
        这三类属预期连接生命周期噪音，不得污染 pytest stderr；
        其他异常必须保留默认堆栈，避免掩盖真实缺陷。
        """
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionAbortedError, BrokenPipeError,
                            ConnectionResetError)):
            return
        super(_Server, self).handle_error(request, client_address)


@pytest.fixture(scope="module")
def fake_service():
    """起/停真实 HTTP 服务；teardown 断言零线程、零活跃请求、端口可重绑。"""
    state = {"active": 0, "lock": threading.Lock(), "hits": [], "thread": None}
    server = _Server(("127.0.0.1", 0), _Handler)
    server.qa_state = state
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever,
                              kwargs={"poll_interval": 0.05}, daemon=True)
    state["thread"] = thread
    thread.start()
    try:
        yield "http://127.0.0.1:%d" % port, state
    finally:
        server.shutdown()
        thread.join(timeout=3)
        assert not thread.is_alive(), "HTTP 服务线程未退出"
        deadline = time.monotonic() + 3
        while state["active"] and time.monotonic() < deadline:
            time.sleep(0.01)
        assert state["active"] == 0, "仍有未结束的 HTTP handler：%d" % state["active"]
        server.server_close()
        assert server.socket.fileno() == -1, "监听 socket 未关闭"
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        finally:
            probe.close()


def _url(base, endpoint, mode="ok"):
    return "%s%s?mode=%s" % (base, endpoint, urllib.parse.quote(mode))


def _post(base, endpoint, mode="ok", timeout=2.0):
    payload = {"model": "fake", "prompt": "测试", "content": "。", "tokens": [42]}
    return token_length_guide._post_json(_url(base, endpoint, mode), payload, timeout)


@pytest.mark.parametrize("endpoint,key", [
    ("/v1/completions", "choices"),
    ("/api/tokenize", "tokens"),
    ("/api/detokenize", "text"),
])
def test_01_ok_json_all_endpoints(fake_service, endpoint, key):
    """200 + 合规 JSON：三个端点的成功路径均可解析。"""
    base, _state = fake_service
    data = _post(base, endpoint, "ok")
    assert isinstance(data, dict) and key in data, data


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize("mode,code", [("http400", 400), ("http500", 500)])
def test_02_http_error_status_fail_closed(fake_service, endpoint, mode, code):
    """400/500：HTTP 错误必须抛明确 GuideError，不得按成功返回。"""
    base, _state = fake_service
    with pytest.raises(token_length_guide.GuideError) as exc:
        _post(base, endpoint, mode)
    msg = str(exc.value)
    assert "调用失败" in msg and endpoint in msg, msg
    assert str(code) in msg or "HTTPError" in msg, msg


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_03_timeout_fail_closed(fake_service, endpoint):
    """超时：客户端 timeout 必须抛 GuideError，服务端稍后完成不残留。"""
    base, _state = fake_service
    with pytest.raises(token_length_guide.GuideError) as exc:
        _post(base, endpoint, TIMEOUT_MODE, timeout=TIMEOUT_CLIENT_SEC)
    assert "调用失败" in str(exc.value) and endpoint in str(exc.value)


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize("mode", ["badjson", "empty"])
def test_04_invalid_json_and_empty_body_fail_closed(fake_service, endpoint, mode):
    """非法 JSON / 空 body：必须抛『返回非法 JSON』，不静默 PASS。"""
    base, _state = fake_service
    with pytest.raises(token_length_guide.GuideError) as exc:
        _post(base, endpoint, mode)
    assert "返回非法 JSON" in str(exc.value), str(exc.value)


def test_05_call_completion_ok_and_error_matrix(fake_service):
    """高层 call_completion 同样受 6 类矩阵约束；异常即上游 NOT_RUN 依据。"""
    base, _state = fake_service

    def _criteria(mode):
        return {"runtime": {
            "endpoint": _url(base, "/v1/completions", mode),
            "temperature": 0.1, "top_p": 1.0, "stop": [],
        }}

    ok = token_length_guide.call_completion(
        _criteria("ok"), "fake", "提示", 8, 1, {}, 2.0)
    assert ok["text"] == "OK" and ok["prompt_tokens"] == 1
    for mode in ("http400", "http500", TIMEOUT_MODE, "badjson", "empty"):
        with pytest.raises(token_length_guide.GuideError) as exc:
            token_length_guide.call_completion(
                _criteria(mode), "fake", "提示", 8, 1, {},
                TIMEOUT_CLIENT_SEC if mode == TIMEOUT_MODE else 2.0)
        assert "调用失败" in str(exc.value) or "返回非法 JSON" in str(exc.value)


def test_06_safe_urlopen_reports_http_status(fake_service):
    """safe_urlopen 直接暴露 HTTP 状态码，不把 4xx/5xx 伪装成 200。"""
    base, _state = fake_service
    for mode, code in (("http400", 400), ("http500", 500)):
        req = urllib.request.Request(
            _url(base, "/v1/completions", mode), data=b"{}",
            headers={"Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as exc:
            safe_url.safe_urlopen(req, timeout=2.0)
        assert exc.value.code == code


def test_07_no_handler_or_port_residual(fake_service):
    """所有请求结束后无活跃 handler、服务线程存活（由 fixture 收尾停止）。"""
    _base, state = fake_service
    deadline = time.monotonic() + 3
    while state["active"] and time.monotonic() < deadline:
        time.sleep(0.01)
    assert state["active"] == 0
    assert len(state["hits"]) >= 3 * 6, \
        "响应矩阵覆盖不足：实际请求 %d 条" % len(state["hits"])
