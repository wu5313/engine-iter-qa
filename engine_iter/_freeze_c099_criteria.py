# -*- coding: utf-8 -*-
r"""一次性冻结 C099 判据：成本阈值 25000 + 逐章贡献度审计（数据驱动降级）。"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "c099_cost_and_expert_criteria.json")


def compute_criteria_hash(data):
    d = dict(data or {})
    d.pop("criteria_hash", None)
    return hashlib.sha256(json.dumps(d, ensure_ascii=False, sort_keys=True,
                                     default=str).encode("utf-8")).hexdigest()


data = {
    "schema_version": "1.0",
    "criteria_id": "C099-ITER-cost-25000-and-expert-contribution-audit",
    "status": "locked_before_running",
    "locked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    "change_id": "C099-ITER",
    "hash_rule": "sha256(json.dumps(fields_excluding_criteria_hash, ensure_ascii=False, sort_keys=True, default=str))",
    "scope": {
        "user_instruction": "成本60000太高改25000（余量不够再加）；baseline做逐章贡献度审计，零贡献的降为按需路由，不拍脑袋删",
        "user_question": "C097接入后的适配1-6项是否都修复完——答复：C098六项均已落地通过198/198，本轮C099按新要求调整①③并重做③",
        "item_1": "cost_limit_per_chapter 60000→25000 并验证不误伤真实章",
        "item_3": "逐章 finding 贡献度审计（多少章实际产生 finding），数据驱动降级 baseline→按需路由",
        "gate_change": "成本阈值收紧为 additive 强化；专家降级受样本充分性门禁约束",
        "no_model_call": True,
        "no_network": True,
        "frozen_baseline_untouched": "engine/ 与 PROD1 备份不改",
    },
    "cost_threshold": {
        "old": 60000,
        "new": 25000,
        "user_decision": "用户明确 60000 太高改 25000，免得超预算太多，不够再加",
        "measured": {"ch01_tokens": 20121, "ch02_tokens": 1846, "ch08_tokens": 1712,
                     "max": 20121, "ratio_new_to_peak": 1.243},
        "must_not_false_positive": ["ch01", "ch02", "ch08", "demo(空账本)"],
        "must_block_over_limit": True,
    },
    "expert_contribution_audit": {
        "mode": "read_only_per_chapter_finding_count",
        "data_source": "report_C*.md 表格的「专家」列（E/G 编号）",
        "unit": "chapter_count_with_finding（多少章实际产生 finding）",
        "baseline_experts": ["E1", "E2", "E4", "E5", "E11"],
        "available_chapters": 3,
        "measured_sample": {
            "E1": {"chapters": 1}, "E2": {"chapters": 3}, "E4": {"chapters": 1},
            "E5": {"chapters": 0}, "E11": {"chapters": 0},
        },
        "sample_note": "仅 3 章独立产物（ch1/ch2/ch8）；ch1/ch2 与 ch8 的专家集合差异大，疑似不同时期配置，不得据小样本断定长期零贡献",
        "downgrade_decision_tree": {
            "min_chapters_for_downgrade": 30,
            "rule": "仅当可用独立章数 >= 30 且某 baseline 专家在其中 0 章产生 finding，才降为按需路由（从 baseline_experts 移除并加入某 routing_rule.activate）",
            "on_insufficient_sample": "fail_closed_keep_config：样本不足则只产出候选清单与报告，不改 config.baseline_experts/routing_rules",
            "no_patch_head": "不得拍脑袋删；不得把小样本零出现当作长期零贡献",
        },
        "expected_this_run": "available=3 < 30 → 不改配置；产出报告+候选清单（E5/E11 零出现、E1/E4(ch8-only)）供用户积累数据后决策",
    },
    "regression_baseline": {
        "demo": "7 findings / 6 工单 / rc=2 / 预算正常",
        "full_unittest": 198,
        "frozen_common_files": 221,
        "frozen_diff": 0,
        "must_not_change": ["demo 发现/拦截/退出码", "engine/PROD1 221 文件", "config.baseline_experts（本轮样本不足不改）"],
    },
    "decision_tree": {
        "prewritten_before_running": True,
        "PASS": "成本阈值=25000且不误伤真实章且超限可拦截；审计脚本产出逐章贡献报告；样本不足时配置零改动；回归基线不变",
        "FAIL": "任一项未达成，如实记录不回填通过",
        "no_post_hoc_relaxation": "不得事后放宽阈值或把小样本结论当作长期零贡献",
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
print("[freeze] reload OK change_id=%s" % loaded["change_id"])
