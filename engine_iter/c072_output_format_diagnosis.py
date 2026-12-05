# -*- coding: utf-8 -*-
r"""c072_output_format_diagnosis.py — C072 输出格式早停诊断（零依赖）

目的：在不改 C071 判据与主链的前提下，验证空响应是否由 raw completion、
停止规则或 chat template 适配造成。判据与产物结构由
`c072_output_format_diagnosis_criteria.json` 运行前锁定；哈希漂移即 fail-closed。

本模块只做诊断，不接主链、不改门禁/账单、不调用平台模型、不训练、不微调。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import token_length_guide as tlg
import safe_url

DEFAULT_CRITERIA = os.path.join(
    HERE, "c072_output_format_diagnosis_criteria.json")


class DiagnosisError(Exception):
    pass


def _sha256_text(text):
    return tlg._sha256_text(text)


def _sha256_obj(obj):
    return tlg._sha256_obj(obj)


def _now():
    return tlg._now()


def _atomic_write_json(fp, obj):
    return tlg._atomic_write_json(fp, obj)


def _post_json(url, payload, timeout):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    try:
        with safe_url.safe_urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8")
    except Exception as ex:
        raise DiagnosisError("%s 调用失败：%s: %s" % (url, type(ex).__name__, ex))
    try:
        return json.loads(raw)
    except ValueError as ex:
        raise DiagnosisError("%s 返回非法 JSON：%s" % (url, ex))


def load_criteria(path=DEFAULT_CRITERIA):
    return tlg.load_criteria(path)


def _seed_base(criteria):
    rule = str(criteria["runtime"].get("seed_rule") or "")
    m = re.match(r"\s*(\d+)", rule)
    if not m:
        raise DiagnosisError("seed_rule 缺少整数基数：%s" % rule)
    return int(m.group(1))


def build_probes(criteria):
    profile = tlg.load_profile(criteria["inputs"]["profile_path"])
    cards = tlg.load_cards(criteria["inputs"]["cards_dir"],
                           criteria["inputs"]["card_min_files"])
    specs = tlg.build_specs(criteria, profile, cards)
    out = []
    for idx in criteria["inputs"]["probe_indices"]:
        i = int(idx)
        if i < 0 or i >= len(specs):
            raise DiagnosisError("probe_index 越界：%s" % idx)
        out.append(specs[i])
    return out


def make_bias(stage, bucket, token_ids, criteria):
    mode = stage.get("bias")
    if mode in (None, "none"):
        return {}
    if mode == "schedule_B":
        return tlg.make_bias("B", bucket, token_ids, criteria)
    raise DiagnosisError("未知 bias 模式：%s" % mode)


def detokenize_one(criteria, token_id):
    if not isinstance(token_id, int):
        return ""
    payload = {"tokens": [token_id]}
    payload.update(dict(criteria["token_resolution"].get(
        "detokenize_request_extra") or {}))
    try:
        resp = _post_json(
            criteria["runtime"]["detokenize_endpoint"], payload,
            int(criteria["runtime"]["timeout_sec"]))
    except DiagnosisError:
        return ""
    if not isinstance(resp, dict):
        return ""
    for key in criteria["token_resolution"].get(
            "detokenize_response_keys", ["text"]):
        if key in resp:
            return resp[key]
    return ""


def call_stage(criteria, stage, spec, token_ids, probe_index):
    rt = criteria["runtime"]
    timeout = int(rt["timeout_sec"])
    seed = _seed_base(criteria) + int(probe_index)
    bias = make_bias(stage, spec["bucket"], token_ids, criteria)
    fmt = stage.get("format")

    if fmt == "raw":
        endpoint = rt[stage["endpoint_key"]]
        payload = {
            "prompt": spec["prompt"],
            "n_predict": int(stage["n_predict"]),
            "temperature": rt["temperature"],
            "top_p": rt["top_p"],
            "seed": seed,
            "stop": list(stage.get("stop") or []),
            "logit_bias": dict(bias),
            "stream": False,
        }
        if stage.get("return_tokens"):
            payload["return_tokens"] = True
        resp = _post_json(endpoint, payload, timeout)
        text = resp.get("content", "") if isinstance(resp, dict) else ""
        tokens = resp.get("tokens", []) if isinstance(resp, dict) else []
        prompt_eval = resp.get("tokens_evaluated") if isinstance(resp, dict) else None
        eval_count = len(tokens) if isinstance(tokens, list) else None
        truncated = resp.get("truncated") if isinstance(resp, dict) else None
    elif fmt == "chat_user":
        endpoint = rt[stage["endpoint_key"]]
        payload = {
            "model": rt["model"],
            "messages": [{"role": "user", "content": spec["prompt"]}],
            "max_tokens": int(stage["max_tokens"]),
            "temperature": rt["temperature"],
            "top_p": rt["top_p"],
            "seed": seed,
            "stop": list(stage.get("stop") or []),
            "logit_bias": dict(bias),
            "stream": False,
        }
        resp = _post_json(endpoint, payload, timeout)
        text = ""
        choices = resp.get("choices") if isinstance(resp, dict) else None
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            msg = choices[0].get("message") or {}
            if isinstance(msg, dict):
                text = msg.get("content") or ""
        tokens = []
        usage = resp.get("usage") if isinstance(resp, dict) else {}
        usage = usage if isinstance(usage, dict) else {}
        prompt_eval = usage.get("prompt_tokens")
        eval_count = usage.get("completion_tokens")
        truncated = None
    else:
        raise DiagnosisError("未知 stage format：%s" % fmt)

    first_id = tokens[0] if isinstance(tokens, list) and tokens else None
    first_text = detokenize_one(criteria, first_id) if first_id is not None else ""
    return {
        "text": text or "",
        "text_sha256": _sha256_text(text or ""),
        "token_ids": _sha256_obj(tokens) if tokens else "",
        "first_token_id": first_id,
        "first_token_text": first_text,
        "prompt_eval_count": prompt_eval,
        "eval_count": eval_count,
        "truncated": truncated,
        "bias": bias,
    }


def verify_preflight(criteria):
    expected = {
        "server_binary_sha256": criteria["runtime"]["server_sha256"],
        "model_sha256": criteria["runtime"]["model_sha256"],
        "model_size": int(criteria["runtime"]["model_expected_size"]),
    }
    return tlg.load_preflight(criteria, expected)


def evaluate(rows, criteria):
    by = {}
    for r in rows:
        by.setdefault(r.get("stage"), []).append(r)
    stop_texts = set(criteria["diagnosis"]["stop_token_texts"])
    eos_ids = {x["id"] for x in (criteria.get("token_ids") or {}).get(
        "eos_candidates", [])} if isinstance(criteria.get("token_ids"), dict) else set()
    first_rows = by.get("first_token", [])
    stop_hits = 0
    for r in first_rows:
        tid = r.get("first_token_id")
        txt = r.get("first_token_text") or ""
        if tid in eos_ids or any(s in txt for s in stop_texts):
            stop_hits += 1
    prefix = re.compile(criteria["diagnosis"]["metadata_prefix_regex"])

    def rate(stage, field):
        items = by.get(stage, [])
        if not items:
            return 0.0
        return round(sum(1 for r in items if r.get(field)) / float(len(items)), 4)

    return {
        "stage_counts": {k: len(v) for k, v in by.items()},
        "empty_rate_raw_stop": rate("raw_stop", "empty"),
        "empty_rate_chat_stop": rate("chat_stop", "empty"),
        "empty_rate_chat_bias": rate("chat_bias", "empty"),
        "metadata_prefix_rate_raw_stop": rate("raw_stop", "metadata_prefix"),
        "metadata_prefix_rate_chat_stop": rate("chat_stop", "metadata_prefix"),
        "stop_first_token_ratio": round(
            stop_hits / float(len(first_rows)), 4) if first_rows else 0.0,
        "error_rate": round(
            sum(1 for r in rows if r.get("error")) / float(len(rows)), 4
        ) if rows else 0.0,
    }


def decide(metrics, criteria):
    th = criteria["diagnosis"]["thresholds"]
    raw = metrics["empty_rate_raw_stop"]
    first = metrics["stop_first_token_ratio"]
    chat = metrics["empty_rate_chat_stop"]
    mismatch = (raw >= float(th["raw_stop_empty_rate_min"])
                and first >= float(th["first_token_stop_ratio_min"]))
    promising = (mismatch
                 and chat <= float(th["chat_stop_empty_rate_max_for_promising"])
                 and (raw - chat) >= float(th["chat_empty_rate_improvement_min"]))
    if promising:
        return "CHAT_TEMPLATE_PROMISING", "格式错配成立，chat template 方向有显著改善"
    if mismatch:
        return "FORMAT_MISMATCH_CONFIRMED", "格式错配成立，但 chat template 未达改善门槛"
    return "INCONCLUSIVE", "未达到冻结的格式错配判定门槛"


def run(criteria_path=DEFAULT_CRITERIA, out_dir="", preflight_only=False,
        dry_run=False):
    criteria = load_criteria(criteria_path)
    if preflight_only:
        obj = tlg.run_preflight(criteria_path)
        print("[c072] preflight=%s reason=%s" % (
            obj.get("status"), obj.get("reason")))
        return {"status": obj.get("status"), "artifact": criteria[
            "preflight_contract"]["file"]}

    ac = criteria["artifact_contract"]
    out_dir = out_dir or os.path.join(HERE, ac["dir"])
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    art = {
        "manifest": os.path.join(out_dir, ac["manifest"].replace("<stamp>", stamp)),
        "rows": os.path.join(out_dir, ac["rows"].replace("<stamp>", stamp)),
        "report": os.path.join(out_dir, ac["report"].replace("<stamp>", stamp)),
    }
    manifest = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "status": "dry_run" if dry_run else "running",
        "locked_at": criteria["locked_at"],
        "model": criteria["runtime"]["model"],
        "model_sha256": criteria["runtime"]["model_sha256"],
        "server_sha256": criteria["runtime"]["server_sha256"],
        "preflight_sha256": "", "probe_count": 0,
        "stage_count": len(criteria["stages"]),
        "artifacts": art, "reason": "", "started_at": _now(),
    }
    try:
        preflight, pf_sha = verify_preflight(criteria)
        manifest["preflight_sha256"] = pf_sha
        token_ids = preflight["resolved"]
        probes = build_probes(criteria)
        manifest["probe_count"] = len(probes)
        if dry_run:
            reason = "dry_run：只校验判据、preflight 与输入，未调用模型"
            manifest["status"] = "NOT_RUN"
            _atomic_write_json(art["manifest"], manifest)
            io.open(art["rows"], "w", encoding="utf-8").close()
            _atomic_write_json(art["report"], {
                "schema_version": criteria["schema_version"],
                "criteria_id": criteria["criteria_id"],
                "criteria_hash": criteria["criteria_hash"],
                "decision": "NOT_RUN", "probe_count": len(probes),
                "stage_count": len(criteria["stages"]),
                "empty_rate_raw_stop": None, "stop_first_token_ratio": None,
                "empty_rate_chat_stop": None, "empty_rate_chat_bias": None,
                "metadata_prefix_rate_raw_stop": None,
                "metadata_prefix_rate_chat_stop": None,
                "thresholds": criteria["diagnosis"]["thresholds"],
                "reason": reason, "finished_at": _now(),
            })
            return {"status": "NOT_RUN", "reason": reason, "artifacts": art}
    except Exception as ex:
        reason = "preflight_fail_closed: %s: %s" % (type(ex).__name__, ex)
        manifest["status"] = "NOT_RUN"
        manifest["reason"] = reason
        _atomic_write_json(art["manifest"], manifest)
        io.open(art["rows"], "w", encoding="utf-8").close()
        _atomic_write_json(art["report"], {
            "schema_version": criteria["schema_version"],
            "criteria_id": criteria["criteria_id"],
            "criteria_hash": criteria["criteria_hash"],
            "decision": "NOT_RUN", "probe_count": 0,
            "stage_count": len(criteria["stages"]),
            "empty_rate_raw_stop": None, "stop_first_token_ratio": None,
            "empty_rate_chat_stop": None, "empty_rate_chat_bias": None,
            "metadata_prefix_rate_raw_stop": None,
            "metadata_prefix_rate_chat_stop": None,
            "thresholds": criteria["diagnosis"]["thresholds"],
            "reason": reason, "finished_at": _now(),
        })
        return {"status": "NOT_RUN", "reason": reason, "artifacts": art}

    criteria_with_ids = dict(criteria)
    criteria_with_ids["token_ids"] = token_ids
    prefix = re.compile(criteria["diagnosis"]["metadata_prefix_regex"])
    rows = []
    with io.open(art["rows"], "w", encoding="utf-8") as rf:
        for pi, spec in enumerate(probes):
            for stage in criteria["stages"]:
                row = {
                    "probe_index": pi, "stage": stage["name"],
                    "bucket": spec["bucket"], "target_chars": spec["target_chars"],
                    "prompt_sha256": _sha256_text(spec["prompt"]),
                    "seed": _seed_base(criteria) + pi,
                    "bias": {}, "text": "", "text_sha256": "", "token_ids": "",
                    "first_token_id": None, "first_token_text": "",
                    "empty": True, "metadata_prefix": False,
                    "prompt_eval_count": None, "eval_count": None,
                    "truncated": None, "elapsed_sec": 0.0, "error": "",
                }
                t0 = time.time()
                try:
                    res = call_stage(criteria, stage, spec, token_ids, pi)
                    row.update(res)
                    row["empty"] = not bool((res["text"] or "").strip())
                    row["metadata_prefix"] = bool(prefix.match(
                        (res["text"] or "").strip()))
                except Exception as ex:
                    row["error"] = "%s: %s" % (type(ex).__name__, ex)
                    row["empty"] = True
                row["elapsed_sec"] = round(time.time() - t0, 2)
                rows.append(row)
                rf.write(json.dumps(row, ensure_ascii=False) + "\n")
                rf.flush()

    metrics = evaluate(rows, criteria_with_ids)
    decision, reason = decide(metrics, criteria)
    report = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "decision": decision,
        "probe_count": len(probes),
        "stage_count": len(criteria["stages"]),
        "empty_rate_raw_stop": metrics["empty_rate_raw_stop"],
        "stop_first_token_ratio": metrics["stop_first_token_ratio"],
        "empty_rate_chat_stop": metrics["empty_rate_chat_stop"],
        "empty_rate_chat_bias": metrics["empty_rate_chat_bias"],
        "metadata_prefix_rate_raw_stop": metrics["metadata_prefix_rate_raw_stop"],
        "metadata_prefix_rate_chat_stop": metrics["metadata_prefix_rate_chat_stop"],
        "stage_counts": metrics["stage_counts"],
        "error_rate": metrics["error_rate"],
        "thresholds": criteria["diagnosis"]["thresholds"],
        "reason": reason, "finished_at": _now(),
    }
    _atomic_write_json(art["report"], report)
    manifest["status"] = decision
    manifest["reason"] = reason
    manifest["finished_at"] = _now()
    _atomic_write_json(art["manifest"], manifest)
    return {"status": decision, "reason": reason, "artifacts": art}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--criteria", default=DEFAULT_CRITERIA)
    ap.add_argument("--out", default="")
    ap.add_argument("--preflight-only", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    try:
        res = run(args.criteria, args.out, args.preflight_only, args.dry_run)
        print("[c072] status=%s reason=%s" % (
            res["status"], res.get("reason", "")))
        for k, v in (res.get("artifacts") or {}).items():
            print("  %s: %s" % (k, v))
    except DiagnosisError as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
