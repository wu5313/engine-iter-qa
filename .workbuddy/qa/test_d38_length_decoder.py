# -*- coding: utf-8 -*-
"""D38：分段长度控制器回归（零依赖）。"""
from __future__ import unicode_literals

import os
import sys
import unittest

sys.path.insert(0, r"D:\MoE-AI\engine")
import length_decoder as ld


class D38LengthDecoder(unittest.TestCase):

    def _drive(self, target, per_segment, params=None):
        c = ld.LengthController(target, params)
        for i in range(c.segments):
            if c.status != "running":
                break  # over_limit / converged 后 fail-closed 禁止继续申请预算
            b = c.budget_for(i)
            text = "字" * per_segment(i, b)
            c.observe(i, text)
        return c

    def test_01_plan_snapshot(self):
        p = ld.plan(1000)
        self.assertEqual(p["target"], 1000)
        self.assertEqual(p["lo"], 950)
        self.assertEqual(p["hi"], 1050)
        self.assertEqual(p["segments"], 6)
        self.assertEqual(p["initial_budget"], 167)

    def test_02_converge_at_exact_budget(self):
        c = self._drive(1000, lambda i, b: b["budget"])
        self.assertEqual(c.status, "converged")
        self.assertTrue(c.verdict()["hit"])
        self.assertTrue(c.lo <= c.total <= c.hi)

    def test_03_over_limit_fail_closed(self):
        c = self._drive(1000, lambda i, b: 400)
        self.assertEqual(c.status, "over_limit")
        self.assertFalse(c.verdict()["hit"])
        # 生成器无视预算时会溢出 hard_max，控制器以 over_limit 显式拦截，
        # 不伪造达标；预算上限只在 budget_for 中给出，不强制截断正文。
        self.assertGreater(c.total, c.hard_max)

    def test_04_exhausted_below_target(self):
        c = self._drive(1000, lambda i, b: 50)
        self.assertEqual(c.status, "exhausted")
        self.assertFalse(c.verdict()["hit"])

    def test_05_empty_segment_fail_closed(self):
        c = ld.LengthController(1000)
        c.budget_for(0)
        with self.assertRaises(ld.LengthControlError):
            c.observe(0, "   ")

    def test_06_token_mode_without_counter_rejected(self):
        with self.assertRaises(ld.LengthControlError):
            ld.LengthController(1000, {"count_mode": "token"})

    def test_07_token_mode_with_counter(self):
        c = ld.LengthController(100, {"count_mode": "token", "segments": 2},
                                counter=lambda s: len(s))
        for i in range(2):
            c.budget_for(i)
            c.observe(i, "x" * 50)
        self.assertEqual(c.status, "converged")
        self.assertEqual(c.verdict()["count_mode"], "token")

    def test_08_invalid_target(self):
        for bad in (0, -1, 12.5, "1000"):
            with self.assertRaises(ld.LengthControlError):
                ld.LengthController(bad)

    def test_09_unknown_param(self):
        with self.assertRaises(ld.LengthControlError):
            ld.LengthController(1000, {"bogus": 1})

    def test_10_alpha_zero_keeps_base(self):
        c = ld.LengthController(1000, {"alpha": 0.0, "segments": 4})
        c.observe(0, "字" * 250)  # 无 budget_for 也能观测
        nxt = c.budget_for(1)
        self.assertEqual(nxt["budget"], 250)

    def test_11_truncate_at_sentence(self):
        text = "第一句。第二句。第三句没完"
        out, cut = ld.truncate_at_sentence(text, 12)
        self.assertTrue(cut)
        self.assertTrue(out.endswith("。"))
        self.assertLessEqual(len(out), 12)

    def test_12_truncate_no_sentence(self):
        out, cut = ld.truncate_at_sentence("没有标点的一段长文字", 5)
        self.assertTrue(cut)
        self.assertEqual(out, "没有标点的")

    def test_13_verdict_before_finish_rejected(self):
        c = ld.LengthController(1000)
        with self.assertRaises(ld.LengthControlError):
            c.verdict()

    def test_14_target_frozen(self):
        c = ld.LengthController(1000)
        c.target = 5000
        p = c.budget_for(0)
        self.assertEqual(c.lo, 950)  # 绑定区间创建时冻结
        self.assertLessEqual(p["budget"], 167)

    def test_15_budget_swing_detected(self):
        # alpha=1.0 且交替超额/欠额 → 预算 125→10→43→10 反向大幅摆动
        c = ld.LengthController(1000, {"segments": 8, "alpha": 1.0,
                                       "min_chunk": 10})
        for i, n in enumerate([300, 20, 300, 20, 300, 20]):
            if c.status != "running":
                break
            c.budget_for(i)
            c.observe(i, "字" * n)
        self.assertFalse(c.budget_stable)

    def test_17_truncate_avoids_unclosed_ascii_quote(self):
        # 回归：切点落在对白内句号会造成未闭合引号（"你是谁。截断）
        text = '她问了一句："你是谁。"男人转身走进雨里，只留下一句话。'
        out, cut = ld.truncate_at_sentence(text, 22)
        self.assertEqual(out.count('"') % 2, 0)
        # 合法切点可含完整对白 "你是谁。"，但绝不能留下未闭合的 "...。
        self.assertFalse(out.count('"') == 1)

    def test_18_truncate_avoids_unclosed_cn_quote(self):
        text = '他说：“你来了。”然后转身离开，雨还在下。'
        out, cut = ld.truncate_at_sentence(text, 12)
        self.assertEqual(out.count("\u201c"), out.count("\u201d"))

    def test_19_two_contracts_not_conflated(self):
        # 契约破裂防线：规划原义(remaining_monotone)与现义(budget_stable)
        # 是两个判据，不得同名。正常单调生成下前者恒真，后者可为假。
        c = ld.LengthController(1000, {"segments": 8, "alpha": 1.0,
                                       "min_chunk": 10})
        for i, n in enumerate([300, 20, 300, 20, 300, 20]):
            if c.status != "running":
                break
            c.budget_for(i)
            c.observe(i, "字" * n)
        self.assertTrue(c.remaining_monotone)   # 规划口径：恒真
        self.assertFalse(c.budget_stable)       # 现口径：抓到震荡
        self.assertFalse(hasattr(c, "monotone"))  # 旧名必须移除

    def test_16_budget_trace_records_current_segment(self):
        # 回归：observe 曾误记上一段 budget，导致轨迹失真
        c = ld.LengthController(1000, {"segments": 4})
        b0 = c.budget_for(0)
        c.observe(0, "字" * b0["budget"])
        b1 = c.budget_for(1)
        c.observe(1, "字" * b1["budget"])
        self.assertEqual(c.trace[0]["budget"], b0["budget"])
        self.assertEqual(c.trace[1]["budget"], b1["budget"])


if __name__ == "__main__":
    unittest.main()
