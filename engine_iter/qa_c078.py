# -*- coding: utf-8 -*-
"""C078-ITER 专项回归：提示单变量 A/B（去负约束示例）。

运行：python qa_c078.py
证明：判据锁定与 runtime/bias 不变、C077 前置哈希强制、brief 转换单变量、
no-think 空 bias 调用体、冻结门槛判定、preflight 缺失时 fail-closed。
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
import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class C078Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c078_")
        self.criteria = c078.load_criteria(c078.DEFAULT_CRITERIA)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = ""
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp, c078.load_criteria(fp)

    def test_01_criteria_locked_single_variable(self):
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        self.assertEqual(self.criteria["scope"]["single_variable"],
                         "brief_negative_constraint_only")
        self.assertEqual(self.criteria["scope"]["runtime_change"], False)
        self.assertEqual(self.criteria["scope"]["bias_change"], False)
        self.assertEqual(self.criteria["runtime"]["logit_bias"], {})
        self.assertEqual(self.criteria["runtime"]["chat_template_kwargs"],
                         {"enable_thinking": False})
        c077_args = c077.load_criteria(
            c077.DEFAULT_CRITERIA)["runtime_configs"]["new"]["server_args_locked"]
        self.assertEqual(self.criteria["runtime"]["server_args_locked"],
                         c077_args)

    def test_02_prerequisite_hash_fail_closed(self):
        self.assertEqual(c078.verify_prerequisite(self.criteria)["decision"],
                         "PASS_CANDIDATE")
        _, bad = self._criteria_copy(
            "bad_prereq.json",
            lambda d: d["prerequisite"].update({"report_sha256": "0" * 64}))
        with self.assertRaises(c078.GuideError) as e:
            c078.verify_prerequisite(bad)
        self.assertIn("SHA256 漂移", str(e.exception))

    def test_03_transform_removes_only_negative_phrase(self):
        brief = (
            "- **情绪曲线**：疑→紧→悬念\n"
            "- **反AI味约束**：禁用=嘴角勾起/眸光一闪/心中一颤；"
            "必含=动作、反应、证据；信息锚点=旧信、邮戳、钟楼\n"
            "- **出场人物**：沈知遥、秦岚")
        out = c078.transform_brief(self.criteria, brief)
        self.assertNotIn("禁用=", out)
        self.assertIn("必含=动作、反应、证据", out)
        self.assertIn("信息锚点=旧信、邮戳、钟楼", out)
        self.assertIn("- **情绪曲线**：疑→紧→悬念", out)
        self.assertIn("- **出场人物**：沈知遥、秦岚", out)
        with self.assertRaises(c078.GuideError):
            c078.transform_brief(self.criteria, "- **情绪曲线**：疑→紧→悬念")

    def test_04_build_prompts_single_variable(self):
        profile = tlg.load_profile(self.criteria["inputs"]["profile_path"])
        cards = tlg.load_cards(self.criteria["inputs"]["cards_dir"],
                               self.criteria["inputs"]["card_min_files"])
        pairs = c078.build_prompts(self.criteria, profile, cards)
        self.assertEqual(len(pairs), 32)
        pair = pairs[0]
        self.assertNotEqual(pair["a_prompt"], pair["b_prompt"])
        self.assertIn("禁用=", pair["a_prompt"])
        self.assertNotIn("禁用=", pair["b_prompt"])
        self.assertIn("必含=动作、反应、证据", pair["b_prompt"])
        self.assertNotEqual(pair["a_brief_sha256"],
                            pair["b_brief_sha256"])

    def test_05_call_carries_nothink_and_empty_bias(self):
        calls = []

        def fake(url, payload, timeout):
            calls.append((url, payload))
            return {"choices": [{"message": {"content": "雨停了。"}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 3}}

        orig = c078._post_json
        c078._post_json = fake
        try:
            res = c078.call_completion(self.criteria, "测试提示", 32, 7000)
        finally:
            c078._post_json = orig
        self.assertEqual(res["text"], "雨停了。")
        self.assertEqual(len(calls), 1)
        payload = calls[0][1]
        self.assertEqual(payload["chat_template_kwargs"],
                         {"enable_thinking": False})
        self.assertEqual(payload["logit_bias"], {})
        self.assertEqual(payload["messages"][0]["role"], "user")
        self.assertNotIn("enable_thinking", payload)

    @staticmethod
    def _row(pair, arm, target, measured):
        return {"pair_index": pair, "arm": arm, "bucket": "at_p50",
                "target_chars": target, "prompt_sha256": "x",
                "brief_sha256": "x", "seed": 7000 + pair, "bias": {},
                "text": "文本。", "text_sha256": "x", "reasoning": "",
                "reasoning_sha256": "", "measured_chars": measured,
                "in_band": abs(measured - target) <= target * 0.35,
                "eval_count": 20, "prompt_eval_count": 30,
                "elapsed_sec": 1.0, "critical": [], "error": "",
                "response_sha256": "x"}

    def test_06_decision_uses_locked_pass_conditions(self):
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

    def test_07_missing_preflight_does_not_generate(self):
        fp, _ = self._criteria_copy(
            "no_pf.json",
            lambda d: d["preflight_contract"].update(
                {"file": os.path.join(self.tmp, "missing.json")}))
        calls = []

        def forbidden(*args, **kwargs):
            calls.append(args)
            raise AssertionError("preflight 缺失时不得调用生成端点")

        orig = c078._post_json
        c078._post_json = forbidden
        try:
            res = c078.run(criteria_path=fp,
                           out_dir=os.path.join(self.tmp, "out"))
        finally:
            c078._post_json = orig
        self.assertEqual(res["status"], "NOT_RUN")
        self.assertIn("preflight_fail_closed", res["reason"])
        self.assertEqual(calls, [])
        with io.open(res["artifacts"]["rows"], encoding="utf-8") as f:
            self.assertEqual(f.read(), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
