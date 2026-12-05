# -*- coding: utf-8 -*-
"""C101-ITER / P0-1：路由执行闭环自证伪故障注入（零依赖）。

失败判据（改动前）：专家 run() 抛异常被降级 warning 后仍写入 executed_experts；
compare([], []) 判 ok=True；E-boom 无法证伪。
通过判据：成功/失败独立回执，失败并入 missing 且产 critical；空激活集 ok=False。
运行：python -m pytest qa_route_exec_closure_failclosed.py -q
"""
from __future__ import unicode_literals

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import route_exec_closure as rec  # noqa: E402
import run_pipeline as rp  # noqa: E402


class _OkExpert(object):
    def run(self, ctx):
        return [{"expert": "E-OK", "severity": "info",
                 "title": "正常发现", "detail": "", "evidence": ""}]


class _BoomExpert(object):
    def run(self, ctx):
        raise RuntimeError("E-boom")


class RouteExecClosureTests(unittest.TestCase):
    def test_01_failed_expert_counts_as_missing(self):
        r = rec.compare(["E1", "E2"], ["E1"], failed=["E2"])
        self.assertFalse(r["ok"])
        self.assertEqual(r["failed"], ["E2"])
        self.assertIn("E2", r["missing"])

    def test_02_empty_active_is_not_trusted(self):
        r = rec.compare([], [])
        self.assertFalse(r["ok"])
        self.assertIn("无任何专家激活", r["reason"])

    def test_03_backward_compatible_success_case(self):
        self.assertTrue(rec.compare(["E1", "E2"], ["E2", "E1"])["ok"])
        r = rec.compare(["E1", "E2"], ["E1", "E9"])
        self.assertEqual(r["missing"], ["E2"])
        self.assertEqual(r["unexpected"], ["E9"])

    def test_04_pipeline_helper_receipts_and_critical(self):
        active = ["E1", "E2", "E3", "E4"]
        experts = {"E1": _OkExpert(), "E2": _BoomExpert(), "E4": _OkExpert()}
        found, executed, failed = rp._execute_active_experts(
            active, experts, {}, [], [])
        self.assertEqual(executed, ["E1", "E4"])
        self.assertEqual(failed, ["E2"])       # E3 注册表缺失不产回执
        critical = [f for f in found if f["severity"] == "critical"]
        self.assertEqual(len(critical), 1)
        self.assertIn("专家执行异常", critical[0]["title"])
        closure = rec.compare(active, executed, failed=failed)
        self.assertFalse(closure["ok"])
        self.assertEqual(closure["missing"], ["E2", "E3"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
