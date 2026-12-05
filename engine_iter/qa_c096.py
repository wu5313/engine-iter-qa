# -*- coding: utf-8 -*-
"""C096-ITER 专项回归：显式句数强制校验器。

证明：判据锁定、C095 前置 fail-closed、句数结构强制正反例（恰好2句/句末
标点/内部无句末标点/拼接一致/拼接sentence_count==2）、字数度量沿用C095、
单臂绝对门槛裁决、样本契约漂移 fail-closed。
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

import c096_sentence_force as c096
import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


class C096Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c096_")
        self.criteria = c096.load_criteria(c096.DEFAULT_CRITERIA)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp, c096.load_criteria(fp)

    def _write_samples(self, rows):
        fp = os.path.join(self.tmp, "samples.jsonl")
        with io.open(fp, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        return fp

    def _sample(self, sid, bucket, target, ordinal, s1, s2):
        text = s1 + s2
        return {"sample_id": sid, "bucket": bucket, "target_chars": target,
                "anchor_ordinal": ordinal, "sentences": [s1, s2], "text": text,
                "text_sha256": c096._sha256_text(text)}

    def _good_rows(self):
        rows = []
        idx = 0
        specs = []
        for b in self.criteria["inputs"]["buckets"]:
            for _ in range(int(b["count"])):
                specs.append((b["name"], int(b["target_chars"])))
        for name, target in specs:
            half = max(6, target // 2 - 1)
            s1 = "夜" + "色" * (half - 1) + "深。"
            s2 = "风" + "声" * (target - half - 2) + "过耳。"
            rows.append(self._sample("s%02d" % idx, name, target, 3, s1, s2))
            idx += 1
        return rows

    def _criteria_with_samples(self, name, rows):
        fp = self._write_samples(rows)
        _, crit = self._criteria_copy(
            name, lambda d: d["inputs"].update({"samples_path": fp}))
        return crit

    def test_01_criteria_locked(self):
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(self.criteria["change_id"], "C096-ITER")
        self.assertEqual(self.criteria["scope"]["single_variable"],
                         "explicit_sentence_count_enforcement_via_structured_two_sentence_template")
        self.assertTrue(self.criteria["measurement"]["structural_force_is_the_single_variable"])
        self.assertEqual(self.criteria["inputs"]["sample_contract"]["sentences_exact_count"], 2)
        self.assertEqual(self.criteria["pass_conditions"]["sentence_structure_ok_rate_min"], 1.0)
        self.assertEqual(self.criteria["pass_conditions"]["sentence_count_ok_rate_min"], 1.0)
        self.assertTrue(self.criteria["decision_tree"]["prewritten_before_running"])
        self.assertTrue(c096.verify_prerequisite(self.criteria))

    def test_02_prerequisite_c095_fail_closed(self):
        _, crit = self._criteria_copy(
            "bad_c095.json",
            lambda d: d["prerequisite"].update({"c095_report_sha256": "0" * 64}))
        with self.assertRaises(c096.C096Error) as e:
            c096.verify_prerequisite(crit)
        self.assertIn("C095 前置报告 SHA256 漂移", str(e.exception))

    def test_03_sentence_structure_positive(self):
        rows = self._good_rows()
        crit = self._criteria_with_samples("good.json", rows)
        loaded, _ = c096.load_samples(crit)
        self.assertEqual(len(loaded), 16)
        self.assertTrue(all(len(r["sentences"]) == 2 for r in loaded))

    def test_04_sentence_structure_negative(self):
        good = self._good_rows()
        contract = self.criteria["inputs"]["sample_contract"]
        # 只有 1 句（C095 的失败模式）
        one = json.loads(json.dumps(good[0]))
        one["sentences"] = [one["text"]]
        with self.assertRaises(c096.C096Error) as e1:
            c096._verify_sentence_structure(contract, one, one["sample_id"])
        self.assertIn("句数", str(e1.exception))
        # 句末无标点
        nopunct = json.loads(json.dumps(good[0]))
        s1, s2 = nopunct["sentences"]
        nopunct["sentences"] = [s1.rstrip("。"), s2]
        with self.assertRaises(c096.C096Error) as e2:
            c096._verify_sentence_structure(contract, nopunct, nopunct["sample_id"])
        self.assertIn("句末标点", str(e2.exception))
        # 句内多余句末标点
        inner = json.loads(json.dumps(good[0]))
        inner["sentences"] = ["夜。色深。", inner["sentences"][1]]
        with self.assertRaises(c096.C096Error) as e3:
            c096._verify_sentence_structure(contract, inner, inner["sample_id"])
        self.assertIn("内部含句末标点", str(e3.exception))
        # 拼接与 text 不一致
        mismatch = json.loads(json.dumps(good[0]))
        mismatch["sentences"][0] = mismatch["sentences"][0].replace("夜", "昼", 1)
        with self.assertRaises(c096.C096Error) as e4:
            c096._verify_sentence_structure(contract, mismatch, mismatch["sample_id"])
        self.assertIn("拼接", str(e4.exception))

    def test_05_measure_and_decide(self):
        rows = self._good_rows()
        crit = self._criteria_with_samples("measure.json", rows)
        loaded, _ = c096.load_samples(crit)
        measured = c096.measure(crit, loaded)
        agg = c096.aggregate(crit, measured)
        self.assertEqual(agg["sentence_structure_ok_rate"], 1.0)
        self.assertEqual(agg["sentence_count_ok_rate"], 1.0)
        d, _ = c096.decide(crit, agg)
        self.assertEqual(d, "PASS_CANDIDATE")
        # 结构达标率不足 → INEFFECTIVE（直接构造 agg 测门槛逻辑）
        bad = dict(agg, sentence_structure_ok_rate=0.5)
        d2, r2 = c096.decide(crit, bad)
        self.assertEqual(d2, "INEFFECTIVE")
        self.assertIn("句数结构", r2)

    def test_06_missing_samples_fail_closed(self):
        fp, _ = self._criteria_copy(
            "no_samples.json",
            lambda d: d["inputs"].update(
                {"samples_path": os.path.join(self.tmp, "missing.jsonl")}))
        res = c096.run(criteria_path=fp, out_dir=os.path.join(self.tmp, "out"))
        self.assertEqual(res["status"], "NOT_RUN")
        self.assertIn("缺样本", res["reason"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
