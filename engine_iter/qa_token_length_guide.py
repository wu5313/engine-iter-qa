# -*- coding: utf-8 -*-
"""C070-ITER 专项回归：隔离 Token 长度指引实验（零依赖 unittest）

运行：python qa_token_length_guide.py
证明：判据运行前锁定、prompt 可复现、bias 静态且来自冻结表、
模型不可用时 fail-closed NOT_RUN、产物结构完整且不接主链。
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

import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class TokenLengthGuideTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_tlg_")
        self.criteria_fp = tlg.DEFAULT_CRITERIA
        self.criteria = tlg.load_criteria(self.criteria_fp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_criteria_is_locked_and_hash_verified(self):
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        bad = json.loads(json.dumps(self.criteria))
        bad["bias_schedule"]["at_p50"]["punct"] = 99
        fp = os.path.join(self.tmp, "tampered.json")
        _write_json(fp, bad)
        with self.assertRaises(tlg.GuideError) as e:
            tlg.load_criteria(fp)
        self.assertIn("哈希不匹配", str(e.exception))

    def test_02_specs_are_deterministic_and_meet_min_pairs(self):
        profile = tlg.load_profile(self.criteria["inputs"]["profile_path"])
        cards = tlg.load_cards(self.criteria["inputs"]["cards_dir"],
                               self.criteria["inputs"]["card_min_files"])
        specs = tlg.build_specs(self.criteria, profile, cards)
        self.assertEqual(len(specs), 4 * len(cards))
        self.assertGreaterEqual(len(specs),
                                self.criteria["pass_conditions"]["min_pairs"])
        again = tlg.build_specs(self.criteria, profile, cards)
        self.assertEqual([tlg._sha256_text(s["prompt"]) for s in specs],
                         [tlg._sha256_text(s["prompt"]) for s in again])
        buckets = {}
        for s in specs:
            buckets[s["bucket"]] = s["target_chars"]
        self.assertEqual(buckets["at_p25"], int(round(profile["p25"])))
        self.assertEqual(buckets["at_p50"], int(round(profile["p50"])))
        self.assertEqual(buckets["at_p75"], int(round(profile["p75"])))

    def test_03_bias_is_static_from_locked_schedule(self):
        token_ids = {"eos_candidates": [{"text": "<|endoftext|>", "id": 151643}],
                     "punctuation": [{"text": "。", "id": 100},
                                     {"text": "！", "id": 101}]}
        a = tlg.make_bias("A", "at_p25", token_ids, self.criteria)
        b = tlg.make_bias("B", "at_p25", token_ids, self.criteria)
        self.assertEqual(a, {})
        sched = self.criteria["bias_schedule"]["at_p25"]
        self.assertEqual(b["151643"], sched["eos"])
        self.assertEqual(b["100"], sched["punct"])
        self.assertEqual(b["101"], sched["punct"])
        self.assertNotIn("per_token", json.dumps(b))

    @staticmethod
    def _row(pair, arm, target, measured, err=False):
        return {"pair_index": pair, "arm": arm, "bucket": "at_p50",
                "target_chars": target, "prompt_sha256": "x", "seed": 1000 + pair,
                "bias": {}, "token_ids": "x", "text": "文本。", "text_sha256": "x",
                "measured_chars": measured, "in_band": abs(measured - target) <= target * .35,
                "eval_count": 20, "prompt_eval_count": 30, "elapsed_sec": 1.0,
                "critical": [], "error": "offline" if err else ""}

    def test_04_decision_uses_locked_pass_conditions(self):
        rows = []
        for i in range(30):
            rows.append(self._row(i, "A", 26, 10))
            rows.append(self._row(i, "B", 26, 26))
        m = tlg.evaluate(rows, self.criteria)
        self.assertEqual(m["A"]["n"], 30)
        self.assertEqual(m["B"]["n"], 30)
        self.assertEqual(m["A"]["hit_rate"], 0.0)
        self.assertEqual(m["B"]["hit_rate"], 1.0)
        self.assertEqual(m["new_critical"], 0)
        self.assertEqual(tlg.decide(rows, m, self.criteria)[0], "PASS_CANDIDATE")

        weak = []
        for i in range(30):
            weak.append(self._row(i, "A", 26, 26))
            weak.append(self._row(i, "B", 26, 10))
        m2 = tlg.evaluate(weak, self.criteria)
        self.assertEqual(tlg.decide(weak, m2, self.criteria)[0], "INEFFECTIVE")

    def test_05_service_unavailable_is_not_run_with_empty_artifacts(self):
        orig = tlg._post_json

        def offline(url, payload, timeout):
            raise tlg.GuideError("offline test")

        tlg._post_json = offline
        try:
            res = tlg.run(os.path.join(self.tmp, "out_offline"), 1, False)
        finally:
            tlg._post_json = orig
        self.assertEqual(res["decision"], "NOT_RUN")
        self.assertIn("EOS token", res["reason"])
        with io.open(res["manifest"], encoding="utf-8") as f:
            man = json.load(f)
        with io.open(res["report"], encoding="utf-8") as f:
            rep = json.load(f)
        self.assertEqual(man["status"], "NOT_RUN")
        self.assertEqual(rep["decision"], "NOT_RUN")
        for field in self.criteria["artifact_contract"]["required_manifest_fields"]:
            self.assertIn(field, man)
        for field in self.criteria["artifact_contract"]["required_report_fields"]:
            self.assertIn(field, rep)
        with io.open(res["rows"], encoding="utf-8") as f:
            self.assertEqual(f.read(), "")

    def test_06_dry_run_does_not_call_model(self):
        calls = []
        orig = tlg._post_json

        def forbidden(url, payload, timeout):
            calls.append(url)
            raise AssertionError("dry_run 不得调用模型或 tokenizer")

        tlg._post_json = forbidden
        try:
            res = tlg.run(os.path.join(self.tmp, "out_dry"), 1, True)
        finally:
            tlg._post_json = orig
        self.assertEqual(res["decision"], "NOT_RUN")
        self.assertEqual(calls, [])
        self.assertIn("dry_run", res["reason"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
