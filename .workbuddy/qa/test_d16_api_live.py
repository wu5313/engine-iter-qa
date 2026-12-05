# -*- coding: utf-8 -*-
"""D16 · API 模式真实 HTTP 往返测试（本地 OpenAI 兼容 mock 服务）。

不访问外部模型：用 127.0.0.1 回环服务验证 engine 真发请求、真解析响应、
真把异常转成「专家执行异常」finding，而不是靠 monkeypatch 假装成功。
"""
import json
import os
import socket
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

QA_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, QA_ROOT)
from _common import ENGINE  # noqa: E402
if ENGINE not in sys.path:
    sys.path.insert(0, ENGINE)
from llm import LLMClient  # noqa: E402


class _Handler(BaseHTTPRequestHandler):
    mode = "ok"
    last_path = ""
    last_auth = ""
    last_payload = {}

    def do_POST(self):
        _Handler.last_path = self.path
        _Handler.last_auth = self.headers.get("Authorization", "")
        n = int(self.headers.get("Content-Length", "0"))
        _Handler.last_payload = json.loads(self.rfile.read(n).decode("utf-8"))

        if self.mode == "abort":
            self.connection.shutdown(socket.SHUT_RDWR)
            self.connection.close()
            return
        if self.mode == "http500":
            body = b'{"error":"boom"}'
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        content = ('[{"severity":"warning","title":"语义命中",'
                   '"detail":"证据充分","evidence":"正文第1句"}]'
                   if self.mode == "ok" else "not-json")
        body = json.dumps({"choices": [{"message": {"content": content}}]},
                          ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class TestApiLive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = "http://127.0.0.1:%d" % cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def setUp(self):
        with open(os.path.join(ENGINE, "config.json"), encoding="utf-8") as f:
            self.cfg = json.load(f)
        self.cfg["meta"]["mode"] = "api"
        tier = self.cfg["model_tiers"]["standard"]
        tier.update({"base_url": self.base_url, "api_key": "test-key",
                     "model": "mock-model", "max_context_tokens": 4096})
        self.llm = LLMClient(self.cfg, out_dir=os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "_api_live_out"))
        _Handler.mode = "ok"

    def _enhance(self):
        return self.llm.enhance(
            "E3", "检查时间线：%s", {"timeline": [{"章号": 1}]},
            "409 年出关。", {"chapter_no": 8})

    def test_success_roundtrip(self):
        findings = self._enhance()
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["title"], "语义命中")
        self.assertEqual(_Handler.last_path, "/chat/completions")
        self.assertEqual(_Handler.last_auth, "Bearer test-key")
        self.assertEqual(_Handler.last_payload["response_format"], {"type": "json_object"})
        self.assertIn("检查时间线", _Handler.last_payload["messages"][1]["content"])

    def test_invalid_json_content_becomes_warning(self):
        _Handler.mode = "bad"
        findings = self._enhance()
        self.assertEqual(len(findings), 1)
        self.assertIn("专家执行异常", findings[0]["title"])
        self.assertIn("非合法 JSON", findings[0]["title"])
        self.assertEqual(findings[0]["severity"], "warning")

    def test_http_500_becomes_no_response_warning(self):
        _Handler.mode = "http500"
        findings = self._enhance()
        self.assertIn("专家执行异常", findings[0]["title"])
        self.assertIn("无响应", findings[0]["title"])

    def test_connection_abort_becomes_no_response_warning(self):
        _Handler.mode = "abort"
        findings = self._enhance()
        self.assertIn("专家执行异常", findings[0]["title"])

    def test_non_http_scheme_is_rejected_before_request(self):
        self.cfg["model_tiers"]["standard"]["base_url"] = "file:///C:/"
        llm = LLMClient(self.cfg)
        findings = llm.enhance("E3", "检查：%s", {}, "正文", {"chapter_no": 8})
        self.assertIn("无响应", findings[0]["title"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
