# -*- coding: utf-8 -*-
"""D20 独立冒烟集：CI 用 `-m smoke` 单独执行，覆盖 P0 与 demo 基线。"""
import os
import shutil
import sys
import tempfile
import unittest

try:
    import pytest
except ImportError:  # Python 3.8 embeddable 无 pytest；unittest 仍需可导入
    pytest = None

_QA = os.path.dirname(os.path.abspath(__file__))
if _QA not in sys.path:
    sys.path.insert(0, _QA)
from _common import DEMO_CHAPTER, DEMO_LEDGER, DEMO_OUTLINE, run_cli  # noqa: E402
from _common import engine_on_path  # noqa: E402
engine_on_path()
from llm import TASK_SUBDIR  # noqa: E402
from wordcount import count_chars, count_han  # noqa: E402

pytestmark = pytest.mark.smoke if pytest else None


class T20Smoke(unittest.TestCase):
    def test_01_demo_pipeline_baseline(self):
        out = tempfile.mkdtemp(prefix="qa_smoke_")
        self.addCleanup(shutil.rmtree, out, True)
        rc, so, se = run_cli("run_pipeline.py", [
            "--chapter", DEMO_CHAPTER, "--outline", DEMO_OUTLINE, "--chapter-no", "8",
            "--ledger-dir", DEMO_LEDGER, "--out", out])
        self.assertEqual(rc, 2, so + se)
        with open(os.path.join(out, "report_C008.md"), encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("发现总数：9", txt)
        self.assertIn("拦截项：4", txt)
        task_dir = os.path.join(out, TASK_SUBDIR)
        self.assertTrue(os.path.isdir(task_dir))
        # 发现数对 ≠ 语义能力跑过：必须确认任务包真的落盘。
        # 只查目录存在会让「info finding 仍产出、任务包写入失败」的假闭环漏过。
        for code in ("E3", "E7"):
            self.assertTrue(
                os.path.isfile(os.path.join(task_dir, "task_C008_%s.md" % code)),
                "语义任务包缺失：task_C008_%s.md（发现数正确不代表语义检查已执行）" % code)

    def test_02_wordcount_helpers(self):
        self.assertEqual(count_chars("汉字，。！？"), 6)
        self.assertEqual(count_han("汉字，。！？"), 2)

    def test_03_run_eval_cli_isolation(self):
        out = tempfile.mkdtemp(prefix="qa_smoke_eval_")
        self.addCleanup(shutil.rmtree, out, True)
        rc, so, se = run_cli("run_eval.py", [
            "--mode", "task", "--ledger-dir", DEMO_LEDGER, "--out", out])
        self.assertEqual(rc, 0, so + se)
        self.assertTrue(os.path.exists(os.path.join(out, TASK_SUBDIR, "eval_task.md")))
        self.assertEqual([f for f in os.listdir(out) if f.endswith(".md")], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
