# -*- coding: utf-8 -*-
"""D24 故障恢复与降级演练：snapshot→破坏→rollback + LLM API 降级日志。"""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_QA = os.path.dirname(os.path.abspath(__file__))
if _QA not in sys.path:
    sys.path.insert(0, _QA)
from _common import run_cli, engine_on_path  # noqa: E402
engine_on_path()
from llm import LLMClient  # noqa: E402


class T24Recovery(unittest.TestCase):
    def test_01_snapshot_rollback_restores_bytes(self):
        out = tempfile.mkdtemp(prefix="qa_d24_rec_")
        self.addCleanup(shutil.rmtree, out, True)
        fp = os.path.join(out, "chapter.md")
        original = "原始正文\n第一行\n"
        with open(fp, "w", encoding="utf-8") as f:
            f.write(original)

        rc, so, se = run_cli("version_tool.py", ["snapshot", "--file", fp, "--label", "改前"])
        self.assertEqual(rc, 0, so + se)
        with open(fp, "w", encoding="utf-8") as f:
            f.write("被破坏的正文\n")

        rc, so, se = run_cli("version_tool.py",
                             ["rollback", "--file", fp, "--to", "001_改前"])
        self.assertEqual(rc, 0, so + se)
        with open(fp, encoding="utf-8") as f:
            restored = f.read()
        self.assertEqual(restored, original)

    def test_02_llm_api_failure_logs_to_stderr(self):
        cfg = {
            "meta": {"mode": "api"},
            "model_tiers": {"light": {"base_url": "http://127.0.0.1:9",
                                      "api_key": "test", "model": "mock"}},
        }
        client = LLMClient(cfg, out_dir=tempfile.mkdtemp(prefix="qa_d24_llm_"))
        self.addCleanup(shutil.rmtree, client.out_dir, True)
        err = io.StringIO()
        with mock.patch("llm.urllib.request.urlopen", side_effect=OSError("boom")), \
                contextlib.redirect_stderr(err):
            out = client.chat("light", "sys", "user")
        self.assertIsNone(out)
        self.assertIn("[API] 语义接口调用失败：boom", err.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
