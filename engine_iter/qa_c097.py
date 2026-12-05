# -*- coding: utf-8 -*-
r"""C097-ITER 专项回归：会话精度主链显式工具接入。

证明：
  1. 判据锁定（status/criteria_hash/change_id/default_off/gate_change）；
  2. C096 前置锁定 fail-closed（report decision/criteria_hash/样本哈希漂移）；
  3. CLI 传入样本哈希必须与判据锁定一致（防篡改）；
  4. 只读回放判定口径与 C096 完全一致（结构1.0/命中1.0/误差2.75/critical0）；
  5. 主链注入：默认关闭不产工件、显式启用产 session_precision_C*.json；
  6. 工具阶段不改 findings/报告文本/退出码（gate 快照三不变）；
  7. 样本结构契约漂移 fail-closed（句子数/标点/拼接）。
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

import session_precision as sp
import c096_sentence_force as c096
import token_length_guide as tlg


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def _read_json(fp):
    with io.open(fp, encoding="utf-8") as f:
        return json.load(f)


class C097CriteriaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c097_")
        self.criteria = sp.load_criteria(sp.DEFAULT_CRITERIA)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _criteria_copy(self, name, mutate):
        data = json.loads(json.dumps(self.criteria))
        mutate(data)
        data["criteria_hash"] = tlg.compute_criteria_hash(data)
        fp = os.path.join(self.tmp, name)
        _write_json(fp, data)
        return fp

    def test_01_criteria_locked(self):
        c = sp.load_criteria(sp.DEFAULT_CRITERIA)
        self.assertEqual(c["change_id"], "C097-ITER")
        self.assertIs(c["scope"]["default_off"], True)
        self.assertIs(c["scope"]["gate_change"], False)
        self.assertIs(c["scope"]["no_rewrite_formal_body"], True)
        self.assertEqual(c["scope"]["local_model_calls"], 0)
        self.assertEqual(c["scope"]["generator"], "none")
        self.assertEqual(c["criteria_hash"], tlg.compute_criteria_hash(
            {k: v for k, v in c.items() if k != "criteria_hash"}))

    def test_02_criteria_hash_drift_fail_closed(self):
        fp = self._criteria_copy("drift.json", lambda d: d["scope"].update(default_off=False))
        # 篡改后重算了 hash，能加载；但 default_off 违例应由 load_criteria 拒绝
        with self.assertRaises(sp.C097Error):
            sp.load_criteria(fp)
        # 不重算 hash 的原始篡改应被 tlg 拒绝
        raw = json.loads(json.dumps(self.criteria))
        raw["scope"]["default_off"] = False
        fp2 = os.path.join(self.tmp, "raw_drift.json")
        _write_json(fp2, raw)
        with self.assertRaises(Exception):
            sp.load_criteria(fp2)

    def test_03_c096_prerequisite_decision_drift(self):
        # 造一个 decision 被改的 C096 report，判据指向它 + 更新其哈希
        rep = json.loads(json.dumps({
            "decision": "INEFFECTIVE",
            "criteria_hash": self.criteria["prerequisite"]["c096_criteria_hash"],
        }))
        bad_rep = os.path.join(self.tmp, "bad_c096_report.json")
        _write_json(bad_rep, rep)
        sha = tlg._sha256_file(bad_rep)

        def mutate(d):
            d["prerequisite"]["c096_report_path"] = bad_rep
            d["prerequisite"]["c096_report_sha256"] = sha
        fp = self._criteria_copy("bad_pre.json", mutate)
        c = sp.load_criteria(fp)
        with self.assertRaises(sp.C097Error) as e:
            sp.verify_prerequisite(c)
        self.assertIn("decision", str(e.exception))

    def test_04_samples_arg_hash_mismatch_fail_closed(self):
        bad = os.path.join(self.tmp, "bad_samples.jsonl")
        with io.open(bad, "w", encoding="utf-8") as f:
            f.write('{"sample_id": "x"}\n')
        with self.assertRaises(sp.C097Error) as e:
            sp._resolve_samples(self.criteria, bad)
        self.assertIn("fail-closed", str(e.exception))
        # 锁定路径（无入参）应解析成功
        p, sha = sp._resolve_samples(self.criteria, None)
        self.assertTrue(os.path.isfile(p))
        self.assertEqual(sha, self.criteria["prerequisite"]["c096_samples_sha256"])

    def test_05_samples_arg_matching_passes(self):
        locked = self.criteria["prerequisite"]["c096_samples_path"]
        p, sha = sp._resolve_samples(self.criteria, locked)
        self.assertEqual(p, locked)
        self.assertEqual(sha, self.criteria["prerequisite"]["c096_samples_sha256"])


class C097ReplayTests(unittest.TestCase):
    def test_06_preflight_pass(self):
        res = sp.run_preflight()
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["sample_count"], 16)
        self.assertIn("本地模型调用 0", res["reason"])

    def test_07_replay_matches_c096_verdict(self):
        art = sp.replay()
        self.assertEqual(art["status"], "PASS_CANDIDATE")
        self.assertEqual(art["sentence_structure_ok_rate"], 1.0)
        self.assertEqual(art["hit_rate"], 1.0)
        self.assertEqual(art["sentence_count_ok_rate"], 1.0)
        self.assertEqual(art["mean_abs_error"], 2.75)
        self.assertEqual(art["new_critical"], 0)
        self.assertEqual(art["model"]["local_model_calls"], 0)
        self.assertEqual(art["model"]["generator"], "none")
        self.assertTrue(art["measured_by"]["judge_separation"])

    def test_08_dry_run_is_not_run(self):
        art = sp.replay(dry_run=True)
        self.assertEqual(art["status"], "NOT_RUN")
        self.assertIn("dry_run", art["reason"])

    def test_09_sample_structure_drift_fail_closed(self):
        # 篡改样本副本：把第 1 条 sentences 改成 1 句，哈希重算过 load_samples 也应拒绝
        criteria = sp.load_criteria(sp.DEFAULT_CRITERIA)
        src = criteria["prerequisite"]["c096_samples_path"]
        rows = []
        with io.open(src, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rows.append(json.loads(line))
        rows[0]["sentences"] = [rows[0]["sentences"][0]]
        tmp = tempfile.mkdtemp(prefix="qa_c097_s_")
        try:
            bad = os.path.join(tmp, "bad_samples.jsonl")
            with io.open(bad, "w", encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
            # 用临时判据：样本路径指向篡改文件 + 更新样本锁哈希（绕过哈希层），
            # 验证结构契约层 fail-closed
            data = json.loads(json.dumps(sp.load_criteria(sp.DEFAULT_CRITERIA)))
            data["inputs"]["samples_path"] = bad
            data["prerequisite"]["c096_samples_sha256"] = tlg._sha256_file(bad)
            data["criteria_hash"] = tlg.compute_criteria_hash(data)
            fp = os.path.join(tmp, "struct_criteria.json")
            _write_json(fp, data)
            with self.assertRaises(c096.C096Error) as e:
                c096.load_samples(sp.load_criteria(fp))
            self.assertIn("句数结构非法", str(e.exception))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class C097MainChainTests(unittest.TestCase):
    """验证主链注入函数不改 findings/报告/退出码，且工具产物独立。"""

    def setUp(self):
        import run_pipeline as rp
        self.rp = rp
        self.tmp = tempfile.mkdtemp(prefix="qa_c097_chain_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_10_tool_stage_does_not_change_gate(self):
        findings = [{"severity": "warning", "title": "x"}]
        rep = os.path.join(self.tmp, "report.md")
        with io.open(rep, "w", encoding="utf-8") as f:
            f.write("baseline report")
        before_sha = tlg._sha256_file(rep)
        findings_before = json.loads(json.dumps(findings))
        samples = sp.load_criteria(sp.DEFAULT_CRITERIA)["prerequisite"]["c096_samples_path"]
        fp = self.rp._run_session_precision(
            self.tmp, 7, samples, {}, findings, rep, 3)
        # 主链状态三不变
        self.assertEqual(findings, findings_before)
        self.assertEqual(tlg._sha256_file(rep), before_sha)
        self.assertTrue(os.path.isfile(fp))
        art = _read_json(fp)
        self.assertEqual(art["gate"]["baseline_exit_code"], 3)
        self.assertTrue(art["gate"]["findings_unchanged"])
        self.assertTrue(art["gate"]["report_unchanged"])
        self.assertTrue(art["gate"]["exit_code_unchanged"])

    def test_11_tool_artifact_status_is_pass_candidate(self):
        samples = sp.load_criteria(sp.DEFAULT_CRITERIA)["prerequisite"]["c096_samples_path"]
        fp = self.rp._run_session_precision(
            self.tmp, 8, samples, {}, [], os.path.join(self.tmp, "r.md"), 0)
        art = _read_json(fp)
        self.assertEqual(art["status"], "PASS_CANDIDATE")
        self.assertEqual(art["change"], "C097-ITER")
        self.assertEqual(art["mode"], "read_only_replay")
        self.assertEqual(art["model"]["local_model_calls"], 0)
        self.assertEqual(art["preflight"]["status"], "PASS")
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "session_precision_C008.json")))

    def test_12_tool_artifact_fail_closed_on_bad_samples(self):
        bad = os.path.join(self.tmp, "bad.jsonl")
        with io.open(bad, "w", encoding="utf-8") as f:
            f.write('{}\n')
        fp = self.rp._run_session_precision(
            self.tmp, 9, bad, {}, [], os.path.join(self.tmp, "r.md"), 0)
        art = _read_json(fp)
        self.assertIn(art["status"], ("ERROR", "NOT_RUN"))
        self.assertIn("fail-closed", art.get("reason", ""))
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "session_precision_C009.json")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
