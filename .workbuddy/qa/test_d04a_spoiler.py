# -*- coding: utf-8 -*-
"""D4a 剧透锁验收用例（10 条，ID 01—10）

只读被审仓库；所有台账落临时目录。直接 import ledger / llm 测试，不经 CLI。
覆盖：可见性过滤、字段级 GENERATION_DROP、伏笔表层/谜底分离、has_spoiler 精度。
"""
import csv
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, r"D:\MoE-AI\.workbuddy\qa")
from _common import engine_on_path  # noqa: E402

engine_on_path()
from ledger import Ledger, LEDGER_FIELDS, GENERATION_DROP  # noqa: E402
from llm import LLMClient, has_spoiler, MAX_SPOILER_NODES  # noqa: E402


class SpoilerBase(unittest.TestCase):
    def make_ledger(self):
        d = tempfile.mkdtemp(prefix="qa_d04a_")
        self.addCleanup(shutil.rmtree, d, True)
        return d, Ledger(d)

    def put(self, led, name, rows):
        """按 schema 写一张表；未在 row 里给出的字段填空串。"""
        fields = LEDGER_FIELDS[name]
        fp = led.path(name)
        with open(fp, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for r in rows:
                w.writerow({k: str(r.get(k, "")) for k in fields})
        return fp


# ---------------------------------------------------------------- 01
class T01VisibilityFilter(SpoilerBase):
    """01. visible_rows(for_generation=True) 过滤 hidden / meta。"""

    def test_hidden_meta_dropped(self):
        _d, led = self.make_ledger()
        self.put(led, "foreshadow", [
            {"编号": "K", "表层提示": "keep-known", "可见性": "known"},
            {"编号": "E", "表层提示": "keep-empty", "可见性": ""},
            {"编号": "H", "表层提示": "drop-hidden", "可见性": "hidden"},
            {"编号": "M", "表层提示": "drop-meta", "可见性": "meta"},
        ])
        got = [r["编号"] for r in led.visible_rows("foreshadow", True)]
        for bad in ("H", "M"):
            with self.subTest(dropped=bad):
                self.assertNotIn(bad, got)
        for good in ("K", "E"):
            with self.subTest(kept=good):
                self.assertIn(good, got)


# ---------------------------------------------------------------- 02
class T02KeepKnownAndEmpty(SpoilerBase):
    """02. known 与空可见性保留；带空白的 ' known ' 亦应保留（代码 strip）。"""

    def test_known_variants_kept(self):
        _d, led = self.make_ledger()
        for name, key in (("state", "对象"), ("naming", "正名"),
                          ("character", "姓名"), ("cp", "角色A")):
            with self.subTest(table=name):
                self.put(led, name, [
                    {key: "甲", "可见性": "known"},
                    {key: "乙", "可见性": ""},
                    {key: "丙", "可见性": " known "},
                    {key: "丁", "可见性": "hidden"},
                ])
                got = [r[key] for r in led.visible_rows(name, True)]
                self.assertIn("甲", got)
                self.assertIn("乙", got)
                self.assertIn("丙", got)
                self.assertNotIn("丁", got)


# ---------------------------------------------------------------- 03
class T03ForeshadowSurfaceOnly(SpoilerBase):
    """03. 伏笔只吐「表层提示」，剔除「谜底」。"""

    def test_mystery_never_in_generation(self):
        _d, led = self.make_ledger()
        self.put(led, "foreshadow", [
            {"编号": "F1", "表层提示": "表层线索", "谜底": "惊天谜底XYZ",
             "可见性": "known"},
            {"编号": "F2", "表层提示": "另一表层", "谜底": "另一谜底ABC",
             "可见性": "known"},
        ])
        rows = led.visible_rows("foreshadow", True)
        self.assertEqual(len(rows), 2)
        blob = json.dumps(rows, ensure_ascii=False)
        for needle in ("惊天谜底XYZ", "另一谜底ABC", "谜底"):
            with self.subTest(needle=needle):
                self.assertNotIn(needle, blob)
        for r in rows:
            with self.subTest(row=r["编号"]):
                self.assertEqual(r.get("伏笔内容"), r.get("表层提示"))


# ---------------------------------------------------------------- 04
class T04GenerationDrop(SpoilerBase):
    """04. GENERATION_DROP 四表六字段：整行 known 也剔除。"""

    def test_field_level_drop(self):
        _d, led = self.make_ledger()
        spec = [
            ("character", "姓名", "作者私藏过往", "SECRET_CHAR"),
            ("growth", "角色", "不可逆点", "SECRET_GROW_A"),
            ("growth", "角色", "终点状态", "SECRET_GROW_B"),
            ("ensemble", "角色", "副本章范围", "SECRET_ENS"),
            ("cp", "角色A", "下一阶段标志", "SECRET_CP_A"),
            ("cp", "角色A", "允许下一阶段章", "SECRET_CP_B"),
        ]
        self.assertEqual(sum(len(v) for v in GENERATION_DROP.values()), 6,
                         "GENERATION_DROP 应为四表六字段")
        for table, keycol, field, sentinel in spec:
            with self.subTest(table=table, field=field):
                self.put(led, table, [{keycol: "甲", field: sentinel,
                                       "可见性": "known"}])
                rows = led.visible_rows(table, True)
                self.assertEqual(len(rows), 1)
                self.assertNotIn(field, rows[0],
                                 "字段级剧透锁失效：%s.%s 仍外泄" % (table, field))
                self.assertNotIn(sentinel, json.dumps(rows, ensure_ascii=False))


# ---------------------------------------------------------------- 05
class T05NonGenerationKeepsAll(SpoilerBase):
    """05. for_generation=False 时四表六字段完整保留（不触发 GENERATION_DROP）。

    注意：visible_rows 的 docstring 是「只返回读者已知条目」，可见性过滤与
    for_generation 无关；hidden 行仍被排除。检查态要拿 hidden 行须走 load()。
    """

    def test_check_mode_keeps_private_fields(self):
        _d, led = self.make_ledger()
        self.put(led, "character", [
            {"姓名": "公开者", "作者私藏过往": "私藏值", "可见性": "known"},
            {"姓名": "隐藏者", "作者私藏过往": "隐藏私藏", "可见性": "hidden"},
        ])
        self.put(led, "foreshadow", [
            {"编号": "F1", "表层提示": "表层", "谜底": "谜底值", "可见性": "known"},
            {"编号": "F2", "表层提示": "隐表层", "谜底": "隐谜底", "可见性": "hidden"},
        ])
        chars = led.visible_rows("character", False)
        with self.subTest("known row keeps private field"):
            self.assertEqual(len(chars), 1)
            self.assertEqual(chars[0].get("作者私藏过往"), "私藏值")
        fogs = led.visible_rows("foreshadow", False)
        with self.subTest("known row keeps mystery"):
            self.assertEqual(len(fogs), 1)
            self.assertEqual(fogs[0].get("谜底"), "谜底值")
        with self.subTest("check mode still filters hidden rows"):
            self.assertEqual([r["姓名"] for r in led.visible_rows("character", False)],
                             ["公开者"])
        with self.subTest("load exposes hidden rows for checking"):
            self.assertEqual(len(led.load("character")), 2)


# ---------------------------------------------------------------- 06
class T06StateRowsConsistency(SpoilerBase):
    """06. state_rows(for_generation=True) 与 visible_rows 行为一致。"""

    def test_state_rows_gate(self):
        _d, led = self.make_ledger()
        self.put(led, "state", [
            {"对象": "公开", "法宝": "公开法宝", "可见性": "known"},
            {"对象": "底牌", "法宝": "隐藏法宝", "可见性": "hidden"},
        ])
        gen = led.state_rows(for_generation=True)
        full = led.state_rows()
        self.assertEqual([r["对象"] for r in gen], ["公开"])
        self.assertNotIn("隐藏法宝", json.dumps(gen, ensure_ascii=False))
        self.assertEqual(len(full), 2)
        self.assertIn("隐藏法宝", json.dumps(full, ensure_ascii=False))


# ---------------------------------------------------------------- 07
class T07HasSpoilerZh(SpoilerBase):
    """07. has_spoiler 命中中文键 可见性=hidden，含键名空格/大小写变体。"""

    def test_chinese_key(self):
        cases = [
            {"可见性": "hidden"},
            {"可见性": " hidden "},
            {"可见性": "HIDDEN"},
            {" 可见性 ": "hidden"},       # 键名带空格：str(k).strip().lower() 规范化后命中
            {"a": [{"b": {" 可见性 ": "HIDDEN"}}]},
        ]
        for obj in cases:
            with self.subTest(obj=json.dumps(obj, ensure_ascii=False)):
                self.assertTrue(has_spoiler(obj))


# ---------------------------------------------------------------- 08
class T08HasSpoilerEn(SpoilerBase):
    """08. has_spoiler 命中英文键 visibility=hidden，含键名空格/大小写变体。"""

    def test_english_key(self):
        positives = ({"visibility": "hidden"},
                     {"a": [{"visibility": "hidden"}]},
                     {"Visibility": "hidden"},     # 首字母大写
                     {" VISIBILITY ": " hidden "},  # 键名带空格且全大写
                     {"a": [{"b": {"Visibility": "HIDDEN"}}]})
        for obj in positives:
            with self.subTest(obj=json.dumps(obj)):
                self.assertTrue(has_spoiler(obj))
        # known/meta 及近似键不得误报（规范化只放宽键名与值的大小写/空白）
        negatives = ({"可见性": "known"}, {"visibility": "meta"}, {"x": 1},
                     {" 可见性 ": "known"}, {"VISIBILITY": "meta"},
                     {"visibilityX": "hidden"})
        for obj in negatives:
            with self.subTest(negative=json.dumps(obj)):
                self.assertFalse(has_spoiler(obj))


# ---------------------------------------------------------------- 09
class T09DepthLimit(SpoilerBase):
    """09. 深度上限已移除：6/7/10/2000 层 hidden 均命中 True；超限 fail-closed。

    旧实现 `if depth > 6: return False` 让 7 层以上静默漏报；改为显式栈迭代后
    深度不再是截断条件。节点数超过 MAX_SPOILER_NODES 则 fail-closed 返回 True。
    """

    @staticmethod
    def _wrap(n):
        obj = {"可见性": "hidden"}
        for _ in range(n):
            obj = {"a": obj}
        return obj

    def test_depth_no_longer_truncates(self):
        # 用 depth 作 subTest 标签：2000 层结构 json.dumps 会触发递归上限。
        for n in (6, 7, 10, 2000):
            with self.subTest(depth=n):
                self.assertTrue(has_spoiler(self._wrap(n)),
                                "深度 %d 的 hidden 被漏报" % n)

    def test_node_budget_fail_closed(self):
        # 无剧透但节点数超预算：必须 fail-closed 返回 True，不得静默返回 False。
        huge = [0] * (MAX_SPOILER_NODES + 1)
        self.assertTrue(has_spoiler(huge),
                        "节点数超预算未 fail-closed，存在静默漏报风险")


# ---------------------------------------------------------------- 10
class T10AllKnownNoWarning(SpoilerBase):
    """10. 全 known 数据不产生剧透提示（判定精确性，避免误报稀释警示）。"""

    def test_no_false_positive(self):
        d, led = self.make_ledger()
        self.put(led, "foreshadow", [
            {"编号": "F1", "表层提示": "表层", "谜底": "不该出现", "可见性": "known"}])
        self.put(led, "character", [
            {"姓名": "甲", "作者私藏过往": "私藏", "可见性": "known"}])
        data = {t: led.visible_rows(t, True)
                for t in ("foreshadow", "state", "character", "growth", "ensemble", "cp")}
        self.assertFalse(has_spoiler(data),
                         "全 known 装配结果被误判为剧透")
        llm = LLMClient({"meta": {"mode": "workbuddy"}, "experts": {}, "model_tiers": {}},
                        out_dir=d)
        fp = llm.workbuddy_task("E99", "测试专家", "检查 %s", data, "正文", {"chapter_no": 8})
        with open(fp, encoding="utf-8") as handle:
            txt = handle.read()
        self.assertNotIn("本包含剧透", txt)
        self.assertEqual(llm.spoiler_files, [])


if __name__ == "__main__":
    unittest.main()
