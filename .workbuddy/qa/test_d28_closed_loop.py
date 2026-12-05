# -*- coding: utf-8 -*-
"""D28 生成闭环 / 句合并 / 场景预算 / 叙事状态 / 百分位面板回归。"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.environ.get("QA_ENGINE") or os.path.join(_ROOT, "engine")
for _p in (_ENGINE, _QA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import generation_loop  # noqa: E402
import genre_profile  # noqa: E402
import narrative_state  # noqa: E402
import scene_budget  # noqa: E402
import sentence_merge  # noqa: E402
import webnovel_panel  # noqa: E402
from context_pack import BUDGET, build_pack  # noqa: E402
from ledger import Ledger  # noqa: E402
from _common import Project  # noqa: E402


def _cfg():
    with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
        return json.load(f)


class T28ClosedLoop(unittest.TestCase):
    def setUp(self):
        self.proj = Project(name="闭环测试")
        self.tmp = tempfile.mkdtemp(prefix="qa_d28_")
        self.cfg = _cfg()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        self.proj.cleanup()

    def test_01_sentence_merge_candidates_and_apply(self):
        self.proj.write_json(os.path.join(self.proj.ledger, "style_profile.json"),
                             {"sentence_chars": {"p50": 20}})
        body = "他笑了。她点头。风很冷。"
        res = sentence_merge.candidates(body, self.proj.ledger)
        self.assertTrue(res["safe"])
        merged, n = sentence_merge.apply(body, res, [0])
        self.assertEqual(n, 1)
        self.assertIn("他笑了，她点头。", merged)

    def test_01b_sentence_merge_inside_dialogue(self):
        self.proj.write_json(os.path.join(self.proj.ledger, "style_profile.json"),
                             {"sentence_chars": {"p50": 20}})
        body = "“我昨天见过他。他没承认。”她看着我。风很冷。"
        res = sentence_merge.candidates(body, self.proj.ledger)
        self.assertTrue(any("我昨天见过他" in c["before"] for c in res["safe"]), res)
        merged, n = sentence_merge.apply(body, res, [0])
        self.assertIn("“我昨天见过他，他没承认。”", merged)
        self.assertGreaterEqual(n, 1)

    def test_01c_sentence_merge_keeps_closing_quote(self):
        self.proj.write_json(os.path.join(self.proj.ledger, "style_profile.json"),
                             {"sentence_chars": {"p50": 20}})
        body = "“你找谁？”他问。风很冷。"
        res = sentence_merge.candidates(body, self.proj.ledger)
        self.assertTrue(res["safe"], res)
        merged, n = sentence_merge.apply(body, res, [0])
        self.assertEqual(n, 1)
        self.assertIn("“你找谁？”", merged)
        self.assertNotIn("，”。", merged)
        self.assertNotIn("，”。", "".join(c["replacement"] for c in res["safe"]))

    def test_02_scene_budget_parse_and_check(self):
        ledger = os.path.join(self.tmp, "04_台账")
        genre_profile.init(ledger, "东方玄幻", "测试")
        card = ("### 第 8 章 测试\n\n"
                "- **章末钩子**（悬念）：他会回来吗？\n"
                "- **场景预算v3**：总目标 2500 字符；场景1：目标600字符；场景2：目标700字符\n"
                "- **字数分解**：2500 字\n")
        info = scene_budget.parse_card(card, 8, ledger)
        self.assertEqual(info["hook_type"], "悬念")
        self.assertEqual(info["hook_signal"], "？")
        self.assertEqual(info["target_chars"], 2500)
        self.assertEqual(len(info["scenes"]), 2)
        self.assertEqual(scene_budget.check_card(card, 8, ledger), [])

    def test_03_scene_budget_check_flags_missing_signal(self):
        ledger = os.path.join(self.tmp, "04_台账")
        genre_profile.init(ledger, "东方玄幻", "测试")
        card = ("### 第 8 章 测试\n\n"
                "- **章末钩子**（悬念）：他转身离开。\n"
                "- **场景预算v3**：场景1：目标600字符\n"
                "- **字数分解**：2500 字\n")
        errs = scene_budget.check_card(card, 8, ledger)
        self.assertTrue(any("信号" in e for e in errs), errs)

    def test_04_narrative_state_chapter_safe(self):
        ledger = os.path.join(self.tmp, "04_台账")
        narrative_state.init(ledger, "都市", "测试")
        narrative_state.add(ledger, "characters",
                            {"姓名": "甲", "created_at": 1, "当前状态": "在场"})
        narrative_state.add(ledger, "past_events",
                            {"事件": "旧事", "valid_at": 4})
        narrative_state.add(ledger, "future_requirements",
                            {"要求": "兑现承诺", "created_at": 2, "due_at": 10})
        narrative_state.add(ledger, "future_requirements",
                            {"要求": "过期义务", "created_at": 2, "due_at": 5})
        narrative_state.add(ledger, "characters",
                            {"姓名": "隐", "created_at": 1, "可见性": "hidden"})
        q3 = narrative_state.query(ledger, 3)
        q6 = narrative_state.query(ledger, 6)
        self.assertEqual(len(q3["characters"]), 1)
        self.assertEqual(q3["past_events"], [])
        self.assertEqual(len(q3["future_requirements"]), 2)
        self.assertEqual(len(q6["future_requirements"]), 1)
        self.assertIn("未结义务", narrative_state.build_context_section(ledger, 3))

    def test_05_context_pack_injects_narrative_state(self):
        self.assertIn("叙事状态（NstAgent 三栏，chapter-safe）", BUDGET)
        narrative_state.init(self.proj.ledger, "武侠", "测试")
        narrative_state.add(self.proj.ledger, "characters",
                            {"姓名": "乙", "created_at": 1, "当前状态": "客栈"})
        led = Ledger(self.proj.ledger)
        pack = build_pack(self.cfg, led, {}, 2, "")
        titles = [s["title"] for s in pack["sections"]]
        self.assertIn("叙事状态（NstAgent 三栏，chapter-safe）", titles)

    def test_06_webnovel_panel_build_and_score(self):
        corpus = os.path.join(self.tmp, "corpus")
        os.makedirs(corpus)
        for i in range(1, 4):
            with io.open(os.path.join(corpus, "第%d章_a.md" % i), "w",
                         encoding="utf-8") as f:
                f.write("他走进房间。她抬起头。窗外很静。\n\n" * 20 + "他会回来吗？")
        ref_fp = os.path.join(self.tmp, "ref.json")
        ref = webnovel_panel.build_reference(corpus, ref_fp, "都市")
        self.assertEqual(ref["count"], 3)
        result = webnovel_panel.score("他走进房间。她抬起头。窗外很静。他会回来吗？",
                                      ref, "", 1)
        self.assertEqual(len(result["dimensions"]), 8)
        self.assertIsInstance(result["composite"], float)

    def test_07_generation_loop_rounds_with_patcher(self):
        self.proj.write_json(os.path.join(self.proj.ledger, "style_profile.json"),
                             {"sentence_chars": {"p50": 27}})
        body = "短。" * 40
        out = os.path.join(self.tmp, "out")
        cfg = _cfg()

        def patcher(old, task_md, findings):
            self.assertIn("修改范围白名单", task_md)
            return "。".join("这是第%d个足够长的句子用来接近目标风格并避免重复" % i
                            for i in range(20)) + "。"

        state = generation_loop.run_rounds(body, "", 1, cfg, self.proj.ledger,
                                           out, patcher=patcher, max_rounds=3)
        self.assertEqual(state["status"], "pass")
        self.assertEqual(len(state["rounds"]), 2)
        self.assertTrue(os.path.exists(os.path.join(out, "generation_loop", "state.json")))

    def test_08_generation_loop_fail_on_critical(self):
        card = "### 第 8 章 测试\n\n- **字数分解**：3000 字\n"
        state = generation_loop.run_rounds("太短。", card, 8, _cfg(),
                                           self.proj.ledger, self.tmp,
                                           patcher=lambda *a: "仍然太短。", max_rounds=3)
        self.assertEqual(state["status"], "fail")


if __name__ == "__main__":
    unittest.main()
