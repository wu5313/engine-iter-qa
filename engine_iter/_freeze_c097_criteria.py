# -*- coding: utf-8 -*-
r"""一次性冻结 C097 接入判据：复用 C096 已验证的 inputs/measurement/pass_conditions，
仅替换 scope/prerequisite/元信息，运行前算 criteria_hash 后原子落盘。判据冻结后本脚本可留档。"""
from __future__ import unicode_literals

import copy
import hashlib
import io
import json
import os
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
C096 = os.path.join(HERE, "c096_sentence_force_criteria.json")
C096_REPORT = os.path.join(HERE, "output", "c096_sentence_force", "s096_report.json")
OUT = os.path.join(HERE, "c097_session_precision_criteria.json")

with io.open(C096, encoding="utf-8-sig") as f:
    c096 = json.load(f)
with io.open(C096_REPORT, "rb") as f:
    report_sha = hashlib.sha256(f.read()).hexdigest()


def compute_criteria_hash(data):
    d = dict(data or {})
    d.pop("criteria_hash", None)
    return hashlib.sha256(json.dumps(d, ensure_ascii=False, sort_keys=True,
                                     default=str).encode("utf-8")).hexdigest()


pc = copy.deepcopy(c096["pass_conditions"])
pc["note"] = ("C097 主链接入：判定阈值沿用 C096 冻结值，本工具只回放只读样本、产独立工件；"
              "gate_change=false / no_rewrite_formal_body=true，不改变 findings/报告/退出码")
pc["gate_change"] = False
pc["no_rewrite_formal_body"] = False

data = {
    "schema_version": "1.0",
    "criteria_id": "C097-ITER-main-chain-session-precision",
    "status": "locked_before_running",
    "locked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    "change_id": "C097-ITER",
    "hash_rule": "sha256(json.dumps(fields_excluding_criteria_hash, ensure_ascii=False, sort_keys=True, default=str))",
    "scope": {
        "change_from_c096": "C096 PASS_CANDIDATE 仅采纳评估；C097 是用户明确授权的独立工具模式主链接入",
        "integration_form": "standalone_explicit_cli_tool",
        "change_to_generation": "none; read-only replay of already-generated samples",
        "target_project": "言情真实语料·会话模型生成结果级长度/结构精度（主链显式工具）",
        "main_chain_integration": True,
        "enabled_by": "explicit_cli_only: --session-precision <samples.jsonl>",
        "default_off": True,
        "gate_change": False,
        "billing_change": False,
        "no_rewrite_formal_body": True,
        "runtime_change": False,
        "local_model_calls": 0,
        "generator": "none",
        "model_training": False,
        "training_or_finetune": False,
        "token_claim": "generation_result_level_precision_not_logits_processor",
        "judge_separation": "生成方不参与判定；engine_iter 脚本独立测量",
        "tool_role": "post_conclusion_diagnostic; write independent artifact only",
        "frozen_baseline_untouched": "engine/ 与 PROD1 备份不改",
    },
    "prerequisite": {
        "c096_report_path": "D:/MoE-AI/engine_iter/output/c096_sentence_force/s096_report.json",
        "c096_report_sha256": report_sha,
        "required_c096_decision": "PASS_CANDIDATE",
        "c096_criteria_hash": "e23db874a77580cb25baf54b9678f0a39f00675cf2157ea6c6e32e28aba9feb8",
        "c096_samples_path": "D:/MoE-AI/engine_iter/output/c096_sentence_force/s096_samples.jsonl",
        "c096_samples_sha256": "068431b9c1e52dadaa309202d8a6398d15949a9e23fbead93cf501ffc71e8f6e",
        "on_failure": "fail_closed_before_measurement",
    },
    "inputs": copy.deepcopy(c096["inputs"]),
    "measurement": copy.deepcopy(c096["measurement"]),
    "pass_conditions": pc,
    "decision_tree": {
        "prewritten_before_running": True,
        "PASS_CANDIDATE": "只读回放达到 C096 冻结门槛；工件记为 PASS_CANDIDATE（诊断工件，不改门禁）",
        "INEFFECTIVE": "只读回放未达门槛；如实记录未过项；不接门禁/账单/原稿",
        "NOT_RUN": "前置/样本契约/判据漂移，fail-closed，工件记为 NOT_RUN，不得记为通过",
        "ERROR": "同 NOT_RUN",
        "no_post_hoc_relaxation": "不得事后放宽门槛、改判据、改样本或把 INEFFECTIVE 回填为通过",
    },
    "decision_labels": ["PASS_CANDIDATE", "INEFFECTIVE", "NOT_RUN", "ERROR"],
    "artifact_contract": {
        "main_chain_artifact": "output/session_precision_C%03d.json（由 run_pipeline.py --session-precision 产出）",
        "standalone_report": "output/c097_session_precision/s097_report.json",
        "enabled_by": "--session-precision <samples.jsonl>",
        "must_not_change": ["findings", "report_text", "exit_code", "formal_body", "gate_R1_R15"],
        "model": {"local_model_calls": 0, "generator": "none"},
    },
}

data["criteria_hash"] = compute_criteria_hash(data)
with io.open(OUT, "w", encoding="utf-8") as f:
    f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
print("[freeze] criteria_hash=%s" % data["criteria_hash"])
print("[freeze] c096_report_sha256=%s" % report_sha)
print("[freeze] written=%s" % OUT)
