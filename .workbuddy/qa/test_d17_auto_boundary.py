# -*- coding: utf-8 -*-
"""D17 原六条边界自动化回归（不许清单推导 + 同义旧值候选）

对应 FROZEN.md 第十四节第 5/6 条从「部分自动/需人填」升级为全自动。
全部零第三方依赖、零网络、临时目录隔离。
"""
import os
import shutil
import sys
import tempfile
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))   # qa → .workbuddy → 项目根
_ENGINE = os.path.join(_ROOT, "engine")
for _p in (_ENGINE, _QA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from auto_boundary import derive_forbidden, synonym_candidates, expand_radiate_values


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


class T17AutoBoundary(unittest.TestCase):

    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="qa_d17_")
        self.addCleanup(shutil.rmtree, self.base, True)
        _write(os.path.join(self.base, "00_创作总案.md"),
               "# 总案\n\n卷一末为护主角而死。\n"
               "卷二末）／制度性打脸（卷三、卷六）／万人开炉（卷六终局）\n")
        _write(os.path.join(self.base, "04_台账", "character.csv"),
               "ID,姓名,禁忌行为,别名\n"
               "C001,沈渡,不铸杀自己人的剑,老沈/铁匠\n"
               "C002,苏挽,不成为等待被救的人,苏姑娘\n")
        _write(os.path.join(self.base, "04_台账", "foreshadow.csv"),
               "编号,表层提示,谜底,状态\n"
               "F001,玉佩纹路,玉佩中寄居上古魔祖残魂,未回收\n")

    def test_01_derive_from_all_three_sources(self):
        """三类来源（节点/人物禁忌/伏笔谜底）都能推导出来。"""
        items = [x["item"] for x in derive_forbidden(self.base)]
        self.assertIn("为护主角而死", items)
        self.assertIn("铸杀自己人的剑", items)      # 已剥否定前缀
        self.assertIn("玉佩中寄居上古魔祖残魂", items)

    def test_02_negative_prefix_stripped(self):
        """对抗式审查：禁忌行为「不X」是底线描述，必须反转为「X」，
        否则正文写「不铸杀自己人的剑」（守底线）会被误报成违规。"""
        items = [x["item"] for x in derive_forbidden(self.base)]
        neg = [x for x in items if x.startswith(("不", "从", "没", "禁", "勿", "莫"))]
        self.assertEqual(neg, [], "不得残留否定前缀：%s" % neg)
        self.assertIn("铸杀自己人的剑", items)
        self.assertIn("成为等待被救的人", items)

    def test_03_compound_node_split(self):
        """节点串含 ／ 和括号夹注时必须拆成独立节点，不得黏成
        「制度性打脸卷三、卷六万人开炉卷六终局」。"""
        items = [x["item"] for x in derive_forbidden(self.base)]
        self.assertIn("制度性打脸", items)
        self.assertIn("万人开炉", items)
        for x in items:
            self.assertNotIn("卷", x, "卷号黏尾：%s" % x)
            self.assertNotIn("，", x, "逗号未拆：%s" % x)

    def test_04_synonym_candidates_semantic(self):
        """语义同义改写（陨落→身死）自动生成候选——原本需人工补旧值。"""
        c = synonym_candidates("剑祖陨落")
        self.assertIn("身死", c)
        self.assertIn("殒命", c)
        self.assertIn("剑祖身死", c)

    def test_05_synonym_candidates_from_alias(self):
        """台账别名是最可靠的同义来源。

        单字别名按项目规则不收录（entity_linker 同口径，误报率过高），
        故用双字别名「娘亲」验证。
        """
        rows = [{"标准名": "母亲", "别名": "娘亲/生母"}]
        c = synonym_candidates("娘亲", rows)
        self.assertIn("母亲", c)
        self.assertIn("生母", c)

    def test_06_expand_includes_original(self):
        """扩展候选必须含原值本身，且去重。"""
        out = expand_radiate_values("陨落", os.path.join(self.base, "04_台账"))
        self.assertEqual(out[0], "陨落")
        self.assertEqual(len(out), len(set(out)), "候选不得重复")

    def test_07_empty_input_safe(self):
        """空值不崩、不返回垃圾。"""
        self.assertEqual(derive_forbidden(self.base, plan_path=""), derive_forbidden(self.base))
        self.assertEqual(synonym_candidates(""), [])
        self.assertEqual(synonym_candidates("a"), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
