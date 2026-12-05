# -*- coding: utf-8 -*-
"""D61：C061 CPU 控制变量实验的口径与纪律回归。

锁定：① 判据运行前锁定且不被事后改写；② 复核复用 forward_7b_review
同一 _parse_result，不另起匹配口径；③ 本地结果不得调用 billing-results
（账目污染）；④ 不达标时明确 FAIL，不静默放行。
"""
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.path.join(_ROOT, "engine")
_PROJ = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信")
_TOOLS = os.path.join(_PROJ, "_tools")
_COMPARE = os.path.join(_PROJ, "_data", "compare")
for _p in (_ENGINE, _QA):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class T61CpuControl(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_d61_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.criteria_path = os.path.join(_COMPARE, "cpu_control_criteria.json")
        self.review = _load(os.path.join(_TOOLS, "cpu_control_review.py"),
                            "cpu_control_review")
        self.base = _load(os.path.join(_TOOLS, "forward_7b_review.py"),
                          "forward_7b_review")

    def test_01_criteria_locked_before_run(self):
        self.assertTrue(os.path.exists(self.criteria_path), "判据须运行前落盘")
        with io.open(self.criteria_path, encoding="utf-8") as f:
            c = json.load(f)
        self.assertTrue(c.get("no_posthoc_change"))
        self.assertEqual(c["criteria"]["evidence_rate_min"], 0.80)
        self.assertIn("PASS", c["decision"])
        self.assertIn("FAIL", c["decision"])

    def test_02_review_reuses_same_parser(self):
        """复核器加载的模块路径必须与核显基线复核一致。"""
        self.assertIn("forward_7b_review", os.path.normcase(
            self.review.REVIEW_MODULE))
        self.assertEqual(self.review.TASKS, self.base.TASKS)

    def test_03_no_empty_is_hard_check(self):
        with io.open(self.criteria_path, encoding="utf-8") as f:
            c = json.load(f)
        out = self.review.evaluate(self.tmp, c)
        self.assertFalse(out["checks"]["no_empty"], "零结果目录不得判通过")
        self.assertFalse(out["passed"])

    def test_04_verdict_fail_is_explicit(self):
        """不达标必须输出 FAIL，不得静默放行。"""
        with io.open(self.criteria_path, encoding="utf-8") as f:
            c = json.load(f)
        out = self.review.evaluate(self.tmp, c)
        self.assertFalse(out["passed"])
        # main() 的裁决串必须含明确不接入语义
        with io.open(os.path.join(_TOOLS, "cpu_control_review.py"),
                     encoding="utf-8") as f:
            main_src = f.read()
        self.assertIn("不接入", main_src)

    def test_05_billing_pollution_guard_documented(self):
        """本地结果不得记 WorkBuddy 积分（C022 账目纪律）。"""
        with io.open(os.path.join(_ENGINE, "FROZEN.md"),
                     encoding="utf-8") as f:
            frozen = f.read()
        self.assertIn("账目污染", frozen)


if __name__ == "__main__":
    unittest.main()
