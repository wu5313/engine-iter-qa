# -*- coding: utf-8 -*-
"""D54：C053 E11 升基线前置证据快照锁定（只读审计，不重扫语料）。"""
import io
import json
import os
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_PROJ = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信")
_DATA = os.path.join(_PROJ, "_data", "compare", "c053_e11_evidence.json")
_DOC = os.path.join(_PROJ, "_data", "compare", "c053_e11_evidence.md")
_SCRIPT = os.path.join(_PROJ, "_tools", "c053_e11_evidence.py")
_REPORT = os.path.join(_ROOT, "方法论", "E11_升基线前置证据采集与裁决报告.md")


class T54E11Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with io.open(_DATA, encoding="utf-8") as f:
            cls.data = json.load(f)

    def test_01_artifacts_exist(self):
        for fp in (_DATA, _DOC, _SCRIPT, _REPORT):
            self.assertTrue(os.path.isfile(fp), fp)

    def test_02_totals_zero_snapshot(self):
        t = self.data["totals"]
        self.assertEqual(t["human_e11_2_hits"], 0)
        self.assertEqual(t["project_promise_unfulfilled"], 0)
        self.assertEqual(t["project_e11_2_hits"], 0)

    def test_03_human_chapter_counts_and_dead_rule(self):
        rows = {x["label"]: x for x in self.data["human_corpus"]}
        self.assertEqual(rows["绝世武神"]["chapters"], 2500)
        self.assertEqual(rows["大奉打更人"]["chapters"], 912)
        self.assertEqual(rows["斗破苍穹"]["chapters"], 1586)
        for x in rows.values():
            self.assertEqual(x["e11_2_hits"], 0)
            self.assertEqual(x["max_consecutive_hit_chapters"], 0)
            self.assertGreater(x["switches_ge2_chapters"], 0)
            self.assertLessEqual(x["sensory_zero_chapters"], 2)

    def test_04_project_promises_parsed_and_fulfilled(self):
        rows = self.data["real_project"]
        self.assertEqual(len(rows), 8)
        for x in rows:
            self.assertEqual(x["promised"]["scenes"], 2)
            self.assertGreater(x["promised"]["sensory"], 0)
            self.assertGreater(x["actual_sensory"], x["promised"]["sensory"])
            self.assertFalse(x["promise_unfulfilled"])

    def test_05_state_machine_not_collectable(self):
        st = self.data["state_machine"]
        self.assertEqual(st["scenes_json_found"], [])
        self.assertFalse(st["collectable"])

    def test_06_baseline_unchanged_and_verdict_locked(self):
        cfg_fp = os.path.join(_ROOT, "engine", "config.json")
        with io.open(cfg_fp, encoding="utf-8-sig") as f:
            cfg = json.load(f)
        # C059：E11 已按 C050 条件②进基线；本条只锁历史结论文本，不锁旧配置。
        self.assertIn("E1", cfg["baseline_experts"])
        self.assertIn("E11", cfg["baseline_experts"])
        with io.open(_REPORT, encoding="utf-8") as f:
            report = f.read()
        self.assertIn("**结论：E11 不进基线", report)
        self.assertIn("词表过宽致规则空转", report)


if __name__ == "__main__":
    unittest.main()
