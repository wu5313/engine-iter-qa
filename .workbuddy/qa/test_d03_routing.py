# -*- coding: utf-8 -*-
"""D3 · 路由与切片（编号 13—22）

被审对象：D:\\Workbuddy\\写作库\\engine（严格只读）
运行：python -m unittest test_d03_routing -v
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import ENGINE, Project, engine_on_path, run_cli, walk_files

engine_on_path()
from gate import Gate                      # noqa: E402
from outline_slice import slice_chapter    # noqa: E402
from rules_loader import merge_config      # noqa: E402

BASE_CFG = os.path.join(ENGINE, "config.json")
DENGXIA = os.path.join(ENGINE, "ledger_dengxia")
TABLES = ["foreshadow", "state", "naming", "timeline",
          "character", "growth", "ensemble", "cp"]


def load_cfg():
    with open(BASE_CFG, encoding="utf-8") as f:
        return json.load(f)


def make_ledger(tmp, project_rules=None, source=None, name="测试书名"):
    led = os.path.join(tmp, "04_台账")
    os.makedirs(led, exist_ok=True)
    src = source or os.path.join(ENGINE, "demo", "ledger")
    for t in TABLES:
        fp = os.path.join(src, t + ".csv")
        if os.path.exists(fp):
            shutil.copy(fp, os.path.join(led, t + ".csv"))
    with open(os.path.join(led, "project.json"), "w", encoding="utf-8") as f:
        json.dump({"name": name}, f, ensure_ascii=False)
    if project_rules is None and src and os.path.exists(os.path.join(src, "project_rules.json")):
        shutil.copy(os.path.join(src, "project_rules.json"), os.path.join(led, "project_rules.json"))
    if project_rules is not None:
        with open(os.path.join(led, "project_rules.json"), "w", encoding="utf-8") as f:
            json.dump(project_rules, f, ensure_ascii=False)
    return led


def parse_route_line(stdout):
    """从 CLI stdout 取 (基线, 路由, 生成专家, 命中组数)。"""
    base, routed, gen, groups = None, None, None, None
    for line in stdout.splitlines():
        if line.startswith("[路由] 基线"):
            head = line.split("→ 激活专家")[0]
            b = head.split("基线 ")[1].split(" + 路由 ")[0]
            r = head.split("+ 路由 ")[1].split(" →")[0]
            base = json.loads(b.replace("'", '"'))
            routed = json.loads(r.replace("'", '"'))
            tail = line.split("| 生成专家")[1].strip()
            gen = None if tail == "无" else tail
        elif line.startswith("[路由] 命中规则组"):
            groups = int(line.split("命中规则组")[1].split("个")[0].strip())
    return base, routed, gen, groups


class D03Routing(unittest.TestCase):
    def setUp(self):
        self.p = Project("测试书名")
        self.body = self.p.chapter("叶尘走出后山。")

    def tearDown(self):
        self.p.cleanup()

    def _gate(self, ledger=None):
        return Gate(BASE_CFG, ledger)

    # ---- 13. 17 组通用路由逐组命中 ----
    def test_13_each_generic_rule_group(self):
        cfg = merge_config(load_cfg(), None)
        rules = cfg["routing_rules"]
        self.assertEqual(len(rules), 17, "通用路由应为 17 组，实际 %d" % len(rules))
        g = Gate(BASE_CFG)
        for i, rule in enumerate(rules):
            word = rule["when_contains"][0]
            with self.subTest(group=i, word=word, activate=rule.get("activate")):
                base, routed, gen, log, hit_base = g.route(word, "")
                active = list(dict.fromkeys(base + routed))
                for e in rule.get("activate", []):
                    self.assertIn(e, active,
                                  "第 %d 组首词「%s」未激活 %s，实际 active=%s"
                                  % (i, word, e, active))
                entries = [x for x in log if x.get("when_contains") == rule["when_contains"]]
                self.assertEqual(len(entries), 1,
                                 "第 %d 组未在 hit_log 中留下明细，log=%s" % (i, log))
                entry = entries[0]
                self.assertEqual(entry["source"], "outline",
                                 "第 %d 组来源应为 outline，实际 %s" % (i, entry["source"]))
                expected = set(rule.get("activate", []))
                if rule.get("gen_expert"):
                    expected.add(rule["gen_expert"])
                self.assertEqual(set(entry["activated"]), expected,
                                 "第 %d 组 activated 与规则声明不符：%s vs %s"
                                 % (i, entry["activated"], sorted(expected)))
                if rule.get("gen_expert"):
                    self.assertEqual(gen, rule["gen_expert"],
                                     "第 %d 组应路由生成专家 %s，实际 %s"
                                     % (i, rule["gen_expert"], gen))

    # ---- 14. 项目层 4 组路由追加生效 ----
    def test_14_project_routing_rules_append(self):
        tmp = tempfile.mkdtemp(prefix="qa_proj_")
        led = make_ledger(tmp, source=DENGXIA, name="灯下无谱")
        try:
            cfg = merge_config(load_cfg(), led)
            self.assertEqual(len(cfg["routing_rules"]), 17 + 4,
                             "项目规则应追加 4 组，实际总数 %d" % len(cfg["routing_rules"]))
            g = Gate(BASE_CFG, led)
            cases = {"换灯": ["E5", "E4"], "塔主": ["E6", "E4"],
                     "登记簿": ["E3", "E2"], "举牌": ["E5", "E4"]}
            for word, expect in cases.items():
                with self.subTest(word=word):
                    base, routed, gen, log, hit_base = g.route("他%s。" % word, "")
                    active = list(dict.fromkeys(base + routed))
                    for e in expect:
                        self.assertIn(e, active,
                                      "项目词「%s」未激活 %s，active=%s" % (word, e, active))
                    self.assertTrue(any(word in x["when_contains"] for x in log),
                                    "项目词「%s」未出现在 hit_log：%s" % (word, log))
            # 换灯组带 gen_expert=G3
            base, routed, gen, log, _ = g.route("他换灯。", "")
            self.assertEqual(gen, "G3", "项目规则 gen_expert 未生效，实际 %s" % gen)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ---- 15. beat_vocabulary 覆盖与来源标注 ----
    def test_15_beat_vocabulary_source_label(self):
        tmp = tempfile.mkdtemp(prefix="qa_proj_")
        try:
            led_proj = make_ledger(os.path.join(tmp, "a"),
                                   {"name": "悬疑书",
                                    "beat_vocabulary": {"情绪回报": ["反转"]}})
            led_none = make_ledger(os.path.join(tmp, "b"))
            g_proj = Gate(BASE_CFG, led_proj)
            g_none = Gate(BASE_CFG, led_none)

            # A) 项目声明「反转」→ 命中情绪回报组，来源=本书词典
            base, routed, gen, log, _ = g_proj.route("章末反转。", "")
            entry = [x for x in log if x.get("category") == "情绪回报"]
            self.assertEqual(len(entry), 1, "「反转」未命中情绪回报组，log=%s" % log)
            self.assertEqual(entry[0]["hit_source_word"], "本书词典",
                             "应为本书词典，实际 %s" % entry[0]["hit_source_word"])
            self.assertEqual(gen, "G2", "情绪回报组应生成 G2，实际 %s" % gen)
            self.assertIn("E7", routed)

            # B) 未声明 → 来源=通用默认
            base, routed, gen, log, _ = g_none.route("当众打脸。", "")
            entry = [x for x in log if x.get("category") == "情绪回报"]
            self.assertEqual(len(entry), 1, "「打脸」未命中情绪回报组：%s" % log)
            self.assertEqual(entry[0]["hit_source_word"], "通用默认",
                             "未声明项目词时应为通用默认，实际 %s" % entry[0]["hit_source_word"])

            # C) 项目声明非空即覆盖默认词：悬疑书用「打脸」不应再误路由到爽文组
            base, routed, gen, log, _ = g_proj.route("章末反转，当众打脸。", "")
            entry = [x for x in log if x.get("category") == "情绪回报"]
            self.assertEqual(len(entry), 1, "项目词「反转」未命中情绪回报组：%s" % log)
            self.assertEqual(entry[0]["hit_source_word"], "本书词典",
                             "项目词非空时应覆盖默认词，实际 %s" % entry[0]["hit_source_word"])
            self.assertIn("反转", entry[0]["hit_from_project"])
            self.assertNotIn("打脸", entry[0]["hit"],
                             "项目已声明本书用词，通用默认词「打脸」不应独立触发该组：%s" % entry)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ---- 16. 词典隔离：项目词非空即覆盖默认词 ----
    def test_16_vocabulary_isolation(self):
        tmp = tempfile.mkdtemp(prefix="qa_proj_")
        try:
            led = make_ledger(tmp, {"name": "悬疑书",
                                    "beat_vocabulary": {"情绪回报": ["反转"]}})
            g = Gate(BASE_CFG, led)
            base, routed, gen, log, _ = g.route("当众打脸。", "")
            hit_cat = [x for x in log if x.get("category") == "情绪回报"]
            self.assertEqual(hit_cat, [],
                             "【缺陷】项目已声明「反转」覆盖情绪回报默认词，"
                             "通用默认词「打脸」仍独立触发该组，题材耦合未消除：%s" % hit_cat)
            # 同书用本书词仍应正常命中，避免把「覆盖」误实现成「整组禁用」
            base, routed, gen, log, _ = g.route("章末反转。", "")
            hit_cat = [x for x in log if x.get("category") == "情绪回报"]
            self.assertEqual(len(hit_cat), 1, "覆盖后本书词「反转」应仍能命中：%s" % log)
            self.assertEqual(hit_cat[0]["hit_source_word"], "本书词典")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ---- 17. 章卡格式 × 前言剥离 ----
    PREAMBLE = ("# 章卡模板（字段速查）\n\n"
                "| 项 | 说明 |\n|---|---|\n"
                "| 章末钩子 | 悬念/危机/期待/反转/信息缺口 |\n"
                "| 本场节拍 | 玄幻可写爽点，悬疑写反转，言情写心动 |\n\n")

    def _hit_groups(self, text):
        g = Gate(BASE_CFG)
        base, routed, gen, log, _ = g.route(text, "")
        return log

    def test_17_card_format_preamble(self):
        # 层 1：切片后（CLI 实际路径）
        for fmt in ("### 第 8 章 山门对峙", "## 第 8 章 山门对峙", "**第 8 章** 山门对峙"):
            with self.subTest(layer="slice+route", fmt=fmt):
                raw = self.PREAMBLE + fmt + "\n\n② 冲突：叶尘 vs 叶孤鸿。\n"
                sl, st = slice_chapter(raw, 8)
                self.assertEqual(st, "sliced", "%s 应被切片" % fmt)
                groups = self._hit_groups(sl)
                self.assertEqual(groups, [],
                                 "切片后仍因模板前言误激活 %s" % [x["when_contains"][:1] for x in groups])
        # 层 2：Gate.route 直接收到整份章卡（库级契约）
        for fmt in ("## 第 8 章 山门对峙", "**第 8 章** 山门对峙"):
            with self.subTest(layer="route_raw", fmt=fmt):
                raw = self.PREAMBLE + fmt + "\n\n② 冲突：叶尘 vs 叶孤鸿。\n"
                groups = self._hit_groups(raw)
                self.assertEqual(groups, [],
                                 "【缺陷】Gate.route 的 strip_card_preamble 只认 '### 第 N 章'"
                                 "（gate.py:11 CARD_CHAPTER_RE），%s 格式的模板前言未被剥离，"
                                 "误激活 %d 组：%s"
                                 % (fmt, len(groups), [x["when_contains"][:1] for x in groups]))
        # 层 3：单 # + 第 N 章标题也应识别，避免模板前言参与路由
        with self.subTest(layer="single_hash_with_chapter_no"):
            raw = self.PREAMBLE + "# 第 8 章章纲 山门对峙\n\n② 冲突：叶尘 vs 叶孤鸿。\n"
            sl, st = slice_chapter(raw, 8)
            self.assertEqual(st, "sliced",
                             "单 # 的「第 N 章」标题应被 CHAPTER_HEAD_RE 识别并切片")
            groups = self._hit_groups(sl)
            self.assertEqual(groups, [],
                             "【缺陷】'# 第 8 章章纲' 切片后仍把模板前言带进路由，"
                             "误激活 %d 组：%s"
                             % (len(groups), [x["when_contains"][:1] for x in groups]))

    # ---- 18. 空模板整体传入是否误命中 ----
    def test_18_empty_template_pollution(self):
        from init_project import SKELETONS
        tpl = SKELETONS["02_大纲/03_章卡_第1-30章.md"] % "测试书名"
        sl, st = slice_chapter(tpl, 1)
        self.assertEqual(st, "single", "空模板无「第N章」标记 → 走单章整体路径")
        groups = self._hit_groups(sl)
        # A) 端到端：新项目首次运行，章卡还是 init_project 生成的空模板
        body = Project.write(os.path.join(self.p.dir, "03_正文", "第0001章.md"),
                             "叶尘走出后山，四下无人。")
        card = Project.write(os.path.join(self.p.dir, "03_章卡_第1-30章.md"), tpl)
        out = self.p.out("out_tpl")
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", body, "--outline", card,
                              "--ledger-dir", self.p.ledger, "--out", out,
                              "--chapter-no", "1"])
        base, routed, gen, ngroups = parse_route_line(so)
        self.assertEqual(routed, [],
                         "【缺陷】init_project 生成、用户尚未填写的章卡模板（含"
                         "「玄幻可写爽点/悬疑可写反转/言情可写心动」示例行）整份传入时，"
                         "路由误激活 %s，并生成指导包 %s——新项目第一次运行就凭空多出"
                         "「情绪回报/CP」检查与写作指导。stdout:\n%s" % (routed, gen, so))
        self.assertEqual(groups, [],
                         "同一问题在 Gate 层复现：误激活 %d 组 %s"
                         % (len(groups), [x["when_contains"][:2] for x in groups]))

    # ---- 19. 整册章卡切片后命中组数应远小于整册直传 ----
    def test_19_whole_volume_slicing(self):
        others = ("② 冲突：对决、生死斗、拍卖会、坊市；③ 爽点、打脸、扬眉吐气；"
                  "④ 钩子：埋下伏笔；⑤ 新增人物与势力；⑥ 情绪：心动、柔情、道侣；"
                  "⑦ 群像席位、成长弧光、顿悟、蜕变；⑧ 日常闲聊过渡。\n")
        parts = ["# 《测试》章卡\n\n"]
        for n in range(1, 11):
            if n == 1:
                block = "### 第 1 章 开局\n\n② 冲突：叶尘下山。\n"
            else:
                block = "### 第 %d 章 章节%d\n\n%s" % (n, n, others)
            parts.append(block)
        card = Project.write(os.path.join(self.p.dir, "02_大纲", "章卡.md"), "".join(parts))
        with open(card, encoding="utf-8") as f:
            raw = f.read()
        sl, st = slice_chapter(raw, 1)
        self.assertEqual(st, "sliced")
        whole = len(self._hit_groups(raw))
        sliced = len(self._hit_groups(sl))
        self.assertLess(sliced, whole,
                        "切片后命中组数应小于整册直传：%d vs %d" % (sliced, whole))
        self.assertEqual(sliced, 0,
                         "第 1 章章卡无任何路由词，切片后不应命中任何组，实际 %d 组：%s"
                         % (sliced, [x["when_contains"][:1] for x in self._hit_groups(sl)]))
        self.assertGreaterEqual(whole, 5, "整册直传应大量误命中，实际 %d" % whole)

    # ---- 20. 正文 500 字窗口截断 ----
    def test_20_body_500_char_window(self):
        for offset, label in ((480, "第480字（窗口内）"), (520, "第520字（窗口外）")):
            with self.subTest(offset=offset):
                body = "啊" * offset + "战斗开始，叶尘出手。"
                bp = os.path.join(self.p.dir, "03_正文", "ch_%d.md" % offset)
                Project.write(bp, body)
                out = self.p.out("out_%d" % offset)
                rc, so, se = run_cli("run_pipeline.py",
                                     ["--chapter", bp, "--ledger-dir", self.p.ledger,
                                      "--out", out, "--chapter-no", "8"])
                base, routed, gen, groups = parse_route_line(so)
                self.assertIsNotNone(routed, "未解析到路由行：\n%s" % so)
                if offset < 500:
                    self.assertIn("E7", routed,
                                  "「战斗」在%s应路由 E7，实际 %s" % (label, routed))
                else:
                    self.assertIn("E7", routed,
                                  "【缺陷】「战斗」位于正文%s，gate.route 内 body_head[:500] "
                                  "硬截断（gate.py:45）+ run_pipeline.py:116 只传 body[:500]，"
                                  "导致战斗/对决类关键词永不路由 E7（节奏质感专家整章不跑），"
                                  "实际 routed=%s" % (label, routed))

    # ---- 21. 路由词跨组重复 ----
    def test_21_cross_group_duplicate_words(self):
        cfg = merge_config(load_cfg(), None)
        rules = cfg["routing_rules"]
        e6_words, e9_words = set(), set()
        for r in rules:
            if r.get("activate") == ["E6"]:
                e6_words |= set(r["when_contains"])
            if r.get("activate") == ["E9"]:
                e9_words |= set(r["when_contains"])
        dup = e6_words & e9_words
        self.assertEqual(dup, set(),
                         "E6 与 E9 路由词重叠：%s" % dup)
        g = Gate(BASE_CFG)
        for word in ("心动", "柔情"):
            with self.subTest(word=word):
                base, routed, gen, log, _ = g.route(word, "")
                self.assertIn("E9", routed)
                self.assertNotIn("E6", routed,
                                 "「%s」不应同时激活 E6（人设），实际 %s" % (word, routed))

    # ---- 22. gen_expert 多组命中只取第一个 ----
    def test_22_gen_expert_first_only(self):
        g = Gate(BASE_CFG)
        base, routed, gen, log, _ = g.route("战斗对决，当众打脸，埋下伏笔，日常闲聊。", "")
        gens = [x.get("gen_expert") for x in merge_config(load_cfg(), None)["routing_rules"]
                if any(k in ("战斗对决，当众打脸，埋下伏笔，日常闲聊。") for k in x["when_contains"])
                and x.get("gen_expert")]
        self.assertGreaterEqual(len(gens), 3, "构造应命中 ≥3 个带 gen_expert 的组：%s" % gens)
        self.assertEqual(gen, gens[0],
                         "多组命中时应只取第一个 gen_expert（%s），实际 %s（全部候选 %s）"
                         % (gens[0], gen, gens))
        # 记录：仅 1/4 生成指导被产出
        out = self.p.out("out_gen")
        card = self.p.card("### 第 8 章 山门\n\n战斗对决，当众打脸，埋下伏笔，日常闲聊。\n")
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", self.body, "--outline", card,
                              "--ledger-dir", self.p.ledger,
                              "--out", out, "--chapter-no", "8"])
        self.assertIn("生成专家 %s" % gen, so, "被选中的生成专家应出现在日志中")
        guides = [os.path.basename(f) for f in walk_files(out)
                  if "guide_" in f and f.endswith(".md")]
        self.assertEqual(len(guides), 1,
                         "命中 %d 个带 gen_expert 的组时只产出 1 份生成指导（其余被丢弃）：%s"
                         % (len(gens), guides))


if __name__ == "__main__":
    unittest.main(verbosity=2)
