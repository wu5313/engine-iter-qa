# -*- coding: utf-8 -*-
"""C083-ITER 专项回归：Nanbeige4.2-3B 模型单变量测试门禁。"""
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

import c082_paragraph_bias_ab as c082
import c083_nanbeige_test as c083
import c077_determinism_gate as c077
import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class C083Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c083_")
        self.criteria = c083.load_criteria(c083.DEFAULT_CRITERIA)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = ""
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp, c083.load_criteria(fp)

    def test_01_criteria_model_only_variable(self):
        c082c = c082.load_criteria(c082.DEFAULT_CRITERIA)
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        self.assertEqual(self.criteria["scope"]["single_variable"],
                         "model_only_vs_C082")
        for key in ("prompt_template", "buckets", "reference_stats"):
            self.assertEqual(self.criteria["inputs"][key], c082c["inputs"][key])
        for key in ("bias_schedule", "metrics", "pass_conditions"):
            self.assertEqual(self.criteria[key], c082c[key])
        self.assertEqual(self.criteria["runtime"]["server_args_locked"],
                         c077.load_criteria(c077.DEFAULT_CRITERIA)[
                             "runtime_configs"]["new"]["server_args_locked"])
        self.assertEqual(self.criteria["runtime"]["chat_template_kwargs"],
                         {"enable_thinking": False})
        self.assertNotEqual(self.criteria["runtime"]["model"],
                            c082c["runtime"]["model"])
        self.assertTrue(self.criteria["scope"]["no_training_or_finetune"])

    def test_02_prerequisite_hash_fail_closed(self):
        pre = c083.verify_prerequisite(self.criteria)
        self.assertEqual(pre["c082"]["decision"], "INEFFECTIVE")
        self.assertEqual(pre["model_sha256"],
                         self.criteria["runtime"]["model_sha256"])
        _, bad = self._criteria_copy(
            "bad_c082.json",
            lambda d: d["prerequisite"].update(
                {"c082_report_sha256": "0" * 64}))
        with self.assertRaises(c083.GuideError) as e1:
            c083.verify_prerequisite(bad)
        self.assertIn("C082 前置报告 SHA256 漂移", str(e1.exception))
        _, bad_model = self._criteria_copy(
            "bad_model.json",
            lambda d: d["runtime"].update({"model_sha256": "0" * 64}))
        with self.assertRaises(c083.GuideError) as e2:
            c083.verify_prerequisite(bad_model)
        self.assertIn("Nanbeige 模型 SHA256 漂移", str(e2.exception))

    def test_03_gate_decision_thresholds(self):
        ok = {"content_nonempty_rate": 1.0,
              "reasoning_nonempty_rate": 0.0,
              "think_tag_nonempty_rate": 0.0, "identical_rate": 1.0}
        self.assertEqual(c083._decide_gate(self.criteria, ok)[0], "PASS")
        bad1 = dict(ok, content_nonempty_rate=0.875)
        self.assertEqual(c083._decide_gate(self.criteria, bad1)[0], "GATE_FAIL")
        bad2 = dict(ok, reasoning_nonempty_rate=0.125)
        self.assertEqual(c083._decide_gate(self.criteria, bad2)[0], "GATE_FAIL")
        bad3 = dict(ok, identical_rate=0.875)
        self.assertEqual(c083._decide_gate(self.criteria, bad3)[0], "GATE_FAIL")
        bad4 = dict(ok, think_tag_nonempty_rate=0.125)
        self.assertEqual(c083._decide_gate(self.criteria, bad4)[0], "GATE_FAIL")

    def test_04_gate_calls_nothink_and_empty_bias(self):
        calls = []

        def fake(url, payload, timeout):
            calls.append((url, payload))
            return {"choices": [{"message": {
                "content": "<think>\n\n</think>\n\n雨停了。他推开木门。信纸被风掀起一角。"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 20}}

        orig = c082._post_json
        c082._post_json = fake
        try:
            pre = {"resolved": {"sha256": "x", "eos_candidates": [
                {"text": "<|end_of_text|>", "id": 1}], "punctuation": [
                {"text": "。", "id": 2}, {"text": "！", "id": 3}]}}
            decision, metrics, fp = c083.run_gate(
                self.criteria, pre, self.tmp, "20261204T210000")
        finally:
            c082._post_json = orig
        self.assertEqual(decision, "PASS")
        self.assertEqual(metrics["probe_count"], 8)
        self.assertEqual(metrics["determinism_pairs"], 8)
        self.assertEqual(metrics["identical_rate"], 1.0)
        self.assertEqual(len(calls), 24)
        for _, payload in calls:
            self.assertEqual(payload["chat_template_kwargs"],
                             {"enable_thinking": False})
            self.assertEqual(payload["logit_bias"], {})
            self.assertEqual(payload["model"], "Nanbeige4.2-3B")
        with io.open(fp, encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual(report["decision"], "PASS")
        self.assertEqual(report["metrics"]["think_tag_nonempty_rate"], 0.0)
        self.assertTrue(all(p["normalized_text"].startswith("雨停了")
                            for p in report["probes"]))

    def test_05_gate_fail_stops_ab(self):
        fp, crit = self._criteria_copy(
            "gate_fail.json",
            lambda d: d["runtime_gate_contract"].update(
                {"file": os.path.join(self.tmp, "gate.json")}))
        pre = {"resolved": {"sha256": "x", "eos_candidates": [
            {"text": "<|end_of_text|>", "id": 1}], "punctuation": [
            {"text": "。", "id": 2}, {"text": "！", "id": 3}]}}
        orig_pf = c083.run_preflight
        orig_call = c082.call_completion
        orig_ab = c082.run

        def fake_pf(path):
            return pre, "pf_sha"

        def empty_call(*args, **kwargs):
            return {"text": "", "reasoning": "", "prompt_tokens": 1,
                    "completion_tokens": 0, "response_sha256": "x"}

        def forbidden(*args, **kwargs):
            raise AssertionError("门禁失败时不得进入 A/B")

        c083.run_preflight = fake_pf
        c082.call_completion = empty_call
        c082.run = forbidden
        try:
            res = c083.run(criteria_path=fp, out_dir=self.tmp)
        finally:
            c083.run_preflight = orig_pf
            c082.call_completion = orig_call
            c082.run = orig_ab
        self.assertEqual(res["status"], "GATE_FAIL")
        with io.open(res["artifacts"]["summary"], encoding="utf-8") as f:
            summary = json.load(f)
        self.assertEqual(summary["ab_decision"], "NOT_RUN")
        self.assertEqual(summary["gate_decision"], "GATE_FAIL")

    def test_06_dry_run_does_not_generate(self):
        fp, crit = self._criteria_copy(
            "dry.json", lambda d: None)
        pre = {"resolved": {"sha256": "x", "eos_candidates": [
            {"text": "<|end_of_text|>", "id": 1}], "punctuation": [
            {"text": "。", "id": 2}, {"text": "！", "id": 3}]}}
        orig_pf = c083.run_preflight
        orig_call = c082.call_completion
        orig_ab = c082.run

        def fake_pf(path):
            return pre, "pf_sha"

        def forbidden(*args, **kwargs):
            raise AssertionError("dry_run 不得生成或进入 A/B")

        c083.run_preflight = fake_pf
        c082.call_completion = forbidden
        c082.run = forbidden
        try:
            res = c083.run(criteria_path=fp, out_dir=self.tmp, dry_run=True)
        finally:
            c083.run_preflight = orig_pf
            c082.call_completion = orig_call
            c082.run = orig_ab
        self.assertEqual(res["status"], "NOT_RUN")
        with io.open(res["artifacts"]["summary"], encoding="utf-8") as f:
            summary = json.load(f)
        req = crit["artifact_contract"]["required_summary_fields"]
        self.assertEqual([k for k in req if k not in summary], [])

    def test_08_gate_reuse_verifies_hash_and_decision(self):
        pre = {"resolved": {"sha256": "pf_sha"}}
        valid = {
            "criteria_hash": self.criteria["criteria_hash"],
            "decision": "PASS",
            "model_sha256": self.criteria["runtime"]["model_sha256"],
            "token_ids_sha256": "pf_sha",
            "metrics": {"content_nonempty_rate": 1.0,
                        "reasoning_nonempty_rate": 0.0,
                        "think_tag_nonempty_rate": 0.0,
                        "identical_rate": 1.0},
        }
        fp = os.path.join(self.tmp, "valid_gate.json")
        _write_json(fp, valid)
        report, sha = c083.load_gate(fp, self.criteria, pre)
        self.assertEqual(report["decision"], "PASS")
        self.assertNotEqual(sha, "")
        bad = json.loads(json.dumps(valid))
        bad["decision"] = "GATE_FAIL"
        bad_fp = os.path.join(self.tmp, "bad_gate.json")
        _write_json(bad_fp, bad)
        with self.assertRaises(c083.GuideError):
            c083.load_gate(bad_fp, self.criteria, pre)

    def test_07_empty_think_shell_is_stripped(self):
        raw = "<think>\n\n</think>\n\n句一。句二。"
        cleaned, flag = c082._prepare_text(self.criteria, raw)
        self.assertFalse(flag)
        self.assertEqual(c082._body(cleaned), "句一。句二。")
        raw2 = "<think>实际推理</think>\n句一。句二。"
        cleaned2, flag2 = c082._prepare_text(self.criteria, raw2)
        self.assertTrue(flag2)
        self.assertEqual(cleaned2, "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
