# -*- coding: utf-8 -*-
"""C108-ITER 变异探针 QA：判据冻结、产物字段、对照组有效性与可复跑性。

不新增业务断言来 kill 变异体；kill 判定完全来自既有 oracle 的 pytest 退出码。
运行：python -m pytest qa_mutation_probe.py -q
"""
from __future__ import unicode_literals

import io
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import c108_mutation_probe as probe  # noqa: E402
import token_length_guide  # noqa: E402

CRITERIA_FP = os.path.join(HERE, "c108_mutation_probe_criteria.json")
REPORT_FP = os.path.join(HERE, "output", "mutation", "mutation_report.json")


def _report():
    with io.open(REPORT_FP, encoding="utf-8") as f:
        return json.load(f)


def _criteria():
    return token_length_guide.load_criteria(CRITERIA_FP)


def test_01_criteria_locked_before_running_and_hash_verified():
    """判据必须运行前锁定、哈希自洽、门槛 0.80、算子/oracle 清单完整。"""
    c = _criteria()
    assert c["status"] == "locked_before_running"
    assert c["criteria_hash"] == token_length_guide.compute_criteria_hash(c)
    assert c["kill_rate_threshold"] == 0.8
    assert {op["id"] for op in c["mutation_operators"]} == {
        "COMPARE_FLIP", "BOOL_FLIP", "CONST_SWAP", "BRANCH_DELETE"}
    assert {o["file"] for o in c["oracles"]} == set(probe.ORACLES)
    assert len(c["target_functions"]) >= 9


def test_02_original_sources_sha256_unchanged():
    """原源码 SHA256 与冻结判据、报告前后快照四方一致。"""
    c = _criteria()
    r = _report()
    actual = probe._target_hashes()
    assert actual == c["source_sha256"]
    assert r["source_sha256_before"] == actual
    assert r["source_sha256_after"] == actual
    assert r["original_source_sha256_unchanged"] is True


def test_03_report_attribution_and_method_fields_complete():
    """产物归因完整：绝对路径、解释器、平台、时间、判据哈希与方法。"""
    c = _criteria()
    r = _report()
    a = r["attribution"]
    for key in ("engine_path", "python_version", "python_executable", "platform",
                "executed_at", "criteria_hash", "command"):
        assert a.get(key), "产物缺归因字段 %s" % key
    assert os.path.isabs(a["engine_path"])
    assert os.path.normcase(a["engine_path"]) == os.path.normcase(HERE)
    assert a["criteria_hash"] == r["criteria_hash"] == c["criteria_hash"]
    assert r["change"] == "C108-ITER"
    assert r["method"]["oracles"] == list(probe.ORACLES)
    assert r["method"]["kill_definition"] == c["kill_definition"]


def test_04_baseline_and_three_controls_valid():
    """有效性对照：baseline 全绿、强变异 killed、弱变异 survived。"""
    r = _report()
    assert not r["baseline"]["killers"]
    assert all(x["returncode"] == 0 for x in r["baseline"]["oracle_results"])
    controls = r["controls"]
    assert controls["baseline"]["expected"] == "all_oracle_pass"
    assert controls["baseline"]["actual"] == "all_oracle_pass"
    assert controls["strong"]["expected"] == "killed"
    assert controls["strong"]["actual"] == "killed"
    assert "qa_route_exec_closure_failclosed.py" in controls["strong"]["detail"]["killers"]
    assert controls["weak"]["expected"] == "survived"
    assert controls["weak"]["actual"] == "survived"
    assert not controls["weak"]["detail"]["killers"]
    assert r["controls_pass"] is True


def test_05_kill_rate_meets_frozen_threshold():
    """kill_rate 由已落盘明细重算一致，且达到冻结门槛。"""
    c = _criteria()
    r = _report()
    assert r["kill_rate_threshold"] == c["kill_rate_threshold"]
    assert r["total"] == len(r["mutants"]) == len(probe.REAL_MUTANTS)
    assert r["killed"] + r["survived"] == r["total"]
    assert r["kill_rate"] == round(r["killed"] / float(r["total"]), 4)
    assert r["kill_rate"] >= c["kill_rate_threshold"]
    assert r["pass"] is True


def test_06_each_mutant_has_falsifiable_evidence():
    """每个变异体记录目标/算子/前后片段/kill 结果与杀死它的 oracle。"""
    r = _report()
    for m in r["mutants"]:
        assert m["id"] and m["kind"] == "real"
        assert m["target"]["file"] and m["target"]["function"]
        assert m["target"]["line_actual"] > 0
        assert m["operator"] in {
            "COMPARE_FLIP", "BOOL_FLIP", "CONST_SWAP", "BRANCH_DELETE"}
        assert m["before"] and m["after"] and m["before"] != m["after"]
        assert m["status"] in ("killed", "survived")
        if m["status"] == "killed":
            assert m["killers"], "killed 缺杀死它的 oracle：%s" % m["id"]
            assert set(m["killers"]) <= set(probe.ORACLES)
            bad = [x["oracle"] for x in m["oracle_results"]
                   if x["oracle"] in m["killers"] and x["returncode"] == 0]
            assert not bad, "杀死证据与退出码矛盾：%s" % bad


def test_07_live_strong_control_is_killed_in_sandbox():
    """现场复跑强对照：沙箱内 ok=True 必须被既有 oracle 杀死。"""
    rec = probe.probe_single(probe.STRONG_CONTROL, "control")
    assert rec["status"] == "killed"
    assert "qa_route_exec_closure_failclosed.py" in rec["killers"]


def test_08_live_weak_control_survives_in_sandbox():
    """现场复跑弱对照：只改文档字符串必须 survived，证明非一律杀。"""
    rec = probe.probe_single(probe.WEAK_CONTROL, "control")
    assert rec["status"] == "survived"
    assert rec["killers"] == []
