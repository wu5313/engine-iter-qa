# -*- coding: utf-8 -*-
"""C073-ITER 专项回归：no-think / 显式 chat template 诊断。

运行：python qa_c073.py
证明：判据锁定、阶段合同含官方 chat_template_kwargs、调用体携带 no-think
参数、判定口径生效、preflight 缺失时 fail-closed 且不调用生成端点。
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

import c073_nothink_diagnosis as c073
import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class C073Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c073_")
        self.criteria = c073.load_criteria(c073.DEFAULT_CRITERIA)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = ""
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp, c073.load_criteria(fp)

    def test_01_criteria_locked(self):
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        self.assertEqual(self.criteria["diagnosis"]["decision_baseline_stage"],
                         "chat_default")
        self.assertEqual(self.criteria["diagnosis"]["promising_stage"],
                         "chat_no_think")

    def test_02_stage_contract(self):
        stages = {s["name"]: s for s in self.criteria["stages"]}
        self.assertEqual(list(stages)[:3],
                         ["apply_template", "raw_completion",
                          "rendered_completion"])
        self.assertFalse(stages["apply_template"]["generation"])
        self.assertEqual(
            stages["chat_no_think"]["chat_extra"]["chat_template_kwargs"][
                "enable_thinking"], False)
        self.assertEqual(
            stages["chat_reasoning_none"]["chat_extra"]["reasoning_effort"],
            "none")
        self.assertEqual(stages["chat_no_think_bias"]["bias"], "schedule_B")

    def test_03_probes_deterministic(self):
        a = c073.build_probes(self.criteria)
        b = c073.build_probes(self.criteria)
        self.assertEqual(len(a), 8)
        self.assertEqual([tlg._sha256_text(x["prompt"]) for x in a],
                         [tlg._sha256_text(x["prompt"]) for x in b])

    def test_04_chat_call_carries_no_think_kwargs(self):
        stages = {s["name"]: s for s in self.criteria["stages"]}
        calls = []

        def fake(url, payload, timeout):
            calls.append((url, payload))
            return {"choices": [{"message": {"content": "雨停了。"}}],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 3}}

        orig = c073._post_json
        c073._post_json = fake
        try:
            res = c073.call_generation(
                self.criteria, stages["chat_no_think"],
                {"bucket": "at_p50", "prompt": "测试提示"}, "", {}, 0)
        finally:
            c073._post_json = orig
        self.assertEqual(res["text"], "雨停了。")
        self.assertEqual(len(calls), 1)
        payload = calls[0][1]
        self.assertEqual(payload["chat_template_kwargs"]["enable_thinking"],
                         False)
        self.assertIn("messages", payload)
        self.assertEqual(payload["messages"][0]["role"], "user")

    def test_05_decision_logic(self):
        base = {
            "prompt_rendered_changed_rate": 1.0,
            "empty_rate_chat_default": 1.0,
            "empty_rate_chat_no_think": 0.0,
            "error_rate": 0.0,
        }
        self.assertEqual(c073.decide(base, self.criteria)[0],
                         "NO_THINK_PROMISING")
        weak = dict(base)
        weak["empty_rate_chat_no_think"] = 1.0
        self.assertEqual(c073.decide(weak, self.criteria)[0],
                         "NO_THINK_INEFFECTIVE")
        err = dict(base)
        err["error_rate"] = 0.01
        self.assertEqual(c073.decide(err, self.criteria)[0], "ERROR")

    def test_06_missing_preflight_does_not_generate(self):
        pf = os.path.join(self.tmp, "missing_preflight.json")
        fp, _ = self._criteria_copy(
            "no_pf.json",
            lambda d: d["preflight_contract"].update({"file": pf}))
        calls = []

        def forbidden(*args, **kwargs):
            calls.append(args)
            raise AssertionError("preflight 缺失时不得调用生成端点")

        orig = c073._post_json
        c073._post_json = forbidden
        try:
            res = c073.run(criteria_path=fp,
                           out_dir=os.path.join(self.tmp, "out"))
        finally:
            c073._post_json = orig
        self.assertEqual(res["status"], "NOT_RUN")
        self.assertIn("preflight_fail_closed", res["reason"])
        self.assertEqual(calls, [])
        with io.open(res["artifacts"]["rows"], encoding="utf-8") as f:
            self.assertEqual(f.read(), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
