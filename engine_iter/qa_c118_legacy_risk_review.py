# -*- coding: utf-8 -*-
"""C118-ITER 遗留风险当前状态复核专项（零依赖）。"""
from __future__ import unicode_literals

import hashlib
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

CRITERIA = "c118_legacy_risk_review_criteria.json"
EXPECTED_HASH = "fb9234a88ba4a8f84523fdf4cb70cad61abb13947e97dbb67ff48a9190c6db9e"
REPORT = ".workbuddy/audit_reports/修复验收报告_C101_C102_C103_20261205.md"
REVIEW_LOG = "CODE_REVIEW_LOG.md"
STATE = "output/gate_confirmation/c118_legacy_risk_review_state.json"


def _sha(rel):
    with open(os.path.join(HERE, rel), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _read(rel):
    with open(os.path.join(HERE, rel), encoding="utf-8") as f:
        return f.read()


def _sha12(rel):
    return _sha(rel)[:12]


class C118LegacyRiskReviewTests(unittest.TestCase):
    def test_01_criteria_hash_locked(self):
        self.assertEqual(_sha(CRITERIA), EXPECTED_HASH)
        c = json.loads(_read(CRITERIA))
        self.assertEqual(c["change_id"], "C118-ITER")
        self.assertEqual(c["status"], "locked_before_running")
        self.assertEqual(c["decision"]["pass_verdict"],
                         "LEGACY_RISKS_REVIEWED_CI_PENDING")

    def test_02_original_section_five_intact(self):
        text = _read(REPORT)
        self.assertIn("## 五、遗留风险与下一步（如实标注）", text)
        block = text.split("## 五、遗留风险与下一步（如实标注）", 1)[1]
        block = block.split("## 六、变更纪律核对", 1)[0]
        lines = [line.strip() for line in block.splitlines()
                 if re.match(r"^\d+\. \*\*", line.strip())]
        self.assertEqual(len(lines), 8)
        self.assertIn("1. **UAT 未执行**", text)
        self.assertIn("8. **测试计划/评审/缺陷记录**", text)

    def test_03_append_section_and_criteria_hash(self):
        text = _read(REPORT)
        self.assertIn("## 七、当前状态复核（C118-ITER，2026-12-05，追加章节）", text)
        self.assertIn("criteria_hash `fb9234a8…`", text)
        self.assertIn("不回改第五节 8 条历史快照", text)
        self.assertIn("整体门禁仍为**有条件通过**", text)

    def test_04_status_matrix(self):
        text = _read(REPORT)
        expected = {
            1: "部分闭环", 2: "已闭环", 3: "已闭环", 4: "部分闭环",
            5: "未闭环", 6: "未闭环，按边界保留", 7: "部分闭环", 8: "已闭环",
        }
        for n, status in expected.items():
            self.assertIn("| %d | " % n, text)
        self.assertIn("| 1 | UAT 未执行 | 部分闭环 |", text)
        self.assertIn("| 2 | 性能无基线 | 已闭环 |", text)
        self.assertIn("| 3 | 变异未实测 | 已闭环 |", text)
        self.assertIn("| 4 | 真实 HTTP 端点 | 部分闭环 |", text)
        self.assertIn("| 5 | CI job 需实跑 | 未闭环 |", text)
        self.assertIn("| 6 | 冻结链遗留 | 未闭环，按边界保留 |", text)
        self.assertIn("| 7 | 约 140 个实验脚本 | 部分闭环 |", text)
        self.assertIn("| 8 | 测试计划/评审/缺陷记录 | 已闭环 |", text)

    def test_05_incremental_review_appended(self):
        text = _read(REVIEW_LOG)
        self.assertIn("## 5. C118-ITER 增量审查（2026-12-05，追加章节）", text)
        self.assertIn("## 4. 交接说明", text)
        for rel in ("prepare_uat.py", "reliability_kill_drill.py",
                    "uat_evidence_consistency.py"):
            self.assertIn("`%s`" % rel, text)
            self.assertIn(_sha12(rel), text)
        self.assertIn("无 blocker / 无 critical / 无 major", text)
        self.assertIn("当前非 `qa_*` 顶层脚本 131", text)

    def test_06_git_block_not_forged(self):
        report = _read(REPORT)
        defect = _read("DEFECT_LOG.md")
        self.assertIn("均非 Git 仓库、无 remote", report)
        self.assertIn("待 push 实跑", defect)
        self.assertIn("无真实 CI run_id 前不得关闭", defect)
        self.assertNotIn("run_id=1", report + defect)
        self.assertNotIn("CI run_id: 1", report + defect)

    def test_07_state_report_shape(self):
        with open(os.path.join(HERE, STATE), encoding="utf-8") as f:
            d = json.load(f)
        self.assertEqual(d["change_id"], "C118-ITER")
        self.assertEqual(d["criteria_sha256"], EXPECTED_HASH)
        self.assertEqual(d["verdict"], "LEGACY_RISKS_REVIEWED_CI_PENDING")
        self.assertEqual(d["counts"], {"total": 8, "closed": 3,
                                       "partial": 3, "open": 2})
        self.assertEqual(d["overall_gate"], "有条件通过")
        self.assertTrue(d["boundary"]["history_report_unchanged"])
        self.assertTrue(d["boundary"]["no_ci_run_id_forged"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
