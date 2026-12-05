# -*- coding: utf-8 -*-
"""D42：句长节奏画像与 AI 味证据回归（C039）。

覆盖：画像 P25/P75 实测定标、R5 只读 p50 不受影响、
IQR 证据出现在同一 finding 内（不新增 finding）、缺画像降级、CV 触发条件不变。
"""
from __future__ import unicode_literals

import io
import json
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.join(_HERE, "..", "..")
sys.path.insert(0, os.path.join(_ROOT, "engine"))

import ai_flavor_guard as afg  # noqa: E402
import release_gate as rg  # noqa: E402
import style_guard as sg  # noqa: E402

LEDGER = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信", "04_台账")
BLIND = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信",
                     "_data", "generated", "hy4_blind", "第01章.md")
CFG = {"quality_rules": {"release_gate": {"enabled": True},
                         "style_guard": {"enabled": True},
                         "ai_flavor_guard": {"enabled": True}}}


class TestRhythmProfile(unittest.TestCase):

    def test_01_profile_has_quantiles(self):
        """画像含实测 P25/P75 且来源标注 measured。"""
        with io.open(os.path.join(LEDGER, "style_profile.json"),
                     encoding="utf-8-sig") as f:
            p = json.load(f)
        sc = p["sentence_chars"]
        self.assertIn("p25", sc)
        self.assertIn("p75", sc)
        self.assertLess(sc["p25"], sc["p50"])
        self.assertLess(sc["p50"], sc["p75"])
        self.assertIn("measured", p["source"])

    def test_02_r5_reads_p50_only(self):
        """新增 p25/p75 不改变 R5 判定（仍只读 p50）。"""
        if not os.path.isfile(BLIND):
            self.skipTest("无盲测稿")
        with io.open(BLIND, encoding="utf-8-sig") as _f:
            body = _f.read()
        fs = rg.check(body, "", 1, CFG, LEDGER)
        r5 = [f for f in fs if "[R5]" in f["title"]]
        self.assertEqual(len(r5), 1)
        self.assertIn("区间 16.9—35.1", r5[0]["title"])

    def test_03_iqr_evidence_in_same_finding(self):
        """IQR 证据附在 CV finding 内，不新增 finding。"""
        if not os.path.isfile(BLIND):
            self.skipTest("无盲测稿")
        with io.open(BLIND, encoding="utf-8-sig") as _f:
            body = _f.read()
        fs = afg.check(body, CFG, LEDGER, 1)
        rhythm = [f for f in fs if "节奏过于均匀" in f["title"]]
        self.assertEqual(len(rhythm), 1)
        self.assertIn("IQR", rhythm[0]["detail"])
        self.assertIn("P25/P75", rhythm[0]["detail"])

    def test_04_no_extra_finding_count(self):
        """IQR 不改变 finding 数量（防共因失效）。"""
        if not os.path.isfile(BLIND):
            self.skipTest("无盲测稿")
        with io.open(BLIND, encoding="utf-8-sig") as _f:
            body = _f.read()
        fs = afg.check(body, CFG, LEDGER, 1)
        titles = [f["title"] for f in fs]
        self.assertEqual(len(titles), len(set(titles)))
        self.assertLessEqual(len(fs), 3)

    def test_05_style_guard_unchanged(self):
        """style_guard 不受画像新增字段影响。"""
        if not os.path.isfile(BLIND):
            self.skipTest("无盲测稿")
        with io.open(BLIND, encoding="utf-8-sig") as _f:
            body = _f.read()
        fs = sg.check(body, "", 1, CFG, LEDGER)
        titles = [f["title"] for f in fs]
        self.assertTrue(any("句长中位数" in t for t in titles))

    def test_06_missing_profile_degrades(self):
        """画像缺失时取不到分位数，不抛异常。"""
        self.assertIsNone(afg._style_quantiles(
            os.path.join(_HERE, "no_such_dir")))

    def test_07_percentile_interpolation(self):
        """分位数插值与 release_gate 同口径。"""
        vals = list(range(1, 101))
        self.assertEqual(afg._pct(vals, .25), 25.75)
        self.assertEqual(afg._pct(vals, .75), 75.25)

    def test_08_cv_threshold_unchanged(self):
        """CV 仍以 0.55 为触发阈值，未被 IQR 取代。"""
        self.assertEqual(afg._cv([10, 10, 10, 10]), 0.0)
        self.assertGreater(afg._cv([5, 40, 8, 35]), 0.55)


if __name__ == "__main__":
    unittest.main()
