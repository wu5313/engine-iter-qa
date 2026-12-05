# -*- coding: utf-8 -*-
"""C091-ITER 专项回归：玄幻专用正式画像落盘与加载隔离。"""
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

import c091_xuanhuan_import as c091
import init_data
import sentence_rhythm_profile as srp
import token_length_guide as tlg

CRITERIA = c091.load_criteria()


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class C091Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c091_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_criteria_frozen_and_rules(self):
        self.assertEqual(CRITERIA["change_id"], "C091-ITER")
        self.assertEqual(CRITERIA["criteria_hash"],
                         tlg.compute_criteria_hash(CRITERIA))
        self.assertEqual(CRITERIA["imports"]["rules_hash"],
                         init_data.rules_hash(c091.XUAN_ITEM))
        self.assertEqual(CRITERIA["imports"]["xuanhuan_item"]["name"],
                         c091.XUAN_ITEM)
        for cid in ("C087-ITER", "C088-ITER", "C089-ITER", "C090-ITER"):
            self.assertIn(cid, CRITERIA["scope"]["supersedes"])

    def test_02_input_hash_fail_closed(self):
        bad = json.loads(json.dumps(CRITERIA))
        bad["locked_inputs"]["rhythm_source_sha256"] = "0" * 64
        bad["criteria_hash"] = tlg.compute_criteria_hash(bad)
        fp = os.path.join(self.tmp, "bad.json")
        _write_json(fp, bad)
        loaded = c091.load_criteria(fp)
        self.assertEqual(loaded["locked_inputs"]["rhythm_source_sha256"],
                         "0" * 64)
        bad_inputs = dict(CRITERIA, locked_inputs=dict(
            CRITERIA["locked_inputs"], rhythm_source_sha256="0" * 64))
        with self.assertRaises(c091.C091Error):
            c091.verify_inputs(bad_inputs)

    def test_03_new_rule_locks_095_and_045(self):
        rule = init_data.RULES[c091.XUAN_ITEM]
        self.assertEqual(float(rule["width_factor"]), 0.95)
        self.assertEqual(float(rule["cv_hard_absolute_floor"]), 0.45)
        self.assertEqual(rule["formal"],
                         "sentence_rhythm_by_chapter_type_xuanhuan.json")

    def test_04_import_and_loader_isolation(self):
        proj = os.path.join(self.tmp, "project")
        led = init_data.ledger_dir(proj)
        os.makedirs(led)
        init_data.bootstrap(proj, c091.XUAN_ITEM)
        src = CRITERIA["locked_inputs"]["rhythm_source"]
        res = init_data.import_item(proj, c091.XUAN_ITEM, src, confirm=True)
        self.assertEqual(res["status"], "imported")
        data = srp.load_xuanhuan(led)
        self.assertTrue(data)
        self.assertIn("tension", data["tiers"])
        self.assertFalse(srp.load(led))
        self.assertFalse(srp.load_corpus(led))
        row = [r for r in init_data.status(proj)
               if r["item"] == c091.XUAN_ITEM][0]
        self.assertEqual(row["formal"], "present")
        self.assertEqual(row["imports"], 1)

    def test_05_project_guard(self):
        bad = json.loads(json.dumps(CRITERIA))
        bad["scope"]["target_project"] = bad["scope"]["no_touch_project"]
        bad["criteria_hash"] = tlg.compute_criteria_hash(bad)
        fp = os.path.join(self.tmp, "guard.json")
        _write_json(fp, bad)
        with self.assertRaises(c091.C091Error) as e:
            c091.load_criteria(fp)
        self.assertIn("禁触项目", str(e.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
