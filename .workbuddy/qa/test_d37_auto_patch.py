# -*- coding: utf-8 -*-
"""D37：R3/R4 失败自动修复闭环回归（C031）。

验收口径：
- 只修 R3/R4，不触碰 R1/R5/R7；
- 章末钩子仍留在段末；
- 对白段不产生 “”“ 连续引号；
- 幂等；引入新违规则回滚；真实盲测稿 4 处全修。
"""
import io
import os
import sys
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.environ.get("QA_ENGINE") or os.path.join(_ROOT, "engine")
_TOOLS = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信", "_tools")
for _p in (_ENGINE, _TOOLS, _QA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import auto_patch as ap  # noqa: E402


LONG = "他站在窗前看着外面下了整夜的雨，心里想着那封迟迟没有寄出的信。"


class T37AutoPatch(unittest.TestCase):
    def test_01_r3_short_tail_merged(self):
        body = "# 第 1 章 测试\n\n" + "\n\n".join(
            [LONG + LONG for _ in range(30)] + ["等她醒来，桌上只剩一张纸条……"])
        after, changes = ap.patch_body(body)
        self.assertTrue(any(c["type"] == "merge_R3" for c in changes))
        self.assertTrue(ap._kind(ap._split(after)[1][-1]) is None)
        self.assertTrue(after.rstrip().endswith("纸条……"))

    def test_02_r4_naked_dialogue_merged(self):
        paras = [LONG + "“查记录的人是谁？”" for _ in range(30)]
        paras[10] = "“没查到。”"
        body = "# 第 1 章 测试\n\n" + "\n\n".join(paras)
        after, changes = ap.patch_body(body)
        self.assertTrue(any(c["type"] == "merge_R4" for c in changes))
        self.assertFalse(any(ap._kind(p) == "R4" for p in ap._split(after)[1]))

    def test_03_no_consecutive_quotes(self):
        # 前段以右引号结尾时不得并入裸对白段
        a = LONG + "“你来了。”"
        b = "“他没说话。”"
        self.assertTrue(ap._bad_join(a, b))
        self.assertFalse(ap._bad_join(LONG, "“他没说话。”"))

    def test_04_idempotent(self):
        body = "# 第 1 章 测试\n\n" + "\n\n".join(
            [LONG + LONG for _ in range(30)] + ["太短了。"])
        once, c1 = ap.patch_body(body)
        twice, c2 = ap.patch_body(once)
        self.assertEqual(once, twice)
        self.assertEqual(len(c2), 0)

    def test_05_real_blind_four_fixes(self):
        """C029 盲测稿 4 处 R3/R4 全部可修，且不引入新违规。"""
        base = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信",
                            "_data", "generated", "hy4_blind")
        if not os.path.isdir(base):
            self.skipTest("盲测样本未生成")
        fixed = 0
        for no in range(1, 9):
            fp = os.path.join(base, "第%02d章.md" % no)
            with io.open(fp, encoding="utf-8-sig") as f:
                before = f.read()
            after, changes = ap.patch_body(before)
            b3 = {x for x in ap._fail_set(before) if x in ("R3", "R4")}
            a3 = {x for x in ap._fail_set(after) if x in ("R3", "R4")}
            if b3:
                self.assertFalse(a3, "C%d 残留 R3/R4" % no)
                fixed += 1
            self.assertFalse(ap._fail_set(after) - ap._fail_set(before),
                             "C%d 引入新违规" % no)
        self.assertEqual(fixed, 4)

    def test_06_does_not_touch_r5(self):
        """R5 句长违规不在本模块修复范围。"""
        short = "短句。"
        body = "# 第 1 章 测试\n\n" + "\n\n".join(
            [(short + short) for _ in range(40)])
        before_fail = ap._fail_set(body)
        after, _ = ap.patch_body(body)
        self.assertIn("R5", before_fail)
        self.assertIn("R5", ap._fail_set(after))


if __name__ == "__main__":
    unittest.main(verbosity=2)
