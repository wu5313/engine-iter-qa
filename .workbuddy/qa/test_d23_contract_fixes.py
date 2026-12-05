# -*- coding: utf-8 -*-
"""D23 契约修复回归：NameError as-library 路径 + 统一退出码。"""
import importlib.util
import os
import sys
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.environ.get("QA_ENGINE") or os.path.join(_ROOT, "engine")
if _ENGINE not in sys.path:
    sys.path.insert(0, _ENGINE)
from report import exit_code, incomplete_from_findings  # noqa: E402


class T23ContractFixes(unittest.TestCase):
    def test_01_repetition_main_no_nameerror_as_library(self):
        spec = importlib.util.spec_from_file_location(
            "isolated_repetition_for_d23", os.path.join(_ENGINE, "repetition.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        old_argv = sys.argv
        sys.argv = ["repetition", "chapter", "--file", os.path.join(_ENGINE, "config.json")]
        try:
            with self.assertRaises(SystemExit) as cm:
                mod.main()
        finally:
            sys.argv = old_argv
        self.assertEqual(cm.exception.code, 2)

    def test_02_exit_code_contract(self):
        self.assertEqual(exit_code([]), 0)
        self.assertEqual(exit_code([{"severity": "warning"}]), 0)
        self.assertEqual(exit_code([{"severity": "warning"}], warning_as_error=True), 1)
        self.assertEqual(exit_code([{"severity": "critical"}]), 2)
        self.assertEqual(exit_code([], incomplete=True), 2)
        self.assertEqual(exit_code([], error=True), 1)
        self.assertEqual(exit_code(["非 dict finding"]), 0)
        self.assertEqual(exit_code([{"gate": "GOV", "severity": "critical"}]), 2)

    def test_03_incomplete_matches_merge_semantics(self):
        # 标题含「检测不完整」但只是 warning：不是检测失败，不得误拦截
        soft = [{"expert": "E1", "severity": "warning", "title": "检测不完整：提示"}]
        self.assertFalse(incomplete_from_findings(soft))
        self.assertEqual(exit_code(soft, incomplete=False), 0)

        # 多个专家执行异常：merge 判检测不完整，exit_code 必须同样返回 2
        errs = [{"expert": "E%d" % i, "severity": "warning",
                 "title": "专家执行异常：语义接口失败"} for i in range(6)]
        self.assertTrue(incomplete_from_findings(errs))
        self.assertEqual(exit_code(errs, incomplete=True), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
