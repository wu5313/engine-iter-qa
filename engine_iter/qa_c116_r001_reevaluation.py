# -*- coding: utf-8 -*-
"""C116-ITER R-001 当前状态复评专项（零依赖）。

覆盖 R-001 历史结论不回改、R-012 新增空签字、B-1/B-2/S-1—S-8 逐项索引、
残余边界与 CI pending。运行：python -m pytest qa_c116_r001_reevaluation.py -q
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

CRITERIA = "c116_r001_reevaluation_criteria.json"
EXPECTED_HASH = "8a66fb679e89d6d64b61505177b9a53b4ffa25d09061eb1bb91223e7e25d722f"
EVIDENCE = "output/gate_confirmation/c116_r001_current_state.json"


def _sha(rel):
    with open(os.path.join(HERE, rel), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _read(rel):
    with open(os.path.join(HERE, rel), encoding="utf-8") as f:
        return f.read()


class R001ReevaluationTests(unittest.TestCase):
    def setUp(self):
        self.criteria = json.loads(_read(CRITERIA))
        self.review = _read("REVIEW_LOG.md")

    def test_01_criteria_hash_locked(self):
        self.assertEqual(_sha(CRITERIA), EXPECTED_HASH)
        self.assertEqual(self.criteria["change_id"], "C116-ITER")
        self.assertEqual(self.criteria["status"], "locked_before_running")

    def test_02_r001_original_verdict_unchanged(self):
        self.assertIn("R-001 · 全栈测试与全项目代码审查", self.review)
        self.assertIn("**结论**：**不通过**", self.review)
        self.assertIn("**独立评审人签字**：吴猛", self.review)

    def test_03_r012_exists_and_is_signed(self):
        self.assertIn("### R-012 · R-001 历史问题当前处置复评", self.review)
        self.assertNotIn("（R-012 新增，待本人填写）", self.review)
        self.assertLess(self.review.index("R-011"), self.review.index("R-012"))
        lines = [line for line in self.review.splitlines()
                 if "独立评审人签字" in line]
        self.assertEqual(len(lines), 12)
        self.assertIn("吴猛", lines[11])
        self.assertNotIn("____________", lines[11])

    def test_04_all_ten_items_indexed(self):
        for item in ("B-1", "B-2", "S-1", "S-2", "S-3", "S-4", "S-5", "S-6", "S-7", "S-8"):
            self.assertIn(item, self.review)

    def test_05_evidence_index_shape(self):
        with open(os.path.join(HERE, EVIDENCE), encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["change_id"], "C116-ITER")
        self.assertEqual(data["criteria_sha256"], EXPECTED_HASH)
        self.assertEqual(data["r001_original_verdict"]["verdict"], "不通过")
        self.assertTrue(data["r001_original_verdict"]["must_not_rewrite"])
        self.assertEqual(set(data["current_status"]),
                         {"B-1", "B-2", "S-1", "S-2", "S-3", "S-4", "S-5", "S-6", "S-7", "S-8"})

    def test_06_current_statuses_honest(self):
        with open(os.path.join(HERE, EVIDENCE), encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["current_status"]["B-1"]["status"], "已关闭")
        self.assertEqual(data["current_status"]["B-2"]["status"], "限定关闭")
        self.assertIn("外部 CI 待实跑", data["current_status"]["S-3"]["status"])
        self.assertEqual(data["current_status"]["S-5"]["status"], "部分关闭")
        self.assertIn("未功能修复", data["current_status"]["S-7"]["status"])
        self.assertIn("主体已关闭", data["current_status"]["S-8"]["status"])

    def test_07_remaining_boundaries_not_hidden(self):
        text = _read(EVIDENCE)
        self.assertIn("pending_external_ci", text)
        self.assertIn("不得伪造 run_id", text)
        self.assertIn("死配置", text)
        self.assertIn("有意保留", text)
        self.assertIn("签字栏留空", text)

    def test_08_overall_gate_still_conditional(self):
        with open(os.path.join(HERE, EVIDENCE), encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["overall_current_gate"], "有条件通过")
        self.assertIn("CI push 外部实跑", data["overall_reason"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
