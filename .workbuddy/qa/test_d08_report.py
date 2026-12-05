# -*- coding: utf-8 -*-
"""D8 · 报告与输出（编号 35—42）

被审对象：D:\\Workbuddy\\写作库\\engine（严格只读）
运行：python -m unittest test_d08_report -v
"""
import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import ENGINE, Project, engine_on_path, run_cli

engine_on_path()
from report import normalize_finding, merge     # noqa: E402
from governance import G                        # noqa: E402
from symbolic import check_all as symbolic_check_all  # noqa: E402
from repetition import check_text               # noqa: E402
from ledger import Ledger                       # noqa: E402

BASE_CFG = os.path.join(ENGINE, "config.json")


def sources():
    """四种真实产出方的样本（形态取自源码）。"""
    return {
        "experts.Finding.to_dict": {"expert": "E2", "severity": "warning",
                                    "title": "状态矛盾", "detail": "d", "evidence": "e"},
        "governance.G": G("章末钩子", "warning", "钩子缺失", "d", "e"),
        "symbolic": {"severity": "critical", "title": "符号问题",
                     "detail": "d", "evidence": "e"},
        "graph_plan": {"severity": "warning", "title": "结构问题", "detail": "d"},
        "repetition": {"severity": "critical", "title": "同章完全重复句出现 2 次",
                       "detail": "x", "evidence": "本章正文"},
    }


