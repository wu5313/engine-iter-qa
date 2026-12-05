# -*- coding: utf-8 -*-
"""C077-ITER 专项回归：llama.cpp 推理确定性 A/A 门禁。

运行：python qa_c077.py
证明：判据锁定与 server_args 单变量、C076 前置哈希强制、preflight 缺失不生成、
no-think 空 bias 调用体、A/A 逐字一致率门槛判定、四份行文件缺失时 fail-closed。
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

import c076_minicpm5_bias_ab as c076
import c077_determinism_gate as c077
import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class C077Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c077_")
        self.criteria = c077.load_criteria(c077.DEFAULT_CRITERIA)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = ""
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp, c077.load_criteria(fp)

    def test_01_criteria_locked_server_args_single_variable(self):
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        old_args = self.criteria["runtime_configs"]["old"]["server_args_locked"]
        new_args = self.criteria["runtime_configs"]["new"]["server_args_locked"]
        c076_args = c076.load_criteria(
            c076.DEFAULT_CRITERIA)["runtime"]["server_args_locked"]
        self.assertEqual(old_args, c076_args)
        self.assertEqual(new_args, old_args + [
            "--no-cache-prompt", "--parallel", "1", "--seed", "5000"])
        self.assertEqual(self.criteria["runtime"]["server_args_locked"],
                         new_args)
        self.assertEqual(self.criteria["runtime"]["logit_bias"], {})
        self.assertEqual(self.criteria["runtime"]["chat_template_kwargs"],
                         {"enable_thinking": False})
        self.assertEqual(self.criteria["scope"]["bias_change"], False)
        self.assertEqual(self.criteria["scope"]["prompt_change"], False)

    def test_02_prerequisite_hash_fail_closed(self):
        self.assertEqual(c077.verify_prerequisite(self.criteria)["decision"],
                         "ERROR")
        _, bad = self._criteria_copy(
            "bad_prereq.json",
            lambda d: d["prerequisite"].update({"report_sha256": "0" * 64}))
        with self.assertRaises(c077.GuideError) as e:
            c077.verify_prerequisite(bad)
        self.assertIn("SHA256 漂移", str(e.exception))

    def test_03_missing_preflight_does_not_generate(self):
        fp, _ = self._criteria_copy(
            "no_pf.json",
            lambda d: d["preflight_contract"].update(
                {"file": os.path.join(self.tmp, "missing.json")}))
        calls = []

        def forbidden(*args, **kwargs):
            calls.append(args)
            raise AssertionError("preflight 缺失时不得调用生成端点")

        orig = c077._post_json
        c077._post_json = forbidden
        try:
            res = c077.run_pass(c077.load_criteria(fp), "old", 1,
                                out_dir=os.path.join(self.tmp, "out"))
        finally:
            c077._post_json = orig
        self.assertEqual(res["status"], "NOT_RUN")
        self.assertIn("preflight_fail_closed", res["reason"])
        self.assertEqual(calls, [])

    def test_04_call_carries_nothink_and_empty_bias(self):
        calls = []

        def fake(url, payload, timeout):
            calls.append((url, payload))
            return {"choices": [{"message": {"content": "雨停了。"}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 3}}

        orig = c077._post_json
        c077._post_json = fake
        try:
            res = c077.call_completion(self.criteria, "测试提示", 32, 5000)
        finally:
            c077._post_json = orig
        self.assertEqual(res["text"], "雨停了。")
        self.assertEqual(len(calls), 1)
        payload = calls[0][1]
        self.assertEqual(payload["chat_template_kwargs"],
                         {"enable_thinking": False})
        self.assertEqual(payload["logit_bias"], {})
        self.assertEqual(payload["messages"][0]["role"], "user")
        self.assertNotIn("enable_thinking", payload)

    @staticmethod
    def _rows(config, pass_index, identical_count):
        rows = []
        for i in range(32):
            text = "雨停了。" if i < identical_count else "雨停了%d。" % i
            rows.append({
                "sample_index": i, "bucket": "at_p50", "target_chars": 26,
                "prompt_sha256": "x", "seed": 5000 + i,
                "pass_index": pass_index, "config": config,
                "server_args_sha256": "x", "text": text,
                "text_sha256": tlg._sha256_text(text), "reasoning": "",
                "reasoning_sha256": "", "measured_chars": len(text),
                "eval_count": 20, "prompt_eval_count": 30,
                "elapsed_sec": 1.0, "critical": [], "error": "",
                "response_sha256": "x",
            })
        return rows

    def test_05_identical_rate_gate(self):
        by_config = {
            "old": (self._rows("old", 1, 32),
                    self._rows("old", 2, 19)),
            "new": (self._rows("new", 1, 32),
                    self._rows("new", 2, 32)),
        }
        metrics = c077.evaluate(self.criteria, by_config)
        self.assertEqual(metrics["old"]["identical_rate"], 0.5938)
        self.assertEqual(metrics["new"]["identical_rate"], 1.0)
        self.assertEqual(metrics["identical_rate_delta"], 0.4062)
        self.assertEqual(c077.decide(metrics, self.criteria)[0],
                         "PASS_CANDIDATE")
        weak = {
            "old": (self._rows("old", 1, 32),
                    self._rows("old", 2, 30)),
            "new": (self._rows("new", 1, 32),
                    self._rows("new", 2, 30)),
        }
        m2 = c077.evaluate(self.criteria, weak)
        self.assertEqual(m2["new"]["identical_rate"], 0.9375)
        self.assertEqual(c077.decide(m2, self.criteria)[0], "INEFFECTIVE")
        err_rows = self._rows("new", 2, 32)
        err_rows[0]["error"] = "offline"
        m3 = c077.evaluate(self.criteria, {
            "old": (self._rows("old", 1, 32), self._rows("old", 2, 32)),
            "new": (self._rows("new", 1, 32), err_rows)})
        self.assertEqual(c077.decide(m3, self.criteria)[0], "ERROR")

    def test_06_compare_requires_all_four_artifacts(self):
        pf_fp = os.path.join(self.tmp, "preflight.json")
        fp, criteria = self._criteria_copy(
            "with_pf.json",
            lambda d: d["preflight_contract"].update({"file": pf_fp}))
        base = {
            "eos_candidates": [{"text": "<|im_end|>", "id": 130073}],
            "punctuation": [{"text": "。", "id": 396}],
        }
        resolved = dict(base)
        resolved["sha256"] = tlg._sha256_obj(base)
        pf = {
            "schema_version": criteria["schema_version"],
            "criteria_id": criteria["criteria_id"],
            "criteria_hash": criteria["criteria_hash"],
            "status": "PASS", "reason": "test",
            "server_binary_sha256": criteria["runtime"]["server_sha256"],
            "model_sha256": criteria["runtime"]["model_sha256"],
            "model_size": criteria["runtime"]["model_expected_size"],
            "token_ids_sha256": resolved["sha256"], "resolved": resolved,
            "checked_at": "2026-12-04T19:16:00+08:00",
        }
        _write_json(pf_fp, pf)
        calls = []

        def forbidden(*args, **kwargs):
            calls.append(args)
            raise AssertionError("compare 不得调用生成端点")

        orig = c077._post_json
        c077._post_json = forbidden
        try:
            res = c077.compare(criteria,
                               out_dir=os.path.join(self.tmp, "out"))
        finally:
            c077._post_json = orig
        self.assertEqual(res["status"], "NOT_RUN")
        self.assertIn("缺 A/A 行文件", res["reason"])
        self.assertEqual(calls, [])
        with io.open(res["artifacts"]["report"], encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual(report["decision"], "NOT_RUN")


if __name__ == "__main__":
    unittest.main(verbosity=2)
