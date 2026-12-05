# -*- coding: utf-8 -*-
"""D14a-A：用标准库 trace 统计 6 个模块的语句覆盖率（不装任何第三方件）。

用法：cd D:\\Workbuddy\\写作库\\.workbuddy\\qa && python _cov_run.py
输出：stdout 打印 JSON + 人读表格；.cover 明细落到临时目录（路径一并打印）。

口径说明：
- 「语句覆盖率」= 被 trace 记录为执行过的可执行行 / trace 认定的全部可执行行。
  未执行的可执行行由 trace 的 show_missing 标注（.cover 中前缀 >>>>>> ）。
- ignoredirs 排除标准库，避免把 unittest/trace 自身算进来。
- 本工具只测「本模块测试套件触及到的路径」，不是全项目覆盖率：
  未被本套件驱动的路径会如实显示为 0，属被测范围声明，不是虚报。
"""
import json
import os
import re
import sys
import tempfile
import trace
import unittest

QA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, QA)

TARGETS = ["gate.py", "experts.py", "ledger.py",
           "report.py", "outline_slice.py", "context_pack.py"]


class _Quiet(unittest.TextTestResult):
    pass


def _run_suite():
    import test_d02_rules  # 导入即决定 ENGINE（QA_ENGINE 可覆盖）
    suite = unittest.defaultTestLoader.loadTestsFromModule(test_d02_rules)
    runner = unittest.TextTestRunner(stream=open(os.devnull, "w"),
                                     verbosity=0, resultclass=_Quiet)
    return runner.run(suite)


def _parse_cover(path):
    """解析 trace 写出的 .cover：返回 (executed_lines, missed_lines)。

    行格式：`%5d: ` 已执行（数字=命中次数）｜`>>>>>> ` 可执行但未执行｜`       ` 非可执行。
    """
    executed, missed = set(), set()
    hit_re = re.compile(r"^\s*\d+: ")
    with open(path, encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f, 1):
            raw = line.rstrip("\n")
            if raw.startswith(">>>>>>"):
                missed.add(i)
            elif hit_re.match(raw):
                executed.add(i)
    return executed, missed


def _ranges(nums):
    """[1,2,3,7,9,10] → '1-3, 7, 9-10'"""
    nums = sorted(nums)
    out, start, prev = [], None, None
    for n in nums:
        if start is None:
            start = prev = n
            continue
        if n == prev + 1:
            prev = n
            continue
        out.append((start, prev))
        start = prev = n
    if start is not None:
        out.append((start, prev))
    return ", ".join("%d" % a if a == b else "%d-%d" % (a, b) for a, b in out)


def main():
    coverdir = tempfile.mkdtemp(prefix="qa_cov_")
    tracer = trace.Trace(count=1, trace=0,
                         ignoredirs=[sys.prefix, sys.exec_prefix])
    result = tracer.runfunc(_run_suite)
    res = tracer.results()
    res.write_results(show_missing=True, summary=False, coverdir=coverdir)

    report = {"coverdir": coverdir,
              "suite_ok": result.wasSuccessful(),
              "tests_run": result.testsRun,
              "failures": len(result.failures),
              "errors": len(result.errors),
              "modules": {}}
    for t in TARGETS:
        base = os.path.splitext(t)[0]
        cov = os.path.join(coverdir, base + ".cover")
        if not os.path.exists(cov):
            report["modules"][t] = {"error": "无 .cover（模块未被任何测试触及）"}
            continue
        executed, missed = _parse_cover(cov)
        total = len(executed) + len(missed)
        pct = round(100.0 * len(executed) / total, 1) if total else 0.0
        report["modules"][t] = {
            "statements": total,
            "covered": len(executed),
            "missed": len(missed),
            "pct": pct,
            "missed_lines": sorted(missed),
            "missed_ranges": _ranges(missed),
        }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.stderr.write("\n[cover] 明细目录：%s\n" % coverdir)


if __name__ == "__main__":
    main()
