# -*- coding: utf-8 -*-
"""C093-ITER 专项回归：画像 schema 修复后再测。

证明：判据锁定、C092H 前置、顶层画像字段、holdout 隔离、preflight、
8 探针 no-think 门禁、no-think 请求契约、冻结门槛裁决与门禁缺失 fail-closed。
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

import c093_profile_schema_fix as c093
import release_gate
import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class C093Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c093_")
        self.criteria = c093.load_criteria(c093.DEFAULT_CRITERIA)
        self.assets = c093.verify_assets(self.criteria)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = ""
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp, c093.load_criteria(fp)

    def test_01_criteria_locked_schema_fix_contract(self):
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(self.criteria["change_id"], "C093-ITER")
        self.assertEqual(self.criteria["scope"]["single_variable"],
                         "profile_schema_only_for_critical_check")
        self.assertEqual(self.criteria["scope"]["change_from_c092h"],
                         "top_level_profile_fields_for_R5_R7")
        self.assertNotIn("cards_dir", self.criteria["inputs"])
        self.assertEqual(self.criteria["source"]["holdout_chapters"], 121)
        self.assertEqual(self.criteria["source"]["calibration_chapters"], 482)
        self.assertEqual([b["target_chars"] for b in
                          self.criteria["inputs"]["buckets"]],
                         [26, 29, 32, 36])
        self.assertEqual(self.criteria["runtime"]["chat_template_kwargs"],
                         {"enable_thinking": False})
        self.assertEqual(self.criteria["bias_schedule"],
                         self.criteria["bias_contract"]["frozen_schedule"])
        self.assertTrue(c093.verify_prerequisite(self.criteria))

    def test_02_top_level_profile_enables_r5_r7(self):
        profile = self.assets["profile"]
        self.assertIn("sentence_chars", profile)
        self.assertIn("paragraph_chars", profile)
        self.assertEqual(profile["sentence_chars"]["p50"], 20.5)
        self.assertEqual(profile["paragraph_chars"]["p50"], 32.0)
        led = os.path.join(self.tmp, "ledger")
        os.makedirs(led, exist_ok=True)
        with io.open(os.path.join(led, "style_profile.json"), "w",
                     encoding="utf-8") as f:
            json.dump(profile, f, ensure_ascii=False)
        loaded = release_gate.load_profile(led)
        self.assertIn("sentence_chars", loaded)
        self.assertIn("paragraph_chars", loaded)
        bad_profile = json.loads(json.dumps(profile))
        del bad_profile["sentence_chars"]
        bad_fp = os.path.join(self.tmp, "bad_profile.json")
        _write_json(bad_fp, bad_profile)
        _, bad = self._criteria_copy(
            "bad_profile_criteria.json",
            lambda d: d["inputs"].update({
                "profile_path": bad_fp, "profile_sha256": c093._sha256_file(bad_fp)}))
        with self.assertRaises(c093.C093Error) as e:
            c093.verify_assets(bad)
        self.assertIn("顶层字段", str(e.exception))

    def test_03_source_hash_and_holdout_assets_fail_closed(self):
        src = c093.verify_source(self.criteria)
        self.assertEqual(len(src["chapters"]), 603)
        self.assertEqual(len(src["holdout"]), 121)
        self.assertTrue(all(c["ordinal"] % 5 == 3 for c in src["holdout"]))
        _, bad_src = self._criteria_copy(
            "bad_source.json",
            lambda d: d["source"].update({"sha256": "0" * 64}))
        with self.assertRaises(c093.C093Error) as e1:
            c093.verify_source(bad_src)
        self.assertIn("SHA256", str(e1.exception))

        corrupt = json.loads(json.dumps(self.assets["manifest"]))
        corrupt["excerpts"][0]["chapter_ordinal"] = 4
        mf = os.path.join(self.tmp, "bad_excerpts.json")
        _write_json(mf, corrupt)
        _, bad_assets = self._criteria_copy(
            "bad_assets.json",
            lambda d: d["inputs"].update({
                "excerpts_path": mf, "excerpts_sha256": c093._sha256_file(mf)}))
        with self.assertRaises(c093.C093Error) as e2:
            c093.verify_assets(bad_assets)
        self.assertIn("holdout", str(e2.exception))

    def test_04_prerequisite_c092h_fail_closed(self):
        _, bad = self._criteria_copy(
            "bad_c092h.json",
            lambda d: d["prerequisite"].update({"c092h_report_sha256": "0" * 64}))
        with self.assertRaises(c093.C093Error) as e:
            c093.verify_prerequisite(bad)
        self.assertIn("C092H 前置报告 SHA256 漂移", str(e.exception))

    def test_05_build_specs_use_human_excerpts_only(self):
        specs = c093.build_specs(self.criteria, self.assets["manifest"])
        self.assertEqual(len(specs), 32)
        self.assertEqual(len({s["bucket"] for s in specs}), 4)
        self.assertEqual(len({s["excerpt_index"] for s in specs}), 8)
        self.assertTrue(all("真实上下文" in s["prompt"] for s in specs))
        self.assertTrue(all("章卡" not in s["prompt"] for s in specs))
        self.assertTrue(all(48 <= s["max_tokens"] <= 160 for s in specs))
        self.assertTrue(all(s["chapter_ordinal"] % 5 == 3 for s in specs))

    def test_06_call_carries_nothink_and_bias(self):
        calls = []

        def fake(url, payload, timeout):
            calls.append((url, payload))
            return {"choices": [{"message": {"content": "雨停了。他离开。"}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5}}

        orig = c093._post_json
        c093._post_json = fake
        try:
            res = c093.call_completion(
                self.criteria, "测试提示", 64, 9500, {"130073": 4})
        finally:
            c093._post_json = orig
        self.assertEqual(res["text"], "雨停了。他离开。")
        payload = calls[0][1]
        self.assertEqual(payload["chat_template_kwargs"],
                         {"enable_thinking": False})
        self.assertEqual(payload["logit_bias"], {"130073": 4})
        self.assertEqual(payload["seed"], 9500)

    def test_07_gate_and_decision_contract(self):
        def row(i, p, text="雨停了。他离开。"):
            return {"probe_index": i, "pass_index": p, "text": text,
                    "text_sha256": "x", "normalized_text": text,
                    "content_nonempty": bool(text), "reasoning_nonempty": False,
                    "think_tag_nonempty": False, "error": ""}
        rows = []
        for i in range(1, 9):
            rows.extend([row(i, 1), row(i, 2)])
        status, metrics, _reason = c093.evaluate_gate(rows, self.criteria)
        self.assertEqual(status, "PASS")
        self.assertEqual(metrics["identical_rate"], 1.0)
        rows[-1]["normalized_text"] = "不同的正文。"
        status2, metrics2, _reason2 = c093.evaluate_gate(rows, self.criteria)
        self.assertEqual(status2, "GATE_FAIL")
        self.assertLess(metrics2["identical_rate"], 0.95)

        def ab_row(pair, arm, measured, overlap=0, reason=False, count_ok=True):
            return {"pair_index": pair, "arm": arm, "bucket": "at_p50",
                    "target_chars": 32, "excerpt_index": 1,
                    "chapter_ordinal": 3, "prompt_sha256": "x", "seed": 9500 + pair,
                    "bias": {}, "token_ids": "x", "text": "句一。句二。",
                    "text_sha256": "x", "reasoning": "", "reasoning_sha256": "",
                    "reasoning_nonempty": reason, "measured_chars": measured,
                    "sentence_count": 2 if count_ok else 1,
                    "sentence_count_ok": count_ok,
                    "in_band": tlg._in_band(measured, 32, 0.2),
                    "excerpt_overlap_chars": overlap, "eval_count": 20,
                    "prompt_eval_count": 30, "elapsed_sec": 1.0,
                    "critical": [], "error": "", "response_sha256": "x",
                    "normalized_text": "句一。句二。"}
        good = []
        for i in range(30):
            good.extend([ab_row(i, "A", 10), ab_row(i, "B", 32)])
        metrics_ab = tlg.evaluate(good, self.criteria)
        self.assertEqual(c093._decide(self.criteria, good, metrics_ab)[0],
                         "PASS_CANDIDATE")
        bad = []
        for i in range(30):
            bad.extend([ab_row(i, "A", 10),
                        ab_row(i, "B", 32, overlap=20)])
        metrics_bad = tlg.evaluate(bad, self.criteria)
        self.assertEqual(c093._decide(self.criteria, bad, metrics_bad)[0],
                         "INEFFECTIVE")

    def test_08_missing_gate_does_not_generate(self):
        fp, crit = self._criteria_copy(
            "no_gate.json",
            lambda d: d["runtime_gate_contract"].update(
                {"file": os.path.join(self.tmp, "missing_gate.json")}))
        orig_pre = c093.verify_preflight
        orig_post = c093._post_json
        calls = []

        def fake_pre(criteria):
            return {"resolved": {"sha256": "x", "eos_candidates": [],
                                 "punctuation": []}}, "pf"

        def forbidden(*args, **kwargs):
            calls.append(args)
            raise AssertionError("门禁缺失时不得调用生成端点")

        c093.verify_preflight = fake_pre
        c093._post_json = forbidden
        try:
            res = c093.run(criteria_path=fp,
                           out_dir=os.path.join(self.tmp, "out"))
        finally:
            c093.verify_preflight = orig_pre
            c093._post_json = orig_post
        self.assertEqual(res["status"], "NOT_RUN")
        self.assertIn("门禁", res["reason"])
        self.assertEqual(calls, [])
        with io.open(res["artifacts"]["rows"], encoding="utf-8") as f:
            self.assertEqual(f.read(), "")
        with io.open(res["artifacts"]["report"], encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual(report["criteria_id"], crit["criteria_id"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
