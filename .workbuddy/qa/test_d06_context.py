# -*- coding: utf-8 -*-
"""D6 · 上下文包（10 条，编号 1—10 / 用例 1—10）

被审对象：D:\\Workbuddy\\写作库\\engine（严格只读）
所有产物落临时目录；in-process 测试只改自己的 cfg 副本，不改 engine/config.json。
运行：python -m unittest test_d06_context -v
"""
import copy
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (ENGINE, Project, TABLES, engine_on_path)

engine_on_path()
from ledger import Ledger, LEDGER_FIELDS          # noqa: E402
import context_pack                              # noqa: E402

CFG_PATH = os.path.join(ENGINE, "config.json")
DEMO_OUTLINE = os.path.join(ENGINE, "demo", "outline.md")


def _load_cfg():
    with open(CFG_PATH, encoding="utf-8") as f:
        return json.load(f)


def _cfg(mode="relevant", **ctx_overrides):
    c = _load_cfg()
    c["context"]["inject_mode"] = mode
    c["context"].update(ctx_overrides)
    return c


def _pack_size(pack):
    return sum(len(s["text"]) for s in pack["sections"])


def _section(pack, title_prefix):
    for s in pack["sections"]:
        if s["title"].startswith(title_prefix):
            return s
    return None


class D06ContextPack(unittest.TestCase):
    def setUp(self):
        self.p = Project("上下文包测试")
        self.led = Ledger(self.p.ledger)
        with open(DEMO_OUTLINE, encoding="utf-8") as f:
            self.outline = f.read()

    def tearDown(self):
        self.p.cleanup()

    # ---- 1. relevant vs full 字符数对比（FROZEN 声明约 47%，此处记录实测比例）----
    def test_01_relevant_vs_full_size(self):
        pack_full = context_pack.build_pack(
            _cfg("full"), self.led, {}, 8, self.outline)
        pack_rel = context_pack.build_pack(
            _cfg("relevant"), self.led, {}, 8, self.outline)
        n_full, n_rel = _pack_size(pack_full), _pack_size(pack_rel)
        self.assertGreater(n_full, 0, "full 装配不应为空")
        self.assertLess(n_rel, n_full,
                        "【缺陷】relevant 模式未减少注入字符：full=%d relevant=%d" % (n_full, n_rel))
        ratio = n_rel / float(n_full)
        print("\n[D6-1] full=%d  relevant=%d  relevant/full=%.4f  削减=%.1f%% "
              "（demo 3 人夹具；FROZEN 的约 47%% 针对生产 20 人语料，需另行核实）"
              % (n_full, n_rel, ratio, (1 - ratio) * 100))

    # ---- 2. 出场人物多种写法解析 ----
    def test_02_cast_parsing_variants(self):
        cases = {
            "⑧ 出场人物：叶尘、叶孤鸿": {"叶尘", "叶孤鸿"},
            "出场人物：叶尘,叶孤鸿": {"叶尘", "叶孤鸿"},
            "出场人物：叶尘，叶孤鸿": {"叶尘", "叶孤鸿"},
            "出场人物：叶尘": {"叶尘"},
            "出场人物：叶尘／叶孤鸿；柳三": {"叶尘", "叶孤鸿", "柳三"},
        }
        for text, expected in cases.items():
            got = context_pack._parse_cast_from_outline(text)
            self.assertEqual(got, expected,
                             "【缺陷】出场人物解析失败：%r → %s，期望 %s" % (text, got, expected))

    # ---- 3. 无 ⑧ 字段时正文兜底；body_scan_chars=0 扫全文 ----
    def test_03_body_scan_full_text(self):
        body = "甲" * 1500 + "叶孤鸿" + "乙" * 30
        outline_no_cast = "# 第 8 章\n① 本章目标：测试正文兜底\n"
        pk_500 = context_pack.build_pack(
            _cfg(body_scan_chars=500), self.led, {}, 8, outline_no_cast, body=body)
        pk_all = context_pack.build_pack(
            _cfg(body_scan_chars=0), self.led, {}, 8, outline_no_cast, body=body)
        self.assertNotIn("叶孤鸿", pk_500.get("cast", []),
                         "500 字窗口下不应命中第 1500 字的人物（对照基线）")
        self.assertIn("叶孤鸿", pk_all.get("cast", []),
                      "【缺陷】body_scan_chars=0 未扫全文，正文第 1500 字的人物漏检")

    # ---- 4. 未出场角色降维为 3 字段索引 ----
    def test_04_absent_cast_reduced_to_index(self):
        outline = "⑧ 出场人物：叶尘\n"
        pack = context_pack.build_pack(_cfg(), self.led, {}, 8, outline)
        sec = _section(pack, "人物卡")
        self.assertIsNotNone(sec, "人物卡节缺失")
        rows = json.loads(sec["text"])
        by_name = {r.get("姓名"): r for r in rows}
        self.assertIn("叶尘", by_name, "出场角色应在人物卡中")
        self.assertIn("行为底层逻辑", by_name["叶尘"], "出场角色应保留全卡")
        # 柳三在 demo 台账中可见性=hidden，生成态被剧透锁整体过滤，不作降维校验对象
        for absent in ("叶孤鸿",):
            self.assertIn(absent, by_name, "未出场角色应以索引形式保留（保住姓名识别）")
            expected = set(_load_cfg()["context"]["absent_character_fields"])
            self.assertEqual(set(by_name[absent].keys()), expected,
                             "【缺陷】未出场角色 %s 降维字段不符：%s，期望 %s"
                             % (absent, sorted(by_name[absent].keys()), sorted(expected)))

    # ---- 5. 名词表剔除人物类 ----
    def test_05_naming_person_category_removed(self):
        outline = "⑧ 出场人物：叶尘\n"
        pk_rel = context_pack.build_pack(_cfg("relevant"), self.led, {}, 8, outline)
        pk_full = context_pack.build_pack(_cfg("full"), self.led, {}, 8, outline)
        rel_rows = json.loads(_section(pk_rel, "名词表")["text"])
        full_rows = json.loads(_section(pk_full, "名词表")["text"])
        self.assertTrue(any(r.get("类别") == "人物" for r in full_rows),
                        "full 模式名词表应保留人物类（对照基线）")
        self.assertFalse(any(r.get("类别") == "人物" for r in rel_rows),
                         "【缺陷】relevant 模式名词表未剔除人物类，与人物卡重复注入")

    # ---- 6. inject_budget_chars 超预算裁剪生效 + 本章章纲豁免 ----
    def test_06_budget_trim_and_outline_exempt(self):
        # 6a 直接验证 _trim_total：动态节的本章章纲必须原样保留
        outline_text = "本章章纲正文，必须完整保留"
        pack = {"chapter_no": 8, "for_generation": True, "sections": [
            {"title": "名词表（T11，防漂移，已过滤剧透）", "text": "X" * 900,
             "src": "x", "stable": True},
            {"title": "本章章纲（T6）", "text": outline_text, "src": "y", "stable": False},
        ]}
        before = _pack_size(pack)
        context_pack._trim_total(pack, 300)
        after = _pack_size(pack)
        self.assertLess(after, before * 0.6,
                        "【缺陷】总预算裁剪未生效：%d → %d（cap=300）" % (before, after))
        self.assertEqual(_section(pack, "本章章纲")["text"], outline_text,
                         "【缺陷】本章章纲在总预算裁剪中被裁剪")

        # 6b 通过 build_pack + inject_budget_chars 走一遍（用 FROZEN 声明的 80000）
        header = LEDGER_FIELDS["character"]
        rows = []
        for i in range(200):
            r = {k: "" for k in header}
            r["ID"] = "CHR-%04d" % i
            r["姓名"] = "压测人物%03d" % i
            r["行为底层逻辑"] = ("人物%d的固定行为逻辑描述，" % i) * 48
            r["可见性"] = "known"
            rows.append([r[k] for k in header])
        self.p.overwrite_table("character", header, rows)
        # full 模式：不让未出场角色降维，确保人数 × 卡长真实超出 80000
        cfg = _cfg("full")
        cfg["quality_rules"]["inject_budget_chars"] = 80000
        cfg_nocap = _cfg("full")
        cfg_nocap["quality_rules"]["inject_budget_chars"] = 10 ** 9  # 关闭总预算，取原始尺寸
        saved = dict(context_pack.BUDGET)
        try:
            for k in context_pack.BUDGET:
                context_pack.BUDGET[k] = 300000   # 抬高节预算，确保只由总预算裁剪
            raw = context_pack.build_pack(
                cfg_nocap, self.led, {}, 8, "⑧ 出场人物：压测人物000\n")
            sized = _pack_size(raw)
            self.assertGreater(sized, 80000,
                               "夹具未构造出超 80000 字符的内容，本用例前置条件不成立")
            # 真实路径：build_pack 直接读 inject_budget_chars=80000 并裁剪
            capped = context_pack.build_pack(
                cfg, self.led, {}, 8, "⑧ 出场人物：压测人物000\n")
            trimmed = _pack_size(capped)
            print("\n[D6-6] 总预算裁剪 %d → %d（cap=80000，配置驱动）" % (sized, trimmed))
            self.assertLess(trimmed, sized,
                            "【缺陷】inject_budget_chars=80000 未触发裁剪")
            self.assertLessEqual(trimmed, 80000 + 400,
                                 "【缺陷】裁剪后仍超预算过多：%d > 80000" % trimmed)
            self.assertEqual(_section(capped, "本章章纲")["text"],
                             "⑧ 出场人物：压测人物000\n",
                             "【缺陷】总预算裁剪破坏了本章章纲")
        finally:
            context_pack.BUDGET.clear()
            context_pack.BUDGET.update(saved)

    # ---- 7. 章节顺序缓存友好（稳定前缀区 / 半稳定区 / 动态区）----
    def test_07_cache_friendly_order(self):
        pack = context_pack.build_pack(_cfg(), self.led, {}, 8, self.outline)
        flags = [s["stable"] for s in pack["sections"]]
        # 所有 stable=True 必须排在 stable=False 之前
        seen_false = False
        for f in flags:
            if not f:
                seen_false = True
            elif seen_false:
                self.fail("【缺陷】稳定段出现在动态段之后，破坏 Prompt Caching 前缀：%s" % flags)
        titles = [s["title"] for s in pack["sections"]]
        self.assertLess(titles.index("名词表（T11，防漂移，已过滤剧透）"),
                        titles.index("人物卡（T4/T15，已过滤剧透）"),
                        "【缺陷】稳定段内部顺序不符 FROZEN 声明")
        self.assertEqual(titles[-1], "本章章纲（T6）",
                         "【缺陷】本章章纲应位于动态区末尾，实际为 %s" % titles[-1])

    # ---- 8. 本章章纲永不裁剪（build_pack 全链路，节预算内）----
    def test_08_outline_never_trimmed(self):
        short_outline = "⑧ 出场人物：叶尘\n本章仅 30 余字，处于节预算 800 以内。"
        cfg = _cfg()
        cfg["quality_rules"]["inject_budget_chars"] = 400   # 强制总预算裁剪
        pack = context_pack.build_pack(cfg, self.led, {}, 8, short_outline)
        sec = _section(pack, "本章章纲")
        self.assertIsNotNone(sec)
        self.assertEqual(sec["text"], short_outline,
                         "【缺陷】本章章纲被裁剪：%r" % sec["text"][:80])

    # ---- 9. 装配结果 JSON 合法（裁剪不得破坏结构）----
    def test_09_sections_json_valid(self):
        outline = "⑧ 出场人物：叶尘、叶孤鸿\n"
        pack = context_pack.build_pack(_cfg(), self.led, {}, 8, outline)
        checked = 0
        for s in pack["sections"]:
            t = s["text"].strip()
            if t.startswith("[") or t.startswith("{"):
                checked += 1
                try:
                    json.loads(t)
                except ValueError as ex:
                    self.fail("【缺陷】节 %s 的 JSON 被截断破坏：%s\n%s"
                              % (s["title"], ex, t[:200]))
        self.assertGreaterEqual(checked, 5, "应有多个 JSON 节参与校验，实际 %d" % checked)

    # ---- 10. pack_to_text 含分区注释且不丢节 ----
    def test_10_pack_to_text_complete(self):
        pack = context_pack.build_pack(_cfg(), self.led, {}, 8, self.outline)
        text = context_pack.pack_to_text(pack)
        self.assertIn("稳定前缀区", text, "缺少稳定前缀区注释")
        self.assertIn("动态区", text, "缺少动态区注释")
        self.assertIn("# 上下文包 · 第 8 章", text, "缺少头部标题")
        for s in pack["sections"]:
            self.assertIn(s["title"], text, "【缺陷】pack_to_text 丢失节：%s" % s["title"])
            self.assertIn(s["text"][:40], text, "【缺陷】pack_to_text 丢失节正文：%s" % s["title"])


if __name__ == "__main__":
    unittest.main()
