# -*- coding: utf-8 -*-
"""C080-ITER 专项回归：critical 口径冲突诊断（零生成）。

运行：python qa_c080.py
证明：判据锁定与只读边界、C079 报告/行文件/口径来源哈希强制、结构口径排除
仅 R3/R5/R7、诊断判定使用 C079 冻结门槛、缺行文件 fail-closed 且不重判。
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

import c080_critical_scope_diagnosis as c080
import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class C080Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c080_")
        self.criteria = c080.load_criteria(c080.DEFAULT_CRITERIA)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = ""
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp, c080.load_criteria(fp)

    def test_01_criteria_locked_read_only_scope(self):
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        sc = self.criteria["scope"]
        self.assertEqual(sc["model_calls"], 0)
        self.assertEqual(sc["modifies_c079_artifacts"], False)
        self.assertEqual(sc["regenerate_text"], False)
        self.assertEqual(sc["gate_change"], False)
        self.assertEqual(sc["main_chain_integration"], False)
        struct = self.criteria["critical_scopes"]["single_sentence_structural"]
        self.assertEqual(struct["exclude_prefixes"], ["R3", "R5", "R7"])
        self.assertEqual(struct["include_all_others"], True)
        self.assertEqual(c080.scope_sha256(self.criteria),
                         c080.scope_sha256(c080.load_criteria(
                             c080.DEFAULT_CRITERIA)))
        self.assertEqual(c080.source_hashes(self.criteria), {
            "release_gate": self.criteria["scope_sources"][
                "release_gate_sha256"],
            "style_profile": self.criteria["scope_sources"][
                "style_profile_sha256"],
        })

    def test_02_prerequisite_hash_fail_closed(self):
        pre = c080.verify_prerequisite(self.criteria)
        self.assertEqual(pre["decision"], "INEFFECTIVE")
        _, bad_report = self._criteria_copy(
            "bad_report.json",
            lambda d: d["prerequisite"].update({"report_sha256": "0" * 64}))
        with self.assertRaises(c080.GuideError) as e1:
            c080.verify_prerequisite(bad_report)
        self.assertIn("C079 前置报告 SHA256 漂移", str(e1.exception))
        _, bad_rows = self._criteria_copy(
            "bad_rows.json",
            lambda d: d["prerequisite"].update({"rows_sha256": "0" * 64}))
        with self.assertRaises(c080.GuideError) as e2:
            c080.verify_prerequisite(bad_rows)
        self.assertIn("C079 前置行文件 SHA256 漂移", str(e2.exception))
        _, bad_src = self._criteria_copy(
            "bad_src.json",
            lambda d: d["scope_sources"].update(
                {"release_gate_sha256": "0" * 64}))
        with self.assertRaises(c080.GuideError) as e3:
            c080.source_hashes(bad_src)
        self.assertIn("release_gate", str(e3.exception))

    def test_03_structural_excludes_only_locked_prefixes(self):
        full = self.criteria["critical_scopes"]["full_book_profile"]
        struct = self.criteria["critical_scopes"]["single_sentence_structural"]
        items = ["[R3] 单句独立成段 1 处", "[R5] 句长中位数越界：15.0",
                 "[R7] 段长中位数越界：15.0", "[R4] 裸对白段 1 处",
                 "[R13] 节奏越界"]
        kept_full, excluded_full = c080.classify(items, full, self.criteria)
        self.assertEqual(excluded_full, [])
        self.assertEqual(kept_full, items)
        kept, excluded = c080.classify(items, struct, self.criteria)
        self.assertEqual(excluded, items[:3])
        self.assertEqual(kept, items[3:])
        with self.assertRaises(c080.GuideError):
            c080.classify(items, {"exclude_prefixes": ["R3"],
                                  "include_all_others": False},
                          self.criteria)

    @staticmethod
    def _row(pair, arm, titles):
        return {"pair_index": pair, "arm": arm, "bucket": "at_p50",
                "target_chars": 26, "critical": list(titles),
                "text_sha256": "x", "measured_chars": 26, "in_band": True}

    @staticmethod
    def _report():
        return {"decision": "INEFFECTIVE", "hit_rate_delta": 0.1875,
                "mean_abs_error_ratio": 0.5817,
                "pass_conditions": {"hit_rate_delta_min": 0.10,
                                    "mean_abs_error_ratio_max": 0.90}}

    def test_04_diagnosis_uses_locked_thresholds(self):
        struct_titles = ["[R3] 单句独立成段 1 处",
                         "[R5] 句长中位数越界：15.0",
                         "[R7] 段长中位数越界：15.0"]
        rows = []
        for i in range(32):
            rows.append(self._row(i, "A", struct_titles))
            rows.append(self._row(i, "B", struct_titles))
        diag_rows, result = c080.analyze(self.criteria, self._report(), rows)
        self.assertEqual(len(diag_rows), 64)
        self.assertEqual(result["full_book_new_critical"], 0)
        self.assertEqual(result["single_sentence_new_critical"], 0)
        self.assertEqual(result["decision"], "SCOPE_DIAGNOSTIC_PASS")
        bad = list(rows)
        bad.append(self._row(i, "B", ["[R4] 裸对白段 1 处"]))
        _, result2 = c080.analyze(self.criteria, self._report(), bad)
        self.assertEqual(result2["decision"], "SCOPE_DIAGNOSTIC_FAIL")
        weak = dict(self._report(), hit_rate_delta=0.01)
        _, result3 = c080.analyze(self.criteria, weak, rows)
        self.assertEqual(result3["decision"], "SCOPE_DIAGNOSTIC_FAIL")

    def test_05_missing_rows_does_not_re_evaluate(self):
        fp, _ = self._criteria_copy(
            "no_rows.json",
            lambda d: d["prerequisite"].update(
                {"rows_path": os.path.join(self.tmp, "missing.jsonl")}))
        res = c080.run(criteria_path=fp,
                       out_dir=os.path.join(self.tmp, "out"))
        self.assertEqual(res["status"], "NOT_RUN")
        self.assertIn("preflight_fail_closed", res["reason"])
        with io.open(res["artifacts"]["rows"], encoding="utf-8") as f:
            self.assertEqual(f.read(), "")
        with io.open(res["artifacts"]["report"], encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual(report["scope_sha256"], c080.scope_sha256(
            c080.load_criteria(fp)))

    def test_06_real_prerequisite_readable(self):
        rows = c080.read_rows(self.criteria["prerequisite"]["rows_path"])
        self.assertEqual(len(rows), 64)
        self.assertTrue(all(isinstance(r.get("critical"), list) for r in rows))


if __name__ == "__main__":
    unittest.main(verbosity=2)
