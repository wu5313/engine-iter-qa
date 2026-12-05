# -*- coding: utf-8 -*-
"""D56：C056 真实章卡→场景投影与 C055 采集结果回归（不碰基线）。"""
import io
import json
import os
import sys
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.path.join(_ROOT, "engine")
_PROJ = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信")
_SCENES = os.path.join(_PROJ, "_data", "scenes_from_cards")
_EVIDENCE = os.path.join(_PROJ, "_data", "compare", "c055_scenes_evidence.json")
_REPORT = os.path.join(_ROOT, "方法论", "E11_真实场景数据接入与P2-1终审报告.md")
if _ENGINE not in sys.path:
    sys.path.insert(0, _ENGINE)

import transition  # noqa: E402


class T56RealScenes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with io.open(_EVIDENCE, encoding="utf-8") as f:
            cls.ev = json.load(f)
        cls.docs = {}
        for n in range(1, 9):
            fp = os.path.join(_SCENES, "第%02d章.scenes.json" % n)
            with io.open(fp, encoding="utf-8") as f:
                cls.docs[n] = json.load(f)

    def test_01_real_projection_fidelity(self):
        self.assertEqual(len(self.docs), 8)
        for n, d in self.docs.items():
            self.assertEqual(d["chapter"], n)
            self.assertEqual(len(d["scenes"]), 2)
            for s in d["scenes"]:
                self.assertEqual(s["preconditions"], [])
                self.assertEqual(s["postconditions"], [])
                self.assertEqual(s["orientation"], "default")
                self.assertTrue(s["info_gain"])
                self.assertTrue(s["location"])
                self.assertTrue(s["forbidden_states"])
            self.assertEqual(d["_source"]["rule"], "C056/1.0")
            self.assertIn("cards", d["_source"]["card"])

    def test_02_c055_no_incident_real_data(self):
        self.assertEqual(self.ev["verdict"], "NO_INCIDENT")
        s = self.ev["stats"]
        self.assertEqual(s["unique_files"], 8)
        self.assertEqual(s["invalid_files"], 0)
        self.assertEqual(s["distinct_incident_candidates"], 0)
        self.assertEqual(s["findings_by_class"], {})

    def test_03_checker_not_broken_falsifiable_control(self):
        ledger = os.path.join(_PROJ, "04_台账")
        doc = {"chapter": 8, "scenes": [{
            "scene_id": "DIAG-S1", "orientation": "action",
            "preconditions": [], "postconditions": ["沈知遥"],
            "forbidden_states": ["沈知遥"], "info_gain": ""}]}
        fs = transition.check(doc, ledger, 8)
        titles = " ".join(x["title"] for x in fs)
        sev = [x["severity"] for x in fs]
        self.assertIn("critical", sev)
        self.assertIn("warning", sev)
        self.assertIn("命中禁止状态", titles)
        self.assertIn("无信息增量", titles)

    def test_04_baseline_unchanged_and_verdict(self):
        with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
            cfg = json.load(f)
        self.assertIn("E1", cfg["baseline_experts"])
        self.assertIn("E11", cfg["baseline_experts"])
        with io.open(_REPORT, encoding="utf-8") as f:
            report = f.read()
        self.assertIn("**终审结论：E11 不进基线", report)
        self.assertIn("契约不匹配", report)


if __name__ == "__main__":
    unittest.main()
