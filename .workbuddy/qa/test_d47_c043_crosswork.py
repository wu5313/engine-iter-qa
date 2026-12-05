# -*- coding: utf-8 -*-
"""D47：C043 跨作品 CV 审计口径与发现锁定（只读语料，缺失即跳过）。"""
from __future__ import unicode_literals

import importlib.util
import io
import json
import os
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.join(_HERE, "..", "..")
_PROJ = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信")


def _load(name, fp):
    spec = importlib.util.spec_from_file_location(name, fp)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CW = _load("c043_cv_crosswork",
           os.path.join(_PROJ, "_tools", "c043_cv_crosswork.py"))
C041_JSON = os.path.join(_PROJ, "_data", "compare", "c041_cv_calibration.json")


class TestC043Crosswork(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.rows = []
        for source in CW.SOURCES:
            label, fp, genre = source
            if not os.path.isfile(fp):
                continue
            cls.rows.append(CW.audit(label, fp, genre))

    def test_01_c041_baseline_reproduced(self):
        """口径对齐：复算第一部须与 C041 原始标定逐值一致。"""
        if len(self.rows) < 1:
            self.skipTest("无原始语料")
        if not os.path.isfile(C041_JSON):
            self.skipTest("无 C041 标定 JSON")
        with io.open(C041_JSON, encoding="utf-8") as f:
            c041 = json.load(f)
        row = self.rows[0]
        self.assertEqual(row["unique_chapters"], 516)
        for key in ("cv", "p25", "iqr"):
            self.assertEqual(row[key]["p50"], c041[key]["p50"], key)

    def test_02_crosswork_cv_shift(self):
        """跨作品 CV p50 偏移达 0.02，与判据阈值同量级。"""
        if len(self.rows) < 2:
            self.skipTest("无第二部语料")
        delta = round(self.rows[1]["cv"]["p50"] - self.rows[0]["cv"]["p50"], 3)
        self.assertGreaterEqual(delta, 0.02)
        self.assertLessEqual(delta, 0.04)

    def test_03_iqr_shift_larger_than_cv(self):
        """IQR 单作品标定比 CV 更不稳：绝对偏移更大。"""
        if len(self.rows) < 2:
            self.skipTest("无第二部语料")
        cv_delta = abs(self.rows[1]["cv"]["p50"] - self.rows[0]["cv"]["p50"])
        iqr_delta = abs(self.rows[1]["iqr"]["p50"] - self.rows[0]["iqr"]["p50"])
        self.assertGreater(iqr_delta, cv_delta * 5)

    def test_04_human_internal_corr_below_mixed_claim(self):
        """人类语料内部 CV-IQR 相关远低于 C039 混合样本 0.702。"""
        if len(self.rows) < 2:
            self.skipTest("无第二部语料")
        for row in self.rows:
            self.assertLess(row["corr_cv_iqr"], 0.5)

    def test_05_p25_band_stable(self):
        """P25 目标带跨作品稳健：两部 p50 差 < 1 字。"""
        if len(self.rows) < 2:
            self.skipTest("无第二部语料")
        delta = abs(self.rows[1]["p25"]["p50"] - self.rows[0]["p25"]["p50"])
        self.assertLess(delta, 1.0)

    def test_06_read_only_audit(self):
        """审计标记只读，不产出源语料副本。"""
        for row in self.rows:
            self.assertTrue(row["read_only"])

    def test_07_three_genres_present(self):
        """跨题材验证须含言情×2 + 玄幻×1。"""
        if len(self.rows) < 3:
            self.skipTest("玄幻语料缺失")
        genres = [r["genre"] for r in self.rows]
        self.assertEqual(genres.count("都市言情"), 2)
        self.assertIn("玄幻", genres)

    def test_08_genre_dominates_crosswork(self):
        """跨题材 CV 差异须大于同题材跨作品差异。"""
        if len(self.rows) < 3:
            self.skipTest("玄幻语料缺失")
        same = abs(self.rows[1]["cv"]["p50"] - self.rows[0]["cv"]["p50"])
        cross = abs(self.rows[2]["cv"]["p50"] - self.rows[1]["cv"]["p50"])
        self.assertGreater(cross, same * 4)

    def test_09_safe_band_fails_on_xuanhuan(self):
        """言情安全带 [0.55,0.78] 对玄幻覆盖率须显著偏低。"""
        if len(self.rows) < 3:
            self.skipTest("玄幻语料缺失")
        romance = min(r["coverage"]["cv_safe_0.55_0.78"] for r in self.rows[:2])
        fantasy = self.rows[2]["coverage"]["cv_safe_0.55_0.78"]
        self.assertLess(fantasy, 60.0)
        self.assertGreater(romance - fantasy, 25.0)

    def test_10_p25_stable_across_genres(self):
        """P25 跨题材相对稳定，但作品级仍有偏移（C046 大奉=11.0）。"""
        if len(self.rows) < 3:
            self.skipTest("玄幻语料缺失")
        vals = [r["p25"]["p50"] for r in self.rows[:3]]
        # 前三部（言情×2 + 绝世武神）差 <=1.5；第四部大奉 11.0 打破该带，
        # 故只锁前三部的历史结论，新偏移由 D50 单独覆盖。
        self.assertLessEqual(max(vals) - min(vals), 1.5)
        if len(self.rows) >= 4:
            self.assertEqual(self.rows[3]["p25"]["p50"], 11.0)

    def test_11_iqr_genre_gap_larger(self):
        """玄幻 IQR 显著高于言情，幅度大于 CV 的相对差。"""
        if len(self.rows) < 3:
            self.skipTest("玄幻语料缺失")
        romance_iqr = max(r["iqr"]["p50"] for r in self.rows[:2])
        self.assertGreater(self.rows[2]["iqr"]["p50"], romance_iqr * 1.7)


if __name__ == "__main__":
    unittest.main()
