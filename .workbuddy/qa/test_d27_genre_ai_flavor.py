# -*- coding: utf-8 -*-
"""D27 多题材项目档案 + AI味守卫回归（零第三方依赖）。"""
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

import ai_flavor_guard  # noqa: E402
import genre_profile  # noqa: E402
import slop_profile  # noqa: E402
from config_check import audit  # noqa: E402
from rules_loader import merge_config  # noqa: E402
from _common import Project, run_cli  # noqa: E402


def _base_cfg():
    with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
        return json.load(f)


class T27GenreAiFlavor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_d27_")
        self.proj = Project(name="四题材测试")
        self.cfg = _base_cfg()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        self.proj.cleanup()

    def test_01_four_genre_presets_are_isolated(self):
        beats = {}
        routes = {}
        for g in genre_profile.GENRES:
            cfg = genre_profile.build(g, g)
            self.assertFalse(genre_profile.check(cfg), cfg)
            beats[g] = cfg["beat_vocabulary"]["成长"]
            routes[g] = [tuple(r["when_contains"][:1]) for r in cfg["routing_rules"]]
        self.assertNotEqual(beats["都市"], beats["武侠"])
        self.assertNotEqual(beats["武侠"], beats["东方玄幻"])
        self.assertNotEqual(beats["东方玄幻"], beats["言情"])
        self.assertNotEqual(routes["都市"], routes["武侠"])

    def test_02_genre_profile_init_and_check(self):
        fp, created = genre_profile.init(self.proj.ledger, "言情", "测试言情")
        self.assertTrue(created)
        self.assertTrue(os.path.exists(fp))
        self.assertFalse(genre_profile.check(genre_profile.load(self.proj.ledger)))
        fp2, created2 = genre_profile.init(self.proj.ledger, "武侠", "覆盖测试")
        self.assertFalse(created2)
        self.assertEqual(fp, fp2)

    def test_03_rules_loader_merges_genre_between_base_and_project(self):
        for g in genre_profile.GENRES:
            ledger = os.path.join(self.tmp, g, "04_台账")
            genre_profile.init(ledger, g, "书-" + g)
            merged = merge_config(self.cfg, ledger)
            gp = merged.get("_genre_profile") or {}
            self.assertEqual(gp.get("genre"), g)
            self.assertTrue(gp.get("extra_routing_rules"))
            # 题材路由必须追加到通用路由之后，不能替换通用层
            self.assertGreater(len(merged["routing_rules"]),
                               len(self.cfg["routing_rules"]))

    def test_04_project_rules_override_genre_vocabulary(self):
        ledger = os.path.join(self.tmp, "都市", "04_台账")
        genre_profile.init(ledger, "都市", "都市书")
        with io.open(os.path.join(ledger, "project_rules.json"), "w", encoding="utf-8") as f:
            json.dump({"name": "都市书", "beat_vocabulary": {"成长": ["本书记忆点"]}},
                      f, ensure_ascii=False)
        merged = merge_config(self.cfg, ledger)
        beat = merged.get("_genre_profile", {}).get("beat_vocabulary", {})
        self.assertEqual(beat.get("成长"), ["本书记忆点"])

    def test_05_init_project_cli_writes_genre_profile(self):
        target = os.path.join(self.tmp, "new_wuxia")
        rc, so, se = run_cli("init_project.py", [
            "--project", target, "--name", "测试武侠", "--genre", "武侠"])
        self.assertEqual(rc, 0, so + se)
        fp = os.path.join(target, "04_台账", "genre_profile.json")
        self.assertTrue(os.path.exists(fp), so)
        with io.open(fp, encoding="utf-8") as f:
            genre = json.load(f)["genre"]
        self.assertEqual(genre, "武侠")

    def test_06_slop_profile_detects_overused_phrase(self):
        human = "\n".join(["他走出门。", "她笑了。", "风吹过街角。"] * 30)
        ai = "\n".join(["就在这时，他走出门。", "就在这时，她笑了。"] * 30)
        hp = os.path.join(self.tmp, "human.md")
        ap = os.path.join(self.tmp, "ai.md")
        with io.open(hp, "w", encoding="utf-8") as f:
            f.write(human)
        with io.open(ap, "w", encoding="utf-8") as f:
            f.write(ai)
        prof = slop_profile.build(hp, ap, "都市", n=4, top=20)
        texts = [x["text"] for x in prof["phrases"]]
        self.assertTrue(any("就在这时" in t for t in texts), texts)

    def test_07_no_profile_keeps_baseline(self):
        cfg = {"quality_rules": {"ai_flavor_guard": {"enabled": True}}}
        self.assertEqual(ai_flavor_guard.check("普通正文。", cfg,
                                               self.proj.ledger, 1), [])

    def test_08_ai_flavor_findings_and_semantic_task(self):
        fp = os.path.join(self.proj.ledger, "slop_profile.json")
        self.proj.write_json(fp, {
            "genre": "东方玄幻",
            "phrases": [{"text": "这一刻", "ratio": 12.0, "ai_per_10k": 50.0}],
            "openers": [], "closers": [],
            "metrics": {"human_sentence_cv": 0.9},
        })
        cfg = _base_cfg()
        body = "这一刻，他笑了。这一刻，她点头。这一刻，风吹过。" * 10
        fs = ai_flavor_guard.check(body, cfg, self.proj.ledger, 8, "")
        titles = [f["title"] for f in fs]
        self.assertTrue(any("套语超" in t for t in titles), titles)
        task = ai_flavor_guard.write_semantic_task(self.tmp, 8, body, "章卡",
                                                   self.proj.ledger, "东方玄幻")
        self.assertTrue(os.path.exists(task))
        with io.open(task, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("StoryScope", text)
        self.assertIn("WebNovelBench", text)

    def test_09_structure_and_completion_findings(self):
        fp = os.path.join(self.proj.ledger, "slop_profile.json")
        self.proj.write_json(fp, {"phrases": [], "openers": [], "closers": [],
                                  "metrics": {"human_sentence_cv": 0.9}})
        cfg = _base_cfg()
        body = ("本章讲述主角出手。主角随后离开。\n\n"
                "随后风吹过。\n\n紧接着他回头。\n\n片刻之后她笑了。\n\n"
                "然后一切结束")
        fs = ai_flavor_guard.check(body, cfg, self.proj.ledger, 8, "")
        titles = [f["title"] for f in fs]
        self.assertTrue(any("梗概式" in t for t in titles), titles)
        self.assertTrue(any("流水账" in t for t in titles), titles)
        self.assertTrue(any("结构不完整" in t for t in titles), titles)

    def test_10_config_keys_referenced(self):
        dead = [r["path"] for r in audit(_ENGINE) if not r["used"]]
        for key in ("enabled", "phrase_per_10k_limit", "ratio_min",
                    "burstiness_min", "theme_overexplain_per_10k",
                    "template_connector_per_10k", "structure_scan_chars",
                    "semantic_task"):
            self.assertNotIn("quality_rules.ai_flavor_guard." + key, dead, dead)


if __name__ == "__main__":
    unittest.main()
