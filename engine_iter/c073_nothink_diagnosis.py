# -*- coding: utf-8 -*-
r"""c073_nothink_diagnosis.py — C073 no-think / 显式 chat template 诊断（零依赖）

判据与产物结构由 c073_nothink_diagnosis_criteria.json 运行前锁定；哈希漂移、
preflight 漂移或服务字段不可用即 fail-closed。只做诊断，不接主链、不改门禁、
不调用平台模型、不训练、不微调。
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
import c072_output_format_diagnosis as c072
import safe_url

DEFAULT_CRITERIA = os.path.join(HERE, "c073_nothink_diagnosis_criteria.json")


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
    return c072.build_probes(criteria)


def make_bias(stage, bucket, token_ids, criteria):
    return c072.make_bias(stage, bucket, token_ids, criteria)


def verify_preflight(criteria):
    expected = {
        "server_binary_sha256": criteria["runtime"]["server_sha256"],
        "model_sha256": criteria["runtime"]["model_sha256"],
        "model_size": int(criteria["runtime"]["model_expected_size"]),
    }
    return tlg.load_preflight(criteria, expected)


def apply_template(criteria, prompt):
    resp = _post_json(
        criteria["runtime"]["apply_template_endpoint"],
        {"messages": [{"role": "user", "content": prompt}]},
        int(criteria["runtime"]["timeout_sec"]))
    rendered = resp.get("prompt") if isinstance(resp, dict) else None
    if not isinstance(rendered, str) or not rendered:
        raise DiagnosisError("apply-template 未返回 prompt 字符串")
    return rendered


def _message_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
            elif isinstance(item, str):
                parts.append(item)
        return "".join(parts)
    return ""


def call_generation(criteria, stage, spec, rendered_prompt, token_ids, probe_index):
    rt = criteria["runtime"]
    timeout = int(rt["timeout_sec"])
    seed = _seed_base(criteria) + int(probe_index)
    bias = make_bias(stage, spec["bucket"], token_ids, criteria)
    fmt = stage.get("format")
    if fmt == "raw":
        prompt = (rendered_prompt if stage.get("prompt_source") == "rendered"
                  else spec["prompt"])
        if not prompt:
            raise DiagnosisError("rendered_completion 缺渲染 prompt")
        payload = {
            "prompt": prompt,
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
        resp = _post_json(rt[stage["endpoint_key"]], payload, timeout)
        text = resp.get("content", "") if isinstance(resp, dict) else ""
        tokens = resp.get("tokens", []) if isinstance(resp, dict) else []
        prompt_eval = resp.get("tokens_evaluated") if isinstance(resp, dict) else None
        eval_count = len(tokens) if isinstance(tokens, list) else None
        truncated = resp.get("truncated") if isinstance(resp, dict) else None
        reasoning = ""
    elif fmt == "chat_user":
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
        payload.update(dict(stage.get("chat_extra") or {}))
        resp = _post_json(rt[stage["endpoint_key"]], payload, timeout)
        text = ""
        reasoning = ""
        choices = resp.get("choices") if isinstance(resp, dict) else None
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            msg = choices[0].get("message") or {}
            if isinstance(msg, dict):
                text = _message_text(msg.get("content"))
                for key in ("reasoning_content", "reasoning", "thinking"):
                    if msg.get(key):
                        reasoning = _message_text(msg.get(key))
                        break
        tokens = []
        usage = resp.get("usage") if isinstance(resp, dict) else {}
        usage = usage if isinstance(usage, dict) else {}
        prompt_eval = usage.get("prompt_tokens")
        eval_count = usage.get("completion_tokens")
        truncated = None
    else:
        raise DiagnosisError("未知生成格式：%s" % fmt)

    first_id = tokens[0] if isinstance(tokens, list) and tokens else None
    first_text = c072.detokenize_one(criteria, first_id) if first_id is not None else ""
    return {
        "text": text or "",
        "text_sha256": _sha256_text(text or ""),
        "reasoning": reasoning or "",
        "reasoning_sha256": _sha256_text(reasoning or ""),
        "bias": bias,
        "chat_extra": dict(stage.get("chat_extra") or {}),
        "first_token_id": first_id,
        "first_token_text": first_text,
        "prompt_eval_count": prompt_eval,
        "eval_count": eval_count,
        "truncated": truncated,
    }


def evaluate(rows, criteria):
    by = {}
    for r in rows:
        by.setdefault(r.get("stage"), []).append(r)
    prefix = re.compile(criteria["diagnosis"]["metadata_prefix_regex"])

    def rate(stage, field):
        items = by.get(stage, [])
        return round(sum(1 for r in items if r.get(field)) / float(len(items)), 4) if items else 0.0

    return {
        "stage_counts": {k: len(v) for k, v in by.items()},
        "prompt_rendered_changed_rate": rate("apply_template", "rendered_changed"),
        "empty_rate_raw_completion": rate("raw_completion", "empty"),
        "empty_rate_rendered_completion": rate("rendered_completion", "empty"),
        "empty_rate_chat_default": rate("chat_default", "empty"),
        "empty_rate_chat_no_think": rate("chat_no_think", "empty"),
        "empty_rate_chat_reasoning_none": rate("chat_reasoning_none", "empty"),
        "empty_rate_chat_no_think_bias": rate("chat_no_think_bias", "empty"),
        "reasoning_nonempty_rate_chat_no_think": rate(
            "chat_no_think", "reasoning_nonempty"),
        "metadata_prefix_rate_chat_no_think": rate(
            "chat_no_think", "metadata_prefix"),
        "error_rate": round(
            sum(1 for r in rows if r.get("error")) / float(len(rows)), 4
        ) if rows else 0.0,
    }


def decide(metrics, criteria):
    cfg = criteria["diagnosis"]
    th = cfg["thresholds"]
    base = cfg["decision_baseline_stage"]
    promising_stage = cfg["promising_stage"]
    baseline_key = "empty_rate_" + base
    promising_key = "empty_rate_" + promising_stage
    if metrics["error_rate"] > float(th["max_error_rate"]):
        return "ERROR", "API 错误率超过冻结门槛"
    if metrics["prompt_rendered_changed_rate"] < float(
            th["prompt_rendered_changed_rate_min"]):
        return "INCONCLUSIVE", "apply-template 未证明渲染 prompt 与原始 prompt 不同"
    baseline = metrics.get(baseline_key, 1.0)
    promising = metrics.get(promising_key, 1.0)
    ok = (
        baseline <= float(th["baseline_empty_rate_max"])
        or promising <= float(th["no_think_empty_rate_max_for_promising"])
    ) and (baseline - promising) >= float(
        th["no_think_empty_rate_improvement_min"])
    if ok:
        return "NO_THINK_PROMISING", "no-think 达到冻结改善门槛"
    return "NO_THINK_INEFFECTIVE", "no-think 未达到冻结改善门槛"


def _empty_report(criteria, decision, reason, probe_count, stage_count):
    keys = [
        "prompt_rendered_changed_rate", "empty_rate_raw_completion",
        "empty_rate_rendered_completion", "empty_rate_chat_default",
        "empty_rate_chat_no_think", "empty_rate_chat_reasoning_none",
        "empty_rate_chat_no_think_bias", "reasoning_nonempty_rate_chat_no_think",
        "error_rate",
    ]
    report = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "decision": decision, "probe_count": probe_count,
        "stage_count": stage_count,
        "thresholds": criteria["diagnosis"]["thresholds"],
        "reason": reason, "finished_at": _now(),
    }
    for k in keys:
        report[k] = None
    return report


def run(criteria_path=DEFAULT_CRITERIA, out_dir="", preflight_only=False,
        dry_run=False):
    criteria = load_criteria(criteria_path)
    if preflight_only:
        obj = tlg.run_preflight(criteria_path)
        print("[c073] preflight=%s reason=%s" % (
            obj.get("status"), obj.get("reason")))
        return {"status": obj.get("status"),
                "artifact": criteria["preflight_contract"]["file"]}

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
            manifest["reason"] = reason
            _atomic_write_json(art["manifest"], manifest)
            io.open(art["rows"], "w", encoding="utf-8").close()
            _atomic_write_json(art["report"], _empty_report(
                criteria, "NOT_RUN", reason, len(probes),
                len(criteria["stages"])))
            return {"status": "NOT_RUN", "reason": reason, "artifacts": art}
    except Exception as ex:
        reason = "preflight_fail_closed: %s: %s" % (type(ex).__name__, ex)
        manifest["status"] = "NOT_RUN"
        manifest["reason"] = reason
        _atomic_write_json(art["manifest"], manifest)
        io.open(art["rows"], "w", encoding="utf-8").close()
        _atomic_write_json(art["report"], _empty_report(
            criteria, "NOT_RUN", reason, 0, len(criteria["stages"])))
        return {"status": "NOT_RUN", "reason": reason, "artifacts": art}

    prefix = re.compile(criteria["diagnosis"]["metadata_prefix_regex"])
    rows = []
    with io.open(art["rows"], "w", encoding="utf-8") as rf:
        for pi, spec in enumerate(probes):
            rendered_prompt = ""
            rendered_error = ""
            try:
                rendered_prompt = apply_template(criteria, spec["prompt"])
            except Exception as ex:
                rendered_error = "%s: %s" % (type(ex).__name__, ex)
            for stage in criteria["stages"]:
                row = {
                    "probe_index": pi, "stage": stage["name"],
                    "bucket": spec["bucket"],
                    "target_chars": spec["target_chars"],
                    "prompt_sha256": _sha256_text(spec["prompt"]),
                    "rendered_prompt_sha256": _sha256_text(rendered_prompt),
                    "rendered_changed": bool(rendered_prompt and
                                             rendered_prompt != spec["prompt"]),
                    "seed": _seed_base(criteria) + pi,
                    "bias": {}, "chat_extra": {}, "text": "",
                    "text_sha256": "", "reasoning": "",
                    "reasoning_sha256": "", "empty": True,
                    "metadata_prefix": False, "prompt_eval_count": None,
                    "eval_count": None, "truncated": None,
                    "elapsed_sec": 0.0, "error": "",
                }
                t0 = time.time()
                try:
                    if not stage.get("generation", True):
                        if rendered_error:
                            raise DiagnosisError(rendered_error)
                        row["text"] = rendered_prompt
                        row["text_sha256"] = _sha256_text(rendered_prompt)
                        row["empty"] = False
                    else:
                        res = call_generation(
                            criteria, stage, spec, rendered_prompt,
                            token_ids, pi)
                        row.update(res)
                        row["rendered_prompt_sha256"] = _sha256_text(
                            rendered_prompt)
                        row["rendered_changed"] = bool(
                            rendered_prompt and rendered_prompt != spec["prompt"])
                        row["empty"] = not bool((res["text"] or "").strip())
                        row["metadata_prefix"] = bool(prefix.match(
                            (res["text"] or "").strip()))
                        row["reasoning_nonempty"] = bool(
                            (res.get("reasoning") or "").strip())
                except Exception as ex:
                    row["error"] = "%s: %s" % (type(ex).__name__, ex)
                    row["empty"] = True
                row["elapsed_sec"] = round(time.time() - t0, 2)
                rows.append(row)
                rf.write(json.dumps(row, ensure_ascii=False) + "\n")
                rf.flush()

    metrics = evaluate(rows, criteria)
    decision, reason = decide(metrics, criteria)
    report = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "decision": decision, "probe_count": len(probes),
        "stage_count": len(criteria["stages"]),
        "prompt_rendered_changed_rate": metrics["prompt_rendered_changed_rate"],
        "empty_rate_raw_completion": metrics["empty_rate_raw_completion"],
        "empty_rate_rendered_completion": metrics["empty_rate_rendered_completion"],
        "empty_rate_chat_default": metrics["empty_rate_chat_default"],
        "empty_rate_chat_no_think": metrics["empty_rate_chat_no_think"],
        "empty_rate_chat_reasoning_none": metrics["empty_rate_chat_reasoning_none"],
        "empty_rate_chat_no_think_bias": metrics["empty_rate_chat_no_think_bias"],
        "reasoning_nonempty_rate_chat_no_think": metrics[
            "reasoning_nonempty_rate_chat_no_think"],
        "metadata_prefix_rate_chat_no_think": metrics[
            "metadata_prefix_rate_chat_no_think"],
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
        print("[c073] status=%s reason=%s" % (
            res["status"], res.get("reason", "")))
        for k, v in (res.get("artifacts") or {}).items():
            print("  %s: %s" % (k, v))
    except DiagnosisError as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