class D08Report(unittest.TestCase):
    def setUp(self):
        self.p = Project("测试书名")
        self.body = self.p.chapter("叶尘出关。")

    def tearDown(self):
        self.p.cleanup()

    # ---- 35. normalize_finding 四源字段补齐 ----
    def test_35_normalize_four_sources(self):
        for name, f in sources().items():
            with self.subTest(source=name):
                out = normalize_finding(f)
                self.assertEqual(sorted(out), ["detail", "evidence", "expert",
                                               "severity", "title"],
                                 "%s 规范化后字段不全：%s" % (name, sorted(out)))
                self.assertTrue(out["expert"], "%s 规范化后 expert 为空" % name)
                self.assertIn(out["severity"], ("critical", "warning", "info"),
                              "%s severity 未归一：%s" % (name, out["severity"]))
        # governance.G 的 gate 应被折算为 expert
        self.assertEqual(normalize_finding(G("章末钩子", "warning", "x"))["expert"], "章末钩子")
        # repetition 无 expert / 无 gate → 回退默认 GOV
        self.assertEqual(normalize_finding(sources()["repetition"])["expert"], "GOV")
        # 真实输出方直采：symbolic / repetition 各跑一次
        real_sym = symbolic_check_all(Ledger(self.p.ledger), chapter=8)
        for f in real_sym:
            self.assertEqual(sorted(normalize_finding(f)),
                             ["detail", "evidence", "expert", "severity", "title"])

    # ---- 36. 未知 severity → info ----
    def test_36_unknown_severity(self):
        for sev in ("fatal", "CRITICAL", "", None, 3):
            with self.subTest(severity=sev):
                out = normalize_finding({"expert": "X", "severity": sev, "title": "t"})
                self.assertEqual(out["severity"], "info",
                                 "未知 severity %r 应归一为 info，实际 %s" % (sev, out["severity"]))

    # ---- 37. 非 dict → info 且不崩 ----
    def test_37_nondict_finding(self):
        for bad in ("字符串发现", None, 42, ["a"]):
            with self.subTest(value=bad):
                out = normalize_finding(bad)
                self.assertEqual(out["severity"], "info")
                self.assertEqual(out["expert"], "GOV")
                self.assertEqual(out["title"], str(bad))
        md, hold = merge(["崩了", None], 8, [], None, True)
        self.assertFalse(hold, "非 dict 发现归为 info，不应触发拦截")
        self.assertIn("字符串发现".replace("字符串发现", "崩了"), md)

    # ---- 38. 专家异常 ≥ 半数 → 检测不完整且阻断 ----
    def test_38_incomplete_detection(self):
        err = lambda c: {"expert": c, "severity": "warning",
                         "title": "专家执行异常：boom", "detail": "", "evidence": ""}
        # 2 个专家全异常 → 必须「检测不完整」且 hold
        md, hold = merge([err("E6"), err("E7")], 8, [], None, True)
        self.assertTrue(hold, "半数以上专家异常时必须阻断")
        self.assertIn("检测不完整", md, "结论应为「检测不完整」")
        self.assertNotIn("✅ 通过", md, "不得判为通过")
        # 4 个专家 1 个异常 → 不阻断，也不应标检测不完整
        md2, hold2 = merge([err("E6"), {"expert": "E7", "severity": "info", "title": "ok"},
                            {"expert": "E8", "severity": "info", "title": "ok"},
                            {"expert": "E9", "severity": "info", "title": "ok"}],
                           8, [], None, True)
        self.assertFalse(hold2, "1/4 异常不应阻断：%s" % hold2)
        self.assertNotIn("检测不完整", md2)
        # 边界：只有 1 个专家且异常 → 1*2 >= 1 → 判定不完整
        md3, hold3 = merge([err("E6")], 8, [], None, True)
        self.assertTrue(hold3, "唯一专家异常时应阻断")

    # ---- 39. 表格转义：detail/evidence 含 | 是否破坏表格 ----
    def test_39_table_escaping(self):
        # A) 端到端：真实数据里出现 `|`（正文重复句含竖线，E1 会把它写进 detail）
        s = "他抬头看向榜单 | 第一名竟是叶尘。"
        body = Project.write(os.path.join(self.p.dir, "03_正文", "带竖线.md"),
                             s + "\n\n" + s + "\n")
        out = self.p.out("out_pipe_real")
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", body, "--ledger-dir", self.p.ledger,
                              "--out", out, "--chapter-no", "8"])
        rep = os.path.join(out, "report_C008.md")
        self.assertTrue(os.path.exists(rep), "报告未落盘\n%s" % se)
        text = Project.read(rep)
        rows = [L for L in text.splitlines()
                if L.startswith("| ") and not L.startswith("| 级别")]
        self.assertTrue(rows, "报告未生成表格数据行")
        widths = {len(L.strip().strip("|").split("|")) for L in rows}
        self.assertEqual(widths, {4},
                         "【缺陷】report.py:76-79 用单元格拼接而未转义 detail/"
                         "evidence 里的竖线（也未处理换行）。正文重复句含竖线时，"
                         "4 列表格被撑成 " + str(widths) + " 列，Markdown 整表错行：\n"
                         + "\n".join(rows))

        # B) 纯合并层复现（不依赖 CLI）
        findings = [{"expert": "E6", "severity": "warning",
                     "title": "人设崩塌 | 关键项", "detail": "对照 character.csv[a|b] 行",
                     "evidence": "第 8 章 | 第 3 段"}]
        md, hold = merge(findings, 8, [], None, True)
        row = [L for L in md.splitlines()
               if L.startswith("| ") and not L.startswith("| 级别")][0]
        self.assertEqual(len(row.strip().strip("|").split("|")), 4,
                         "【缺陷】含 `|` 的标题/证据未转义，表格列数错乱：\n%s" % row)

    # ---- 40. 空 findings → 无发现行 ----
    def test_40_empty_findings(self):
        md, hold = merge([], 8, [], None, True)
        self.assertFalse(hold, "空 findings 不应拦截")
        self.assertIn("无发现", md, "空 findings 应显式给出「无发现」占位行")
        self.assertIn("| — | — | 无发现 | — |", md.replace("  ", " "),
                      "占位行格式不符 report.py:81：\n%s" % md)
        self.assertIn("发现总数：0", md)

    # ---- 41. critical 计数与 hold 一致 ----
    def test_41_critical_count_vs_hold(self):
        cases = [
            ([{"expert": "E1", "severity": "critical", "title": "a"}], True, 1),
            ([{"expert": "E1", "severity": "warning", "title": "b"}], False, 0),
            ([{"expert": "E1", "severity": "critical", "title": "a"},
              {"expert": "E2", "severity": "critical", "title": "b"},
              {"expert": "E3", "severity": "info", "title": "c"}], True, 2),
            ([{"expert": "E1", "severity": "fatal", "title": "未知级别"}], False, 0),
        ]
        for findings, expect_hold, expect_n in cases:
            with self.subTest(titles=[f["title"] for f in findings]):
                md, hold = merge(findings, 8, [], None, True)
                self.assertEqual(hold, expect_hold, "hold 与 critical 存在性不一致")
                m = re.search(r"拦截项：(\d+)", md)
                self.assertIsNotNone(m, "报告未给出拦截项计数")
                self.assertEqual(int(m.group(1)), expect_n,
                                 "拦截项计数应为 %d，实际 %s" % (expect_n, m.group(1)))
                if expect_hold:
                    self.assertIn("暂缓发布", md)
                else:
                    self.assertNotIn("暂缓发布", md)

    # ---- 42. 报告编码 UTF-8，可被 utf-8-sig 读取 ----
    def test_42_report_encoding(self):
        out = self.p.out("out_enc")
        card = self.p.card("### 第 8 章 山门\n\n闭关出关\n")
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", self.body, "--outline", card,
                              "--ledger-dir", self.p.ledger, "--out", out,
                              "--chapter-no", "8"])
        rep = os.path.join(out, "report_C008.md")
        with open(rep, "rb") as f:
            raw = f.read()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"),
                         "报告应为无 BOM 的 UTF-8（当前带 BOM）")
        raw.decode("utf-8")
        with open(rep, encoding="utf-8-sig") as f:
            text = f.read()
        self.assertIn("第 8 章", text)
        self.assertIn("本章质检报告", text)
        # 同样检查生成指导与任务包：不应带 BOM（避免下游读取出 \ufeff）
        for fn in os.listdir(os.path.join(out, "质检任务")):
            fp = os.path.join(out, "质检任务", fn)
            with open(fp, "rb") as f:
                b = f.read()
            self.assertFalse(b.startswith(b"\xef\xbb\xbf"), "%s 带 BOM" % fn)
            b.decode("utf-8")


if __name__ == "__main__":
    unittest.main(verbosity=2)
