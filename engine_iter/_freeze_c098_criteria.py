# -*- coding: utf-8 -*-
r"""一次性冻结 C098 成本闸门优化判据：运行前锁定阈值取值依据与回归基线。"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "c098_cost_gate_criteria.json")


def compute_criteria_hash(data):
    d = dict(data or {})
    d.pop("criteria_hash", None)
    return hashlib.sha256(json.dumps(d, ensure_ascii=False, sort_keys=True,
                                     default=str).encode("utf-8")).hexdigest()


data = {
    "schema_version": "1.0",
    "criteria_id": "C098-ITER-cost-gate-and-moe-observability",
    "status": "locked_before_running",
    "locked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    "change_id": "C098-ITER",
    "hash_rule": "sha256(json.dumps(fields_excluding_criteria_hash, ensure_ascii=False, sort_keys=True, default=str))",
    "scope": {
        "items": [
            "①启用成本代理限额 cost_limit_per_chapter=60000",
            "②建立 model_baseline.json 基线快照",
            "③baseline 专家贡献度只读审计（不动配置）",
            "④路由激活→执行闭环差集断言",
            "⑤dashboard 标注 api 热备未启用",
            "⑥A/B 口径边界文档化",
        ],
        "user_authorized": "按建议逐一执行（2026-12-05）",
        "gate_change": "additive_only; 成本闸门为新增可审计闸门，不削弱 R1-R15",
        "cost_limit_user_decision": "用户选 60000（实测峰值 20121 的约 3 倍，宽松兜底）",
        "expert_sparse_user_decision": "用户选只审计不动配置；baseline_experts 不改",
        "no_model_call": True,
        "no_network": True,
        "no_baseline_engine_change": True,
        "frozen_baseline_untouched": "engine/ 与 PROD1 备份不改",
    },
    "cost_threshold_evidence": {
        "sample_chapters": 3,
        "per_chapter_max_tokens": 20121,
        "per_chapter_median_tokens": 1846,
        "chosen_limit": 60000,
        "ratio_to_peak": 2.982,
        "ledger_records": 34,
        "ledger_total_tokens": 23679,
        "sha256": "3e3155b91dac34cc642898c2e101df9aac30be9b9e3d379bba7bf1e628f85560",
        "note": "仅 3 章样本，阈值宽松兜底；后续用更多真实章数据再收紧，不伪造精确阈值",
    },
    "regression_baseline": {
        "demo_chapter": "8 findings / 3 blocks / rc=2",
        "full_unittest_baseline": 186,
        "frozen_common_files": 221,
        "frozen_diff": 0,
        "must_not_change": ["demo findings 数", "demo 拦截数", "demo 退出码", "engine/PROD1 221 文件"],
    },
    "item_criteria": {
        "①": {
            "config_field": "moe_scheduler.cost_limit_per_chapter",
            "value": 60000,
            "check_function": "cost_ledger.check",
            "no_false_positive": "demo 章（无账单记录）与真实章 max=20121 均不得被 block",
            "unit_note": "check 用 total_tokens 优先、否则 chars；单位口径须与配置注释一致",
        },
        "②": {
            "file": "model_baseline.json",
            "before": "check=absent / ok=true",
            "after": "check=match / ok=true；篡改受监视配置段后 changed 非空且 strict 下 ok=false",
            "watched_sections": ["model_tiers", "experts", "quality_rules", "routing_rules",
                                 "baseline_experts", "context", "hybrid_retrieval",
                                 "semantic_vector", "temporal_kg", "moe_scheduler"],
        },
        "③": {
            "mode": "read_only_audit",
            "output": "审计脚本+报告；baseline_experts 配置零改动",
            "must_not_change": ["config.baseline_experts", "config.routing_rules"],
        },
        "④": {
            "name": "路由激活→执行闭环差集断言",
            "closed_loop": "plan.experts.active vs 实际执行清单差集非空即 critical",
            "fail_closed": "无法判定执行清单时显式标注未执行，不得静默判通过",
        },
        "⑤": {
            "dashboard": "显式标注 model_router 热备在 workbuddy 模式下未启用",
            "must_not_mislead": "不得让读者误以为有 api 容灾能力",
        },
        "⑥": {
            "doc": "ab_log 运行A/B（只记录不判定） vs C系列隔离实验A/B（冻结判据自动判定）边界",
        },
    },
    "decision_tree": {
        "prewritten_before_running": True,
        "PASS": "六项全部达成且回归基线不变、冻结基线差异0",
        "FAIL": "任一项未达成或回归基线漂移，如实记录，不回填通过",
        "no_post_hoc_relaxation": "不得事后改阈值/判据粉饰",
    },
    "decision_labels": ["PASS", "FAIL"],
}

data["criteria_hash"] = compute_criteria_hash(data)
with io.open(OUT, "w", encoding="utf-8") as f:
    f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
print("[freeze] criteria_hash=%s" % data["criteria_hash"])
print("[freeze] written=%s" % OUT)

# 自洽校验
import token_length_guide as tlg
loaded = tlg.load_criteria(OUT)
print("[freeze] reload OK change_id=%s" % loaded["change_id"])
