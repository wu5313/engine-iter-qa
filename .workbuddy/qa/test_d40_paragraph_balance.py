# -*- coding: utf-8 -*-
"""D40：paragraph_balance 段落分布修复器回归（C037）。

覆盖：R4 合并、R7 拆分、文字守恒、幂等、次长段回退、
fail-closed（画像缺失/配置非法/不可拆）、不引入新违规。
"""
from __future__ import unicode_literals

import os
import re
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "..", "engine"))

import paragraph_balance as pb  # noqa: E402
import release_gate as rg  # noqa: E402

LEDGER = os.path.join(_HERE, "..", "..", "正向基线", "Hy4flash_雨夜来信",
                      "04_台账")
COMPARE = os.path.join(_HERE, "..", "..", "正向基线", "Hy4flash_雨夜来信",
                       "_data", "compare")
CFG = {"quality_rules": {"release_gate": {"enabled": True}}}


def nospace(text):
    return re.sub(r"\s", "", text)


class TestParagraphBalance(unittest.TestCase):

    def test_01_r4_naked_dialogue_merged(self):
        """裸对白段（叙述不足10字）并入相邻段后 R4 清零。"""
        body = ("# 第 1 章 测试\n\n"
                " editorial narrative here with enough characters to stay safe.\n\n"
                "“是沈先生和秦小姐吗？”男子的声音略显沧桑。\n\n"
                "下一段有足够的叙述文字，不构成任何违规段落。\n")
        after, changes = pb.rebalance(body, LEDGER, CFG)
        self.assertTrue(any(c["type"] == "R4_merge" for c in changes))
        rules = {f["title"].split("]")[0].strip("[")
                 for f in rg.check(after, "", 1, CFG, LEDGER)}
        self.assertNotIn("R4", rules)

    def test_02_r7_long_paragraph_split(self):
        """超长段按句末切口拆分后中位数入区间；每句须 >=25 字否则会触发 R3。"""
        para = ("第一句话有足够的字数构成合法段落因此可以独立成段而不会触发任何单句短段的规则判定。"
                "第二句话同样拥有充足的字数能够单独成为一段并且完全符合发布门禁对于段落长度的严格要求。"
                "第三句话也足够长以避免任何单句违规的判定同时确保段长中位数落在项目画像规定的合理区间之内。")
        body = ("# 第 1 章 测试\n\n" + para + "\n\n"
                + para + "\n\n" + para + "\n")
        after, changes = pb.rebalance(body, LEDGER, CFG)
        self.assertTrue(any(c["type"] == "R7_split" for c in changes))
        paras = rg.paragraphs(after)
        lens = [pb._len(p) for p in paras]
        p50 = rg._pct(lens, .5)
        self.assertLessEqual(p50, 42 * 1.35)

    def test_03_text_conserved(self):
        """只重排不改字：去空白后字符序列完全一致。"""
        fp = os.path.join(COMPARE, "lenvm_p3_reverify_c036_body.md")
        if not os.path.isfile(fp):
            self.skipTest("无 C036 正文产物")
        with open(fp, encoding="utf-8-sig") as f:
            before = f.read()
        after, _ = pb.rebalance(before, LEDGER, CFG)
        self.assertEqual(nospace(before), nospace(after))

    def test_04_idempotent(self):
        """修复稿再跑一次无变化。"""
        fp = os.path.join(COMPARE, "lenvm_p3_reverify_c036_body.md")
        if not os.path.isfile(fp):
            self.skipTest("无 C036 正文产物")
        with open(fp, encoding="utf-8-sig") as f:
            before = f.read()
        after, _ = pb.rebalance(before, LEDGER, CFG)
        again, changes2 = pb.rebalance(after, LEDGER, CFG)
        self.assertEqual(nospace(after), nospace(again))
        self.assertEqual(changes2, [])

    def test_05_no_new_violations_real(self):
        """真实 5 份 P3 正文：修复后不得新增任何规则违规。"""
        names = ["lenvm_p3_target1500_body.md", "lenvm_p3_7b_ctx4096_body.md",
                 "lenvm_p3_7b_ctx4096_run2_body.md",
                 "lenvm_p3_7b_ctx4096_run3_body.md",
                 "lenvm_p3_reverify_c036_body.md"]
        for fn in names:
            fp = os.path.join(COMPARE, fn)
            if not os.path.isfile(fp):
                continue
            with open(fp, encoding="utf-8-sig") as f:
                before = f.read()
            after, _ = pb.rebalance(before, LEDGER, CFG)
            ok, b, a = pb.verify(before, after, CFG, LEDGER)
            self.assertTrue(ok, "%s 引入新违规 %s" % (fn, set(a) - set(b)))
            self.assertEqual(a, [], "%s 修复后仍有 %s" % (fn, a))

    def test_06_fallback_to_next_longest(self):
        """最长段单句不可拆时改试次长段（C037 回归发现的缺陷）。"""
        fp = os.path.join(COMPARE, "lenvm_p3_7b_ctx4096_body.md")
        if not os.path.isfile(fp):
            self.skipTest("无 ctx4096 正文产物")
        with open(fp, encoding="utf-8-sig") as f:
            before = f.read()
        after, changes = pb.rebalance(before, LEDGER, CFG)
        splits = [c for c in changes if c["type"] == "R7_split"]
        self.assertGreaterEqual(len(splits), 2,
                                "应在多个超长段上拆分，而非卡在单个不可拆段")

    def test_07_fail_closed_missing_profile(self):
        """画像缺失时 R7 不启用，只做 R4，不报错也不伪造达标。"""
        body = "“对白很少”叙述也不够。\n\n下一段有足够叙述文字不构成违规。"
        after, changes = pb.rebalance(body, os.path.join(_HERE, "no_such_dir"), CFG)
        self.assertTrue(any(c["type"] == "R4_merge" for c in changes))
        self.assertFalse(any(c["type"] == "R7_split" for c in changes))

    def test_08_fail_closed_bad_config(self):
        """配置非法 fail-closed。"""
        bad = {"quality_rules": {"release_gate": {"tolerance": 0}}}
        with self.assertRaises(pb.BalanceError):
            pb.rebalance("正文一段。\n", LEDGER, bad)

    def test_09_sentence_split_quote_aware(self):
        """切句不在引号内部断开：引号内两句不得切开。"""
        text = "他说：“第一句。第二句。”然后离开。"
        sents = pb._sentences(text)
        self.assertEqual(len(sents), 1)
        self.assertIn("第一句。第二句。”", sents[0])
        # 无引号时按句号正常切分
        self.assertEqual(len(pb._sentences("他离开。她留下。")), 2)

    def test_10_verify_detects_new_violation(self):
        """verify 能识别新增违规。"""
        good = "这是一段足够长的正常叙述文字，不构成任何发布门禁违规。"
        bad = "# 标题\n\n“短对白。”\n"
        ok, b, a = pb.verify(good, bad, CFG, LEDGER)
        self.assertFalse(ok)
        self.assertTrue(set(a) - set(b))


if __name__ == "__main__":
    unittest.main()
