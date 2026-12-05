# -*- coding: utf-8 -*-
r"""c083_nanbeige_test.py — C083 Nanbeige4.2-3B 模型单变量测试（零依赖）。

承接 C082 `INEFFECTIVE`：prompt、目标桶、bias 表、runtime 参数、critical 口径
全部不变，只把模型从 MiniCPM5-1B-Q4_K_M 换为 Nanbeige4.2-3B-Q4_K_M。
运行前先冻结判据与产物结构；模型 SHA256、server 哈希、C082/C081/C077 前置、token 回环、
no-think 探针与 A/A 确定性门禁任一失败即 fail-closed，不进入 A/B。
不接主链、不改门禁/账单、不训练、不微调。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import c082_paragraph_bias_ab as c082
import token_length_guide as tlg

DEFAULT_CRITERIA = os.path.join(HERE, "c083_nanbeige42_3b_criteria.json")


class GuideError(Exception):
    pass


def _sha256_file(path):
    return tlg._sha256_file(path)


def _sha256_obj(obj):
    return tlg._sha256_obj(obj)


def _now():
    return tlg._now()


def _atomic_write_json(fp, obj):
    return tlg._atomic_write_json(fp, obj)


def load_criteria(path=DEFAULT_CRITERIA):
    criteria = tlg.load_criteria(path)
    if tlg.compute_criteria_hash(criteria) != criteria.get("criteria_hash"):
        raise GuideError("C083 判据 SHA256 漂移")
    return criteria


def verify_prerequisite(criteria):
    try:
        c082.verify_prerequisite(criteria)
    except c082.GuideError as ex:
        raise GuideError(str(ex))
    pre = criteria["prerequisite"]
    try:
        c082_report = c082._check_report(
            pre["c082_report_path"], pre["c082_report_sha256"], "C082 前置报告")
    except c082.GuideError as ex:
        raise GuideError(str(ex))
    if c082_report.get("decision") != pre["required_c082_decision"]:
        raise GuideError("C082 前置报告 decision 不匹配")
    rt = criteria["runtime"]
    if not os.path.isfile(rt["model_path"]):
        raise GuideError("缺 Nanbeige 模型文件：%s" % rt["model_path"])
    size = os.path.getsize(rt["model_path"])
    if size != int(rt["model_expected_size"]):
        raise GuideError("Nanbeige 模型大小 %d != 锁定值 %d" % (
            size, int(rt["model_expected_size"])))
    model_sha = _sha256_file(rt["model_path"])
    if model_sha != rt["model_sha256"]:
        raise GuideError("Nanbeige 模型 SHA256 漂移")
    server_sha, _ = tlg._file_sha256_and_size(rt["server_binary"])
    if server_sha != rt["server_sha256"]:
        raise GuideError("llama-server SHA256 漂移")
    return {"c082": c082_report, "model_sha256": model_sha,
            "model_size": size, "server_sha256": server_sha}


def run_preflight(criteria_path=DEFAULT_CRITERIA):
    criteria = load_criteria(criteria_path)
    verify_prerequisite(criteria)
    obj = c082.run_preflight(criteria_path)
    if obj.get("status") != criteria["preflight_contract"]["status_pass"]:
        raise GuideError("preflight 未 PASS：%s" % obj.get("reason"))
    data, pf_sha = c082.verify_preflight(criteria)
    return data, pf_sha


def _probe_specs(criteria, cards):
    gc = criteria["runtime_gate_contract"]
    cards = sorted(cards, key=lambda c: c["file"])
    count = int(gc["probe_source"].split("_")[1])
    selected = cards[:count]
    if len(selected) < count:
        raise GuideError("no-think 探针章卡不足 %d" % count)
    tpl = criteria["inputs"]["prompt_template"]
    target = int(gc["probe_target_chars"])
    out = []
    for card in selected:
        out.append(tpl.replace("{brief}", card["brief"]).replace(
            "{target_chars}", str(target)))
    return out


def _decide_gate(criteria, metrics):
    gc = criteria["runtime_gate_contract"]
    if metrics["content_nonempty_rate"] < float(gc["min_content_nonempty_rate"]):
        return "GATE_FAIL", "no-think 探针存在空 content"
    if metrics["reasoning_nonempty_rate"] > float(gc["max_reasoning_nonempty_rate"]):
        return "GATE_FAIL", "no-think 探针出现 reasoning 非空"
    if metrics["think_tag_nonempty_rate"] > float(
            gc["max_think_tag_nonempty_rate"]):
        return "GATE_FAIL", "no-think 探针出现非空 think 标签"
    if metrics["identical_rate"] < float(gc["min_identical_rate"]):
        return "GATE_FAIL", "A/A 逐字一致率未达门槛"
    return "PASS", "no-think 与 A/A 确定性门禁通过"


def run_gate(criteria, preflight, out_dir, stamp):
    gc = criteria["runtime_gate_contract"]
    rt = criteria["runtime"]
    cards = tlg.load_cards(criteria["inputs"]["cards_dir"],
                           criteria["inputs"]["card_min_files"])
    prompts = _probe_specs(criteria, cards)
    token_ids = preflight["resolved"]

    probes = []
    for i, prompt in enumerate(prompts):
        res = c082.call_completion(criteria, prompt,
                                   int(gc["probe_max_tokens"]),
                                   int(gc["probe_seed_base"]) + i, {})
        cleaned, think_tag_nonempty = c082._prepare_text(
            criteria, res["text"])
        body = c082._body(cleaned)
        probes.append({
            "probe_index": i, "prompt_sha256": tlg._sha256_text(prompt),
            "text": res["text"], "text_sha256": tlg._sha256_text(res["text"]),
            "normalized_text": body,
            "reasoning": res["reasoning"],
            "reasoning_nonempty": bool((res["reasoning"] or "").strip()),
            "think_tag_nonempty": think_tag_nonempty,
            "content_nonempty": bool(body.strip()) and not think_tag_nonempty,
            "response_sha256": res["response_sha256"],
        })

    pairs = []
    for i, prompt in enumerate(prompts):
        seed = int(gc["determinism_seed_base"]) + i
        a = c082.call_completion(criteria, prompt,
                                 int(gc["probe_max_tokens"]), seed, {})
        b = c082.call_completion(criteria, prompt,
                                 int(gc["probe_max_tokens"]), seed, {})
        pairs.append({
            "pair_index": i, "prompt_sha256": tlg._sha256_text(prompt),
            "seed": seed, "text_a": a["text"], "text_b": b["text"],
            "identical": a["text"] == b["text"],
            "response_sha256_a": a["response_sha256"],
            "response_sha256_b": b["response_sha256"],
        })

    def rate(items, key):
        return round(sum(1 for x in items if x.get(key)) / float(len(items)), 4) \
            if items else 0.0

    metrics = {
        "probe_count": len(probes),
        "content_nonempty_rate": rate(probes, "content_nonempty"),
        "reasoning_nonempty_rate": rate(probes, "reasoning_nonempty"),
        "think_tag_nonempty_rate": rate(probes, "think_tag_nonempty"),
        "determinism_pairs": len(pairs),
        "identical_rate": rate(pairs, "identical"),
    }
    decision, reason = _decide_gate(criteria, metrics)
    report = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "decision": decision, "reason": reason, "metrics": metrics,
        "model": rt["model"], "model_sha256": rt["model_sha256"],
        "token_ids_sha256": token_ids["sha256"],
        "probes": probes, "pairs": pairs, "finished_at": _now(),
    }
    fp = os.path.join(out_dir, os.path.basename(
        gc["file"].replace("<stamp>", stamp)))
    _atomic_write_json(fp, report)
    return decision, metrics, fp


def load_gate(path, criteria, preflight):
    """复用已冻结判据下产生的 PASS 门禁报告；任一字段漂移即 fail-closed。"""
    if not os.path.isfile(path):
        raise GuideError("缺门禁报告：%s" % path)
    with io.open(path, encoding="utf-8-sig") as f:
        report = json.load(f)
    if report.get("criteria_hash") != criteria["criteria_hash"]:
        raise GuideError("门禁报告 criteria_hash 漂移")
    if report.get("decision") != "PASS":
        raise GuideError("门禁报告不是 PASS")
    if report.get("model_sha256") != criteria["runtime"]["model_sha256"]:
        raise GuideError("门禁报告 model_sha256 漂移")
    if report.get("token_ids_sha256") != preflight["resolved"]["sha256"]:
        raise GuideError("门禁报告 token_ids_sha256 漂移")
    metrics = report.get("metrics") or {}
    decision, reason = _decide_gate(criteria, metrics)
    if decision != "PASS":
        raise GuideError("门禁报告指标重判失败：%s" % reason)
    return report, _sha256_file(path)


def _empty_summary(criteria, gate_sha, gate_decision, reason):
    return {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "gate_sha256": gate_sha, "gate_decision": gate_decision,
        "ab_decision": "NOT_RUN", "ab_report_sha256": "",
        "model_sha256": criteria["runtime"]["model_sha256"],
        "server_args_sha256": _sha256_obj(
            criteria["runtime"]["server_args_locked"]),
        "reason": reason, "finished_at": _now(),
    }


def run(criteria_path=DEFAULT_CRITERIA, out_dir="", dry_run=False,
        preflight_only=False, gate_only=False, gate_path_reuse=""):
    criteria = load_criteria(criteria_path)
    ac = criteria["artifact_contract"]
    out_dir = out_dir or os.path.join(HERE, ac["dir"])
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    summary_path = os.path.join(out_dir, ac["summary"].replace("<stamp>", stamp))

    verify_prerequisite(criteria)
    preflight, pf_sha = run_preflight(criteria_path)
    if preflight_only:
        summary = _empty_summary(
            criteria, pf_sha, "PREFLIGHT_PASS", "preflight_only：未调用生成端点")
        _atomic_write_json(summary_path, summary)
        return {"status": "PREFLIGHT_PASS", "artifacts": {
            "preflight": criteria["preflight_contract"]["file"],
            "summary": summary_path}}

    if dry_run:
        summary = _empty_summary(
            criteria, pf_sha, "NOT_RUN", "dry_run：只校验前置、判据、模型与 token 回环")
        _atomic_write_json(summary_path, summary)
        return {"status": "NOT_RUN", "reason": summary["reason"],
                "artifacts": {"summary": summary_path}}

    if gate_path_reuse:
        gate_report, gate_sha = load_gate(gate_path_reuse, criteria, preflight)
        gate_decision = "PASS"
        gate_metrics = gate_report["metrics"]
        gate_path = gate_path_reuse
    else:
        gate_decision, gate_metrics, gate_path = run_gate(
            criteria, preflight, out_dir, stamp)
        gate_sha = _sha256_file(gate_path)
    if gate_decision != "PASS":
        summary = _empty_summary(
            criteria, gate_sha, gate_decision, "门禁未通过，未进入 A/B")
        _atomic_write_json(summary_path, summary)
        return {"status": gate_decision, "reason": "门禁未通过，未进入 A/B",
                "artifacts": {"gate": gate_path, "summary": summary_path}}

    if gate_only:
        summary = _empty_summary(
            criteria, gate_sha, gate_decision, "gate_only：未进入 A/B")
        _atomic_write_json(summary_path, summary)
        return {"status": "GATE_PASS", "reason": summary["reason"],
                "artifacts": {"gate": gate_path, "summary": summary_path}}

    ab = c082.run(out_dir=out_dir, criteria_path=criteria_path)
    ab_report = ab["artifacts"]["report"]
    summary = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "gate_sha256": gate_sha, "gate_decision": gate_decision,
        "gate_metrics": gate_metrics,
        "ab_decision": ab["status"],
        "ab_report_sha256": _sha256_file(ab_report),
        "model_sha256": criteria["runtime"]["model_sha256"],
        "server_args_sha256": _sha256_obj(
            criteria["runtime"]["server_args_locked"]),
        "reason": ab.get("reason", ""), "finished_at": _now(),
        "artifacts": dict(ab["artifacts"], gate=gate_path, summary=summary_path),
    }
    _atomic_write_json(summary_path, summary)
    return {"status": ab["status"], "reason": ab.get("reason", ""),
            "artifacts": summary["artifacts"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--criteria", default=DEFAULT_CRITERIA)
    ap.add_argument("--out", default="")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--preflight-only", action="store_true")
    ap.add_argument("--gate-only", action="store_true")
    ap.add_argument("--gate-report", default="",
                    help="复用同一判据哈希下已 PASS 的门禁报告")
    args = ap.parse_args()
    try:
        res = run(args.criteria, args.out, args.dry_run,
                  args.preflight_only, args.gate_only, args.gate_report)
        print("[c083] status=%s reason=%s" % (
            res["status"], res.get("reason", "")))
        for k, v in (res.get("artifacts") or {}).items():
            print("  %s: %s" % (k, v))
    except GuideError as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
