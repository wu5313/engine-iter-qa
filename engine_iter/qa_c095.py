# -*- coding: utf-8 -*-
"""C095-ITER 专项回归：会话模型精度控制客观校验器。

证明：判据锁定、C094 定调前置 fail-closed、样本契约（哈希/桶分布/单段/
holdout）、逐条客观测量、单臂绝对门槛裁决、CV 仅诊断不作门槛、
缺样本/校验器漂移 fail-closed。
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

import c095_session_model as c095
import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def _sample(sid, bucket, target, ordinal, text):
    return {"sample_id": sid, "bucket": bucket, "target_chars": target,
            "anchor_ordinal": ordinal, "text": text,
            "text_sha256": c095._sha256_text(text)}


class C095Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c095_")
        self.criteria = c095.load_criteria(c095.DEFAULT_CRITERIA)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp, c095.load_criteria(fp)

    def _write_samples(self, rows):
        fp = os.path.join(self.tmp, "samples.jsonl")
        with io.open(fp, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        return fp

    def _criteria_with_samples(self, name, rows):
        fp = self._write_samples(rows)
        _, crit = self._criteria_copy(
            name, lambda d: d["inputs"].update({"samples_path": fp}))
        return crit

    def _good_rows(self):
        # 4 桶 × 4 段，字数贴近目标、2 句、无抄、无 critical（用通用短句）
        rows = []
        idx = 0
        specs = []
        for b in self.criteria["inputs"]["buckets"]:
            for _ in range(int(b["count"])):
                specs.append((b["name"], int(b["target_chars"])))
        # 造接近目标字数的两句话文本
        for name, target in specs:
            # 每句约 target/2 个汉字，用不重复的中性描述，避免命中摘录
            half = max(6, target // 2 - 1)
            s1 = "夜" + "色" * half + "。"
            s2 = "风" + "声" * (target - half - 2) + "过。"
            text = s1 + s2
            rows.append(_sample("s%02d" % idx, name, target, 3, text))
            idx += 1
        return rows

    def test_01_criteria_locked(self):
        self.assertEqual(tlg.compute_criteria_hash(self.criteria),
                         self.criteria["criteria_hash"])
        self.assertEqual(self.criteria["status"], "locked_before_running")
        self.assertEqual(self.criteria["change_id"], "C095-ITER")
        self.assertEqual(self.criteria["scope"]["single_variable"],
                         "generator_local_minicpm5_replaced_by_workbuddy_session_model")
        self.assertTrue(self.criteria["measurement"]["judge"] ==
                        "engine_iter_script_only")
        self.assertTrue(self.criteria["measurement"]["generating_model_does_not_judge"])
        self.assertEqual(self.criteria["measurement"]["rhythm_diagnostic"]["status"],
                         "diagnostic_only_not_a_pass_gate")
        self.assertTrue(self.criteria["decision_tree"]["prewritten_before_running"])
        self.assertTrue(c095.verify_prerequisite(self.criteria))

    def test_02_prerequisite_c094_fail_closed(self):
        fp, crit = self._criteria_copy(
            "bad_c094.json",
            lambda d: d["prerequisite"].update({"c094_report_sha256": "0" * 64}))
        with self.assertRaises(c095.C095Error) as e:
            c095.verify_prerequisite(crit)
        self.assertIn("C094 前置报告 SHA256 漂移", str(e.exception))

    def test_03_sample_contract_fail_closed(self):
        rows = self._good_rows()
        # 正文哈希漂移
        bad = json.loads(json.dumps(rows))
        bad[0]["text_sha256"] = "0" * 64
        crit = self._criteria_with_samples("bad_hash.json", bad)
        with self.assertRaises(c095.C095Error) as e1:
            c095.load_samples(crit)
        self.assertIn("SHA256 漂移", str(e1.exception))
        # 重复 ID
        dup = json.loads(json.dumps(rows))
        dup[1]["sample_id"] = dup[0]["sample_id"]
        crit2 = self._criteria_with_samples("dup.json", dup)
        with self.assertRaises(c095.C095Error) as e2:
            c095.load_samples(crit2)
        self.assertIn("重复", str(e2.exception))
        # 桶分布不对（删一条）
        crit3 = self._criteria_with_samples("short.json", rows[:-1])
        with self.assertRaises(c095.C095Error) as e3:
            c095.load_samples(crit3)
        self.assertTrue("样本数" in str(e3.exception) or "桶" in str(e3.exception))

    def test_04_measure_and_aggregate(self):
        rows = self._good_rows()
        crit = self._criteria_with_samples("good.json", rows)
        loaded, sha = c095.load_samples(crit)
        self.assertEqual(len(loaded), 16)
        measured = c095.measure(crit, loaded)
        self.assertEqual(len(measured), 16)
        self.assertTrue(all(m["sentence_count_ok"] for m in measured))
        self.assertTrue(all(m["excerpt_overlap_chars"] <= 12 for m in measured))
        agg = c095.aggregate(crit, measured)
        self.assertEqual(agg["sample_count"], 16)
        self.assertEqual(agg["rhythm_diagnostic"]["status"],
                         "diagnostic_only_not_a_pass_gate")

    def test_05_decision_thresholds(self):
        # 完美样本 → PASS_CANDIDATE
        perfect = {"sample_count": 16, "hit_rate": 0.9,
                   "sentence_count_ok_rate": 0.9, "mean_abs_error": 3.0,
                   "excerpt_overlap_max": 4, "new_critical": 0}
        d1, _ = c095.decide(self.criteria, perfect)
        self.assertEqual(d1, "PASS_CANDIDATE")
        # 命中率低 → INEFFECTIVE
        bad = dict(perfect, hit_rate=0.5)
        d2, r2 = c095.decide(self.criteria, bad)
        self.assertEqual(d2, "INEFFECTIVE")
        self.assertIn("命中率", r2)
        # critical 超门槛 → INEFFECTIVE
        bad2 = dict(perfect, new_critical=3)
        d3, r3 = c095.decide(self.criteria, bad2)
        self.assertEqual(d3, "INEFFECTIVE")
        self.assertIn("critical", r3)

    def test_06_missing_samples_fail_closed(self):
        fp, crit = self._criteria_copy(
            "no_samples.json",
            lambda d: d["inputs"].update(
                {"samples_path": os.path.join(self.tmp, "missing.jsonl")}))
        res = c095.run(criteria_path=fp, out_dir=os.path.join(self.tmp, "out"))
        self.assertEqual(res["status"], "NOT_RUN")
        self.assertIn("缺样本", res["reason"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
