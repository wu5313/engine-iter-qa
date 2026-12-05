# -*- coding: utf-8 -*-
"""B 档融合专项回归（C067-ITER，零依赖 unittest）

运行：python qa_b_fusion.py
范围：B1 quality_profile / B2 brief_freeze / B3 scene_budget+card_v3 /
      B4 ai_flavor_guard / B5 platform_profile / B6 temporal_kg /
      B7 run_manifest+draft_state。不触碰 PROD-1 基线。
"""
from __future__ import unicode_literals

import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ai_flavor_guard
import brief_freeze
import card_v3
import draft_state
import platform_profile
import quality_profile
import run_manifest
import scene_budget
import temporal_kg
import webnovel_panel


class FusionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_b_fusion_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------- B1 ----------
    def test_b1_collect_without_reference_is_honest(self):
        data = quality_profile.collect("他推开门。她没有回头。", "章卡", 8,
                                       self.tmp, self.tmp,
                                       [{"severity": "warning"}], False)
        self.assertEqual(data["bench_percentile"]["status"], "not_measured")
        self.assertEqual(data["tension"]["status"], "not_measured")
        self.assertEqual(data["verdict"]["warning"], 1)
        self.assertEqual(data["verdict"]["label"], "OK")
        fp = quality_profile.write(self.tmp, data)
        with io.open(fp, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["chapter"], 8)

    def test_b1_collect_with_reference_uses_proxy(self):
        corpus = os.path.join(self.tmp, "corpus")
        os.makedirs(corpus)
        for i in (1, 2):
            with io.open(os.path.join(corpus, "第%04d章.md" % i), "w",
                         encoding="utf-8") as f:
                f.write("第%d章正文。他推开门，她没有回头。灯还亮着。" % i)
        ref = os.path.join(self.tmp, "webnovel_reference.json")
        webnovel_panel.build_reference(corpus, ref, "都市")
        data = quality_profile.collect("他推开门。她没有回头。", "", 8,
                                       self.tmp, self.tmp)
        self.assertEqual(data["bench_percentile"]["status"], "proxy")
        self.assertIsNotNone(data["bench_percentile"]["percentile"])

    # ---------- B2 ----------
    def test_b2_freeze_mismatch_and_correction(self):
        ledger = os.path.join(self.tmp, "ledger")
        os.makedirs(ledger)
        r1 = brief_freeze.freeze("原始章卡", 8, ledger, source="card.md")
        self.assertEqual(r1["status"], "registered")
        self.assertEqual(brief_freeze.check("原始章卡", 8, ledger)["status"], "frozen")
        self.assertEqual(brief_freeze.check("改写章卡", 8, ledger)["status"], "mismatch")
        with self.assertRaises(ValueError):
            brief_freeze.freeze("改写章卡", 8, ledger)
        r2 = brief_freeze.correct("改写章卡", 8, ledger, "作者修正笔误")
        self.assertEqual(r2["record"]["kind"], "correction")
        self.assertEqual(brief_freeze.check("改写章卡", 8, ledger)["status"], "frozen")
        with io.open(brief_freeze.path_of(ledger), encoding="utf-8") as f:
            self.assertEqual(len([x for x in f if x.strip()]), 2)

    # ---------- B6 ----------
    def test_b6_knowledge_boundary_has_acquisition(self):
        g = temporal_kg.empty_graph()
        temporal_kg.add_edge(g, "CHR-0001", "知晓", "秘密X", 12, 30,
                             edge_type="cognition", acquisition="亲见")
        rows = temporal_kg.knowledge_boundary_details(g, 30, "CHR-0001")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["acquisition"], "亲见")
        self.assertEqual(temporal_kg.knowledge_boundary(g, 30, "CHR-0001"), ["秘密X"])
        challenge = os.path.join(self.tmp, "challenge.csv")
        with io.open(challenge, "w", encoding="utf-8") as f:
            f.write("角色,事实,获知章,获知方式\nCHR-0002,账本,20,听闻\n")
        shutil.copy(challenge, os.path.join(self.tmp, "knowledge.csv"))
        g2 = temporal_kg.empty_graph()
        self.assertEqual(temporal_kg.import_knowledge(g2, self.tmp), 1)
        self.assertEqual(temporal_kg.knowledge_boundary_details(
            g2, 30, "CHR-0002")[0]["acquisition"], "听闻")

    # ---------- B3 ----------
    def test_b3_scene_type_guidance(self):
        scenes = scene_budget.classify_scenes([
            {"no": 1, "detail": "【结构】状态转移"},
            {"no": 2, "detail": "【火花】情感高点"},
            {"no": 3, "detail": "普通场景"},
        ])
        self.assertEqual([s["type"] for s in scenes], ["structure", "spark", "unknown"])
        self.assertTrue(any("火花评分" in x for x in scene_budget.guidance_for("spark")))
        fp = scene_budget.write_guidance(self.tmp, 8, scenes)
        self.assertTrue(fp.endswith("guide_scenetype_C008.md"))
        with io.open(fp, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("场景2（spark）", text)
        self.assertNotIn("场景3（unknown）", text)
        card = "### 第 8 章\n- **场景预算v3**：总目标 1000 字符；场景1：【火花】目标500字符。\n"
        parsed = card_v3.parse(card, 8)
        self.assertTrue(any(s["type"] == "spark" for s in parsed["scene_types"]))

    # ---------- B4 ----------
    def test_b4_semantic_task_has_hook_forms(self):
        fp = ai_flavor_guard.write_semantic_task(self.tmp, 8, "他伸手去拉门。",
                                                 "章卡正文", "", "都市")
        with io.open(fp, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("章末钩子三形态复核", text)
        for form in ai_flavor_guard.HOOK_FORMS:
            self.assertIn(form, text)
        self.assertIn("## 本章正文", text)
        self.assertIn("## 本章章卡（切片）", text)

    # ---------- B5 ----------
    def test_b5_platform_profile_no_false_gate(self):
        ledger = os.path.join(self.tmp, "ledger")
        os.makedirs(ledger)
        fp = platform_profile.init(ledger, "番茄")
        with io.open(fp, encoding="utf-8") as f:
            data = json.load(f)
        self.assertFalse(data["hard_gate_enabled"])
        self.assertIsNone(data["ai_content_threshold"])
        self.assertEqual(platform_profile.validate_unit({}),
                         list(platform_profile.REQUIRED_UNIT_FIELDS))
        payload = {"unit": 1, "visual_scene": "雨夜追车", "hook_form": "即时冲突",
                   "character_oneline": "冷面会计"}
        self.assertEqual(platform_profile.validate_unit(payload), [])
        ap = platform_profile.record_unit(ledger, payload)
        with io.open(ap, encoding="utf-8") as f:
            self.assertEqual(json.loads(f.readline())["unit"], 1)

    # ---------- B7 ----------
    def test_b7_draft_mark_and_filter(self):
        out = os.path.join(self.tmp, "out")
        os.makedirs(out)
        fp = os.path.join(out, "run_manifest.json")
        run_manifest.begin(fp, 8, "key-1")
        run_manifest.finish(fp, 8, run_manifest.DONE, draft=True)
        self.assertTrue(run_manifest.status(fp, 8)["draft"])
        hits = [{"chapter": 8, "file": "a.md"}, {"chapter": 7, "file": "b.md"}]
        kept, dropped = draft_state.filter_hits(hits, out)
        self.assertEqual([h["chapter"] for h in dropped], [8])
        self.assertEqual([h["chapter"] for h in kept], [7])


if __name__ == "__main__":
    unittest.main(verbosity=2)
