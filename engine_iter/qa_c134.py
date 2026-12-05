# -*- coding: utf-8 -*-
"""C134-ITER 守护：minLength 进语法层、located 并列、V4 不改。

CI 无 ollama、无模型，本文件**不调用任何模型**，只做可离线核验：
1. 判据自洽（criteria_hash 可复算）、修订只发生在首次有效运行之前
2. 及格线与 C132/C133 逐字相同（0.90 / 0.80 / (0,1) / 0.20）——「修装置不是修门槛」
3. **V4 不改**：仍全量 33/33，只把复跑改走 call_full
4. 两臂齐全且 A 为唯一主判对象；B 臂不参与决策树
5. located_rate 与 no_problem_finding_rate 在判据里明写「不进门槛」
6. no_problem 必须做否定前缀排除（否则「未交代清楚」被误计）
7. minLength 只落在 evidence 上，判定函数仍全部复用 base
8. 工件与判据一致（无工件时跳过）
"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CRIT = os.path.join(HERE, "c134_7b_minlen_criteria.json")
CRIT_C133 = os.path.join(HERE, "c133_7b_probe_criteria.json")
CRIT_C132 = os.path.join(HERE, "c132_l1_probe2_criteria.json")
PROBE = os.path.join(HERE, "c134_l1_probe_7b_minlen.py")
OUT = os.path.join(HERE, "output", "c134_l1_probe_7b_minlen")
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


class T134(unittest.TestCase):

    def test_01_criteria_hash_is_self_consistent(self):
        d = _load(CRIT)
        self.assertEqual(d["criteria_hash"], _sha256(d))
        self.assertEqual(d["status"], "locked_before_running")
        self.assertEqual(len(d["revisions"]), 1)
        self.assertIn("有效运行之前", d["revisions"][0]["when"])
        self.assertIn("不是事后放宽", d["revisions"][0]["discipline"])

    def test_02_thresholds_are_identical_to_c133_and_c132(self):
        c134, c133, c132 = _load(CRIT), _load(CRIT_C133), _load(CRIT_C132)
        for v in ("L1_DIRECT_OK", "L1_FORMAT_UNSTABLE", "L1_EVIDENCE_WEAK"):
            self.assertEqual(_nums(_branch(c134, v)["when"]),
                             _nums(_branch(c133, v)["when"]), v)
            self.assertEqual(_nums(_branch(c134, v)["when"]),
                             _nums(_branch(c132, v)["when"]), v)
        self.assertEqual(_nums(_gate(c134, "V5")["rule"]), _nums(_gate(c132, "V5")["rule"]))
        self.assertEqual([g["id"] for g in c134["validity_gates"]], ["V1", "V2", "V3", "V4", "V5"])

    def test_03_v4_is_not_relaxed(self):
        """用户明确「V4 不改」：仍是全量 33/33；本轮只改复跑的记录方式。"""
        rule = _gate(_load(CRIT), "V4")["rule"]
        self.assertIn("全量 33 包", rule)
        self.assertIn("33/33", rule)
        self.assertIn("门槛不变", rule)
        self.assertIn("call_full", rule)
        self.assertIn("V4 不改", _load(CRIT)["hard_rules"]["thresholds_untouched"])

    def test_04_two_arms_with_single_subject(self):
        d = _load(CRIT)
        self.assertEqual(d["sample"]["arms"], ["schema_minlen8", "schema_c133"])
        self.assertIn("主判对象", d["decision_tree"]["subject_arm"])
        self.assertIn("不参与裁决", d["decision_tree"]["subject_arm"])
        self.assertIn("why_two_arms_this_time", d["design"])
        self.assertIn("跨轮比较不可用", d["design"]["why_two_arms_this_time"])

    def test_05_side_metrics_do_not_gate(self):
        d = _load(CRIT)
        self.assertIn("不进任何门", d["design"]["located_metric"]["threshold"])
        self.assertIn("门槛仍用严格口径", d["design"]["located_metric"]["threshold"])
        self.assertIn("不进任何门", d["design"]["no_problem_metric"]["threshold"])
        for b in d["decision_tree"]["branches"]:
            self.assertNotIn("located", b["when"])
            self.assertNotIn("no_problem", b["when"])

    def test_06_no_problem_excludes_negation(self):
        """口径必须能区分「未交代清楚」（问题）与「已交代清楚」（无问题）。"""
        import c134_l1_probe_7b_minlen as c134
        cases = [("倒叙与顺叙切换未交代清楚", False),
                 ("倒叙与顺叙切换已交代清楚", True),
                 ("时间线前后不一致", False),
                 ("时间线前后一致", True),
                 ("本章无明显反派洗白情节", True),
                 ("后续情节中未发现明显的时间跳跃", True),
                 ("证据不足", False)]
        for s, want in cases:
            self.assertEqual(c134.is_no_problem(s), want, s)
        self.assertIn("否定前缀排除", _load(CRIT)["design"]["no_problem_metric"]["definition"])

    def test_07_minlength_only_on_evidence(self):
        src = _text()
        self.assertIn('it["properties"]["evidence"] = {"type": "string", "minLength": n}', src)
        self.assertIn("schema_minlen(8)", src)
        self.assertIn("copy.deepcopy(base.SCHEMA)", src)
        # 不许在 C134 里重写跨字段结构：只能从 base.SCHEMA 深拷贝后改一处
        self.assertNotIn("SCHEMA = {", src)
        self.assertNotIn('s["anyOf"] =', src)

    def test_08_probe_reuses_judgement(self):
        src = _text()
        self.assertIn("import c132_l1_probe as base", src)
        self.assertIn("import c133_l1_probe_7b as c133", src)
        self.assertIn("c133.call_full(", src)
        for bad in ("def evidence_kind", "def classify_evidence", "def detect_loop",
                    "def validate(", "def parse_envelope", "MIN_EVIDENCE_CHARS ="):
            self.assertNotIn(bad, src)

    def test_09_precheck_is_recorded(self):
        p = _load(CRIT)["design"]["apparatus_precheck"]
        self.assertIn("真正强制执行", p["conclusion"])
        self.assertIn("40", p["P5c"])
        self.assertIn("补足引文", p["conclusion"])
        # 预检必须写明它为什么必要（allOf 前例）
        self.assertIn("allOf", p["why"])

    def test_10_risk_register_complete(self):
        r = _load(CRIT)["risk_register"]
        ids = [x["id"] for x in r]
        self.assertEqual(ids, ["R%d" % i for i in range(1, len(ids) + 1)])
        joined = json.dumps(r, ensure_ascii=False)
        self.assertIn("title/detail", joined)
        self.assertIn("残余", joined)

    def test_11_cannot_conclude_guards(self):
        joined = "\n".join(_load(CRIT)["cannot_conclude"])
        for frag in ("C062", "宣称解封", "8 包旧契约", "约束增益", "定位坐标是对的",
                     "no_problem_finding_rate", "外推到"):
            self.assertIn(frag, joined)

    def test_12_artifacts_match_criteria(self):
        if not (os.path.exists(RUNLOG) and os.path.exists(SUM)):
            self.skipTest("工件未生成")
        crit, log, s = _load(CRIT), _load(RUNLOG), _load(SUM)
        self.assertEqual(log["meta"]["criteria_hash"], crit["criteria_hash"])
        self.assertEqual(s["criteria_hash"], crit["criteria_hash"])
        self.assertEqual(log["meta"]["model"], "qwen2.5:7b")
        self.assertEqual(log["meta"]["arms"], crit["sample"]["arms"])
        self.assertEqual(len(log["records"]), crit["sample"]["pack_count_expected"])
        packs = [r["pack"] for r in log["records"]]
        self.assertEqual(len(packs), len(set(packs)))
        for r in log["records"]:
            for arm in crit["sample"]["arms"]:
                self.assertIn(arm, r)
                self.assertIn("format_valid", r[arm])

    def test_13_summary_shape(self):
        if not os.path.exists(SUM):
            self.skipTest("工件未生成")
        s = _load(SUM)
        self.assertIn(s["verdict"], VERDICTS)
        self.assertEqual(s["pack_count"], 33)
        for arm in ("arm_schema_minlen8", "arm_schema_c133"):
            self.assertEqual(set(s[arm]["evidence_source_mix"]), SOURCES)
            self.assertIn("located_rate", s[arm])
            self.assertIn("no_problem_finding_rate", s[arm])
            self.assertIn("evidence_len_stats", s[arm])
        self.assertEqual(s["cost"]["billed_amount"], 0)
        self.assertIn("不进门槛", s["verdict_rule"]["located_rate"])
        if s["verdict"] == "INVALID":
            self.assertFalse(all(g["ok"] for g in s["validity_gates"]))

    def test_14_delta_has_both_directions(self):
        if not os.path.exists(SUM):
            self.skipTest("工件未生成")
        d = _load(SUM)["delta_A_minus_B"]
        for k in ("format_valid_rate", "abstain_rate", "evidence_hit_rate",
                  "located_rate", "no_problem_finding_rate", "truncated_rate"):
            self.assertIn(k, d)


if __name__ == "__main__":
    unittest.main()
