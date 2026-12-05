# -*- coding: utf-8 -*-
"""D21 字数门禁端到端：补 D4/B3 的接线层覆盖盲区。"""
import os
import sys
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
if _QA not in sys.path:
    sys.path.insert(0, _QA)
from _common import Project, run_cli  # noqa: E402


class T21WordCountE2E(unittest.TestCase):
    def setUp(self):
        self.p = Project("字数门禁E2E")
        self.out = self.p.out("out")
        self.report = os.path.join(self.out, "report_C008.md")

    def tearDown(self):
        self.p.cleanup()

    def _run(self, card_text=None, body="测" * 100, root_card=False):
        if card_text is not None:
            name = "章卡.md" if root_card else os.path.join("02_大纲", "章卡.md")
            self.p.write(os.path.join(self.p.dir, name), card_text)
        fp = self.p.chapter(body)
        args = ["--chapter", fp, "--chapter-no", "8",
                "--ledger-dir", self.p.ledger, "--out", self.out]
        rc, so, se = run_cli("run_pipeline.py", args)
        if os.path.exists(self.report):
            with open(self.report, encoding="utf-8") as f:
                txt = f.read()
        else:
            txt = ""
        return rc, so + se, txt

    def test_01_no_card_is_not_enabled(self):
        rc, log, txt = self._run(body="测" * 10)
        self.assertEqual(rc, 2)  # demo ledger 自带 legacy findings；只看字数门禁分支
        self.assertIn("[字数门禁] 未启用", log)
        self.assertNotIn("字数不足", txt)

    def test_02_shortage_blocks(self):
        rc, log, txt = self._run("### 第 8 章\n- **字数分解**：1000 字\n", "测" * 100)
        self.assertEqual(rc, 2, log)
        self.assertIn("字数不足", txt)
        self.assertIn("预算来源：", txt)

    def test_03_missing_chapter_budget_fail_closed(self):
        rc, log, txt = self._run("### 第 7 章\n- **字数分解**：1000 字\n", "测" * 100)
        self.assertEqual(rc, 2, log)
        self.assertIn("检测不完整", txt)

    def test_04_root_card_also_applies(self):
        rc, log, txt = self._run("### 第 8 章\n- **字数分解**：1000 字\n", "测" * 100,
                                 root_card=True)
        self.assertEqual(rc, 2, log)
        self.assertIn("字数不足", txt)

    def test_05_punctuation_padding_blocks(self):
        rc, log, txt = self._run("### 第 8 章\n- **字数分解**：100 字\n",
                                 "，。！？" * 40)
        self.assertEqual(rc, 2, log)
        self.assertIn("字数虚高", txt)
        self.assertIn("🔴 拦截", txt)

    def test_06_invalid_range_fail_closed(self):
        rc, log, txt = self._run("### 第 8 章\n- **字数分解**：3000-2000 字\n", "测" * 100)
        self.assertEqual(rc, 2, log)
        self.assertIn("字数预算区间非法", txt)

    def test_07_nested_chapter_finds_root_card(self):
        self.p.write(os.path.join(self.p.dir, "章卡.md"),
                     "### 第 8 章\n- **字数分解**：1000 字\n")
        fp = self.p.chapter("测" * 100, name=os.path.join("卷1", "第0008章.md"))
        rc, so, se = run_cli("run_pipeline.py", [
            "--chapter", fp, "--chapter-no", "8",
            "--ledger-dir", self.p.ledger, "--out", self.out])
        self.assertEqual(rc, 2, so + se)
        self.assertIn("字数不足", self.ctx_report())

    def ctx_report(self):
        if os.path.exists(self.report):
            with open(self.report, encoding="utf-8") as f:
                return f.read()
        return ""


if __name__ == "__main__":
    unittest.main(verbosity=2)
