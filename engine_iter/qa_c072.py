# -*- coding: utf-8 -*-
"""C072-ITER 专项回归：输出格式早停诊断（零依赖 unittest）。

运行：python qa_c072.py
证明：判据锁定、探针可复现、阶段合同来自冻结表、判定口径生效、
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

import c072_output_format_diagnosis as c072
import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class C072Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c072_")
        self.criteria = c072.load_criteria(c072.DEFAULT_CRITERIA)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = ""
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp, c072.load_criteria(fp)

    def test_01_criteria_locked(self):
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        self.assertEqual(self.criteria["scope"]["diagnostic_only"], True)
        self.assertEqual(self.criteria["scope"]["main_chain_integration"], False)

    def test_02_probes_are_deterministic(self):
        a = c072.build_probes(self.criteria)
        b = c072.build_probes(self.criteria)
        self.assertEqual(len(a), len(self.criteria["inputs"]["probe_indices"]))
        self.assertEqual(len(a), 8)
        self.assertEqual([tlg._sha256_text(x["prompt"]) for x in a],
                         [tlg._sha256_text(x["prompt"]) for x in b])
        self.assertEqual([x["bucket"] for x in a],
                         ["lt_p25", "lt_p25", "at_p25", "at_p25",
                          "at_p50", "at_p50", "at_p75", "at_p75"])

    def test_03_stages_from_locked_table(self):
        names = [s["name"] for s in self.criteria["stages"]]
        self.assertEqual(names, ["first_token", "raw_stop", "chat_stop",
                                 "chat_bias"])
        formats = {s["name"]: s["format"] for s in self.criteria["stages"]}
        self.assertEqual(formats["first_token"], "raw")
        self.assertEqual(formats["raw_stop"], "raw")
        self.assertEqual(formats["chat_stop"], "chat_user")
        self.assertEqual(formats["chat_bias"], "chat_user")

    def test_04_bias_modes(self):
        token_ids = {"eos_candidates": [{"text": "<|im_end|>", "id": 130073}],
                     "punctuation": [{"text": "。", "id": 396}]}
        raw = {"name": "raw_stop", "bias": "none"}
        chat = {"name": "chat_bias", "bias": "schedule_B"}
        self.assertEqual(c072.make_bias(raw, "at_p25", token_ids,
                                        self.criteria), {})
        b = c072.make_bias(chat, "at_p25", token_ids, self.criteria)
        self.assertEqual(b["130073"], -100)
        self.assertEqual(b["396"], -5)

    def test_05_decision_logic(self):
        th = self.criteria["diagnosis"]["thresholds"]
        base = {
            "empty_rate_raw_stop": 0.75,
            "stop_first_token_ratio": 1.0,
            "empty_rate_chat_stop": 0.0,
            "empty_rate_chat_bias": 0.0,
            "metadata_prefix_rate_raw_stop": 0.5,
            "metadata_prefix_rate_chat_stop": 0.125,
        }
        self.assertEqual(c072.decide(base, self.criteria)[0],
                         "CHAT_TEMPLATE_PROMISING")
        limited = dict(base)
        limited["empty_rate_chat_stop"] = 0.75
        self.assertEqual(c072.decide(limited, self.criteria)[0],
                         "FORMAT_MISMATCH_CONFIRMED")
        weak = dict(base)
        weak["stop_first_token_ratio"] = 0.0
        self.assertEqual(c072.decide(weak, self.criteria)[0], "INCONCLUSIVE")
        self.assertGreater(float(th["raw_stop_empty_rate_min"]), 0.0)

    def test_06_missing_preflight_does_not_generate(self):
        pf = os.path.join(self.tmp, "missing_preflight.json")
        fp, _ = self._criteria_copy(
            "no_pf.json",
            lambda d: d["preflight_contract"].update({"file": pf}))
        calls = []

        def forbidden(*args, **kwargs):
            calls.append(args)
            raise AssertionError("preflight 缺失时不得调用生成端点")

        orig = c072._post_json
        c072._post_json = forbidden
        try:
            res = c072.run(criteria_path=fp,
                           out_dir=os.path.join(self.tmp, "out"))
        finally:
            c072._post_json = orig
        self.assertEqual(res["status"], "NOT_RUN")
        self.assertIn("preflight_fail_closed", res["reason"])
        self.assertEqual(calls, [])
        with io.open(res["artifacts"]["rows"], encoding="utf-8") as f:
            self.assertEqual(f.read(), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
