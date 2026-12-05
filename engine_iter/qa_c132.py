# -*- coding: utf-8 -*-
"""C132-ITER 守护：跨字段 schema + 循环抑制 + V4 全量比对的装置契约。

CI 无 ollama、无模型，本文件**不调用任何模型**，只做可离线核验：
1. 判据自洽（criteria_hash 可复算）
2. **阈值与 C131 逐字相同**——这是「本轮不是靠放宽及格线通过」的机械证据
3. 预算仍为 512 且判据内附推导；循环抑制参数进判据与执行器
4. 跨字段约束必须是 anyOf 分支（allOf/if-then 已被实测证明静默不生效）
5. V4 必须是全量比对，不得再出现抽样常量
6. 约束生效判据与裁决上限规则存在
7. 落工件与判据一致（无工件时跳过）
"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CRIT = os.path.join(HERE, "c132_l1_probe2_criteria.json")
CRIT_C131 = os.path.join(HERE, "c131_l1_probe_criteria.json")
PROBE = os.path.join(HERE, "c132_l1_probe.py")
SUM = os.path.join(HERE, "output", "c132_l1_probe2", "probe_summary.json")
ABL = os.path.join(HERE, "output", "c132_l1_probe2", "ablation_summary.json")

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


class T132(unittest.TestCase):

    def test_01_criteria_hash_is_self_consistent(self):
        d = _load(CRIT)
        self.assertEqual(d["criteria_hash"], _sha256(d))
        self.assertEqual(d["status"], "locked_before_running")

    def test_02_thresholds_are_identical_to_c131(self):
        """C132 存在的理由是修装置，不是修及格线；阈值必须与 C131 逐字相同。"""
        c132, c131 = _load(CRIT), _load(CRIT_C131)
        gate_ids = lambda c: [g["id"] for g in c["validity_gates"]]
        self.assertEqual(gate_ids(c132), gate_ids(c131))
        # 及格线三处数字同源：0.90 / 0.80 / (0,1)，截断门 0.20 一字未改
        self.assertIn("0.90", c132["decision_tree"]["branches"][0]["when"])
        self.assertIn("0.80", c132["decision_tree"]["branches"][0]["when"])
        dt = json.dumps(c132["decision_tree"], ensure_ascii=False)
        self.assertIn("0 < 弃答率 < 1", dt, "弃答区间 (0,1) 必须以原文形式留在判据里")
        self.assertIn("0.90", c131["decision_tree"]["branches"][0]["when"])
        self.assertIn("0.80", c131["decision_tree"]["branches"][0]["when"])
        # V5 措辞不同（C131「如实记录；>0.20 判 INVALID」/ C132「≤0.20」），
        # 但提取出的数值门槛必须同为 0.20 —— 比措辞更重要的是不变量本身
        def v5_threshold(c):
            rule = [g["rule"] for g in c["validity_gates"] if g["id"] == "V5"][0]
            nums = [float(x) for x in re.findall(r"\d+\.\d+", rule)]
            assert len(set(nums)) == 1, "V5 内出现多个阈值：%s" % nums
            return nums[0]
        self.assertEqual(v5_threshold(c132), 0.20)
        self.assertEqual(v5_threshold(c131), 0.20)
        self.assertEqual(v5_threshold(c132), v5_threshold(c131))

    def test_03_budget_stays_512_with_derivation(self):
        """预算不动（512）：推导写明它已是最大已完成输出 239 的 2.1 倍。"""
        d, src = _load(CRIT), _text()
        bd = d["design"]["budget_derivation"]
        self.assertIn("512", bd["conclusion"])
        self.assertIn("239", bd["measured"])
        self.assertIn("预算不是 C131 截断的成因", bd["conclusion"])
        self.assertIn("self_falsification", bd)
        self.assertRegex(src, r'"num_predict":\s*512\b')

    def test_04_loop_suppression_is_explicit_in_both_sides(self):
        d, src = _load(CRIT), _text()
        self.assertIn("repeat_penalty", d["design"]["loop_suppression"]["fix"])
        self.assertIn("1.0", d["design"]["loop_suppression"]["root_cause"])
        self.assertRegex(src, r'"repeat_penalty":\s*1\.1\b')
        self.assertRegex(src, r'"repeat_last_n":\s*64\b')
        self.assertIn("repeat_penalty", d["design"]["fixed_constants"])

    def test_05_cross_field_uses_anyof_not_allof(self):
        """预检 P4 已证 allOf 被接受却静默不执行；装置必须用 anyOf 分支。"""
        src = _text()
        self.assertIn('"anyOf"', src)
        self.assertNotIn('"allOf"', src)
        self.assertNotIn("if_then", src)
        cf = _load(CRIT)["design"]["schema_cross_field"]
        self.assertIn("anyOf", cf["form_used"])
        self.assertIn("allOf", cf["why_not_if_then"])
        self.assertIn("minItems", cf["form_used"])
        self.assertIn("maxItems", cf["form_used"])

    def test_06_v4_is_full_comparison_not_sampling(self):
        """C131 的 V4 抽 5 包给过假绿；C132 必须全量。"""
        d, src = _load(CRIT), _text()
        v4 = [g for g in d["validity_gates"] if g["id"] == "V4"][0]
        self.assertIn("全量 33 包", v4["rule"])
        self.assertIn("packs", src)
        self.assertNotRegex(src, r"packs\[:5\]")
        self.assertNotIn("[:5]", src.split("def run_main")[1].split("def run_ablation")[0])
        self.assertIn("all_consistent", src)

    def test_07_constraint_enforcement_caps_verdict(self):
        src, d = _text(), _load(CRIT)
        self.assertIn("enforced", src)
        self.assertRegex(src, r'self_consistent_rate"\] == 1\.0')
        self.assertIn("constraint_enforced", src)
        rule = d["design"]["schema_cross_field"]["enforcement_rule"]
        self.assertIn("1.0", rule)
        self.assertIn("L1_CANDIDATE_ONLY", rule)

    def test_08_predicted_outcome_is_pre_registered(self):
        po = _load(CRIT)["predicted_outcome"]
        self.assertTrue(po["pre_registered"])
        self.assertTrue(any("L1_EVIDENCE_WEAK" in x for x in po["expect"]))
        self.assertTrue(any("不触及" in x or "越" in x for x in po["expect"]))

    def test_09_risk_register_is_complete(self):
        rs = _load(CRIT)["risk_register"]
        self.assertEqual(len(rs), 26)
        self.assertEqual([r["id"] for r in rs], ["R%d" % i for i in range(1, 27)])
        ids = {r["id"] for r in rs}
        self.assertTrue({"R21", "R22", "R23", "R24", "R25", "R26"} <= ids,
                        "C131 暴露的新风险必须登记")
        residual = [r["id"] for r in rs if "残余风险" in (r.get("residual") or "")]
        self.assertTrue({"R8", "R15"} <= set(residual))

    def test_10_executor_keeps_min_evidence_and_source_classes(self):
        src = _text()
        self.assertRegex(src, r"MIN_EVIDENCE_CHARS\s*=\s*8\b")
        for s in SOURCES:
            self.assertIn('"%s"' % s, src)
        self.assertIn("ledger_span", src)
        self.assertIn("detect_loop", src)
        self.assertIn("PLACEHOLDER_RE", src)

    def test_11_ablation_sample_comes_from_c131_artifact(self):
        src = _text()
        self.assertIn("c131_truncated_packs", src)
        self.assertIn("c131_l1_probe", src)
        d = _load(CRIT)
        self.assertIn("output/c131_l1_probe/run_log.json", d["sample"]["ablation_source"])
        cc = json.dumps(d["cannot_conclude"], ensure_ascii=False)
        self.assertIn("不能把消融结果当作主裁决依据", cc)

    def test_12_executor_writes_only_inside_its_own_output_dir(self):
        src = _text()
        self.assertIn('OUT_DIR = os.path.join("output", "c132_l1_probe2")', src)
        self.assertIn("note_not_signature", src)
        self.assertTrue(_load(CRIT)["hard_rules"]["no_reuse_of_c131_dir"])

    def test_13_summary_matches_criteria_when_present(self):
        if not os.path.exists(SUM):
            return
        s, d = _load(SUM), _load(CRIT)
        self.assertEqual(s["criteria_hash"], d["criteria_hash"])
        self.assertIn(s["verdict"], VERDICTS)
        self.assertEqual(s["cost"]["billed_amount"], 0)
        self.assertEqual(len(s["validity_gates"]), 5)
        self.assertEqual(set(s["arm_schema"]["evidence_source_mix"]), SOURCES)
        self.assertIn("constraint_enforced", s)
        self.assertEqual(s["determinism"]["checked"], 33, "V4 必须是全量 33 包")

    def test_14_summary_never_claims_unblock_or_accuracy(self):
        if not os.path.exists(SUM):
            return
        s = _load(SUM)
        body = {k: v for k, v in s.items() if k != "cannot_conclude"}
        blob = json.dumps(body, ensure_ascii=False)
        for banned in ("解封", "准确率="):
            self.assertNotIn(banned, blob)
        self.assertTrue(any("C062" in c for c in s["cannot_conclude"]))

    def test_15_ablation_summary_reports_four_cells(self):
        if not os.path.exists(ABL):
            return
        a = _load(ABL)
        self.assertEqual(sorted(a["cells"]), ["b1024_rp10", "b1024_rp11",
                                              "b512_rp10", "b512_rp11"])
        for c, v in a["cells"].items():
            self.assertEqual(v["n"], 15, "消融样本应为 C131 实测截断的 15 包")
