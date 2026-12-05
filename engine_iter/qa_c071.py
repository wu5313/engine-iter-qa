# -*- coding: utf-8 -*-
"""C071-ITER 专项回归：llama.cpp + MiniCPM5-1B 隔离实验适配器。

运行：python qa_c071.py
证明：判据运行前锁定、llama.cpp tokenizer 请求字段生效、preflight 缺失败即
fail-closed、无 preflight 不进入生成、preflight 通过后才能进入 A/B。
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

import token_length_guide as tlg

C071_CRITERIA = os.path.join(HERE, "c071_token_length_guide_criteria.json")


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class C071Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c071_")
        self.criteria = tlg.load_criteria(C071_CRITERIA)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = ""
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp, tlg.load_criteria(fp)

    @staticmethod
    def _fake_post_factory(token_ids):
        reverse = {v: k for k, v in token_ids.items()}
        calls = []

        def fake(url, payload, timeout):
            calls.append((url, payload))
            if "/tokenize" in url:
                text = payload.get("content")
                if text not in token_ids:
                    raise tlg.GuideError("unexpected tokenize candidate: %r" % text)
                return {"tokens": [token_ids[text]]}
            if "/detokenize" in url:
                tid = payload.get("tokens", [None])[0]
                if tid not in reverse:
                    raise tlg.GuideError("unexpected detokenize id: %r" % tid)
                return {"content": reverse[tid]}
            raise AssertionError("unexpected endpoint: %s" % url)

        return fake, calls

    def test_01_criteria_locked_for_llamacpp(self):
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        self.assertEqual(self.criteria["runtime"]["model"], "MiniCPM5-1B")
        self.assertIn("/v1/completions", self.criteria["runtime"]["endpoint"])
        self.assertIn("/tokenize", self.criteria["runtime"]["tokenize_endpoint"])
        self.assertIn("/detokenize", self.criteria["runtime"]["detokenize_endpoint"])
        self.assertIn("preflight_contract", self.criteria)

    def test_02_tokenizer_extra_request_fields_are_used(self):
        token_ids = {
            "<|end_of_text|>": 200001, "<|endoftext|>": 200002,
            "<|im_end|>": 200003, "</s>": 200004, "<|EOT|>": 200005,
            "。": 100, "！": 101, "？": 102, "；": 103, "…": 104, "\n": 105,
        }
        fake, calls = self._fake_post_factory(token_ids)
        orig = tlg._post_json
        tlg._post_json = fake
        try:
            resolved = tlg.resolve_token_ids(
                self.criteria, self.criteria["runtime"]["model"], 5)
        finally:
            tlg._post_json = orig
        self.assertEqual(resolved["eos_candidates"][0]["id"], 200001)
        self.assertGreaterEqual(len(resolved["punctuation"]), 2)
        tokenize_calls = [c for c in calls if "/tokenize" in c[0]]
        detok_calls = [c for c in calls if "/detokenize" in c[0]]
        self.assertTrue(tokenize_calls)
        self.assertTrue(detok_calls)
        for _, payload in tokenize_calls:
            self.assertIs(payload.get("parse_special"), True)
            self.assertIs(payload.get("add_special"), False)
            self.assertIs(payload.get("with_pieces"), False)
            self.assertIn("content", payload)

    def test_03_preflight_fail_closed_when_model_missing(self):
        pf_path = os.path.join(self.tmp, "preflight_missing.json")

        def mutate(d):
            d["runtime"]["model_path"] = os.path.join(self.tmp, "no-such.gguf")
            d["preflight_contract"]["file"] = pf_path

        fp, _ = self._criteria_copy("missing_model.json", mutate)
        obj = tlg.run_preflight(fp)
        self.assertEqual(obj["status"], "FAIL")
        self.assertIn("文件不存在", obj["reason"])
        self.assertTrue(os.path.isfile(pf_path))
        with io.open(pf_path, encoding="utf-8") as f:
            written = json.load(f)
        for key in self.criteria["preflight_contract"]["required_fields"]:
            self.assertIn(key, written)

    def test_04_run_without_valid_preflight_does_not_generate(self):
        pf_path = os.path.join(self.tmp, "no_preflight.json")

        def mutate(d):
            d["preflight_contract"]["file"] = pf_path

        fp, _ = self._criteria_copy("no_preflight.json", mutate)
        calls = []

        def forbidden(*args, **kwargs):
            calls.append(args)
            raise AssertionError("preflight 无效时不得调用生成端点")

        orig = tlg.call_completion
        tlg.call_completion = forbidden
        try:
            res = tlg.run(os.path.join(self.tmp, "out_no_pf"), 1, False, fp)
        finally:
            tlg.call_completion = orig
        self.assertEqual(res["decision"], "NOT_RUN")
        self.assertIn("preflight_fail_closed", res["reason"])
        self.assertEqual(calls, [])
        with io.open(res["rows"], encoding="utf-8") as f:
            self.assertEqual(f.read(), "")

    def test_05_valid_preflight_allows_generation_stage(self):
        pf_path = os.path.join(self.tmp, "valid_preflight.json")
        criterion_fp, criterion = self._criteria_copy(
            "valid_pf.json", lambda d: d["preflight_contract"].update(
                {"file": pf_path}))
        bin_sha, _ = tlg._file_sha256_and_size(
            criterion["runtime"]["server_binary"])
        model_sha, model_size = tlg._file_sha256_and_size(
            criterion["runtime"]["model_path"])
        resolved = {
            "eos_candidates": [{"text": "<|end_of_text|>", "id": 200001}],
            "punctuation": [{"text": "。", "id": 100}, {"text": "！", "id": 101}],
            "unresolved": [], "model": criterion["runtime"]["model"],
            "sha256": tlg._sha256_obj({
                "eos_candidates": [{"text": "<|end_of_text|>", "id": 200001}],
                "punctuation": [{"text": "。", "id": 100}, {"text": "！", "id": 101}],
                "unresolved": [], "model": criterion["runtime"]["model"]}),
        }
        pf = {
            "schema_version": criterion["schema_version"],
            "criteria_id": criterion["criteria_id"],
            "criteria_hash": criterion["criteria_hash"],
            "status": criterion["preflight_contract"]["status_pass"],
            "reason": "test preflight",
            "server_binary_sha256": bin_sha,
            "model_sha256": model_sha,
            "model_size": model_size,
            "token_ids_sha256": resolved["sha256"],
            "resolved": resolved,
            "checked_at": tlg._now(),
        }
        _write_json(pf_path, pf)

        calls = []

        def fake_completion(*args, **kwargs):
            calls.append(args)
            return {"text": "雨夜来信。", "prompt_tokens": 12,
                    "completion_tokens": 3, "response_sha256": "x"}

        orig = tlg.call_completion
        tlg.call_completion = fake_completion
        try:
            res = tlg.run(os.path.join(self.tmp, "out_valid"), 1, False,
                          criterion_fp)
        finally:
            tlg.call_completion = orig
        self.assertEqual(res["decision"], "INSUFFICIENT", res["reason"])
        self.assertIn("样本", res["reason"])
        self.assertEqual(len(calls), 2)
        with io.open(res["manifest"], encoding="utf-8") as f:
            manifest = json.load(f)
        self.assertEqual(manifest["preflight_status"], "PASS")
        self.assertEqual(manifest["model_sha256"], model_sha)
        self.assertEqual(manifest["token_ids_sha256"], resolved["sha256"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
