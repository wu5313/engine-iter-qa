# -*- coding: utf-8 -*-
"""C101-ITER / P0-4：report 检测不完整判定故障注入（零依赖）。

失败判据（改动前）：4 专家各 1 正常 finding + 1 专家异常 → 1*2 < 4，
incomplete=False；异常被淹没，章节被错误放行。
通过判据：任一「专家执行异常」即 incomplete=True；分母取 active 声明激活
清单（含激活但零发现的专家），不再从 findings 反推。
运行：python -m pytest qa_report_incomplete.py -q
"""
from __future__ import unicode_literals

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import report  # noqa: E402


def _finding(expert, title="正常发现", severity="info"):
    return {"expert": expert, "severity": severity, "title": title,
            "detail": "", "evidence": ""}


class ReportIncompleteTests(unittest.TestCase):
    def test_01_four_normal_plus_one_exception_is_incomplete(self):
        active = ["E1", "E2", "E3", "E4"]
        findings = [_finding(x) for x in active]
        findings.append(_finding("E2", "专家执行异常：语义接口无响应", "warning"))
        detail = report.incomplete_detail(findings, active_experts=active)
        self.assertTrue(detail["incomplete"])
        self.assertEqual(detail["errors"], 1)
        self.assertEqual(detail["denominator"], 4)
        self.assertEqual(detail["error_experts"], ["E2"])
        self.assertTrue(report.incomplete_from_findings(
            findings, active_experts=active))
        md, hold = report.merge(findings, 8, [], None, True,
                                active_experts=active)
        self.assertTrue(hold)
        self.assertIn("检测不完整", md)
        self.assertIn("激活分母 4", md)

    def test_02_active_zero_finding_expert_in_denominator(self):
        active = ["E1", "E2", "E3", "E4", "E5"]
        # E3/E5 激活但零发现；异常来自 E4。旧口径只能从 findings 反推到 3 个专家。
        findings = [_finding("E1"), _finding("E2"),
                    _finding("E4", "专家执行异常：run() 抛异常", "critical")]
        detail = report.incomplete_detail(findings, active_experts=active)
        self.assertTrue(detail["incomplete"])
        self.assertEqual(detail["active"], active)
        self.assertEqual(detail["denominator"], 5)
        legacy = report.incomplete_detail(findings)
        self.assertEqual(legacy["denominator"], 3)
        md, hold = report.merge(findings, 8, [], None, True,
                                active_experts=active)
        self.assertTrue(hold)
        self.assertIn("激活分母 5", md)

    def test_03_no_exception_keeps_findings_and_exit_code_unchanged(self):
        active = ["E1", "E2", "E3"]
        findings = [_finding("E1"), _finding("E2", "普通警告", "warning")]
        detail = report.incomplete_detail(findings, active_experts=active)
        self.assertFalse(detail["incomplete"])
        self.assertEqual(detail["denominator"], 3)
        md, hold = report.merge(findings, 8, [], None, True,
                                active_experts=active)
        self.assertFalse(hold)
        self.assertNotIn("检测不完整", md)
        self.assertIn("发现总数：2", md)
        self.assertEqual(report.exit_code(findings, incomplete=False), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
