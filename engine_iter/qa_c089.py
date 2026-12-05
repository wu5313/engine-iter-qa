# -*- coding: utf-8 -*-
"""C089-ITER 专项回归：玄幻专用宽度判据与 CV 绝对下限。"""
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

import c089_xuanhuan_rhythm as c089
import c087_xuanhuan_corpus as c087
import init_data
import token_length_guide as tlg

CRITERIA = c089.load_criteria()
VALID_LENGTHS = [v for _ in range(10) for v in (8, 60, 13, 44, 20, 30)]


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def _copy(tmp, name, mutate, recompute=True):
    d = json.loads(json.dumps(CRITERIA))
    mutate(d)
    if recompute:
        d["criteria_hash"] = tlg.compute_criteria_hash(d)
    fp = os.path.join(tmp, name)
    _write_json(fp, d)
    return fp


class C089Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c089_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_criteria_frozen_and_genre_specific(self):
        self.assertEqual(CRITERIA["change_id"], "C089-ITER")
        self.assertEqual(CRITERIA["criteria_hash"],
                         tlg.compute_criteria_hash(CRITERIA))
        self.assertEqual(float(CRITERIA["sampling"]["width_factor"]), 0.95)
        self.assertEqual(float(CRITERIA["statistics"]["cv_hard_absolute_floor"]),
                         0.50)
        self.assertIn("C087-ITER", CRITERIA["scope"]["supersedes"])
        self.assertIn("C088-ITER", CRITERIA["scope"]["supersedes"])
        self.assertEqual(CRITERIA["imports"]["rules_hash"],
                         init_data.rules_hash(c089.CORPUS_ITEM))

    def test_02_tampered_hash_and_wrong_rules_fail(self):
        bad = json.loads(json.dumps(CRITERIA))
        bad["sampling"]["width_factor"] = 1.2
        fp = os.path.join(self.tmp, "tampered.json")
        _write_json(fp, bad)
        with self.assertRaises(Exception) as e:
            c089.load_criteria(fp)
        self.assertIn("判据哈希不匹配", str(e.exception))

        fp2 = _copy(self.tmp, "width.json",
                    lambda d: d["sampling"].update({"width_factor": 1.2}))
        with self.assertRaises(c089.C089Error) as e:
            c089.load_criteria(fp2)
        self.assertIn("0.95", str(e.exception))

        fp3 = _copy(self.tmp, "floor.json",
                    lambda d: d["statistics"].update(
                        {"cv_hard_absolute_floor": 0.4}))
        with self.assertRaises(c089.C089Error) as e:
            c089.load_criteria(fp3)
        self.assertIn("0.50", str(e.exception))

    def test_03_width_095_accepts_realistic_xuanhuan_shape(self):
        rows = [{"lengths": VALID_LENGTHS, "n_sent": len(VALID_LENGTHS)}]
        stats = c089.tier_stats(rows, CRITERIA)
        self.assertEqual((stats["p25"], stats["p50"], stats["p75"]),
                         (13, 25, 44))
        self.assertGreaterEqual(stats["p75"] - stats["p25"],
                                0.95 * stats["p50"])

    def test_04_cv_absolute_floor_fail_closed(self):
        orig = c087.tier_stats
        try:
            c087.tier_stats = lambda rows, criteria: {
                "p25": 11, "p50": 31, "p75": 45,
                "cv_target": [0.60, 0.70], "cv_warn_below": 0.55,
                "cv_hard_below": 0.40,
            }
            with self.assertRaises(c089.C089Error) as e:
                c089.tier_stats([], CRITERIA)
            self.assertIn("CV 硬门槛", str(e.exception))
        finally:
            c087.tier_stats = orig

    def test_05_product_paths_isolated_from_prior_changes(self):
        self.assertIn("c089", CRITERIA["products"]["out_dir"])
        self.assertIn("c089", CRITERIA["imports"]["webnovel_reference"]["source_name"])
        self.assertIn("c089", CRITERIA["imports"][
            "sentence_rhythm_by_chapter_type_corpus"]["source_name"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
