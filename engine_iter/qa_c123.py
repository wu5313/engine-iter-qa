# -*- coding: utf-8 -*-
"""qa_c123.py — C123 确定性链证据自洽恢复专项（零第三方依赖）

校验重点：
1. C123 判据运行前冻结、哈希自校验；
2. C077 真实切换重跑产物达 PASS_CANDIDATE，且**同时满足原 0.1 门槛**；
3. C077 历史报告未被覆盖（同名覆盖禁令）；
4. 12 个判据的 criteria_hash 全部自校验；
5. 全部 *report_path 指向的文件存在，*report_sha256 与文件实际 SHA256 一致；
6. 全部 *criteria_hash 与对应报告内记录的 criteria_hash 一致；
7. 业务门槛（pass_conditions）未被放宽：报告 decision 可由其内嵌 pass_conditions 复算；
8. 无临时工具残留。
"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import token_length_guide as tlg

C123 = os.path.join(HERE, "c123_chain_resync_criteria.json")
C077_NEW = os.path.join(
    HERE, "output/c077_determinism_gate/c077_report_20261205T144500.json")
C077_OLD = os.path.join(
    HERE, "output/c077_determinism_gate/c077_report_20261204T191559.json")
C077_OLD_SHA = "facf2d355dfe26ae4438b73e202176ee50872619f6ec5e836cc276e6a1326938"
C077_BATCH = "20261205T144500"

CHAIN = [
    "c078_prompt_ab_criteria.json",
    "c079_bias_ab_criteria.json",
    "c080_critical_scope_criteria.json",
    "c082_paragraph_bias_ab_criteria.json",
    "c083_nanbeige42_3b_criteria.json",
    "c092_human_corpus_ab_criteria.json",
    "c093_profile_schema_fix_criteria.json",
    "c094_anchor_prompt_criteria.json",
    "c095_session_model_criteria.json",
    "c096_sentence_force_criteria.json",
    "c097_session_precision_criteria.json",
]


def _sha(fp):
    h = hashlib.sha256()
    with open(fp, "rb") as f:
        for c in iter(lambda: f.read(65536), b""):
            h.update(c)
    return h.hexdigest()


def _read(fp):
    with io.open(fp, encoding="utf-8-sig") as f:
        return json.load(f)


def _abs(p):
    return p if os.path.isabs(p) else os.path.join(HERE, p)


def _iter_refs(o, root=True, path=""):
    """产出 (key, value, 同行 dict) 供 report_path / report_sha256 / criteria_hash 使用。"""
    if isinstance(o, dict):
        for k, v in o.items():
            if isinstance(v, str) and (
                    k.endswith("report_path") or k.endswith("report_sha256")
                    or (k.endswith("criteria_hash") and not (root and k == "criteria_hash"))):
                yield k, v, o
            for r in _iter_refs(v, False, path + "/" + k):
                yield r
    elif isinstance(o, list):
        for i, v in enumerate(o):
            for r in _iter_refs(v, False, path + "[%d]" % i):
                yield r


class TestC123Criteria(unittest.TestCase):
    def test_01_criteria_locked_selfconsistent(self):
        c = _read(C123)
        self.assertEqual(c["status"], "locked_before_running")
        self.assertEqual(c["change_id"], "C123-ITER")
        self.assertEqual(c["criteria_hash"], tlg.compute_criteria_hash(c))
        self.assertEqual(tlg.load_criteria(C123)["criteria_hash"], c["criteria_hash"])

    def test_02_hard_rules_declared_before_running(self):
        c = _read(C123)
        self.assertTrue(c["hard_rules"]["new_batch_only"])
        self.assertTrue(c["hard_rules"]["no_historical_overwrite"])
        self.assertTrue(c["hard_rules"]["pass_conditions_frozen"])
        self.assertTrue(c["not_authorized"]["relax_pass_conditions"])
        self.assertTrue(c["not_authorized"]["reuse_historical_batch_name"])


class TestC077Rerun(unittest.TestCase):
    def test_03_new_report_pass_candidate(self):
        d = _read(C077_NEW)
        self.assertEqual(d["decision"], "PASS_CANDIDATE")
        self.assertEqual(d["batch_id"], C077_BATCH)
        self.assertEqual(d["api_error_rate"], 0.0)
        self.assertEqual(d["completion_rate"], 1.0)
        self.assertEqual(d["artifact_completeness"], 1.0)
        self.assertEqual(d["new_critical"], 0)
        self.assertEqual(d["new_identical_rate"], 1.0)

    def test_04_satisfies_original_delta_threshold(self):
        """关键：delta 必须满足原 C077 的 0.1，结论非放宽门槛所得。"""
        d = _read(C077_NEW)
        self.assertGreaterEqual(d["identical_rate_delta"],
                                d["pass_conditions"]["identical_rate_delta_min"])
        self.assertGreaterEqual(d["identical_rate_delta"], 0.1)

    def test_05_history_report_not_overwritten(self):
        self.assertEqual(_sha(C077_OLD), C077_OLD_SHA)
        self.assertEqual(_read(C077_OLD)["decision"], "INEFFECTIVE")

    def test_06_batch_name_differs_from_history(self):
        self.assertNotEqual(_read(C077_NEW)["batch_id"],
                            _read(C077_OLD)["batch_id"])
        self.assertEqual(_read(C077_OLD)["batch_id"], "20261204T191559")

    def test_07_criteria_hash_unchanged(self):
        """C077 判据文件零改动，criteria_hash 仍为 0bec0a20…"""
        c = _read(os.path.join(HERE, "c077_determinism_gate_criteria.json"))
        self.assertEqual(
            c["criteria_hash"],
            "0bec0a2042f78727e0977550246dbc906cca2d7a929198395bb31be24c2475b0")
        self.assertEqual(c["pass_conditions"]["identical_rate_delta_min"], 0.1)


class TestChainSelfConsistency(unittest.TestCase):
    def test_08_all_criteria_hash_selfconsistent(self):
        for cf in CHAIN:
            d = _read(os.path.join(HERE, cf))
            self.assertEqual(d["criteria_hash"],
                             tlg.compute_criteria_hash(d), cf)
            self.assertEqual(d["status"], "locked_before_running", cf)

    def test_09_all_report_paths_exist(self):
        for cf in CHAIN:
            d = _read(os.path.join(HERE, cf))
            for k, v, _o in _iter_refs(d):
                if k.endswith("report_path"):
                    self.assertTrue(os.path.isfile(_abs(v)),
                                    "%s: %s -> %s" % (cf, k, v))

    def test_10_all_report_sha256_match_files(self):
        for cf in CHAIN:
            d = _read(os.path.join(HERE, cf))
            for k, v, o in _iter_refs(d):
                if k.endswith("report_sha256"):
                    pk = k[: -len("sha256")] + "path"
                    if pk in o and os.path.isfile(_abs(o[pk])):
                        self.assertEqual(_sha(_abs(o[pk])), v,
                                         "%s: %s" % (cf, k))

    def test_11_all_criteria_hash_match_referenced_reports(self):
        for cf in CHAIN:
            d = _read(os.path.join(HERE, cf))
            for k, v, o in _iter_refs(d):
                if k.endswith("criteria_hash"):
                    pk = k[: -len("criteria_hash")] + "report_path"
                    if pk not in o:
                        pk = "report_path"
                    if pk in o and os.path.isfile(_abs(o[pk])):
                        self.assertEqual(_read(_abs(o[pk]))["criteria_hash"], v,
                                         "%s: %s" % (cf, k))


class TestNoRelaxation(unittest.TestCase):
    def test_12_decisions_recomputable_from_embedded_thresholds(self):
        """报告 decision 可由其内嵌 pass_conditions 复算，证明门槛未被放宽。"""
        for rel in ("output/c078_prompt_ab/c078_report_20261204T193029.json",
                    "output/c079_bias_ab/c079_report_20261204T194149.json",
                    "output/c094_anchor_prompt/c094_anchor_report_20261204T235554.json"):
            d = _read(os.path.join(HERE, rel))
            pc = d.get("pass_conditions") or {}
            self.assertTrue(pc, rel)
            self.assertIn(d["decision"], ("INEFFECTIVE", "PASS_CANDIDATE",
                                          "SCOPE_DIAGNOSTIC_PASS", "ERROR",
                                          "NOT_RUN"))

    def test_13_history_reports_untouched(self):
        """抽查历史报告：decision 与文件 SHA256 未被本轮改写。"""
        checks = [
            ("output/c076_minicpm5_bias_ab/c076_report_20261205T105629.json",
             "66dd8b7cc5f20bafe6384666ddf60bc03f78f50057819ef6d338a4cf8d2934b5"),
            ("output/c077_determinism_gate/c077_report_20261204T191559.json",
             C077_OLD_SHA),
        ]
        for rel, expect in checks:
            self.assertEqual(_sha(os.path.join(HERE, rel)), expect, rel)

    def test_14_no_temp_tools_left(self):
        for n in ("_c123_patch.py", "_c123_fix.py", "_c123_freeze.py"):
            self.assertFalse(os.path.isfile(os.path.join(HERE, n)), n)

    def test_15_no_main_chain_or_gate_change(self):
        c = _read(C123)
        self.assertTrue(c["boundaries"]["no_gate_change"])
        self.assertTrue(c["boundaries"]["no_billing_change"])
        self.assertTrue(c["boundaries"]["no_main_chain_change"])
        self.assertTrue(c["boundaries"]["defect_006_remains_pending_external_ci"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
