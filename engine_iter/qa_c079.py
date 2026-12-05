# -*- coding: utf-8 -*-
"""C079-ITER 专项回归：降幅静态 bias 单变量 A/B。

运行：python qa_c079.py
证明：判据锁定与 prompt/runtime 不变、双前置哈希强制、bias 幅度契约、
no-think 调用体、冻结门槛判定、preflight 缺失时 fail-closed 且不生成。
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
import c078_prompt_ab as c078
import c079_bias_ab as c079
import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class C079Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c079_")
        self.criteria = c079.load_criteria(c079.DEFAULT_CRITERIA)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = ""
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp, c079.load_criteria(fp)

    def test_01_criteria_locked_single_variable(self):
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        self.assertEqual(self.criteria["scope"]["single_variable"],
                         "bias_schedule_only")
        self.assertEqual(self.criteria["scope"]["prompt_change"], False)
        self.assertEqual(self.criteria["scope"]["runtime_change"], False)
        self.assertEqual(self.criteria["scope"]["main_chain_integration"], False)
        self.assertEqual(self.criteria["runtime"]["chat_template_kwargs"],
                         {"enable_thinking": False})
        self.assertEqual(self.criteria["runtime"]["logit_bias"], {})
        self.assertEqual(self.criteria["runtime"]["seed_rule"],
                         "7000 + pair_index")
        self.assertEqual(self.criteria["bias_schedule"], c079.FROZEN_SCHEDULE)
        c077_args = c077.load_criteria(
            c077.DEFAULT_CRITERIA)["runtime_configs"]["new"]["server_args_locked"]
        self.assertEqual(self.criteria["runtime"]["server_args_locked"],
                         c077_args)
        c078_criteria = c078.load_criteria(c078.DEFAULT_CRITERIA)
        self.assertEqual(self.criteria["inputs"]["prompt_template"],
                         c078_criteria["inputs"]["prompt_template"])
        self.assertNotIn("brief_transform", self.criteria["inputs"])
        self.assertTrue(c079.verify_bias_contract(self.criteria))

    def test_02_dual_prerequisite_hash_fail_closed(self):
        pre = c079.verify_prerequisites(self.criteria)
        self.assertEqual(pre["c078"]["decision"], "INEFFECTIVE")
        self.assertEqual(pre["c077"]["decision"], "PASS_CANDIDATE")
        _, bad_c078 = self._criteria_copy(
            "bad_c078.json",
            lambda d: d["prerequisite"].update({"report_sha256": "0" * 64}))
        with self.assertRaises(c079.GuideError) as e1:
            c079.verify_prerequisites(bad_c078)
        self.assertIn("C078 前置报告 SHA256 漂移", str(e1.exception))
        _, bad_c077 = self._criteria_copy(
            "bad_c077.json",
            lambda d: d["prerequisite_chain"].update(
                {"determinism_report_sha256": "0" * 64}))
        with self.assertRaises(c079.GuideError) as e2:
            c079.verify_prerequisites(bad_c077)
        self.assertIn("C077 确定性前置报告 SHA256 漂移", str(e2.exception))

    def test_03_bias_from_reduced_frozen_schedule(self):
        token_ids = {
            "eos_candidates": [{"text": "<|im_end|>", "id": 130073}],
            "punctuation": [{"text": "。", "id": 396},
                            {"text": "！", "id": 1398}],
            "sha256": "test-token-ids",
        }
        a = tlg.make_bias("A", "lt_p25", token_ids, self.criteria)
        b_short = tlg.make_bias("B", "lt_p25", token_ids, self.criteria)
        b_lower = tlg.make_bias("B", "at_p25", token_ids, self.criteria)
        b_long = tlg.make_bias("B", "at_p75", token_ids, self.criteria)
        self.assertEqual(a, {})
        self.assertEqual(b_short, {"130073": 4, "396": 3, "1398": 3})
        self.assertEqual(b_lower, {"130073": 3, "396": 2, "1398": 2})
        self.assertEqual(b_long, {"130073": -1, "396": -1, "1398": -1})
        with self.assertRaises(c079.GuideError):
            c079.verify_bias_contract(self._criteria_copy(
                "full_amplitude.json",
                lambda d: d["bias_schedule"].update(
                    {"lt_p25": {"eos": 8, "punct": 5}}))[1])

    def test_04_call_carries_nothink_and_bias(self):
        calls = []

        def fake(url, payload, timeout):
            calls.append((url, payload))
            return {"choices": [{"message": {"content": "雨停了。"}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 3}}

        orig = c079._post_json
        c079._post_json = fake
        try:
            res = c079.call_completion(self.criteria, "测试提示", 32, 7000,
                                       {"130073": 4})
        finally:
            c079._post_json = orig
        self.assertEqual(res["text"], "雨停了。")
        self.assertEqual(len(calls), 1)
        payload = calls[0][1]
        self.assertEqual(payload["chat_template_kwargs"],
                         {"enable_thinking": False})
        self.assertEqual(payload["logit_bias"], {"130073": 4})
        self.assertEqual(payload["seed"], 7000)
        self.assertEqual(payload["messages"][0]["role"], "user")
        self.assertNotIn("enable_thinking", payload)

    @staticmethod
    def _row(pair, arm, target, measured):
        return {"pair_index": pair, "arm": arm, "bucket": "at_p50",
                "target_chars": target, "prompt_sha256": "x",
                "seed": 7000 + pair, "bias": {}, "token_ids": "x",
                "text": "文本。", "text_sha256": "x", "reasoning": "",
                "reasoning_sha256": "", "measured_chars": measured,
                "in_band": abs(measured - target) <= target * 0.35,
                "eval_count": 20, "prompt_eval_count": 30,
                "elapsed_sec": 1.0, "critical": [], "error": "",
                "response_sha256": "x"}

    def test_05_decision_uses_locked_pass_conditions(self):
        rows = []
        for i in range(30):
            rows.append(self._row(i, "A", 26, 10))
            rows.append(self._row(i, "B", 26, 26))
        m = tlg.evaluate(rows, self.criteria)
        self.assertEqual(tlg.decide(rows, m, self.criteria)[0],
                         "PASS_CANDIDATE")
        weak = []
        for i in range(30):
            weak.append(self._row(i, "A", 26, 26))
            weak.append(self._row(i, "B", 26, 10))
        m2 = tlg.evaluate(weak, self.criteria)
        self.assertEqual(tlg.decide(weak, m2, self.criteria)[0],
                         "INEFFECTIVE")

    def test_06_missing_preflight_does_not_generate(self):
        fp, _ = self._criteria_copy(
            "no_pf.json",
            lambda d: d["preflight_contract"].update(
                {"file": os.path.join(self.tmp, "missing.json")}))
        calls = []

        def forbidden(*args, **kwargs):
            calls.append(args)
            raise AssertionError("preflight 缺失时不得调用生成端点")

        orig = c079._post_json
        c079._post_json = forbidden
        try:
            res = c079.run(criteria_path=fp,
                           out_dir=os.path.join(self.tmp, "out"))
        finally:
            c079._post_json = orig
        self.assertEqual(res["status"], "NOT_RUN")
        self.assertIn("preflight_fail_closed", res["reason"])
        self.assertEqual(calls, [])
        with io.open(res["artifacts"]["rows"], encoding="utf-8") as f:
            self.assertEqual(f.read(), "")
        with io.open(res["artifacts"]["report"], encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual(report["bias_schedule_sha256"],
                         c079.bias_schedule_sha256(c079.load_criteria(fp)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
