# -*- coding: utf-8 -*-
"""D62 节点保护 fail-closed 回归用例。

锁定安全审查修复（run_pipeline.py:477-484）：governance 节点保护模块抛异常时
必须产出 expert=NP / severity=critical 的 finding，并在 stdout 显式报失败，
不再静默放行。用 sys.modules 注入临时损坏的 governance 模块，不改磁盘真实模块。
"""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import types
import unittest

sys.path.insert(0, r"D:\MoE-AI\.workbuddy\qa")
from _common import ENGINE, DEMO_CHAPTER, DEMO_LEDGER, TABLES  # noqa: E402

sys.path.insert(0, ENGINE)
import run_pipeline  # noqa: E402

FAULT = "QA-D62-FAULT-INJECTED"


@contextlib.contextmanager
def broken_governance():
    """临时把 governance 换成抛 OSError 的假模块，退出时恢复。"""
    fake = types.ModuleType("governance")

    def boom(*_a, **_kw):
        raise OSError(FAULT)

    fake.extract_node_protection = boom
    fake.check_against_node_protection = boom
    old = sys.modules.get("governance")
    sys.modules["governance"] = fake
    try:
        yield
    finally:
        if old is None:
            sys.modules.pop("governance", None)
        else:
            sys.modules["governance"] = old


class T62NodeProtectionFailClosed(unittest.TestCase):
    def test_node_protection_error_is_fail_closed(self):
        proj = tempfile.mkdtemp(prefix="qa_d62_")
        self.addCleanup(shutil.rmtree, proj, True)
        led = os.path.join(proj, "04_台账")
        os.makedirs(led, exist_ok=True)
        for t in TABLES:
            src = os.path.join(DEMO_LEDGER, t + ".csv")
            if os.path.exists(src):
                shutil.copy(src, os.path.join(led, t + ".csv"))
        for fp in (os.path.join(led, "project.json"),
                   os.path.join(proj, "project.json")):
            shutil.copy(os.path.join(DEMO_LEDGER, "project.json"), fp)
        chapter = os.path.join(proj, "第0008章.md")
        shutil.copy(DEMO_CHAPTER, chapter)
        out = os.path.join(proj, "out")

        # 在 merge 入口截获 findings 实参，直接断言 finding 结构，
        # 避免从 markdown 报告反推 severity（标题字符串判定不可靠）。
        captured = {}
        real_merge = run_pipeline.merge

        def spy_merge(findings, *a, **kw):
            captured["findings"] = list(findings)
            return real_merge(findings, *a, **kw)

        buf = io.StringIO()
        old_argv = sys.argv
        try:
            sys.argv = ["run_pipeline.py", "--chapter", chapter,
                        "--chapter-no", "8", "--ledger-dir", led, "--out", out]
            run_pipeline.merge = spy_merge
            with broken_governance():
                with contextlib.redirect_stdout(buf):
                    try:
                        run_pipeline.main()
                    except SystemExit:
                        pass
        finally:
            sys.argv = old_argv
            run_pipeline.merge = real_merge

        stdout = buf.getvalue()
        findings = captured.get("findings", [])
        np = [f for f in findings
              if isinstance(f, dict) and f.get("expert") == "NP"]

        with self.subTest("① findings 含 expert=NP / severity=critical"):
            self.assertTrue(np, "未捕获到 NP finding：%s" % findings[:6])
            self.assertTrue(any(f.get("severity") == "critical" for f in np),
                            "NP finding 不是 critical：%s" % np)
            self.assertTrue(any(FAULT in str(f.get("detail", "")) for f in np),
                            "NP finding detail 未含注入故障信息：%s" % np)

        with self.subTest("② stdout 出现节点保护失败字样"):
            self.assertIn("节点保护", stdout)
            self.assertIn("失败", stdout)
            self.assertIn("已按 critical 上报", stdout)

        with self.subTest("③ 不再静默放行"):
            self.assertNotIn("[节点保护] 跳过", stdout)
            rep_fp = os.path.join(out, "report_C008.md")
            self.assertTrue(os.path.isfile(rep_fp), "未落盘质检报告")
            with open(rep_fp, encoding="utf-8") as handle:
                report = handle.read()
            self.assertIn("检测不完整：节点保护执行失败", report)
            self.assertIn("NP", report)


if __name__ == "__main__":
    unittest.main()
