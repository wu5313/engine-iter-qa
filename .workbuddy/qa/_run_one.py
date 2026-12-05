# -*- coding: utf-8 -*-
"""单次跑测试套件并把「逐用例通过/失败」输出为 JSON（供变异测试比对）。

ENGINE 由环境变量 QA_ENGINE 决定；不设则指向原始 engine 目录（只读）。
基线覆盖 d02 规则、d18 P0、d21 字数 E2E、d22 run_eval CLI、d23 契约回归。
"""
import json
import os
import sys
import unittest

QA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, QA)


class Recorder(unittest.TextTestResult):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.outcome = {}

    def addSuccess(self, test):
        super().addSuccess(test)
        self.outcome[str(test.id())] = "pass"

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.outcome[str(test.id())] = "fail"

    def addError(self, test, err):
        super().addError(test, err)
        self.outcome[str(test.id())] = "error"

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.outcome[str(test.id())] = "skip"

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self.outcome[str(test.id())] = "fail"


def main():
    import test_d02_rules
    import test_d18_p0_fixes
    import test_d21_wordcount_e2e
    import test_d22_run_eval_cli
    import test_d23_contract_fixes
    loader = unittest.defaultTestLoader
    suite = unittest.TestSuite([
        loader.loadTestsFromModule(m) for m in (
            test_d02_rules, test_d18_p0_fixes, test_d21_wordcount_e2e,
            test_d22_run_eval_cli, test_d23_contract_fixes)
    ])
    runner = unittest.TextTestRunner(stream=open(os.devnull, "w"), verbosity=0,
                                     resultclass=Recorder)
    result = runner.run(suite)
    print(json.dumps({
        "engine": test_d02_rules.ENGINE,
        "tests": result.outcome,
        "n": result.testsRun,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
