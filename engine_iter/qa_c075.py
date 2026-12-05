# -*- coding: utf-8 -*-
"""C075-ITER 专项回归：no-think 无 bias 自然长度基线。

运行：python qa_c075.py
证明：判据锁定、C074 前置哈希强制、no-think 且无 bias 调用、冻结门槛判定、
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

import c075_nothink_nobias_baseline as c075
import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class C075Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c075_")
        self.criteria = c075.load_criteria(c075.DEFAULT_CRITERIA)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = ""
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp, c075.load_criteria(fp)

    def test_01_criteria_locked_nobias(self):
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        self.assertEqual(self.criteria["runtime"]["chat_template_kwargs"],
                         {"enable_thinking": False})
        self.assertEqual(self.criteria["runtime"]["logit_bias"], {})
        self.assertEqual(self.criteria["scope"]["measurement_only"], True)
        self.assertEqual(self.criteria["scope"]["main_chain_integration"], False)

    def test_02_prerequisite_hash_fail_closed(self):
        self.assertEqual(c075.verify_prerequisite(self.criteria)["decision"],
                         "INEFFECTIVE")
        _, bad = self._criteria_copy(
            "bad_prereq.json",
            lambda d: d["prerequisite"].update({"report_sha256": "0" * 64}))
        with self.assertRaises(c075.GuideError) as e:
            c075.verify_prerequisite(bad)
        self.assertIn("SHA256 漂移", str(e.exception))

    def test_03_call_carries_nothink_and_empty_bias(self):
        calls = []

        def fake(url, payload, timeout):
            calls.append((url, payload))
            return {"choices": [{"message": {"content": "雨停了。"}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 3}}

        orig = c075._post_json
        c075._post_json = fake
        try:
            res = c075.call_completion(self.criteria, "测试提示", 32, 5000)
        finally:
            c075._post_json = orig
        self.assertEqual(res["text"], "雨停了。")
        payload = calls[0][1]
        self.assertEqual(payload["chat_template_kwargs"],
                         {"enable_thinking": False})
        self.assertEqual(payload["logit_bias"], {})
        self.assertNotIn("enable_thinking", payload)

    @staticmethod
    def _row(i, measured=26, reasoning="", error=""):
        return {"sample_index": i, "bucket": "at_p50", "target_chars": 26,
                "prompt_sha256": "x", "seed": 5000 + i, "text": "正文。",
                "text_sha256": "x", "reasoning": reasoning,
                "reasoning_sha256": tlg._sha256_text(reasoning),
                "measured_chars": measured, "in_band": abs(measured - 26) <= 9,
                "eval_count": 20, "prompt_eval_count": 30,
                "elapsed_sec": 1.0, "critical": [], "error": error,
                "response_sha256": "x"}

    def test_04_decision_and_bucket_direction(self):
        rows = [self._row(i, 26) for i in range(32)]
        m = c075.evaluate(rows, self.criteria)
        self.assertEqual(c075.decide(m, self.criteria)[0], "MEASURED")
        self.assertEqual(m["by_bucket"]["at_p50"]["bias_direction"], "in_band")
        long_rows = [self._row(i, 40) for i in range(32)]
        m2 = c075.evaluate(long_rows, self.criteria)
        self.assertEqual(m2["by_bucket"]["at_p50"]["bias_direction"], "too_long")
        reason_rows = [self._row(i, 26, reasoning="思考") for i in range(32)]
        m3 = c075.evaluate(reason_rows, self.criteria)
        self.assertEqual(c075.decide(m3, self.criteria)[0], "INSUFFICIENT")
        err_rows = [self._row(i, 26, error="offline") for i in range(32)]
        m4 = c075.evaluate(err_rows, self.criteria)
        self.assertEqual(c075.decide(m4, self.criteria)[0], "ERROR")

    def test_05_missing_preflight_does_not_generate(self):
        fp, _ = self._criteria_copy(
            "no_pf.json",
            lambda d: d["preflight_contract"].update(
                {"file": os.path.join(self.tmp, "missing.json")}))
        calls = []

        def forbidden(*args, **kwargs):
            calls.append(args)
            raise AssertionError("preflight 缺失时不得调用生成端点")

        orig = c075._post_json
        c075._post_json = forbidden
        try:
            res = c075.run(criteria_path=fp,
                           out_dir=os.path.join(self.tmp, "out"))
        finally:
            c075._post_json = orig
        self.assertEqual(res["status"], "NOT_RUN")
        self.assertIn("preflight_fail_closed", res["reason"])
        self.assertEqual(calls, [])
        with io.open(res["artifacts"]["rows"], encoding="utf-8") as f:
            self.assertEqual(f.read(), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
