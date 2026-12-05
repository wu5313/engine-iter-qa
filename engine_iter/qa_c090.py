# -*- coding: utf-8 -*-
"""C090-ITER 专项回归：玄幻 CV 绝对下限 0.45 重冻。"""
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

import c087_xuanhuan_corpus as c087
import c090_xuanhuan_rhythm as c090
import init_data
import token_length_guide as tlg

CRITERIA = c090.load_criteria()


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def _copy(tmp, name, mutate):
    d = json.loads(json.dumps(CRITERIA))
    mutate(d)
    d["criteria_hash"] = tlg.compute_criteria_hash(d)
    fp = os.path.join(tmp, name)
    _write_json(fp, d)
    return fp


class C090Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c090_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_criteria_frozen(self):
        self.assertEqual(CRITERIA["change_id"], "C090-ITER")
        self.assertEqual(CRITERIA["criteria_hash"],
                         tlg.compute_criteria_hash(CRITERIA))
        self.assertEqual(float(CRITERIA["sampling"]["width_factor"]), 0.95)
        self.assertEqual(float(CRITERIA["statistics"]["cv_hard_absolute_floor"]),
                         0.45)
        for cid in ("C087-ITER", "C088-ITER", "C089-ITER"):
            self.assertIn(cid, CRITERIA["scope"]["supersedes"])
        self.assertEqual(CRITERIA["imports"]["rules_hash"],
                         init_data.rules_hash(c090.CORPUS_ITEM))

    def test_02_tampering_and_wrong_rules_fail(self):
        bad = json.loads(json.dumps(CRITERIA))
        bad["statistics"]["cv_hard_absolute_floor"] = 0.50
        fp = os.path.join(self.tmp, "tampered.json")
        _write_json(fp, bad)
        with self.assertRaises(Exception) as e:
            c090.load_criteria(fp)
        self.assertIn("判据哈希不匹配", str(e.exception))

        fp2 = _copy(self.tmp, "floor.json",
                    lambda d: d["statistics"].update(
                        {"cv_hard_absolute_floor": 0.50}))
        with self.assertRaises(c090.C090Error) as e:
            c090.load_criteria(fp2)
        self.assertIn("0.45", str(e.exception))

        fp3 = _copy(self.tmp, "width.json",
                    lambda d: d["sampling"].update({"width_factor": 1.2}))
        with self.assertRaises(c090.C090Error):
            c090.load_criteria(fp3)

    def test_03_floor_045_accepts_hard_046(self):
        orig = c087.tier_stats
        try:
            c087.tier_stats = lambda rows, criteria: {
                "p25": 14, "p50": 31, "p75": 45,
                "cv_target": [0.60, 0.81], "cv_warn_below": 0.50,
                "cv_hard_below": 0.46,
            }
            stats = c090.tier_stats([], CRITERIA)
            self.assertEqual(stats["cv_hard_below"], 0.46)
        finally:
            c087.tier_stats = orig

    def test_04_floor_below_045_fail_closed(self):
        orig = c087.tier_stats
        try:
            c087.tier_stats = lambda rows, criteria: {
                "p25": 14, "p50": 31, "p75": 45,
                "cv_target": [0.60, 0.81], "cv_warn_below": 0.50,
                "cv_hard_below": 0.40,
            }
            with self.assertRaises(c090.C090Error) as e:
                c090.tier_stats([], CRITERIA)
            self.assertIn("CV 硬门槛", str(e.exception))
        finally:
            c087.tier_stats = orig

    def test_05_product_paths_isolated(self):
        self.assertIn("c090", CRITERIA["products"]["out_dir"])
        self.assertIn("c090", CRITERIA["imports"]["webnovel_reference"]["source_name"])
        self.assertIn("c090", CRITERIA["imports"][
            "sentence_rhythm_by_chapter_type_corpus"]["source_name"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
