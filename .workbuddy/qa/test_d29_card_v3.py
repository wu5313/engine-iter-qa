# -*- coding: utf-8 -*-
"""D29 章卡六要素审计与 v3 控制要素回归。"""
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
import card_v3  # noqa: E402
import narrative_state  # noqa: E402
from _common import Project  # noqa: E402


def _cfg():
    with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
        return json.load(f)


def _card():
    return ("### 第 8 章 测试\n\n"
            "- **目标**：查清旧玉佩来历。\n"
            "- **冲突**：家主不许他追问。\n"
            "- **信息增量**：玉佩与林家旧案有关。\n"
            "- **情绪曲线**：压→稳→扬。\n"
            "- **章末钩子**（悬念）：他会回来吗？\n"
            "- **字数与场景**：2500 字符。\n"
            "- **场景预算v3**：总目标 2500 字符；场景1：目标600字符；场景2：目标700字符。\n"
            "- **未结义务**：要求=找回那枚旧玉佩；截止=30；始于=8；可见性=known。\n"
            "- **反AI味约束**：禁用=这一刻；必含=玉佩；信息锚点=林家旧案。\n")


class T29CardV3(unittest.TestCase):
    def setUp(self):
        self.proj = Project(name="章卡v3测试")
        self.tmp = tempfile.mkdtemp(prefix="qa_d29_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        self.proj.cleanup()

    def test_01_core_six_pass_without_control(self):
        card = _card()
        self.assertTrue(card_v3.check(card, 8, self.proj.ledger, strict=False)["ok"])

    def test_02_strict_flags_missing_control(self):
        card = "\n".join(l for l in _card().splitlines()
                         if "场景预算v3" not in l and "未结义务" not in l
                         and "反AI味约束" not in l)
        result = card_v3.check(card, 8, self.proj.ledger, strict=True)
        self.assertFalse(result["ok"])
        self.assertTrue(any("场景预算v3" in e for e in result["errors"]))
        self.assertTrue(any("未结义务" in e for e in result["errors"]))
        self.assertTrue(any("反AI味约束" in e for e in result["errors"]))

    def test_03_template_has_nine_fields(self):
        text = card_v3.template(8, 2500, "悬念", "？", 29)
        for label in card_v3.CORE_SIX + card_v3.CONTROL_THREE:
            self.assertIn(label, text)

    def test_04_import_duty_is_idempotent_and_chapter_safe(self):
        narrative_state.init(self.proj.ledger, "武侠", "测试")
        self.assertEqual(narrative_state.import_card(_card(), 8, self.proj.ledger), 1)
        self.assertEqual(narrative_state.import_card(_card(), 8, self.proj.ledger), 0)
        st = narrative_state.load(self.proj.ledger)
        self.assertEqual(len(st["future_requirements"]), 1)
        req = st["future_requirements"][0]
        self.assertEqual(req["要求"], "找回那枚旧玉佩")
        self.assertEqual(req["due_at"], 30)
        self.assertEqual(req["created_at"], 8)
        q7 = narrative_state.query(self.proj.ledger, 7)
        self.assertEqual(q7["future_requirements"], [])

    def test_05_anti_ai_constraints_detected(self):
        self.proj.write_json(os.path.join(self.proj.ledger, "slop_profile.json"),
                             {"phrases": [], "openers": [], "closers": [],
                              "metrics": {"human_sentence_cv": 0.9}})
        body = "这一刻，他笑了。"
        fs = ai_flavor_guard.check(body, _cfg(), self.proj.ledger, 8, _card())
        titles = [f["title"] for f in fs]
        self.assertTrue(any("禁用表达" in t for t in titles), titles)
        self.assertTrue(any("缺信息锚点" in t for t in titles), titles)

    def test_06_init_project_template_mentions_control_fields(self):
        fp = os.path.join(_ENGINE, "init_project.py")
        with io.open(fp, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("场景预算v3", text)
        self.assertIn("未结义务", text)
        self.assertIn("反AI味约束", text)


if __name__ == "__main__":
    unittest.main()
