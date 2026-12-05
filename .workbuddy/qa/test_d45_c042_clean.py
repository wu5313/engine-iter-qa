# -*- coding: utf-8 -*-
"""D45：C042 干净稿流水线（C037 扩展 R3/R4/单句回退 + 串联复核）。"""
from __future__ import unicode_literals

import importlib.util
import io
import os
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.join(_HERE, "..", "..")
_ENGINE = os.path.join(_ROOT, "engine")
_PROJ = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信")
_AB = os.path.join(_PROJ, "_data", "compare", "c041_ab")
import sys  # noqa: E402
sys.path.insert(0, _ENGINE)

import paragraph_balance as pb  # noqa: E402
import sentence_balance as sb  # noqa: E402
import release_gate as rg  # noqa: E402
import wordcount as wc  # noqa: E402

LEDGER = os.path.join(_PROJ, "04_台账")
CFG = {"quality_rules": {"release_gate": {"enabled": True},
                         "wordcount": {"enabled": True}}}


def _load(name, fp):
    spec = importlib.util.spec_from_file_location(name, fp)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CP = _load("c042_clean_pipeline",
           os.path.join(_PROJ, "_tools", "c042_clean_pipeline.py"))
with io.open(os.path.join(_AB, "对照卡.md"), encoding="utf-8-sig") as _f:
    CARD = _f.read()


def c041_body(pair, arm):
    fp = os.path.join(_AB, "pair%d" % pair, arm + ".md")
    with io.open(fp, encoding="utf-8-sig") as f:
        return f.read()


class TestC042Clean(unittest.TestCase):

    def test_01_r3_short_single_merged(self):
        """C037 新增 R3：短单句段并入相邻段。"""
        body = ("前一段有足够的叙述文字可以独立成段而不会触发任何违规判定。\n\n"
                "太短。\n\n"
                "后一段同样有足够的叙述文字可以独立成段并且完全合法。\n")
        after, changes = pb.rebalance(body, LEDGER, CFG)
        self.assertTrue(any(c["type"] == "R3_merge" for c in changes))
        rules = {f["title"].split("]")[0].strip("[")
                 for f in rg.check(after, "", 1, CFG, LEDGER)}
        self.assertNotIn("R3", rules)

    def test_02_r4_quote_adjacent_with_space(self):
        """引号相邻的对白用空白合并，空白不计入字数。"""
        a = "“天亮前把来源核实清楚。”秦岚说，“钟楼下周就要开始修复，这个节骨眼上不能出岔子。”"
        b = "“我查一下是从哪个邮局发出的。”"
        joined = pb._concat_r4(a, b)
        self.assertIn("\u201d \u201c", joined)
        self.assertEqual(wc.count_chars(a + b), wc.count_chars(joined))

    def test_03_long_single_sentence_comma_fallback(self):
        """C041 pair1 实验的超长单句可由合法逗号切口拆分。"""
        body = c041_body(1, "实验")
        after, changes = pb.rebalance(sb.rebalance_sentence(body, LEDGER, CFG)[0],
                                      LEDGER, CFG)
        self.assertTrue(any(c["type"] == "R7_comma_split" for c in changes))
        rules = {f["title"].split("]")[0].strip("[")
                 for f in rg.check(after, "", 1, CFG, LEDGER)}
        self.assertNotIn("R7", rules)

    def test_04_all_c041_drafts_cleanable(self):
        """12 份 C041 实体稿全部可清到零 critical 且字数守恒。"""
        for i in range(1, 7):
            for arm in ("对照", "实验"):
                body = c041_body(i, arm)
                out, rep = CP.clean(body, CARD, LEDGER)
                self.assertEqual(rep["after_rules"], [], "pair%d %s" % (i, arm))
                self.assertEqual(rep["han_before"], rep["han_after"])
                self.assertEqual(rep["chars_before"], rep["chars_after"])
                self.assertTrue(1400 <= rep["chars_after"] <= 1600)

    def test_05_clean_is_idempotent(self):
        """干净稿再跑流水线不产生新变化。"""
        body = c041_body(6, "对照")
        once, _ = CP.clean(body, CARD, LEDGER)
        twice, rep = CP.clean(once, CARD, LEDGER)
        self.assertEqual(once, twice)
        self.assertFalse(rep["sentence_changes"])
        self.assertFalse(rep["paragraph_changes"])

    def test_06_no_new_rules(self):
        """清洗后的规则集合不得是原集合的超集。"""
        for i in (1, 4, 6):
            for arm in ("对照", "实验"):
                body = c041_body(i, arm)
                out, rep = CP.clean(body, CARD, LEDGER)
                self.assertFalse(set(rep["after_rules"]) - set(rep["before_rules"]))

    def test_07_p50_shares_gate_caliber(self):
        """C042 根因：右引号独占片段不得被修复器计成长度 0 的假句。"""
        body = ("他说：“天亮前把来源核实清楚。”\n\n"
                "这是一段足够长的叙述文字内容，用来把句长中位数拉到目标区间，"
                "不会因为过短而触发单句独立成段的门禁判定。\n")
        parts = [s for s in rg.SENT_SPLIT.split(rg._clean(body)) if s.strip()]
        zero = [s for s in parts if not rg.PUNCT.sub("", s)]
        self.assertTrue(zero, "夹具须含右引号独占片段")
        self.assertTrue(all(s == "\u201d" for s in zero))
        # 旧口径把零长度计入，必然低于新口径；新口径与门禁逐字一致。
        old = rg._pct([len(rg.PUNCT.sub("", s)) for s in parts], .5)
        self.assertGreater(sb._p50(body), old)
        gated = [rg.PUNCT.sub("", s) for s in rg.SENT_SPLIT.split(rg._clean(body))]
        self.assertEqual(sb._p50(body), rg._pct([len(s) for s in gated if s], .5))

    def test_08_pair5_cleanable(self):
        """C042 停点：pair5 实验稿清洗失败（R5 反向修复）已修。"""
        fp = os.path.join(_PROJ, "_data", "compare", "c042_ab", "pair5", "实验.md")
        if not os.path.isfile(fp):
            self.skipTest("无 C042 pair5 稿")
        with io.open(fp, encoding="utf-8-sig") as f:
            body = f.read()
        out, rep = CP.clean(body, CARD, LEDGER)
        self.assertEqual(rep["after_rules"], [])
        self.assertLessEqual(rep["rounds"], CP.MAX_ROUNDS)
        self.assertEqual(rep["han_before"], rep["han_after"])
        self.assertEqual(rep["chars_before"], rep["chars_after"])

    def test_09_iteration_recovers_single_pass_regression(self):
        """单趟串联若让 R5 复活，联合闭环必须收回（标点耦合）。"""
        fp = os.path.join(_PROJ, "_data", "compare", "c042_ab", "pair5", "实验.md")
        if not os.path.isfile(fp):
            self.skipTest("无 C042 pair5 稿")
        with io.open(fp, encoding="utf-8-sig") as f:
            body = f.read()
        s_body, _ = sb.rebalance_sentence(body, LEDGER, CFG)
        p_body, _ = pb.rebalance(s_body, LEDGER, CFG)
        single = {f["title"].split("]")[0].strip("[")
                  for f in rg.check(p_body, "", 1, CFG, LEDGER)}
        out, rep = CP.clean(body, CARD, LEDGER)
        self.assertNotIn("R5", rep["after_rules"])
        if "R5" in single:
            self.assertGreater(rep["rounds"], 1, "单趟遗留 R5 时闭环须多轮")


if __name__ == "__main__":
    unittest.main()
