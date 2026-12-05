# -*- coding: utf-8 -*-
r"""qa_c122.py — C122 确定性充分性门禁专项（零第三方依赖）

校验重点：
1. 判据运行前冻结、哈希自校验、C077 判据与历史报告零改动；
2. 现存 C122 报告的决策由门槛复算得出，且**同时满足原 C077 的 delta>=0.1**
   （证明结论不是靠放宽门槛取得）；
3. 真实切换 server 的证据：两组命令行 / args / PID 不同且各自就绪；
4. 不一致样本全部落在 lt_p25（OLD 组），NEW 组全一致；
5. 未触碰正式台账、未改引擎行为。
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
import c077_determinism_gate as c077

CRITERIA = os.path.join(HERE, "c122_determinism_sufficiency_criteria.json")
C077_CRITERIA = os.path.join(HERE, "c077_determinism_gate_criteria.json")
C077_REPORT = os.path.join(
    HERE, "output/c077_determinism_gate/c077_report_20261204T191559.json")
OUT = os.path.join(HERE, "output/c122_determinism_sufficiency")
BATCH = "20261205T141200"

C077_HASH_FROZEN = "0bec0a2042f78727e0977550246dbc906cca2d7a929198395bb31be24c2475b0"
C077_REPORT_SHA_FROZEN = "facf2d355dfe26ae4438b73e202176ee50872619f6ec5e836cc276e6a1326938"


def _sha_file(fp):
    h = hashlib.sha256()
    with open(fp, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _read(fp):
    with io.open(fp, encoding="utf-8-sig") as f:
        return json.load(f)


def _report():
    return _read(os.path.join(OUT, "c122_report_%s.json" % BATCH))


def _switch():
    return _read(os.path.join(OUT, "c122_server_switch_%s.json" % BATCH))


def _rows():
    out = {}
    for cfg in ("old", "new"):
        for p in (1, 2):
            fp = os.path.join(OUT, "c122_%s_pass%d_%s.jsonl" % (cfg, p, BATCH))
            out[(cfg, p)] = c077._load_rows(fp)
    return out


class TestC122CriteriaFrozen(unittest.TestCase):
    def test_01_criteria_locked_and_hash_selfconsistent(self):
        c = _read(CRITERIA)
        self.assertEqual(c["status"], "locked_before_running")
        self.assertEqual(c["change_id"], "C122-ITER")
        self.assertEqual(c["criteria_hash"], tlg.compute_criteria_hash(c))
        # load_criteria 自身也会拒绝漂移
        self.assertEqual(tlg.load_criteria(CRITERIA)["criteria_hash"],
                         c["criteria_hash"])

    def test_02_c077_criteria_untouched(self):
        c = _read(C077_CRITERIA)
        self.assertEqual(c["criteria_hash"], C077_HASH_FROZEN)
        self.assertEqual(
            c["pass_conditions"]["identical_rate_delta_min"], 0.1,
            "C077 原判据门槛必须保持 0.1，不得被 C122 改写")
        self.assertEqual(c["runtime"]["retries"], 3)

    def test_03_c077_history_report_untouched(self):
        self.assertEqual(_sha_file(C077_REPORT), C077_REPORT_SHA_FROZEN)
        self.assertEqual(_read(C077_REPORT)["decision"], "INEFFECTIVE")

    def test_04_c122_does_not_edit_c077_runner(self):
        src = io.open(os.path.join(HERE, "c077_determinism_gate.py"),
                      encoding="utf-8").read()
        self.assertNotIn("c122", src.lower())


class TestC122Decision(unittest.TestCase):
    def test_05_decision_recomputed_from_thresholds(self):
        rep = _report()
        self.assertEqual(rep["criteria_hash"], _read(CRITERIA)["criteria_hash"])
        self.assertEqual(rep["decision"], "PASS_CANDIDATE")
        pc = _read(CRITERIA)["pass_conditions"]
        self.assertGreaterEqual(rep["new_identical_rate"], pc["new_identical_rate_min"])
        self.assertGreaterEqual(rep["identical_rate_delta"],
                                pc["identical_rate_delta_min"])
        self.assertLessEqual(rep["new_critical"], pc["new_critical_max"])
        self.assertLessEqual(rep["api_error_rate"], pc["api_error_rate_max"])
        self.assertGreaterEqual(rep["completion_rate"], pc["completion_rate"])
        self.assertGreaterEqual(rep["artifact_completeness"],
                                pc["artifact_completeness"])

    def test_06_also_passes_original_c077_delta_gate(self):
        """关键：delta 必须同时满足原 C077 的 0.1，证明结论非放水所得。"""
        rep = _report()
        c077_pc = _read(C077_CRITERIA)["pass_conditions"]
        self.assertGreaterEqual(
            rep["identical_rate_delta"], c077_pc["identical_rate_delta_min"],
            "C122 结论若不能满足原 0.1 门槛，则只能是放宽门槛的产物")
        self.assertGreaterEqual(rep["new_identical_rate"],
                                c077_pc["new_identical_rate_min"])
        self.assertLessEqual(rep["new_critical"], c077_pc["new_critical_max"])

    def test_07_sample_count_meets_min_pairs(self):
        rep = _report()
        self.assertEqual(rep["sample_count"], 64)
        self.assertGreaterEqual(rep["sample_count"],
                                _read(CRITERIA)["pass_conditions"]["min_pairs"])


class TestC122RealServerSwitch(unittest.TestCase):
    def test_08_two_sessions_distinct_args_and_pids(self):
        s = _switch()
        self.assertEqual(len(s["sessions"]), 2)
        old, new = s["sessions"]
        self.assertEqual([x["config"] for x in s["sessions"]], ["old", "new"])
        self.assertNotEqual(old["pid"], new["pid"])
        self.assertTrue(old["ready"] and new["ready"])
        self.assertNotEqual(old["command"], new["command"])
        self.assertNotEqual(old["server_args_locked"], new["server_args_locked"])
        self.assertIn("--seed", new["server_args_locked"])
        self.assertIn("--no-cache-prompt", new["server_args_locked"])
        self.assertNotIn("--seed", old["server_args_locked"])

    def test_09_rows_bind_their_own_config_args(self):
        c = _read(CRITERIA)
        expect = {
            "old": c077.server_args_sha256(c, "old"),
            "new": c077.server_args_sha256(c, "new"),
        }
        self.assertNotEqual(expect["old"], expect["new"])
        for (cfg, _p), rows in _rows().items():
            self.assertTrue(rows)
            for r in rows:
                self.assertEqual(r["config"], cfg)
                self.assertEqual(r["server_args_sha256"], expect[cfg])

    def test_10_no_errors_and_all_pairs_present(self):
        rows = _rows()
        for key, rs in rows.items():
            self.assertEqual(len(rs), 32, key)
            self.assertEqual(sum(1 for r in rs if r.get("error")), 0, key)
        rep = _report()
        self.assertEqual(rep["api_error_rate"], 0.0)


class TestC122DiffPattern(unittest.TestCase):
    def test_11_old_group_has_diffs_all_in_lt_p25(self):
        rows = _rows()
        pairs = c077._aligned_pairs(rows[("old", 1)], rows[("old", 2)])
        diffs = [(a, b) for a, b in pairs if a["text"] != b["text"]]
        self.assertEqual(len(pairs), 32)
        self.assertEqual(len(diffs), 4, "OLD 组应有 4 对不一致（实测 0.875）")
        for a, b in diffs:
            self.assertEqual(a["bucket"], "lt_p25")
            self.assertEqual(a["target_chars"], 11)

    def test_12_new_group_fully_identical(self):
        rows = _rows()
        pairs = c077._aligned_pairs(rows[("new", 1)], rows[("new", 2)])
        self.assertEqual(len(pairs), 32)
        self.assertEqual([(a, b) for a, b in pairs if a["text"] != b["text"]], [])
        self.assertEqual(_report()["new_identical_rate"], 1.0)

    def test_13_delta_matches_arithmetic(self):
        rep = _report()
        self.assertAlmostEqual(
            rep["identical_rate_delta"],
            round(rep["new_identical_rate"] - rep["old_identical_rate"], 4))


class TestC122Boundaries(unittest.TestCase):
    def test_14_no_bias_or_prompt_scope_creep(self):
        c = _read(CRITERIA)
        self.assertFalse(c["scope"]["prompt_change"])
        self.assertFalse(c["scope"]["bias_change"])
        self.assertFalse(c["scope"]["main_chain_integration"])
        self.assertFalse(c["scope"]["gate_change"])
        self.assertFalse(c["scope"]["billing_change"])
        self.assertEqual(c["runtime"]["logit_bias"], {})

    def test_15_does_not_write_formal_ledger(self):
        rep = _report()
        self.assertNotIn("台账", json.dumps(rep, ensure_ascii=False))
        led = os.path.join(HERE, "04_台账")
        self.assertFalse(os.path.isdir(os.path.join(led, "c122")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
