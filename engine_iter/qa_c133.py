# -*- coding: utf-8 -*-
"""C133-ITER 守护：把 C132 装置原样用在 7B 上，及格线一格不动。

CI 无 ollama、无模型，本文件**不调用任何模型**，只做可离线核验：
1. 判据自洽（criteria_hash 可复算）、且在运行前锁定
2. 及格线与 C132 逐字相同（0.90 / 0.80 / (0,1) / 0.20）——「换模型不是换门槛」的机械证据
3. 只跑 A 臂是**预注册的设计删减**，且判据明写它不构成放宽
4. 执行器复用 C132 判定函数（SYS/schema/证据判定逐字同一），不复制不重写
5. 可审计性补丁在位：`invalid_reason` + `output_full`
6. 自洽率双分母（all_packs / among_valid），enforced 取 among_valid（C132 的 R27 不得重演）
7. 工件与判据一致（无工件时跳过）
"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CRIT = os.path.join(HERE, "c133_7b_probe_criteria.json")
CRIT_C132 = os.path.join(HERE, "c132_l1_probe2_criteria.json")
PROBE = os.path.join(HERE, "c133_l1_probe_7b.py")
OUT = os.path.join(HERE, "output", "c133_l1_probe_7b")
RUNLOG = os.path.join(OUT, "run_log.json")
SUM = os.path.join(OUT, "probe_summary.json")

VERDICTS = {"L1_DIRECT_OK", "L1_CANDIDATE_ONLY", "L1_FORMAT_UNSTABLE",
            "L1_EVIDENCE_WEAK", "INVALID"}
SOURCES = {"body", "ledger", "instruction", "vacuous", "none"}


def _load(p):
    with io.open(p, encoding="utf-8") as f:
        return json.load(f)


def _text(p=PROBE):
    with io.open(p, encoding="utf-8") as f:
        return f.read()


def _sha256(d):
    payload = {k: v for k, v in d.items() if k != "criteria_hash"}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                     default=str).encode("utf-8")).hexdigest()


def _nums(s):
    return set(re.findall(r"\d+\.\d+", s))


def _branch(c, verdict):
    for b in c["decision_tree"]["branches"]:
        if b["verdict"] == verdict:
            return b
    raise AssertionError("缺少分支 %s" % verdict)


def _gate(c, gid):
    for g in c["validity_gates"]:
        if g["id"] == gid:
            return g
    raise AssertionError("缺少门 %s" % gid)


class T133(unittest.TestCase):

    def test_01_criteria_hash_is_self_consistent(self):
        d = _load(CRIT)
        self.assertEqual(d["criteria_hash"], _sha256(d))
        self.assertEqual(d["status"], "locked_before_running")
        self.assertTrue(d["locked_at"])

    def test_02_thresholds_are_identical_to_c132(self):
        """换模型必须一格不动门槛；这是数值证据，不是措辞证据。"""
        c133, c132 = _load(CRIT), _load(CRIT_C132)
        self.assertEqual(_nums(_branch(c133, "L1_DIRECT_OK")["when"]),
                         _nums(_branch(c132, "L1_DIRECT_OK")["when"]))
        self.assertEqual(_nums(_branch(c133, "L1_FORMAT_UNSTABLE")["when"]),
                         _nums(_branch(c132, "L1_FORMAT_UNSTABLE")["when"]))
        self.assertEqual(_nums(_branch(c133, "L1_EVIDENCE_WEAK")["when"]),
                         _nums(_branch(c132, "L1_EVIDENCE_WEAK")["when"]))
        self.assertEqual(_nums(_gate(c133, "V5")["rule"]), _nums(_gate(c132, "V5")["rule"]))
        self.assertEqual([g["id"] for g in c133["validity_gates"]],
                         [g["id"] for g in c132["validity_gates"]])

    def test_03_single_arm_is_preregistered_not_a_relaxation(self):
        d = _load(CRIT)
        why = d["design"]["why_not_two_arms_again"]
        self.assertIn("只跑 A 臂", why)
        self.assertIn("不构成放宽", why)
        self.assertTrue(d["decision_tree"]["no_constraint_gain_required"])
        self.assertIn("不适用", d["decision_tree"]["no_constraint_gain_required"])
        # 单臂不得变成「少一道门」：五道门必须齐全
        self.assertEqual([g["id"] for g in d["validity_gates"]], ["V1", "V2", "V3", "V4", "V5"])

    def test_04_model_and_sample_scope_are_locked(self):
        d = _load(CRIT)
        self.assertIn("qwen2.5:7b", d["design"]["independent_variable"])
        self.assertEqual(d["sample"]["pack_count_expected"], 33)
        joined = "\n".join(d["cannot_conclude"])
        self.assertIn("不能外推", joined)
        self.assertIn("qwen2.5:7b", joined)

    def test_05_c062_comparison_is_forbidden(self):
        """C062 是 8 包旧契约的终裁，与 33 包新契约不可比。"""
        joined = "\n".join(_load(CRIT)["cannot_conclude"])
        self.assertIn("C062", joined)
        self.assertIn("宣称解封", joined)
        self.assertIn("须另立判据", joined)
        self.assertIn("8 包旧契约", joined)
        self.assertIn("不能声称约束增益", joined)

    def test_06_probe_reuses_c132_measuring_functions(self):
        src = _text()
        self.assertIn("import c132_l1_probe as base", src)
        self.assertIn('base.MODEL = "qwen2.5:7b"', src)
        # 不许复制一份 SYS/SCHEMA/OPTIONS 出来——复制即两侧脱钩
        for bad in ("SYS = ", "SCHEMA = {", "OPTIONS = {"):
            self.assertNotIn(bad, src)
        for fn in ("base.parse_envelope", "base.validate", "base.detect_loop",
                   "base.evidence_check", "base.one_call", "base.load_packs",
                   "base.split_sections", "base.ledger_span"):
            self.assertIn(fn, src)

    def test_07_auditability_patch_in_place(self):
        """C131 的 R22 教训：不合格必须能定位到是哪一项。"""
        src = _text()
        self.assertIn("def invalid_reason(", src)
        self.assertIn("def call_full(", src)
        self.assertIn('r["invalid_reason"]', src)
        self.assertIn('r["output_full"]', src)
        self.assertIn("item%s_empty_%s", src)
        self.assertIn("msg[:4000]", src)

    def test_08_self_consistent_rate_has_two_denominators(self):
        """R27：分母取全部包会把「无法解析」与「自洽失败」混计。"""
        src = _text()
        self.assertIn("self_consistent_rate_all_packs", src)
        self.assertIn("self_consistent_rate_among_valid", src)
        self.assertIn('enforced = A["self_consistent_rate_among_valid"] == 1.0', src)

    def test_09_v4_is_full_sample_not_sampling(self):
        src = _text()
        self.assertIn("全量 33 包重跑", src)
        self.assertIn("for p in packs:", src)
        self.assertNotIn("SAMPLE", src)
        self.assertNotIn("[:5]", src)
        self.assertIn("all_consistent", src)

    def test_10_opt_in_isolated_dir(self):
        d = _load(CRIT)
        self.assertEqual(d["hard_rules"]["opt_in_isolated_dir"],
                         "output/c133_l1_probe_7b/，不覆盖 c131/c132 任何工件")
        src = _text()
        self.assertIn('OUT_DIR = os.path.join("output", "c133_l1_probe_7b")', src)
        self.assertNotIn("c132_l1_probe2", src)
        self.assertNotIn("c131_l1_probe", src)

    def test_11_risk_register_is_complete_and_unique(self):
        r = _load(CRIT)["risk_register"]
        ids = [x["id"] for x in r]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids, ["R%d" % i for i in range(1, len(ids) + 1)])
        for x in r:
            self.assertTrue(x["risk"].strip())
            self.assertTrue(x["handling"].strip())
            self.assertTrue(x["residual"].strip())

    def test_12_decision_tree_is_preregistered(self):
        d = _load(CRIT)["decision_tree"]
        self.assertTrue(d["prewritten_before_running"])
        self.assertIn("不得改判", d["gate"])
        self.assertIn("no_post_hoc_relaxation", d)
        self.assertEqual({b["verdict"] for b in d["branches"]}, VERDICTS - {"INVALID"})

    def test_13_no_billing_fabrication_and_no_engine_change(self):
        h = _load(CRIT)["hard_rules"]
        for k in ("no_config_change", "no_routing_rule_change", "no_expert_logic_change",
                  "no_engine_change", "no_write_back_to_manuscript"):
            self.assertTrue(h[k], k)
        self.assertIn("账单记 0", h["no_billing_fabrication"])
        self.assertIn("逐字相同", h["apparatus_must_match_c132"])

    def test_14_artifacts_match_criteria(self):
        if not (os.path.exists(RUNLOG) and os.path.exists(SUM)):
            self.skipTest("工件未生成")
        crit, log, s = _load(CRIT), _load(RUNLOG), _load(SUM)
        self.assertEqual(log["meta"]["criteria_hash"], crit["criteria_hash"])
        self.assertEqual(s["criteria_hash"], crit["criteria_hash"])
        self.assertEqual(log["meta"]["model"], "qwen2.5:7b")
        self.assertEqual(len(log["records"]), crit["sample"]["pack_count_expected"])
        packs = [r["pack"] for r in log["records"]]
        self.assertEqual(len(packs), len(set(packs)))
        for r in log["records"]:
            self.assertIn("schema", r)
            self.assertIn("format_valid", r["schema"])
            if not r["schema"].get("format_valid") and not r["schema"].get("api_error"):
                self.assertIn("invalid_reason", r["schema"])
        self.assertEqual(set(s["arm_schema"]["evidence_source_mix"]), SOURCES)

    def test_15_summary_is_self_consistent(self):
        if not os.path.exists(SUM):
            self.skipTest("工件未生成")
        s = _load(SUM)
        self.assertIn(s["verdict"], VERDICTS)
        A = s["arm_schema"]
        # 裁决必须能被工件复算出来，不得手写
        if s["verdict"] == "INVALID":
            self.assertFalse(all(g["ok"] for g in s["validity_gates"]))
        self.assertEqual(s["constraint_enforced_among_valid"],
                         A["self_consistent_rate_among_valid"] == 1.0)
        self.assertEqual(s["cost"]["billed_amount"], 0)
        self.assertTrue(s["cost"]["local_inference"])
        self.assertIn("不适用", s["verdict_rule"]["require_constraint_gain"])
        self.assertEqual(s["pack_count"], 33)

    def test_16_probe_does_not_reimplement_judgement(self):
        """判定口径只许有一份：本文件不得出现自写的证据比对/循环检测逻辑。"""
        src = _text()
        for bad in ("def evidence_kind", "def classify_evidence", "def detect_loop",
                    "def validate(", "def parse_envelope", "MIN_EVIDENCE_CHARS ="):
            self.assertNotIn(bad, src)


if __name__ == "__main__":
    unittest.main()
