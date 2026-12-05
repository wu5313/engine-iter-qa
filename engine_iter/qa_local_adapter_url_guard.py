# -*- coding: utf-8 -*-
"""DEF-008 回归：本地模型适配器必须走 safe_url scheme 白名单。

- 全程离线、零第三方依赖、**不 mock safe_url**（不用被测自己证自己）；
- 断言来自 `call_ollama()` 抛出的 LengthControlError 原文与真实本地 HTTP 往返；
- 运行：python -m pytest qa_local_adapter_url_guard.py -q
"""
from __future__ import unicode_literals

import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import length_decoder as ld
import length_decoder_local_adapter as adapter


class _OllamaStub(BaseHTTPRequestHandler):
    def do_POST(self):
        size = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(size)
        body = json.dumps({"response": "本地桩响应", "eval_count": 3}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass  # 保持 stderr 0 字节


class LocalAdapterUrlGuardTests(unittest.TestCase):
    def test_01_file_scheme_endpoint_is_rejected_fail_closed(self):
        with self.assertRaises(ld.LengthControlError) as e:
            adapter.call_ollama("prompt", "model", endpoint="file:///etc/passwd")
        msg = str(e.exception)
        self.assertIn("本地模型调用失败", msg)
        self.assertIn("scheme", msg)
        self.assertIn("禁止", msg)

    def test_02_custom_scheme_is_rejected(self):
        with self.assertRaises(ld.LengthControlError) as e:
            adapter.call_ollama("prompt", "model",
                                endpoint="myproto://internal/path")
        self.assertIn("scheme 不在白名单", str(e.exception))

    def test_03_embedded_credentials_are_rejected(self):
        with self.assertRaises(ld.LengthControlError) as e:
            adapter.call_ollama(
                "prompt", "model",
                endpoint="http://user:pwd@127.0.0.1:1/api/generate")
        self.assertIn("凭据", str(e.exception))

    def test_04_whitelisted_http_still_uses_original_fail_closed_path(self):
        # 端口 1 不可达：允许 http 的请求应走原有网络异常 fail-closed，
        # 而不是被白名单误拒——证明守卫没有空转把所有端点都拒掉。
        with self.assertRaises(ld.LengthControlError) as e:
            adapter.call_ollama("prompt", "model",
                                endpoint="http://127.0.0.1:1/api/generate",
                                timeout=2)
        msg = str(e.exception)
        self.assertIn("本地模型调用失败", msg)
        self.assertNotIn("scheme", msg)
        self.assertNotIn("白名单", msg)

    def test_05_whitelisted_http_real_roundtrip_succeeds(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _OllamaStub)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            endpoint = "http://127.0.0.1:%d/api/generate" % server.server_port
            text, resp = adapter.call_ollama("prompt", "model",
                                             endpoint=endpoint, timeout=5)
            self.assertEqual(text, "本地桩响应")
            self.assertEqual(adapter.token_counter_from_response(resp), 3)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
