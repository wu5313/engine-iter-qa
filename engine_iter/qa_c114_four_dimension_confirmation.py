# -*- coding: utf-8 -*-
"""C114-ITER 门禁剩余四维度确认专项（零依赖）。

覆盖用户选择、性能/兼容性收窄口径、可靠性 kill 报告、QA 流程状态更正与签字表。
运行：python -m pytest qa_c114_four_dimension_confirmation.py -q
"""
from __future__ import unicode_literals

import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import reliability_kill_drill as rkd  # noqa: E402

CRITERIA = "c114_four_dimension_confirmation_criteria.json"


def _read(rel):
    with open(os.path.join(HERE, rel), encoding="utf-8") as f:
        return f.read()


class FourDimensionConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.criteria = json.loads(_read(CRITERIA))

    def test_01_criteria_hash_and_decisions(self):
        self.assertEqual(rkd.sha256_file(os.path.join(HERE, CRITERIA)),
                         rkd.EXPECTED_CRITERIA_SHA256)
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(self.criteria["user_decisions"], {
            "performance": "本机单用户通过",
            "compatibility": "收窄范围通过",
            "reliability": "现在补做 kill 演练",
            "qa_process": "准备签字表由我填",
        })

    def test_02_performance_evidence_hash(self):
        rel = self.criteria["performance"]["evidence_path"]
        self.assertEqual(rkd.sha256_file(os.path.join(HERE, rel)),
                         self.criteria["performance"]["evidence_sha256"])

    def test_03_compatibility_claim_narrowed(self):
        readme = _read("README.md")
        self.assertIn("仅 Windows 11 + Python 3.13.14 已实测", readme)
        self.assertIn("Python 3.8+ / POSIX 未做矩阵验证", readme)
        self.assertNotIn("Python 3.8+ 标准库可跑", readme)

    def test_04_test_plan_statuses_updated(self):
        plan = _read("TEST_PLAN.md")
        self.assertNotIn("3 处 `skipTest` 假绿待修", plan)
        self.assertNotIn("有假绿遗留待复核", plan)
        self.assertNotIn("dev-coverage 补测中", plan)
        self.assertNotIn("约 140 实验脚本未逐行审查", plan)
        self.assertIn("通过（限定本机单用户 CLI 章节级流水线）", plan)
        self.assertIn("通过（限定 Windows 11 + Python 3.13.14）", plan)
        self.assertIn("通过（已验证真实进程中断恢复）", plan)

    def test_05_defect_log_statuses_updated(self):
        defects = _read("DEFECT_LOG.md")
        self.assertNotIn("修复中/处理中，待复核 | DEF-001、DEF-002、DEF-007", defects)
        self.assertIn("作者已签字，证据一致性成立", defects)
        self.assertIn("待 push 实跑（本人已签知悉，未关闭）", defects)
        self.assertIn("缺陷关闭确认签字表（C114 准备，C115 已由吴猛本人填写）", defects)

    def test_06_review_log_has_new_signed_records(self):
        review = _read("REVIEW_LOG.md")
        self.assertIn("R-010 · UAT 签字与证据一致性", review)
        self.assertIn("R-011 · 门禁剩余四维度确认", review)
        self.assertNotIn("（待真实评审）", review)
        lines = [line for line in review.splitlines()
                 if "独立评审人签字" in line]
        self.assertEqual(len(lines), 12)
        for line in lines:
            self.assertIn("吴猛", line)
            self.assertNotIn("____________", line)
        self.assertNotIn("（R-012 新增，待本人填写）", review)

    def test_07_reliability_kill_report_passes(self):
        path = os.path.join(HERE, "output", "reliability_kill", "kill_drill_report.json")
        with open(path, encoding="utf-8") as f:
            report = json.load(f)
        self.assertTrue(report["ok"])
        self.assertEqual(report["verdict"],
                         "FOUR_DIMENSIONS_CONFIRMED_PENDING_SIGNATURE")
        self.assertEqual(report["counts"]["failed"], 0)
        self.assertEqual(report["counts"]["total"], 11)
        for name in ("child_alive_before_kill", "ledger_unchanged_after_kill",
                     "no_final_report_after_kill", "rerun_demo_baseline"):
            check = next(c for c in report["checks"] if c["name"] == name)
            self.assertTrue(check["ok"], name)

    def test_08_signatures_are_human_not_ai(self):
        for rel in ("REVIEW_LOG.md", "DEFECT_LOG.md", "TEST_PLAN.md"):
            text = _read(rel)
            self.assertNotIn("签字：AI", text)
            self.assertNotIn("签字：agent", text)
        for rel in ("REVIEW_LOG.md", "DEFECT_LOG.md", "TEST_PLAN.md"):
            self.assertNotIn("____________", _read(rel))


if __name__ == "__main__":
    unittest.main(verbosity=2)
