# -*- coding: utf-8 -*-
"""C074-ITER 专项回归：no-think 32 对静态 bias A/B。

运行：python qa_c074.py
证明：判据锁定、C073 前置证据哈希强制、no-think 调用体正确、冻结门槛判定、
preflight 缺失时 fail-closed 且不调用生成端点。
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

import c074_nothink_length_guide as c074
import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class C074Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c074_")
        self.criteria = c074.load_criteria(c074.DEFAULT_CRITERIA)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = ""
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp, c074.load_criteria(fp)

    def test_01_criteria_locked_with_nothink(self):
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        self.assertEqual(self.criteria["runtime"]["chat_template_kwargs"],
                         {"enable_thinking": False})
        self.assertNotIn("reasoning_effort",
                         self.criteria["runtime"]["chat_template_kwargs"])
        self.assertEqual(self.criteria["scope"]["experiment_only"], True)
        self.assertEqual(self.criteria["scope"]["main_chain_integration"], False)

    def test_02_prerequisite_hash_fail_closed(self):
        self.assertEqual(c074.verify_prerequisite(self.criteria)["decision"],
                         "NO_THINK_PROMISING")
        fp, bad = self._criteria_copy(
            "bad_prereq.json",
            lambda d: d["prerequisite"].update({"report_sha256": "0" * 64}))
        with self.assertRaises(c074.GuideError) as e:
            c074.verify_prerequisite(bad)
        self.assertIn("SHA256 漂移", str(e.exception))

    def test_03_call_carries_nothink_and_bias(self):
        calls = []

        def fake(url, payload, timeout):
            calls.append((url, payload))
            return {"choices": [{"message": {"content": "雨停了。"}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 3}}

        orig = c074._post_json
        c074._post_json = fake
        try:
            res = c074.call_completion(
                self.criteria, "测试提示", 32, 4000, {"100": -5})
        finally:
            c074._post_json = orig
        self.assertEqual(res["text"], "雨停了。")
        self.assertEqual(len(calls), 1)
        payload = calls[0][1]
        self.assertEqual(payload["chat_template_kwargs"],
                         {"enable_thinking": False})
        self.assertEqual(payload["logit_bias"], {"100": -5})
        self.assertEqual(payload["messages"][0]["role"], "user")

    @staticmethod
    def _row(pair, arm, target, measured):
        return {"pair_index": pair, "arm": arm, "bucket": "at_p50",
                "target_chars": target, "prompt_sha256": "x",
                "seed": 4000 + pair, "bias": {}, "token_ids": "x",
                "text": "文本。", "text_sha256": "x", "reasoning": "",
                "reasoning_sha256": "", "measured_chars": measured,
                "in_band": abs(measured - target) <= target * 0.35,
                "eval_count": 20, "prompt_eval_count": 30,
                "elapsed_sec": 1.0, "critical": [], "error": "",
                "response_sha256": "x"}

    def test_04_decision_uses_locked_pass_conditions(self):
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

    def test_05_missing_preflight_does_not_generate(self):
        fp, _ = self._criteria_copy(
            "no_pf.json",
            lambda d: d["preflight_contract"].update(
                {"file": os.path.join(self.tmp, "missing.json")}))
        calls = []

        def forbidden(*args, **kwargs):
            calls.append(args)
            raise AssertionError("preflight 缺失时不得调用生成端点")

        orig = c074._post_json
        c074._post_json = forbidden
        try:
            res = c074.run(criteria_path=fp,
                           out_dir=os.path.join(self.tmp, "out"))
        finally:
            c074._post_json = orig
        self.assertEqual(res["status"], "NOT_RUN")
        self.assertIn("preflight_fail_closed", res["reason"])
        self.assertEqual(calls, [])
        with io.open(res["artifacts"]["rows"], encoding="utf-8") as f:
            self.assertEqual(f.read(), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
