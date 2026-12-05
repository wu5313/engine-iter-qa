# -*- coding: utf-8 -*-
"""D00 验收基线（3 条）

27. demo 金样：run_pipeline --chapter demo/chapter.md --outline demo/outline.md
    --chapter-no 8 --ledger-dir demo/ledger → 退出码 2、C030 起拦截 4 条
28. 发现总数与 FROZEN 声明（C030 起 9 发现 4 拦截）是否一致
29. 剧透终验：demo 全产物中 hidden 内容泄漏数应为 0

被审仓库只读；demo/ledger 只被读取，输出全部落临时目录。
"""
import csv
import os
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, r"D:\MoE-AI\.workbuddy\qa")
from _common import (DEMO_CHAPTER, DEMO_LEDGER, DEMO_OUTLINE, ENGINE,  # noqa: E402
                     Project, grep_text, run_cli)

REPORT_NAME = "report_C008.md"
TASK_SUBDIR = "质检任务"


def demo_out():
    """跑一次 demo 金样，返回 (rc, stdout, stderr, out_dir, report_text)。"""
    out = tempfile.mkdtemp(prefix="qa_d00_out_")
    rc, so, se = run_cli("run_pipeline.py",
                         ["--chapter", DEMO_CHAPTER, "--outline", DEMO_OUTLINE,
                          "--chapter-no", "8", "--ledger-dir", DEMO_LEDGER, "--out", out])
    rep = os.path.join(out, REPORT_NAME)
    text = Project.read(rep) if os.path.exists(rep) else ""
    return rc, so, se, out, text


def parse_table(report_text):
    """解析报告 Markdown 表：返回 [(级别, 专家, 发现)]。"""
    rows = []
    for line in report_text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and cells[0].startswith(("🔴", "🟡", "🔵")):
            rows.append((cells[0], cells[1], cells[2]))
    return rows


def frozen_baseline_demo():
    """从 FROZEN.md 读取 demo 章回归基线的声明数字。"""
    text = Project.read(os.path.join(ENGINE, "FROZEN.md"))
    for line in text.splitlines():
        if "demo 章" in line and "发现" in line:
            m = re.search(r"(\d+)\s*发现\s*(\d+)\s*拦截", line)
            if m:
                return int(m.group(1)), int(m.group(2)), line.strip()
    return None, None, ""


def hidden_needles():
    """从 demo 台账抽取「生成侧永不得外泄」的内容（FROZEN 第五节剧透锁两层）。"""
    needles = []

    def rows(name):
        fp = os.path.join(DEMO_LEDGER, name + ".csv")
        if not os.path.exists(fp):
            return []
        with open(fp, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    for r in rows("foreshadow"):
        if (r.get("可见性") or "").strip() == "hidden":
            needles.append(r.get("谜底"))
    for r in rows("character"):
        needles.append(r.get("作者私藏过往"))
    for r in rows("growth"):
        needles += [r.get("终点状态"), r.get("不可逆点")]
    for r in rows("ensemble"):
        needles.append(r.get("副本章范围"))
    for r in rows("cp"):
        needles.append(r.get("下一阶段标志"))
    for name in ("state", "naming", "timeline", "character", "ensemble"):
        for r in rows(name):
            if (r.get("可见性") or "").strip() == "hidden":
                for k, v in r.items():
                    if k in ("ID", "可见性") or not v:
                        continue
                    needles.append(v)
    clean, seen = [], set()
    for n in needles:
        n = (n or "").strip()
        if len(n) < 4 or n in seen:
            continue
        if re.fullmatch(r"[\d\-–—./]+", n):   # 纯编号/区间，字面命中无意义
            continue
        seen.add(n)
        clean.append(n)
    return clean


class D00Acceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rc, cls.so, cls.se, cls.out, cls.report = demo_out()
        cls.addClassCleanup(shutil.rmtree, cls.out, True)

    # ------------------------------------------------------------ 27
    def test_27a_exit_code_2(self):
        self.assertEqual(self.rc, 2,
                         "demo 金样应拦截（退出码 2）；实际 %d\n%s\n%s" % (
                             self.rc, self.so, self.se))
        self.assertIn("暂缓发布", self.so)

    def test_27b_three_critical(self):
        rows = parse_table(self.report)
        crit = [r for r in rows if r[0].startswith("🔴")]
        self.assertEqual(len(crit), 4, "C030 起含 RG/R3 共 4 条；实际 %d：%s" % (len(crit), crit))
        self.assertIn("发现总数：%d ｜ 拦截项：%d" % (len(rows), len(crit)),
                      self.report,
                      "报告头部统计与实际表格不一致\n%s" % self.report)
        experts = {r[1] for r in crit}
        self.assertTrue({"E2", "E3", "E4"} <= experts,
                        "三条拦截应覆盖 E2/E3/E4；实际 %s" % experts)

    # ------------------------------------------------------------ 28
    def test_28a_total_matches_frozen(self):
        n_frozen, n_crit_frozen, line = frozen_baseline_demo()
        self.assertIsNotNone(n_frozen, "FROZEN.md 未找到 demo 章回归基线声明")
        rows = parse_table(self.report)
        self.assertEqual(len(rows), n_frozen,
                         "发现总数与 FROZEN 声明不一致：实测 %d，声明 %d（%s）" % (
                             len(rows), n_frozen, line))

    def test_28b_delta_is_info_only(self):
        """差异定位：非 info 的实质发现数与拦截数应与基线一致，差值只在 info 层。"""
        rows = parse_table(self.report)
        crit = [r for r in rows if r[0].startswith("🔴")]
        warn = [r for r in rows if r[0].startswith("🟡")]
        info = [r for r in rows if r[0].startswith("🔵")]
        self.assertEqual(len(crit), 4, "C030 起基线为 4 拦截；实际 %s" % crit)
        self.assertEqual(len(warn), 3, "warning 数应与基线一致；实际 %s" % warn)
        packs = sorted(r[1] for r in info)
        self.assertEqual(packs, ["E3", "E7"],
                         "info 层应为 E3/E7 两个语义任务包；实际 %s" % packs)

    # ------------------------------------------------------------ 29
    def test_29_no_spoiler_leak_in_generation_outputs(self):
        needles = hidden_needles()
        self.assertGreaterEqual(len(needles), 5, "未能从 demo 台账抽到 hidden 内容")
        hits = [h for h in grep_text(self.out, needles)
                if TASK_SUBDIR not in h[1]]
        self.assertEqual(hits, [],
                         "生成侧产物泄漏 hidden 内容 %d 处：%s" % (len(hits), hits[:5]))
        # 生成指导（给作者写正文时参考）必须零泄漏
        guide = os.path.join(self.out, "guide_C008_G1.md")
        if os.path.exists(guide):
            gtext = Project.read(guide)
            leaked = [n for n in needles if n in gtext]
            self.assertEqual(leaked, [], "生成指导泄漏：%s" % leaked)


if __name__ == "__main__":
    unittest.main(verbosity=2)
