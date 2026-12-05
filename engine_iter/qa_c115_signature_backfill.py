# -*- coding: utf-8 -*-
"""C115-ITER 真实签字回填专项（零依赖）。

覆盖 11 条评审签字、8 条缺陷签字行、5 条测试计划确认、历史结论不变与 CI 未伪造。
运行：python -m pytest qa_c115_signature_backfill.py -q
"""
from __future__ import unicode_literals

import hashlib
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

CRITERIA = "c115_signature_backfill_criteria.json"
EXPECTED_HASH = "a5a416fe89bc6fc4006c81b86d3f26e4a077f018fa171b5cf3a346f660af42d3"


def _sha(rel):
    with open(os.path.join(HERE, rel), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _read(rel):
    with open(os.path.join(HERE, rel), encoding="utf-8") as f:
        return f.read()


class SignatureBackfillTests(unittest.TestCase):
    def setUp(self):
        self.criteria = json.loads(_read(CRITERIA))
        self.date_re = re.compile(self.criteria["date_regex"])

    def test_01_criteria_hash_locked(self):
        self.assertEqual(_sha(CRITERIA), EXPECTED_HASH)
        self.assertEqual(self.criteria["change_id"], "C115-ITER")
        self.assertEqual(self.criteria["status"], "locked_before_running")

    def test_02_review_log_all_11_signed(self):
        text = _read("REVIEW_LOG.md")
        markers = re.findall(r"- \*\*独立评审人签字\*\*：([^\n]+)", text)
        self.assertEqual(len(markers), 12)
        for line in markers:
            self.assertIn("吴猛", line)
            m = re.search(r"(\d{4}-\d{2}[-.]\d{1,2})", line)
            self.assertTrue(m, line)
            self.assertTrue(self.date_re.match(m.group(1)), line)
        self.assertNotIn("（待真实评审）", text)
        self.assertNotIn("（R-012 新增，待本人填写）", text)
        self.assertNotIn("所有签字栏为空", text)
        self.assertNotIn("____________", text)

    def test_03_review_log_historical_conclusions_unchanged(self):
        text = _read("REVIEW_LOG.md")
        self.assertIn("**结论**：**不通过**", text)
        self.assertIn("**真实 UAT 未执行**", text)
        self.assertIn("UAT-5 仍为 A 路径", text)
        self.assertIn("CI push 实跑无法本机完成", text)

    def test_04_defect_log_closed_set_updated(self):
        text = _read("DEFECT_LOG.md")
        self.assertIn("已关闭（经吴猛本人签字确认）", text)
        for did in ("DEF-001", "DEF-002", "DEF-005", "DEF-007", "DEF-008", "DEF-009"):
            self.assertIn(did, text)
        self.assertNotIn("已关闭 | **无**", text)
        self.assertNotIn("签字/日期仍留空", text)
        self.assertIn("待 push 实跑（本人已签知悉，未关闭）", text)
        self.assertIn("有意保留（本人已签知悉，未关闭）", text)

    def test_05_defect_signature_rows_all_signed(self):
        text = _read("DEFECT_LOG.md")
        rows = [line for line in text.splitlines()
                if line.startswith("| DEF-") and "| 吴猛" in line]
        self.assertEqual(len(rows), 8)
        for line in rows:
            m = re.search(r"\|\s*(\d{4}-\d{2}[-.]\d{1,2})\s*\|\s*$", line)
            self.assertTrue(m, line)
            self.assertTrue(self.date_re.match(m.group(1)), line)

    def test_06_test_plan_signature_rows_updated(self):
        text = _read("TEST_PLAN.md")
        self.assertIn("## 7. 评审与签字（C115 已由本人回填）", text)
        self.assertNotIn("工程侧签字留空", text)
        self.assertNotIn("待真实评审签字", text)
        self.assertNotIn("____________", text)
        for label in self.criteria["test_plan_signature_rows"]["rows"]:
            self.assertIn(label, text)

    def test_07_no_ai_predeclared_signature(self):
        for rel in ("REVIEW_LOG.md", "DEFECT_LOG.md", "TEST_PLAN.md"):
            text = _read(rel)
            self.assertNotIn("签字：AI", text)
            self.assertNotIn("签字：agent", text)
            self.assertNotIn("吴猛 | AI", text)

    def test_08_ci_not_forged(self):
        text = _read("REVIEW_LOG.md") + _read("DEFECT_LOG.md") + _read("TEST_PLAN.md")
        self.assertIn("pending_external_ci", text)
        self.assertNotIn("CI run_id: 1", text)
        self.assertNotIn("run_id=1", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
