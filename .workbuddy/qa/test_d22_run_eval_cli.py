# -*- coding: utf-8 -*-
"""D22 run_eval CLI 级隔离回归（补 D18 只测库函数的盲区）。"""
import json
import os
import shutil
import sys
import tempfile
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
if _QA not in sys.path:
    sys.path.insert(0, _QA)
from _common import DEMO_LEDGER, run_cli  # noqa: E402
from _common import engine_on_path  # noqa: E402
engine_on_path()
from llm import TASK_SUBDIR  # noqa: E402

NEEDLES = ["叶孤鸿师门已投靠魔道", "开天残片", "金丹一层"]


class T22RunEvalCLI(unittest.TestCase):
    def setUp(self):
        self.out = tempfile.mkdtemp(prefix="qa_d22_eval_")
        self.addCleanup(shutil.rmtree, self.out, True)

    def test_01_cli_out_respected(self):
        rc, so, se = run_cli("run_eval.py", [
            "--mode", "task", "--ledger-dir", DEMO_LEDGER, "--out", self.out])
        self.assertEqual(rc, 0, so + se)
        fp = os.path.join(self.out, TASK_SUBDIR, "eval_task.md")
        self.assertTrue(os.path.exists(fp), so)
        self.assertEqual([f for f in os.listdir(self.out) if f.endswith(".md")], [])

    def test_02_banner_and_prompt(self):
        rc, so, se = run_cli("run_eval.py", [
            "--mode", "task", "--ledger-dir", DEMO_LEDGER, "--out", self.out])
        self.assertEqual(rc, 0, so + se)
        with open(os.path.join(self.out, TASK_SUBDIR, "eval_task.md"),
                  encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("本包含剧透", txt)
        self.assertIn("[剧透提示]", so)
        self.assertTrue(all(n in txt for n in NEEDLES), "判题 hidden 不得被过滤")

    def test_03_project_scan_prompt(self):
        proj = tempfile.mkdtemp(prefix="qa_d22_proj_")
        self.addCleanup(shutil.rmtree, proj, True)
        ledger_dir = os.path.join(proj, "04_台账")
        os.makedirs(ledger_dir, exist_ok=True)
        with open(os.path.join(ledger_dir, "project.json"), "w", encoding="utf-8") as f:
            json.dump({"name": "CLI提示测试"}, f)
        out = os.path.join(proj, "out")
        os.makedirs(out, exist_ok=True)
        rc, so, se = run_cli("run_eval.py", [
            "--mode", "task", "--ledger-dir", DEMO_LEDGER, "--out", out])
        self.assertEqual(rc, 0, so + se)
        self.assertIn("[扫描提示]", so)
        self.assertIn("排除「质检任务」目录", so)


if __name__ == "__main__":
    unittest.main(verbosity=2)
