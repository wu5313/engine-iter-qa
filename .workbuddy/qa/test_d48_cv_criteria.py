# -*- coding: utf-8 -*-
"""D48：cv_criteria 判据单一真相源（C044，项目化 + 运行前锁定）。"""
from __future__ import unicode_literals

import io
import json
import os
import shutil
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.join(_HERE, "..", "..")
sys.path.insert(0, os.path.join(_ROOT, "engine"))

import cv_criteria as cc  # noqa: E402

LEDGER = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信", "04_台账")


class TestCvCriteria(unittest.TestCase):

    def test_01_profile_values_match_legacy(self):
        """言情项目数值与历史硬编码一致——迁移不改历史结论。"""
        crit = cc.load(LEDGER)
        self.assertEqual(crit["cv_target"], 0.66)
        self.assertEqual(crit["cv_band"], [0.61, 0.7])
        self.assertEqual(crit["cv_safe"], [0.55, 0.78])
        self.assertEqual(crit["p25_band"], [12.0, 16.0])

    def test_02_gain_min_tightened(self):
        """gain_min 默认 0.04，超过同题材组间差异上界。"""
        self.assertEqual(cc.load(LEDGER)["cv_gain_min"], 0.04)
        self.assertEqual(cc.load(LEDGER, gain_min=0.02)["cv_gain_min"], 0.02)

    def test_03_source_is_profile(self):
        """来源必须是画像，不再硬编码。"""
        crit = cc.load(LEDGER)
        self.assertEqual(crit["source"], cc.CRITERIA_SOURCE)
        self.assertIsInstance(crit["note"], str)

    def test_04_snapshot_does_not_mutate(self):
        """快照返回新 dict，不改入参。"""
        crit = cc.load(LEDGER)
        before = dict(crit)
        base = {"pairs": 6, "need_pairs": 4}
        snap = cc.snapshot(crit, base)
        self.assertEqual(crit, before)
        self.assertEqual(snap["pairs"], 6)
        self.assertEqual(snap["cv_target"], 0.66)

    def test_05_verify_roundtrip(self):
        """同判据校验通过。"""
        crit = cc.load(LEDGER)
        self.assertTrue(cc.verify(cc.snapshot(crit), crit))

    def test_06_verify_drift_fail_closed(self):
        """判据漂移必须 fail-closed，不静默放行。"""
        crit = cc.load(LEDGER)
        snap = cc.snapshot(crit)
        snap["cv_gain_min"] = 0.02
        with self.assertRaises(cc.CriteriaError):
            cc.verify(snap, crit)

    def test_07_verify_source_drift(self):
        """来源漂移也须 fail-closed。"""
        crit = cc.load(LEDGER)
        snap = cc.snapshot(crit)
        snap["source"] = "hardcoded"
        with self.assertRaises(cc.CriteriaError):
            cc.verify(snap, crit)

    def test_08_missing_profile_fail_closed(self):
        """画像缺失不得回退硬编码常量。"""
        tmp = tempfile.mkdtemp()
        try:
            with self.assertRaises(cc.CriteriaError):
                cc.load(tmp)
        finally:
            shutil.rmtree(tmp)

    def test_09_missing_quantile_fail_closed(self):
        """分位字段缺失须 fail-closed。"""
        tmp = tempfile.mkdtemp()
        try:
            data = {"sentence_cv": {"p05": 0.55, "p25": 0.61, "p50": 0.66,
                                    "p75": 0.70}}
            with io.open(os.path.join(tmp, cc.PROFILE_NAME), "w",
                         encoding="utf-8") as f:
                json.dump(data, f)
            with self.assertRaises(cc.CriteriaError):
                cc.load(tmp)
        finally:
            shutil.rmtree(tmp)

    def test_10_nonmonotonic_fail_closed(self):
        """分位非严格递增须 fail-closed。"""
        tmp = tempfile.mkdtemp()
        try:
            data = {"sentence_cv": {"p05": 0.55, "p25": 0.70, "p50": 0.66,
                                    "p75": 0.61, "p95": 0.78}}
            with io.open(os.path.join(tmp, cc.PROFILE_NAME), "w",
                         encoding="utf-8") as f:
                json.dump(data, f)
            with self.assertRaises(cc.CriteriaError):
                cc.load(tmp)
        finally:
            shutil.rmtree(tmp)

    def test_11_xuanhuan_profile_gives_different_target(self):
        """玄幻画像给出不同目标——证明项目化生效。"""
        tmp = tempfile.mkdtemp()
        try:
            data = {"source": "玄幻语料实测",
                    "sentence_cv": {"p05": 0.61, "p25": 0.71, "p50": 0.77,
                                    "p75": 0.83, "p95": 0.93, "_note": "玄幻"}}
            with io.open(os.path.join(tmp, cc.PROFILE_NAME), "w",
                         encoding="utf-8") as f:
                json.dump(data, f)
            crit = cc.load(tmp)
            self.assertEqual(crit["cv_target"], 0.77)
            self.assertEqual(crit["cv_safe"], [0.61, 0.93])
            self.assertEqual(crit["profile_source"], "玄幻语料实测")
            self.assertNotEqual(crit["cv_target"], cc.load(LEDGER)["cv_target"])
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
