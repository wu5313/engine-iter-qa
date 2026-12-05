# -*- coding: utf-8 -*-
"""C109-ITER / M12：经济反馈只读加载器专项（零依赖）。

覆盖：判据哈希冻结、骨架隔离、缺数据 not_available、坏行 invalid、
共现只统计不推断因果、软信号 critical/blocking 恒 False、只读不写文件、
describe 边界可读。运行：python -m pytest qa_economic_feedback.py -q
"""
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

import economic_feedback as ef  # noqa: E402


def _write(path, text):
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(text)


class EconomicFeedbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.criteria = ef.load_criteria()

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_economic_feedback_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _formal(self, text):
        _write(os.path.join(self.tmp, "economic_feedback.jsonl"), text)

    def _skeleton(self, text):
        sk = os.path.join(self.tmp, "_init")
        os.makedirs(sk, exist_ok=True)
        _write(os.path.join(sk, "economic_feedback.jsonl.init"), text)

    def test_01_criteria_hash_frozen(self):
        import token_length_guide as tlg
        self.assertEqual(self.criteria["criteria_hash"],
                         tlg.compute_criteria_hash(self.criteria))
        self.assertEqual(self.criteria["status"], "locked_before_running")

    def test_02_missing_formal_is_not_available_and_no_fabrication(self):
        got = ef.load(self.tmp, self.criteria)
        self.assertEqual(got["status"], "not_available")
        self.assertEqual(got["count"], 0)
        self.assertFalse(got["available"])
        assoc = ef.associate(got, self.criteria)
        self.assertEqual(assoc["per_chapter"], [])
        self.assertTrue(assoc["no_causal_inference"])

    def test_03_skeleton_isolated_never_loaded(self):
        self._skeleton(json.dumps({"_meta": {"status": "not_enabled"},
                                   "data": {"rows": [
                                       {"chapter": "C1", "platform_status": "过审",
                                        "retention": 0.5}]}}, ensure_ascii=False))
        got = ef.load(self.tmp, self.criteria)
        self.assertEqual(got["status"], "not_available")
        self.assertTrue(got["skeleton_isolated"])
        self.assertEqual(got["count"], 0)

    def test_04_valid_rows_load(self):
        self._formal("\n".join([
            json.dumps({"chapter": "C1", "platform_status": "过审",
                        "retention": 0.42, "quality_band": "A", "revenue": 12.5},
                       ensure_ascii=False),
            json.dumps({"chapter": "C2", "platform_status": "驳回",
                        "retention": 0.10, "quality_band": "C"},
                       ensure_ascii=False),
        ]))
        got = ef.load(self.tmp, self.criteria)
        self.assertEqual(got["status"], "ok")
        self.assertEqual(got["count"], 2)
        self.assertEqual(got["errors"], [])

    def test_05_bad_rows_and_missing_fields_fail_closed(self):
        self._formal("\n".join([
            "{not json",
            json.dumps({"chapter": "C2", "platform_status": "过审"},
                       ensure_ascii=False),  # 缺 retention
        ]))
        got = ef.load(self.tmp, self.criteria)
        self.assertEqual(got["status"], "invalid")
        self.assertTrue(got["errors"])
        self.assertFalse(got["critical"])

    def test_06_association_is_cooccurrence_only(self):
        self._formal("\n".join([
            json.dumps({"chapter": "C1", "platform_status": "过审",
                        "retention": 0.42, "quality_band": "A", "revenue": 12.5},
                       ensure_ascii=False),
            json.dumps({"chapter": "C2", "platform_status": "过审",
                        "retention": 0.44, "quality_band": "A", "revenue": 13.0},
                       ensure_ascii=False),
        ]))
        got = ef.load(self.tmp, self.criteria)
        assoc = ef.associate(got, self.criteria)
        self.assertEqual(assoc["method"], "cooccurrence_only")
        self.assertTrue(assoc["no_causal_inference"])
        self.assertEqual(assoc["cooccurrence_counts"].get("A|过审"), 2)
        self.assertEqual(len(assoc["per_chapter"]), 2)
        self.assertFalse(assoc["changes_findings"])
        self.assertFalse(assoc["changes_exit_code"])
        self.assertFalse(assoc["in_release_gate"])

    def test_07_soft_signal_never_critical(self):
        self._formal(json.dumps({"chapter": "C1", "platform_status": "过审",
                                 "retention": 0.42, "quality_band": "A"},
                                ensure_ascii=False))
        got = ef.load(self.tmp, self.criteria)
        assoc = ef.associate(got, self.criteria)
        for obj in (got, assoc):
            self.assertFalse(obj["critical"])
            self.assertFalse(obj["blocking"])
        self.assertIn("critical=false", ef.describe(self.criteria))

    def test_08_readonly_no_files_written(self):
        self._formal(json.dumps({"chapter": "C1", "platform_status": "过审",
                                 "retention": 0.42}, ensure_ascii=False))
        before = sorted(os.listdir(self.tmp))
        ef.load(self.tmp, self.criteria)
        ef.associate(ef.load(self.tmp, self.criteria), self.criteria)
        self.assertEqual(sorted(os.listdir(self.tmp)), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
