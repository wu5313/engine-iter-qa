# -*- coding: utf-8 -*-
"""D41：sentence_balance 句级修复器回归（C038）。

覆盖：R5 偏低/偏高修复、汉字比约束、R3 预检、跨段回退、
字数守恒、R1 分层（超标删重复/不足不假修）、fail-closed、幂等。
"""
from __future__ import unicode_literals

import os
import re
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.join(_HERE, "..", "..")
sys.path.insert(0, os.path.join(_ROOT, "engine"))

import sentence_balance as sb  # noqa: E402
import paragraph_balance as pb  # noqa: E402
import release_gate as rg  # noqa: E402
import wordcount as wc  # noqa: E402

LEDGER = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信", "04_台账")
BASE = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信", "_data")
CFG = {"quality_rules": {"release_gate": {"enabled": True},
                         "wordcount": {"enabled": True, "han_min_ratio": 0.8}}}


def card_of(n):
    return os.path.join(BASE, "cards", "第%02d章.md" % n)


def blind_of(n):
    return os.path.join(BASE, "generated", "hy4_blind", "第%02d章.md" % n)


class TestSentenceBalance(unittest.TestCase):

    def test_01_r5_low_merge(self):
        """R5 偏低：短句合并到区间。"""
        fp = blind_of(1)
        if not os.path.isfile(fp):
            self.skipTest("无盲测稿")
        with open(fp, encoding="utf-8-sig") as f:
            before = f.read()
        after, changes = sb.rebalance_sentence(before, LEDGER, CFG)
        self.assertGreater(sb._p50(after), sb._p50(before))
        self.assertTrue(all(c["type"] == "merge" for c in changes))
        self.assertLessEqual(sb._p50(after), 26 * 1.35)

    def test_02_han_conserved(self):
        """只改标点不改汉字：汉字数守恒。"""
        for n in range(1, 9):
            fp = blind_of(n)
            if not os.path.isfile(fp):
                continue
            with open(fp, encoding="utf-8-sig") as f:
                before = f.read()
            after, _ = sb.rebalance_sentence(before, LEDGER, CFG)
            self.assertEqual(wc.count_han(before), wc.count_han(after),
                             "C%d 汉字数变化" % n)

    def test_03_no_new_critical(self):
        """8 章盲测稿修复后不新增任何 critical。"""
        for n in range(1, 9):
            fp, cp = blind_of(n), card_of(n)
            if not os.path.isfile(fp) or not os.path.isfile(cp):
                continue
            with open(fp, encoding="utf-8-sig") as f:
                before = f.read()
            with open(cp, encoding="utf-8-sig") as f:
                card = f.read()
            after, _ = sb.rebalance_sentence(before, LEDGER, CFG)
            ok, b, a = sb.verify(before, after, card, n, CFG, LEDGER)
            self.assertTrue(ok, "C%d 新增 critical %s" % (n, set(a) - set(b)))

    def test_04_r5_all_cleared(self):
        """8 章 R5 全部清除。"""
        cleared = 0
        for n in range(1, 9):
            fp, cp = blind_of(n), card_of(n)
            if not os.path.isfile(fp) or not os.path.isfile(cp):
                continue
            with open(fp, encoding="utf-8-sig") as f:
                before = f.read()
            with open(cp, encoding="utf-8-sig") as f:
                card = f.read()
            after, _ = sb.rebalance_sentence(before, LEDGER, CFG)
            rules = [f["title"].split("]")[0].strip("[")
                     for f in rg.check(after, card, n, CFG, LEDGER)]
            if "R5" not in rules:
                cleared += 1
        self.assertEqual(cleared, 8, "仅 %d/8 章清除 R5" % cleared)

    def test_05_r1_shortfall_report_only(self):
        """R1 字数不足不假修：action=report_only，正文不变。"""
        fp, cp = blind_of(3), card_of(3)
        if not os.path.isfile(fp):
            self.skipTest("无盲测稿")
        with open(fp, encoding="utf-8-sig") as f:
            before = f.read()
        with open(cp, encoding="utf-8-sig") as f:
            card = f.read()
        after, info = sb.rebalance_wordcount(before, card, 3, CFG)
        self.assertEqual(after, before)
        self.assertEqual(info["action"], "report_only")
        self.assertGreater(info["shortfall"], 0)

    def test_06_r1_excess_dedup(self):
        """R1 超标：只删重复句。"""
        dup = "这是一段足够长的正常叙述文字内容不会触发任何门禁规则的判定。"
        other = "这是另一段完全不同的叙述文字内容也足够长不会触发门禁规则判定。"
        body = dup + other * 3 + "\n\n" + dup * 2
        card = "### 第 1 章\n\n**字数与场景**：100-110 字\n"
        cfg = {"quality_rules": {"wordcount": {"enabled": True,
                                               "han_min_ratio": 0}}}
        after, info = sb.rebalance_wordcount(body, card, 1, cfg)
        self.assertEqual(info["action"], "dedup")
        self.assertLess(wc.count_chars(after), wc.count_chars(body))

    def test_07_r1_excess_no_dup_report(self):
        """超标但无重复句：不擅删，report_only。"""
        body = ("这是第一段足够长的完全不同叙述文字内容且不会触发门禁规则判定。"
                "这是第二段足够长的完全不同叙述文字内容且不会触发门禁规则判定。"
                "这是第三段足够长的完全不同叙述文字内容且不会触发门禁规则判定。"
                "这是第四段足够长的完全不同叙述文字内容且不会触发门禁规则判定。"
                "这是第五段足够长的完全不同叙述文字内容且不会触发门禁规则判定。")
        card = "### 第 1 章\n\n**字数与场景**：100-110 字\n"
        cfg = {"quality_rules": {"wordcount": {"enabled": True,
                                               "han_min_ratio": 0}}}
        after, info = sb.rebalance_wordcount(body, card, 1, cfg)
        self.assertEqual(info["action"], "report_only")
        self.assertEqual(after, body)

    def test_08_no_r3_introduced_cross_para(self):
        """跨段合并回退：合并后不得产生 R3 单句短段。"""
        body = ("短句一在此。短句二在此且足够长不会触发任何门禁规则判定。"
                "\n\n另一段短句三。另一段短句四也足够长不会触发门禁规则。")
        after, _ = sb.rebalance_sentence(body, LEDGER, CFG)
        rules = [f["title"].split("]")[0].strip("[")
                 for f in rg.check(after, "", 1, CFG, LEDGER)]
        self.assertNotIn("R3", rules)

    def test_09_fail_closed_no_profile(self):
        """画像缺失时 R5 未启用，fail-closed。"""
        with self.assertRaises(sb.BalanceError):
            sb.rebalance_sentence("一段足够长的正常叙述文字内容。",
                                  os.path.join(_HERE, "no_such_dir"), CFG)

    def test_10_c037_c038_chain(self):
        """串联：C038 修 R5 后 C037 能修 R7 偏低。"""
        src = os.path.join(BASE, "compare", "c038_第07章.md")
        if not os.path.isfile(src):
            self.skipTest("无 C038 产物")
        with open(src, encoding="utf-8-sig") as f:
            before = f.read()
        after, changes = pb.rebalance(before, LEDGER, CFG)
        self.assertTrue(any(c["type"] == "R7_merge" for c in changes),
                        "应通过合并短段修复偏低的中位数")
        rules = [f["title"].split("]")[0].strip("[")
                 for f in rg.check(after, "", 1, CFG, LEDGER)]
        self.assertNotIn("R7", rules)

    def test_11_idempotent(self):
        """修复稿再跑一次无变化。"""
        fp = blind_of(1)
        if not os.path.isfile(fp):
            self.skipTest("无盲测稿")
        with open(fp, encoding="utf-8-sig") as f:
            before = f.read()
        after, _ = sb.rebalance_sentence(before, LEDGER, CFG)
        again, changes2 = sb.rebalance_sentence(after, LEDGER, CFG)
        self.assertEqual(wc.count_han(after), wc.count_han(again))
        self.assertEqual(changes2, [])

    def test_12_sent_units_quote_aware(self):
        """句切分不在引号内部断句。"""
        units = sb._sent_units("他说：“第一句。第二句。”然后离开。")
        self.assertEqual(len(units), 1)


if __name__ == "__main__":
    unittest.main()
