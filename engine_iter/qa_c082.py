# -*- coding: utf-8 -*-
"""C082-ITER 专项回归：段落级降幅 bias A/B。

运行：python qa_c082.py
证明：判据锁定与四重前置哈希、bias 表不变、段落目标与 2—3 句契约、
no-think 调用体、冻结门槛判定、preflight 缺失 fail-closed。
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

import c077_determinism_gate as c077
import c079_bias_ab as c079
import c082_paragraph_bias_ab as c082
import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class C082Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c082_")
        self.criteria = c082.load_criteria(c082.DEFAULT_CRITERIA)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = ""
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp, c082.load_criteria(fp)

    def test_01_criteria_locked_paragraph_contract(self):
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        self.assertEqual(self.criteria["scope"]["single_variable"],
                         "bias_schedule_only")
        self.assertEqual(self.criteria["scope"]["critical_scope"],
                         "full_book_profile_all_rules")
        self.assertEqual(self.criteria["runtime"]["chat_template_kwargs"],
                         {"enable_thinking": False})
        self.assertEqual(self.criteria["runtime"]["seed_rule"],
                         "8000 + pair_index")
        self.assertEqual(self.criteria["metrics"]["sentence_count_min"], 2)
        self.assertEqual(self.criteria["metrics"]["sentence_count_max"], 3)
        self.assertEqual([b["target_chars"] for b in
                          self.criteria["inputs"]["buckets"]], [28, 29, 31, 35])
        self.assertEqual(self.criteria["bias_schedule"],
                         self.criteria["bias_contract"]["frozen_schedule"])
        self.assertEqual(self.criteria["bias_schedule"], c079.FROZEN_SCHEDULE)
        c077_args = c077.load_criteria(
            c077.DEFAULT_CRITERIA)["runtime_configs"]["new"]["server_args_locked"]
        self.assertEqual(self.criteria["runtime"]["server_args_locked"],
                         c077_args)
        self.assertTrue(c082.verify_bias_contract(self.criteria))

    def test_02_prerequisite_hash_fail_closed(self):
        pre = c082.verify_prerequisite(self.criteria)
        self.assertEqual(pre["c080"]["decision"], "SCOPE_DIAGNOSTIC_PASS")
        self.assertEqual(pre["c079"]["decision"], "INEFFECTIVE")
        self.assertEqual(pre["c077"]["decision"], "PASS_CANDIDATE")
        _, bad = self._criteria_copy(
            "bad_c080.json",
            lambda d: d["prerequisite"].update({"c080_report_sha256": "0" * 64}))
        with self.assertRaises(c082.GuideError) as e1:
            c082.verify_prerequisite(bad)
        self.assertIn("C080 前置报告 SHA256 漂移", str(e1.exception))
        _, bad_ref = self._criteria_copy(
            "bad_ref.json",
            lambda d: d["prerequisite"].update({"reference_sha256": "0" * 64}))
        with self.assertRaises(c082.GuideError) as e2:
            c082.verify_prerequisite(bad_ref)
        self.assertIn("webnovel_reference SHA256 漂移", str(e2.exception))
        _, bad_src = self._criteria_copy(
            "bad_src.json",
            lambda d: d["prerequisite"].update(
                {"reference_source_sha256": "0" * 64}))
        with self.assertRaises(c082.GuideError):
            c082.verify_prerequisite(bad_src)

    def test_03_build_specs_paragraph_targets(self):
        cards = tlg.load_cards(self.criteria["inputs"]["cards_dir"],
                               self.criteria["inputs"]["card_min_files"])
        specs = c082.build_specs(self.criteria, cards)
        self.assertEqual(len(specs), 32)
        self.assertEqual(sorted({s["target_chars"] for s in specs}),
                         [28, 29, 31, 35])
        self.assertTrue(all("2—3 句" in s["prompt"] for s in specs))
        self.assertTrue(all(48 <= s["max_tokens"] <= 160 for s in specs))

    def test_04_paragraph_measure_contract(self):
        text = "雨停了，他推开木门。信纸被风掀起一角。"
        self.assertEqual(c082._sentence_count(text), 2)
        self.assertEqual(c082._measured_chars(text), 16)
        self.assertEqual(c082._sentence_count("只有一句话。"), 1)
        self.assertEqual(c082._body("句一。句二。\n第二段的尾巴。"), "句一。句二。")

    def test_05_call_carries_nothink_and_bias(self):
        calls = []

        def fake(url, payload, timeout):
            calls.append((url, payload))
            return {"choices": [{"message": {"content": "雨停了。他离开。"}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5}}

        orig = c082._post_json
        c082._post_json = fake
        try:
            res = c082.call_completion(self.criteria, "测试提示", 64, 8000,
                                       {"130073": 4})
        finally:
            c082._post_json = orig
        self.assertEqual(res["text"], "雨停了。他离开。")
        self.assertEqual(len(calls), 1)
        payload = calls[0][1]
        self.assertEqual(payload["chat_template_kwargs"],
                         {"enable_thinking": False})
        self.assertEqual(payload["logit_bias"], {"130073": 4})
        self.assertEqual(payload["seed"], 8000)
        self.assertEqual(payload["messages"][0]["role"], "user")
        self.assertNotIn("enable_thinking", payload)

    @staticmethod
    def _row(pair, arm, measured=26, count_ok=True, critical=None,
             target=26, tol=0.20):
        return {"pair_index": pair, "arm": arm, "bucket": "at_p50",
                "target_chars": target, "prompt_sha256": "x", "seed": 8000 + pair,
                "bias": {}, "token_ids": "x", "text": "句一。句二。",
                "text_sha256": "x", "reasoning": "", "reasoning_sha256": "",
                "reasoning_nonempty": False, "measured_chars": measured,
                "sentence_count": 2 if count_ok else 1,
                "sentence_count_ok": count_ok,
                "in_band": tlg._in_band(measured, target, tol),
                "eval_count": 20, "prompt_eval_count": 30,
                "elapsed_sec": 1.0, "critical": critical or [], "error": "",
                "response_sha256": "x"}

    def test_06_decision_uses_locked_pass_conditions(self):
        rows = []
        for i in range(30):
            rows.append(self._row(i, "A", 10))
            rows.append(self._row(i, "B", 26))
        m = tlg.evaluate(rows, self.criteria)
        self.assertEqual(c082._decide(self.criteria, rows, m)[0],
                         "PASS_CANDIDATE")
        bad = []
        for i in range(30):
            bad.append(self._row(i, "A", 26))
            bad.append(self._row(i, "B", 10, count_ok=False,
                                 critical=["[R3] 单句独立成段 1 处"]))
        m2 = tlg.evaluate(bad, self.criteria)
        self.assertEqual(c082._decide(self.criteria, bad, m2)[0],
                         "INEFFECTIVE")

    def test_07_missing_preflight_does_not_generate(self):
        fp, _ = self._criteria_copy(
            "no_pf.json",
            lambda d: d["preflight_contract"].update(
                {"file": os.path.join(self.tmp, "missing.json")}))
        calls = []

        def forbidden(*args, **kwargs):
            calls.append(args)
            raise AssertionError("preflight 缺失时不得调用生成端点")

        orig = c082._post_json
        c082._post_json = forbidden
        try:
            res = c082.run(criteria_path=fp,
                           out_dir=os.path.join(self.tmp, "out"))
        finally:
            c082._post_json = orig
        self.assertEqual(res["status"], "NOT_RUN")
        self.assertIn("preflight_fail_closed", res["reason"])
        self.assertEqual(calls, [])
        with io.open(res["artifacts"]["rows"], encoding="utf-8") as f:
            self.assertEqual(f.read(), "")
        with io.open(res["artifacts"]["report"], encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual(report["bias_schedule_sha256"],
                         c082.bias_schedule_sha256(c082.load_criteria(fp)))

    def test_08_preflight_uses_c082_paragraph_specs(self):
        fp, crit = self._criteria_copy(
            "c082_pf.json",
            lambda d: d["preflight_contract"].update(
                {"file": os.path.join(self.tmp, "pf.json")}))
        base = {
            "eos_candidates": [{"text": "<|end_of_text|>", "id": 1}],
            "punctuation": [{"text": "。", "id": 2}, {"text": "！", "id": 3}],
            "unresolved": [], "model": crit["runtime"]["model"],
        }
        base["sha256"] = tlg._sha256_obj(base)
        orig_hash = tlg._file_sha256_and_size
        orig_resolve = tlg.resolve_token_ids

        def fake_hash_size(path):
            path = str(path)
            if path.endswith("llama-server.exe"):
                return crit["runtime"]["server_sha256"], 1
            if path.endswith(".gguf"):
                return (crit["runtime"]["model_sha256"],
                        int(crit["runtime"]["model_expected_size"]))
            raise AssertionError("unexpected path: %s" % path)

        def fake_resolve(criteria_arg, model, timeout):
            self.assertEqual(criteria_arg["criteria_id"],
                             crit["criteria_id"])
            return base

        tlg._file_sha256_and_size = fake_hash_size
        tlg.resolve_token_ids = fake_resolve
        try:
            obj = c082.run_preflight(fp)
            data, _ = c082.verify_preflight(c082.load_criteria(fp))
        finally:
            tlg._file_sha256_and_size = orig_hash
            tlg.resolve_token_ids = orig_resolve
        self.assertEqual(obj["status"], "PASS")
        self.assertEqual(obj["spec_count"], 32)
        self.assertIn("C082", obj["reason"])
        self.assertEqual(data["token_ids_sha256"], base["sha256"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
