# -*- coding: utf-8 -*-
"""D51：C048 玄幻节奏 A/B 真实结论锁定（防事后改判据翻案）。"""
from __future__ import unicode_literals

import io
import json
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.join(_HERE, "..", "..")
sys.path.insert(0, os.path.join(_ROOT, "engine"))

import cv_criteria as cc  # noqa: E402

PROJ = os.path.join(_ROOT, "正向基线", "大奉打更人_玄幻")
AB = os.path.join(PROJ, "_data", "compare", "ab_rhythm")
MANIFEST = os.path.join(AB, "cards_manifest.json")
REPORT = os.path.join(AB, "report.json")
LEDGER = os.path.join(PROJ, "04_台账")


class TestXuanhuanAB(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        with io.open(REPORT, encoding="utf-8") as f:
            cls.rep = json.load(f)
        with io.open(MANIFEST, encoding="utf-8") as f:
            cls.man = json.load(f)

    def test_01_verdict_locked(self):
        """真实结论：0/6 达标，INEFFECTIVE，不事后翻案。"""
        self.assertEqual(self.rep["good_pairs"], 0)
        self.assertEqual(self.rep["need_pairs"], 4)
        self.assertEqual(self.rep["verdict"], "INEFFECTIVE")
        self.assertEqual(len(self.rep["pairs"]), 6)

    def test_02_criteria_no_drift(self):
        """报告判据与运行前快照、当前画像三方一致。"""
        current = cc.load(LEDGER)
        cc.verify(self.man["criteria"], current)
        cc.verify(self.rep["criteria"], current)
        for key in ("cv_target", "cv_band", "cv_safe", "cv_gain_min", "p25_band"):
            self.assertEqual(self.rep["criteria"][key], self.man["criteria"][key])

    def test_03_all_pairs_cleaned(self):
        """12 稿全部清洗成功，字数在门禁区间，无新增违规。"""
        for row in self.rep["pairs"]:
            self.assertTrue(row["clean_ok"], row.get("reasons"))
            for key in ("control", "experiment"):
                self.assertTrue(1400 <= row[key]["chars"] <= 1600)
                self.assertEqual(row[key]["rules"], [])
            self.assertEqual(row["new_rules"], [])

    def test_04_instruction_raises_cv_but_overshoots(self):
        """指令确实抬 CV，但均值越过目标带上界。"""
        cvs = [r["control"]["cv"] for r in self.rep["pairs"]]
        exps = [r["experiment"]["cv"] for r in self.rep["pairs"]]
        self.assertGreater(sum(exps) / 6.0 - sum(cvs) / 6.0, 0.2)
        self.assertGreater(sum(exps) / 6.0, self.rep["criteria"]["cv_band"][1])
        self.assertLess(sum(1 for r in self.rep["pairs"]
                            if r["cv_gain"] >= 0.04), 4)

    def test_05_p25_conflict_recorded(self):
        """P25 与指令的设计冲突在运行前登记，且不改判据。"""
        with io.open(os.path.join(AB, "generation_log.md"), encoding="utf-8") as f:
            log = f.read()
        self.assertIn("设计张力", log)
        self.assertIn("12,16", log)
        with io.open(os.path.join(AB, "c048_report.md"), encoding="utf-8") as f:
            report = f.read()
        self.assertIn("不事后改带翻案", report)
        self.assertIn("不改任何判据", report)

    def test_06_no_fabricated_success(self):
        """不存在被判 OK 的对，也不存在缺稿对。"""
        self.assertFalse(any(r["ok"] for r in self.rep["pairs"]))
        for i in range(1, 7):
            d = os.path.join(AB, "pair%d" % i)
            for name in ("对照.md", "实验.md", "对照_clean.md",
                         "实验_clean.md", "clean_report.json"):
                self.assertTrue(os.path.isfile(os.path.join(d, name)), name)


if __name__ == "__main__":
    unittest.main()
