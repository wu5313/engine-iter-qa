# -*- coding: utf-8 -*-
"""C131-ITER 守护：L1 最小能力探针的判据与落工件一致性。

CI 无 ollama、无模型，故本文件**不调用任何模型**，只做三类可离线核验的事：
1. 判据自洽：criteria_hash 可复算、阈值与 revision 声明一致、风险登记项数与编号连续
2. 装置契约：三态信封、最小证据长度、分源类目、V1—V5 门与四分支裁决都在
3. 工件一致：若 output/c131_l1_probe/ 已落盘，则其 criteria_hash 必须等于判据文件，
   裁决必须是四分支之一或 INVALID，且 cost 必须记 0（本地推理无计费）且不得伪造 usage

纪律：不声称 1B 能力、不读成 C062 解封；本文件只守护口径，不产出结论。
"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CRIT = os.path.join(HERE, "c131_l1_probe_criteria.json")
PROBE = os.path.join(HERE, "c131_l1_probe.py")
SUM = os.path.join(HERE, "output", "c131_l1_probe", "probe_summary.json")

VERDICTS = {"L1_DIRECT_OK", "L1_CANDIDATE_ONLY", "L1_FORMAT_UNSTABLE",
            "L1_EVIDENCE_WEAK", "INVALID"}
SOURCES = {"body", "ledger", "instruction", "vacuous", "none"}


def _load(p=CRIT):
    with io.open(p, encoding="utf-8") as f:
        return json.load(f)


def _text(p=PROBE):
    with io.open(p, encoding="utf-8") as f:
        return f.read()


def _sha256(d):
    payload = {k: v for k, v in d.items() if k != "criteria_hash"}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                     default=str).encode("utf-8")).hexdigest()


class T131(unittest.TestCase):

    def test_01_criteria_hash_is_self_consistent(self):
        d = _load()
        assert d["criteria_hash"] == _sha256(d), "criteria_hash 不可复算，判据被改过"

    def test_02_thresholds_match_frozen_literals(self):
        """及格线在判据与执行器里必须同一组数字，改一处就是事后放宽。"""
        d, src = _load(), _text()
        assert d["decision_tree"]["branches"][0]["when"].find("0.90") >= 0
        assert d["decision_tree"]["branches"][0]["when"].find("0.80") >= 0
        assert "0.90" in src and "0.80" in src
        assert '0.0 < A["abstain_rate"] < 1.0' in src
        assert '0.20' in src, "V5 截断率门限缺失"

    def test_03_revisions_are_apparatus_only(self):
        d = _load()
        revs = d.get("revisions") or []
        assert [r["revision"] for r in revs] == sorted(r["revision"] for r in revs)
        for r in revs:
            assert r.get("semantics_unchanged") is True, "revision %s 改了语义" % r["revision"]
            assert r.get("evidence"), "revision %s 缺实测依据" % r["revision"]
        last = revs[-1]["thresholds_untouched"]
        assert last["format_valid_rate_min"] == 0.90
        assert last["evidence_hit_rate_min"] == 0.80
        assert last["truncated_rate_max"] == 0.20

    def test_04_risk_register_is_complete_and_numbered(self):
        rs = _load()["risk_register"]
        assert len(rs) == 20, "风险登记项数变了：%d" % len(rs)
        assert [r["id"] for r in rs] == ["R%d" % i for i in range(1, 21)]
        for r in rs:
            assert r.get("handling"), "%s 无处置" % r["id"]
            assert "residual" in r, "%s 未声明残余风险" % r["id"]
        residual = [r["id"] for r in rs if "残余风险" in (r.get("residual") or "")]
        assert set(residual) >= {"R8", "R15"}, "根本残余风险（相关性/R8、样本量/R15）不得删除"

    def test_05_measurement_contract_is_three_state_and_declares_deviation(self):
        mc = _load()["design"]["measurement_contract"]
        for s in ("findings", "no_finding", "insufficient"):
            assert s in mc["envelope"]
        assert "不得当作生产契约变更" in mc["note"], "三态信封必须显式声明为偏离"
        d = _load()
        assert d["not_authorized"]["change_production_contract"] is True

    def test_06_validity_gates_are_v1_to_v5(self):
        g = [x["id"] for x in _load()["validity_gates"]]
        assert g == ["V1", "V2", "V3", "V4", "V5"]

    def test_07_decision_tree_has_four_branches_and_no_relaxation(self):
        dt = _load()["decision_tree"]
        vs = [b["verdict"] for b in dt["branches"]]
        assert set(vs) == {"L1_DIRECT_OK", "L1_CANDIDATE_ONLY",
                           "L1_FORMAT_UNSTABLE", "L1_EVIDENCE_WEAK"}
        assert dt.get("no_post_hoc_relaxation"), "缺『不事后放宽』声明"
        assert dt.get("prewritten_before_running") is True

    def test_08_executor_declares_min_evidence_and_source_classes(self):
        """revision 4 的最小证据长度与 revision 3 的分源类目必须都在执行器里。"""
        src = _text()
        assert "MIN_EVIDENCE_CHARS" in src
        assert re.search(r"MIN_EVIDENCE_CHARS\s*=\s*8\b", src)
        for s in SOURCES:
            assert '"%s"' % s in src, "分源类目缺 %s" % s
        assert "ledger_span" in src, "台账 JSON span 未切分则分源失真"

    def test_09_executor_writes_only_inside_its_own_output_dir(self):
        """opt-in 隔离：不得写正文、不得写 engine/config/台账。"""
        src = _text()
        assert 'OUT_DIR = os.path.join("output", "c131_l1_probe")' in src
        assert "note_not_signature" in src
        bad = re.findall(r'open\([^)]*"w"[^)]*\)', src)
        for b in bad:
            assert "root" in b or "log_path" in b, "发现可疑写路径：%s" % b

    def test_10_v1_is_strict_not_bypassable_by_max_packs(self):
        """V1 必须要求 33 包齐全，不能用 --max-packs 小样本冒充完整样本。"""
        src = _text()
        assert 'n == crit["sample"]["pack_count_expected"]' in src
        assert "both_arms" in src

    def test_11_no_findings_is_not_evidence_weak(self):
        """全程 0 条 findings 时命中率无定义，不得判成「有结论但引用不可核验」。"""
        src = _text()
        assert "have_findings" in src
        assert "no_findings_at_all" in src

    def test_12_summary_matches_criteria_when_present(self):
        if not os.path.exists(SUM):
            return  # CI 干净克隆里若无工件则跳过；有工件时必须一致
        s, d = _load(SUM), _load()
        assert s["criteria_hash"] == d["criteria_hash"], "工件与当前判据脱钩"
        assert s["verdict"] in VERDICTS
        assert s["cost"]["billed_amount"] == 0
        assert "不得伪造" in s["cost"]["note"]
        assert set(s["arm_schema"]["evidence_source_mix"]) == SOURCES
        assert len(s["validity_gates"]) == 5

    def test_13_summary_never_claims_unblock_or_accuracy(self):
        if not os.path.exists(SUM):
            return
        s = _load(SUM)
        # 只看「正文」，不看禁令段：cannot_conclude 里本来就写着「不能当作 C062 解封」，
        # 那是禁令本身，把它当违规会让守卫变成反向陷阱。
        body = {k: v for k, v in s.items() if k != "cannot_conclude"}
        blob = json.dumps(body, ensure_ascii=False)
        for banned in ("解封", "C062 已", "准确率="):
            assert banned not in blob, "工件正文出现越界结论：%s" % banned
        assert any("不能声称" in c for c in s["cannot_conclude"])
        assert any("C062" in c and "解封" in c for c in s["cannot_conclude"]), \
            "boundary 段必须显式保留 C062 不解封的禁令"
