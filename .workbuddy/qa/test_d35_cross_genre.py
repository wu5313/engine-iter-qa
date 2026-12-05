# -*- coding: utf-8 -*-
"""D35 跨题材回归：项目层密度阈值、E1 提示来源、收束钩子默认信号。"""
import io
import json
import os
import sys
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.environ.get("QA_ENGINE") or os.path.join(_ROOT, "engine")
for _p in (_ENGINE, _QA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import experts  # noqa: E402
import rules_loader  # noqa: E402
import scene_budget  # noqa: E402
from ledger import Ledger  # noqa: E402
from _common import Project  # noqa: E402


def _cfg():
    with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
        return json.load(f)


class T35CrossGenre(unittest.TestCase):
    def setUp(self):
        self.proj = Project(name="跨题材测试")

    def tearDown(self):
        self.proj.cleanup()

    def _write_rules(self, rules):
        self.proj.write_json(os.path.join(self.proj.ledger, "project_rules.json"), rules)

    def test_01_density_override_is_applied(self):
        self._write_rules({
            "quality_rules": {
                "ban_words_density": {"瞬间": {"warn": 1.25, "critical": 2.5}},
                "density_enforce": False,
                "density_note": "本项目口径",
            }
        })
        cfg = rules_loader.merge_config(_cfg(), self.proj.ledger)
        self.assertEqual(cfg["quality_rules"]["ban_words_density"]["瞬间"]["warn"], 1.25)
        self.assertFalse(cfg["quality_rules"]["density_enforce"])
        self.assertEqual(cfg["quality_rules"]["density_note"], "本项目口径")

    def test_02_e1_density_detail_uses_project_note(self):
        self._write_rules({
            "quality_rules": {
                "ban_words_density": {"瞬间": {"warn": 0.1, "critical": 0}},
                "density_note": "本项目口径：实测 p99 校准",
            }
        })
        cfg = rules_loader.merge_config(_cfg(), self.proj.ledger)
        led = Ledger(self.proj.ledger)
        e = experts.E1Hard(cfg, led, None)
        findings = e.run({"body": "瞬间" * 40, "chapter_no": 1})
        hits = [f for f in findings if "风格词密度超标" in f.title]
        self.assertEqual(len(hits), 1)
        self.assertIn("本项目口径", hits[0].detail)
        self.assertNotIn("《绝世武神》", hits[0].detail)

    def test_03_closing_hook_has_default_signal(self):
        self.assertEqual(scene_budget.hook_signal("收束", ""), "。")


if __name__ == "__main__":
    unittest.main()
