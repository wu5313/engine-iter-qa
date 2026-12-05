# -*- coding: utf-8 -*-
"""C094-ITER 专项回归：短场景锚点隔离实验。

证明：判据锁定、C093 前置 fail-closed、锚点不可复述契约、源/holdout 隔离、
prompt 只用锚点不含原文、preflight、8 探针门禁、no-think 请求契约、
冻结门槛裁决、预写决策树定调、门禁缺失 fail-closed。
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

import c094_anchor_prompt as c094
import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class C094Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c094_")
        self.criteria = c094.load_criteria(c094.DEFAULT_CRITERIA)
        self.assets = c094.verify_assets(self.criteria)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp, c094.load_criteria(fp)

    def test_01_criteria_locked_single_variable_contract(self):
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(self.criteria["change_id"], "C094-ITER")
        self.assertEqual(self.criteria["scope"]["single_variable"],
                         "prompt_brief_full_excerpt_replaced_by_scene_anchor")
        self.assertEqual(self.criteria["scope"]["change_to_generation"],
                         "prompt_input_only")
        self.assertFalse(self.criteria["scope"]["runtime_change"])
        self.assertFalse(self.criteria["scope"]["gate_change"])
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
        self.assertTrue(self.criteria["decision_tree"]["prewritten_before_running"])
        self.assertTrue(c094.verify_prerequisite(self.criteria))

    def test_02_anchors_not_copyable_and_no_proper_nouns(self):
        anchors = self.assets["anchors"]["anchors"]
        self.assertEqual(len(anchors), 8)
        excerpts = {int(e["chapter_ordinal"]): e["text"]
                    for e in self.assets["manifest"]["excerpts"]}
        limit = int(self.criteria["inputs"]["anchor_contract"][
            "max_common_run_with_source_max"])
        forbidden = self.criteria["inputs"]["anchor_contract"][
            "forbidden_proper_noun_fragments"]
        for a in anchors:
            text = a["anchor_text"]
            self.assertEqual(c094._sha256_text(text), a["anchor_sha256"])
            run = c094.max_common_run(text, excerpts[a["chapter_ordinal"]])
            self.assertLessEqual(run, limit)
            for frag in forbidden:
                self.assertNotIn(frag, text)

    def test_03_bad_anchor_run_fails_closed(self):
        anchors_orig = self.assets["anchors"]
        corrupt = json.loads(json.dumps(anchors_orig))
        corrupt["anchors"][0]["anchor_text"] = self.assets["manifest"][
            "excerpts"][0]["text"]
        corrupt["anchors"][0]["max_common_run_with_source"] = 95
        corrupt["anchors"][0]["anchor_sha256"] = c094._sha256_text(
            corrupt["anchors"][0]["anchor_text"])
        af = os.path.join(self.tmp, "bad_anchors.json")
        _write_json(af, corrupt)
        _, bad = self._criteria_copy(
            "bad_anchor_criteria.json",
            lambda d: d["inputs"].update({
                "anchors_path": af, "anchors_sha256": c094._sha256_file(af)}))
        with self.assertRaises(c094.C094Error) as e:
            c094.verify_assets(bad)
        self.assertIn("连续重合", str(e.exception))

    def test_04_prerequisite_c093_fail_closed(self):
        _, bad = self._criteria_copy(
            "bad_c093.json",
            lambda d: d["prerequisite"].update({"c093_report_sha256": "0" * 64}))
        with self.assertRaises(c094.C094Error) as e:
            c094.verify_prerequisite(bad)
        self.assertIn("C093 前置报告 SHA256 漂移", str(e.exception))

    def test_05_source_hash_and_holdout_fail_closed(self):
        src = c094.verify_source(self.criteria)
        self.assertEqual(len(src["chapters"]), 603)
        self.assertEqual(len(src["holdout"]), 121)
        self.assertTrue(all(c["ordinal"] % 5 == 3 for c in src["holdout"]))
        _, bad_src = self._criteria_copy(
            "bad_source.json",
            lambda d: d["source"].update({"sha256": "0" * 64}))
        with self.assertRaises(c094.C094Error) as e1:
            c094.verify_source(bad_src)
        self.assertIn("SHA256", str(e1.exception))

    def test_06_build_specs_use_anchors_not_source_text(self):
        specs = c094.build_specs(self.criteria, self.assets)
        self.assertEqual(len(specs), 32)
        self.assertEqual(len({s["bucket"] for s in specs}), 4)
        self.assertEqual(len({s["excerpt_index"] for s in specs}), 8)
        self.assertTrue(all("场景要素" in s["prompt"] for s in specs))
        self.assertTrue(all("真实上下文" not in s["prompt"] for s in specs))
        excerpt_texts = {e["text"] for e in self.assets["manifest"]["excerpts"]}
        self.assertTrue(all(not any(t in s["prompt"] for t in excerpt_texts)
                            for s in specs))
        self.assertTrue(all(48 <= s["max_tokens"] <= 160 for s in specs))
        self.assertTrue(all(s["chapter_ordinal"] % 5 == 3 for s in specs))
        self.assertTrue(all(s["anchor_sha256"] for s in specs))

    def test_07_call_carries_nothink_and_bias(self):
        calls = []

        def fake(url, payload, timeout):
            calls.append((url, payload))
            return {"choices": [{"message": {"content": "雨停了。他离开。"}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5}}

        orig = c094._post_json
        c094._post_json = fake
        try:
            res = c094.call_completion(
                self.criteria, "测试提示", 64, 9500, {"130073": 4})
        finally:
            c094._post_json = orig
        self.assertEqual(res["text"], "雨停了。他离开。")
        payload = calls[0][1]
        self.assertEqual(payload["chat_template_kwargs"],
                         {"enable_thinking": False})
        self.assertEqual(payload["logit_bias"], {"130073": 4})
        self.assertEqual(payload["seed"], 9500)

    def test_08_gate_decision_and_decision_tree(self):
        def row(i, p, text="雨停了。他离开。"):
            return {"probe_index": i, "pass_index": p, "text": text,
                    "text_sha256": "x", "normalized_text": text,
                    "content_nonempty": bool(text), "reasoning_nonempty": False,
                    "think_tag_nonempty": False, "error": ""}
        rows = []
        for i in range(1, 9):
            rows.extend([row(i, 1), row(i, 2)])
        status, metrics, _ = c094.evaluate_gate(rows, self.criteria)
        self.assertEqual(status, "PASS")
        self.assertEqual(metrics["identical_rate"], 1.0)
        rows[-1]["normalized_text"] = "不同的正文。"
        status2, metrics2, _ = c094.evaluate_gate(rows, self.criteria)
        self.assertEqual(status2, "GATE_FAIL")

        def ab_row(pair, arm, measured, overlap=0):
            return {"pair_index": pair, "arm": arm, "bucket": "at_p50",
                    "target_chars": 32, "excerpt_index": 1,
                    "chapter_ordinal": 3, "prompt_sha256": "x", "seed": 9500 + pair,
                    "bias": {}, "token_ids": "x", "text": "句一。句二。",
                    "text_sha256": "x", "reasoning": "", "reasoning_sha256": "",
                    "reasoning_nonempty": False, "measured_chars": measured,
                    "sentence_count": 2, "sentence_count_ok": True,
                    "in_band": tlg._in_band(measured, 32, 0.2),
                    "excerpt_overlap_chars": overlap, "eval_count": 20,
                    "prompt_eval_count": 30, "elapsed_sec": 1.0,
                    "critical": [], "error": "", "response_sha256": "x",
                    "normalized_text": "句一。句二。"}
        good = []
        for i in range(30):
            good.extend([ab_row(i, "A", 10), ab_row(i, "B", 32)])
        m_good = tlg.evaluate(good, self.criteria)
        self.assertEqual(c094._decide(self.criteria, good, m_good)[0],
                         "PASS_CANDIDATE")
        bad = []
        for i in range(30):
            bad.extend([ab_row(i, "A", 10), ab_row(i, "B", 32, overlap=20)])
        m_bad = tlg.evaluate(bad, self.criteria)
        self.assertEqual(c094._decide(self.criteria, bad, m_bad)[0],
                         "INEFFECTIVE")
        # 决策树：INEFFECTIVE 触发定调，PASS_CANDIDATE 仅采纳评估
        tree = self.criteria["decision_tree"]
        self.assertIn("定调", tree["INEFFECTIVE"])
        self.assertIn("采纳评估", tree["PASS_CANDIDATE"])
        self.assertTrue(tree["no_post_hoc_relaxation"])

    def test_09_missing_gate_does_not_generate(self):
        fp, crit = self._criteria_copy(
            "no_gate.json",
            lambda d: d["runtime_gate_contract"].update(
                {"file": os.path.join(self.tmp, "missing_gate.json")}))
        orig_pre = c094.verify_preflight
        orig_post = c094._post_json
        calls = []

        def fake_pre(criteria):
            return {"resolved": {"sha256": "x", "eos_candidates": [],
                                 "punctuation": []}}, "pf"

        def forbidden(*args, **kwargs):
            calls.append(args)
            raise AssertionError("门禁缺失时不得调用生成端点")

        c094.verify_preflight = fake_pre
        c094._post_json = forbidden
        try:
            res = c094.run(criteria_path=fp,
                           out_dir=os.path.join(self.tmp, "out"))
        finally:
            c094.verify_preflight = orig_pre
            c094._post_json = orig_post
        self.assertEqual(res["status"], "NOT_RUN")
        self.assertIn("门禁", res["reason"])
        self.assertEqual(calls, [])
        with io.open(res["artifacts"]["rows"], encoding="utf-8") as f:
            self.assertEqual(f.read(), "")
        with io.open(res["artifacts"]["report"], encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual(report["criteria_id"], crit["criteria_id"])
        self.assertFalse(report["anchor_integrity_ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
