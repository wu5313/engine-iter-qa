# -*- coding: utf-8 -*-
r"""一次性冻结 C100 判据：扩样 ≥30 章逐章贡献度审计 + 零贡献降级。"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "c100_expert_contribution_30ch_criteria.json")


def compute_criteria_hash(data):
    d = dict(data or {})
    d.pop("criteria_hash", None)
    return hashlib.sha256(json.dumps(d, ensure_ascii=False, sort_keys=True,
                                     default=str).encode("utf-8")).hexdigest()


data = {
    "schema_version": "1.0",
    "criteria_id": "C100-ITER-expert-contribution-30ch",
    "status": "locked_before_running",
    "locked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    "change_id": "C100-ITER",
    "hash_rule": "sha256(json.dumps(fields_excluding_criteria_hash, ensure_ascii=False, sort_keys=True, default=str))",
    "scope": {
        "user_instruction": "扩大样章大于30章再跑（逐章贡献度审计，零贡献降为按需路由）",
        "user_decision_on_scope": "用户选「用玄幻正文+demo台账跑30章」；审计结论须标注台账正文不匹配噪音局限",
        "no_model_call": True,
        "no_network": True,
        "frozen_baseline_untouched": "engine/ 与 PROD1 备份不改",
        "mode": "offline_batch_run_then_read_only_audit",
    },
    "sample": {
        "chapter_source": "output/c087_xuanhuan_corpus/chapters/第00NN章.md",
        "chapter_numbers": list(range(31, 61)),
        "chapter_count": 30,
        "ledger_dir": "demo/ledger",
        "out_dir": "output/c100_expert_samples",
        "probe_chapter": 31,
        "probe_result": {"rc": 2, "findings": 4, "report_produced": True, "elapsed_sec": 27},
        "noise_limitation": "demo台账含言情超期伏笔等数据，与玄幻正文不匹配；E4等专家会每章报同类台账finding，贡献度偏台账噪音，须在结论标注，不得据此把专家当真实稳定贡献",
    },
    "audit": {
        "script": "audit_expert_contribution.py",
        "data_source": "report_C*.md 表格「专家」列",
        "expert_id_pattern": "E\\d+|G\\d+|RG",
        "unit": "chapter_count_with_finding（产生过≥1条 finding 的独立章数）",
        "root": "output/c100_expert_samples",
        "baseline_experts": ["E1", "E2", "E4", "E5", "E11"],
        "dedup": "诊断副本按章号去重",
    },
    "downgrade_decision_tree": {
        "min_chapters_for_downgrade": 30,
        "rule": "独立章数>=30 且某 baseline 专家在全部章 0 章产出 finding → 降为按需路由（从 baseline_experts 移除并加入某 routing_rule.activate）",
        "zero_contribution_experts": "依据实测报告确定；样本内零贡献且满足门槛才降级",
        "on_sample_sufficient": "apply_downgrade_for_zero_contribution_only",
        "noise_guard": "因台账不匹配噪音而被判为有贡献的专家（如E4），不得当作真实稳定贡献；降级只针对确实0章产出的专家",
        "require_user_confirm": "降级改 config 属质量门禁变更，须在报告中列明并执行；判据已授权本轮按数据降级",
    },
    "regression_baseline": {
        "demo": "7 findings / 6 工单 / rc=2 / 预算正常 / 闭环一致",
        "full_unittest": 208,
        "frozen_common_files": 221,
        "frozen_diff": 0,
        "must_not_change": ["demo 发现/拦截/退出码", "engine/PROD1 221 文件"],
    },
    "decision_tree": {
        "prewritten_before_running": True,
        "PASS": "30章全部产出报告；审计产出逐章贡献数据；零贡献专家按决策树降级；回归基线不变；噪音局限已标注",
        "FAIL": "任一项未达成（含章数不足30、报告缺失、回归漂移），如实记录不回填通过",
        "no_post_hoc_relaxation": "不得事后放宽门槛、改判据或把噪音当真实贡献",
    },
    "decision_labels": ["PASS", "FAIL"],
}

data["criteria_hash"] = compute_criteria_hash(data)
with io.open(OUT, "w", encoding="utf-8") as f:
    f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
print("[freeze] criteria_hash=%s" % data["criteria_hash"])
print("[freeze] written=%s" % OUT)
import token_length_guide as tlg
loaded = tlg.load_criteria(OUT)
print("[freeze] reload OK change_id=%s chapters=%d" % (
    loaded["change_id"], loaded["sample"]["chapter_count"]))
