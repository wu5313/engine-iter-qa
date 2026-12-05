# -*- coding: utf-8 -*-
"""C117-ITER R-012 签字回填专项（零依赖）。"""
from __future__ import unicode_literals

import hashlib
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

CRITERIA = "c117_r012_signature_backfill_criteria.json"
EXPECTED_HASH = "63f198196eb9840b94a5ffa31e365fdffe1e611f31a9c7bb1882224863531a07"


def _sha(rel):
    with open(os.path.join(HERE, rel), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _read(rel):
    with open(os.path.join(HERE, rel), encoding="utf-8") as f:
        return f.read()


class R012SignatureBackfillTests(unittest.TestCase):
    def test_01_criteria_hash_locked(self):
        self.assertEqual(_sha(CRITERIA), EXPECTED_HASH)
        c = json.loads(_read(CRITERIA))
        self.assertEqual(c["change_id"], "C117-ITER")
        self.assertEqual(c["status"], "locked_before_running")

    def test_02_all_12_signature_rows_signed(self):
        text = _read("REVIEW_LOG.md")
        markers = re.findall(r"- \*\*独立评审人签字\*\*：([^\n]+)", text)
        self.assertEqual(len(markers), 12)
        for line in markers:
            self.assertIn("吴猛", line)
            m = re.search(r"(\d{4}-\d{2}[-.]\d{1,2})", line)
            self.assertTrue(m, line)
            self.assertTrue(re.match(r"^2026-12[-.]0?5$", m.group(1)), line)
        self.assertNotIn("____________", text)

    def test_03_r012_marker_removed_and_conclusion_unchanged(self):
        text = _read("REVIEW_LOG.md")
        self.assertNotIn("（R-012 新增，待本人填写）", text)
        self.assertIn("### R-012 · R-001 历史问题当前处置复评", text)
        self.assertIn("R-001 历史「不通过」成立且保留", text)
        self.assertIn("整体门禁仍为**有条件通过**", text)

    def test_04_r001_history_unchanged(self):
        text = _read("REVIEW_LOG.md")
        self.assertIn("**结论**：**不通过**", text)
        self.assertIn("**独立评审人签字**：吴猛", text)
        self.assertNotIn("结论：通过", text.split("### R-002")[0])

    def test_05_c116_frozen_artifacts_unchanged(self):
        self.assertEqual(_sha("c116_r001_reevaluation_criteria.json"),
                         "8a66fb679e89d6d64b61505177b9a53b4ffa25d09061eb1bb91223e7e25d722f")
        self.assertEqual(_sha("output/gate_confirmation/c116_r001_current_state.json"),
                         "fab2206134c404098e5bb71f6a38f02b73dc21a4a01977423b6e986eda8e68e8")

    def test_06_ci_not_forged(self):
        text = _read("REVIEW_LOG.md") + _read("DEFECT_LOG.md") + _read("TEST_PLAN.md")
        self.assertIn("pending_external_ci", text)
        self.assertNotIn("run_id=1", text)
        self.assertNotIn("CI run_id: 1", text)

    def test_07_state_report_shape(self):
        p = os.path.join(HERE, "output/gate_confirmation/c117_r012_signature_state.json")
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        self.assertEqual(d["change_id"], "C117-ITER")
        self.assertEqual(d["verdict"], "R012_SIGNED_CI_PENDING")
        self.assertEqual(d["signature_facts"]["signed_rows"], 12)
        self.assertEqual(d["overall_gate"], "有条件通过")

    def test_08_no_ai_predeclared_signature(self):
        text = _read("REVIEW_LOG.md")
        self.assertNotIn("签字：AI", text)
        self.assertNotIn("签字：agent", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
