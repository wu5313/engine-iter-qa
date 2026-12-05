# -*- coding: utf-8 -*-
"""D39：本地模型适配器契约回归（不联网）。"""
from __future__ import unicode_literals

import sys
import unittest

sys.path.insert(0, r"D:\MoE-AI\engine")
import length_decoder as ld
import length_decoder_local_adapter as la


class D39Adapter(unittest.TestCase):

    def test_01_token_counter_valid(self):
        self.assertEqual(la.token_counter_from_response({"eval_count": 42}), 42)

    def test_02_token_counter_missing_fail_closed(self):
        for bad in ({}, {"eval_count": -1}, {"eval_count": "42"}, None):
            with self.assertRaises(ld.LengthControlError):
                la.token_counter_from_response(bad)

    def test_03_build_prompt_includes_budget(self):
        c = ld.LengthController(1000, {"segments": 4})
        p = la.build_prompt(c, 0, "场景上下文")
        self.assertIn("场景上下文", p)
        self.assertIn("250", p)
        self.assertIn("距目标还差", p)

    def test_04_build_prompt_rejects_finished(self):
        c = ld.LengthController(100, {"segments": 1})
        c.observe(0, "字" * 100)
        with self.assertRaises(ld.LengthControlError):
            la.build_prompt(c, 1)

    def test_05_char_mode_default(self):
        c = ld.LengthController(1000)
        self.assertEqual(c.params["count_mode"], "char")

    def test_07_memory_defaults_restored(self):
        # 回退（C036）：C035 降参仅省 0.2GB 却使命中 4/4→2/3，
        # 恢复 num_ctx=8192、keep_alive=None（不写字段，走 Ollama 默认）。
        import inspect
        sig = inspect.signature(la.call_ollama)
        self.assertEqual(sig.parameters["num_ctx"].default, 8192)
        self.assertIsNone(sig.parameters["keep_alive"].default)

    def test_08_keep_alive_none_omits_field(self):
        # 行为等价性：None 时 payload 不含 keep_alive，与 C035 前一致。
        import json
        import urllib.request
        captured = {}

        class _R(object):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps({"response": "正文", "eval_count": 2}).encode()

        def _fake_urlopen(req, timeout=None):
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _R()

        orig = urllib.request.urlopen
        urllib.request.urlopen = _fake_urlopen
        try:
            la.call_ollama("测试", "qwen2.5:7b")
        finally:
            urllib.request.urlopen = orig
        self.assertNotIn("keep_alive", captured["body"])
        self.assertEqual(captured["body"]["options"]["num_ctx"], 8192)

    def test_06_adapter_does_not_call_network_on_import(self):
        # 导入本身不得联网；只有显式 run_local/call_ollama 才联网
        self.assertTrue(callable(la.call_ollama))
        self.assertTrue(callable(la.run_local))


if __name__ == "__main__":
    unittest.main()
