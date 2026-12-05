# -*- coding: utf-8 -*-
r"""c075_nothink_nobias_baseline.py — C075 no-think 无 bias 自然长度基线

目的：在 C074 证明沿用 bias 表无效后，测量 MiniCPM5-1B no-think 在四个目标桶
上的自然句长分布与偏差方向。判据、前置证据哈希与产物结构运行前锁定；漂移
即 fail-closed。仅测量，不授权采纳、不改主链/门禁/账单、不训练、不微调。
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

DEFAULT_CRITERIA = os.path.join(HERE, "c075_nothink_nobias_baseline_criteria.json")


class GuideError(Exception):
    pass


def _sha256_text(text):
    return tlg._sha256_text(text)


def _sha256_file(path):
    return tlg._sha256_file(path)


def _sha256_obj(obj):
    return tlg._sha256_obj(obj)


def _now():
    return tlg._now()


def _atomic_write_json(fp, obj):
    return tlg._atomic_write_json(fp, obj)


def load_criteria(path=DEFAULT_CRITERIA):
    return tlg.load_criteria(path)


def _post_json(url, payload, timeout):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    try:
        with safe_url.safe_urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8")
    except Exception as ex:
        raise GuideError("%s 调用失败：%s: %s" % (url, type(ex).__name__, ex))
    try:
        return json.loads(raw)
    except ValueError as ex:
        raise GuideError("%s 返回非法 JSON：%s" % (url, ex))


def _seed_base(criteria):
    m = re.match(r"\s*(\d+)", str(criteria["runtime"].get("seed_rule") or ""))
    if not m:
        raise GuideError("seed_rule 缺少整数基数")
    return int(m.group(1))


def _message_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "".join(parts)
    return ""


def verify_prerequisite(criteria):
    pre = criteria["prerequisite"]
    fp = pre["report_path"]
    if not os.path.isfile(fp):
        raise GuideError("缺 C074 前置报告：%s" % fp)
    if _sha256_file(fp) != pre["report_sha256"]:
        raise GuideError("C074 前置报告 SHA256 漂移")
    with io.open(fp, encoding="utf-8-sig") as f:
        data = json.load(f)
    if data.get("criteria_id") != pre["required_criteria_id"]:
        raise GuideError("C074 前置报告 criteria_id 不匹配")
    if data.get("decision") != pre["required_decision"]:
        raise GuideError("C074 前置报告 decision 不匹配：%s" % data.get("decision"))
    if float(data.get("completion_rate", 0.0)) < float(
            pre["required_completion_rate_min"]):
        raise GuideError("C074 前置报告完成率不足")
    if float(data.get("api_error_rate", 1.0)) > float(pre["required_error_rate_max"]):
        raise GuideError("C074 前置报告错误率超门槛")
    return data


def verify_preflight(criteria):
    expected = {
        "server_binary_sha256": criteria["runtime"]["server_sha256"],
        "model_sha256": criteria["runtime"]["model_sha256"],
        "model_size": int(criteria["runtime"]["model_expected_size"]),
    }
    return tlg.load_preflight(criteria, expected)


def call_completion(criteria, prompt, max_tokens, seed):
    rt = criteria["runtime"]
    payload = {
        "model": rt["model"],
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": int(max_tokens),
        "temperature": rt["temperature"],
        "top_p": rt["top_p"],
        "seed": int(seed),
        "stop": list(rt["stop"]),
        "logit_bias": dict(rt.get("logit_bias") or {}),
        "stream": False,
        "chat_template_kwargs": dict(rt.get("chat_template_kwargs") or {}),
    }
    resp = _post_json(rt["endpoint"], payload, int(rt["timeout_sec"]))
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
    usage = resp.get("usage") if isinstance(resp, dict) else {}
    usage = usage if isinstance(usage, dict) else {}
    return {
        "text": text,
        "reasoning": reasoning,
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "response_sha256": _sha256_obj(resp),
    }


def _pct(values, q):
    vals = sorted(v for v in values if isinstance(v, (int, float)))
    if not vals:
        return None
    k = (len(vals) - 1) * float(q)
    lo, hi = int(k), min(int(k) + 1, len(vals) - 1)
    return round(vals[lo] + (vals[hi] - vals[lo]) * (k - lo), 2)


def evaluate(rows, criteria):
    cfg = criteria["measurement"]
    tol = float(cfg["band_tolerance"])
    good = [r for r in rows if not r.get("error") and r.get("text")]
    measured = [r["measured_chars"] for r in good
                if isinstance(r.get("measured_chars"), (int, float))]
    errs = [abs(float(r["measured_chars"]) - float(r["target_chars"]))
            for r in good if isinstance(r.get("measured_chars"), (int, float))]
    by_bucket = {}
    buckets = {}
    for r in rows:
        buckets.setdefault(r["bucket"], []).append(r)
    for name, items in buckets.items():
        ok = [r for r in items if not r.get("error") and r.get("text")]
        vals = [r["measured_chars"] for r in ok
                if isinstance(r.get("measured_chars"), (int, float))]
        target = int(items[0]["target_chars"])
        mean = round(sum(vals) / float(len(vals)), 2) if vals else None
        if mean is None:
            direction = "not_measured"
        elif mean > target * (1 + tol):
            direction = "too_long"
        elif mean < target * (1 - tol):
            direction = "too_short"
        else:
            direction = "in_band"
        by_bucket[name] = {
            "n": len(items),
            "target_chars": target,
            "hit_rate": round(sum(1 for r in ok if r.get("in_band")) /
                              float(len(ok)), 4) if ok else 0.0,
            "mean_measured_chars": mean,
            "mean_abs_error": round(
                sum(abs(float(r["measured_chars"]) - target) for r in ok) /
                float(len(ok)), 2) if ok else None,
            "bias_direction": direction,
        }
    total = len(rows)
    return {
        "sample_count": total,
        "completion_rate": round(len(good) / float(total), 4) if total else 0.0,
        "api_error_rate": round(
            sum(1 for r in rows if r.get("error")) / float(total), 4
        ) if total else 0.0,
        "artifact_completeness": round(
            sum(1 for r in rows if r.get("text_sha256")) / float(total), 4
        ) if total else 0.0,
        "reasoning_nonempty_rate": round(
            sum(1 for r in rows if (r.get("reasoning") or "").strip()) /
            float(total), 4) if total else 0.0,
        "hit_rate": round(sum(1 for r in good if r.get("in_band")) /
                          float(len(good)), 4) if good else 0.0,
        "mean_abs_error": round(sum(errs) / float(len(errs)), 2) if errs else None,
        "observed_p25": _pct(measured, .25),
        "observed_p50": _pct(measured, .5),
        "observed_p75": _pct(measured, .75),
        "by_bucket": by_bucket,
    }


def decide(metrics, criteria):
    m = criteria["measurement"]
    if metrics["api_error_rate"] > float(m["api_error_rate_max"]):
        return "ERROR", "API 错误率超过冻结门槛"
    if (metrics["sample_count"] < int(m["min_samples"])
            or metrics["completion_rate"] < float(m["completion_rate_min"])
            or metrics["reasoning_nonempty_rate"] > float(
                m["reasoning_nonempty_rate_max"])
            or metrics["artifact_completeness"] < float(
                m["artifact_completeness_min"])):
        return "INSUFFICIENT", "基线样本或完整性未达冻结门槛"
    return "MEASURED", "自然长度基线测量完成"


def _empty_report(criteria, decision, reason, sample_count):
    return {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "decision": decision, "sample_count": sample_count,
        "completion_rate": 0.0, "api_error_rate": 0.0,
        "artifact_completeness": 0.0, "reasoning_nonempty_rate": None,
        "hit_rate": None, "mean_abs_error": None,
        "observed_p25": None, "observed_p50": None, "observed_p75": None,
        "by_bucket": {}, "measurement": criteria["measurement"],
        "reason": reason, "finished_at": _now(),
    }


def run(out_dir="", max_samples=0, dry_run=False,
        criteria_path=DEFAULT_CRITERIA, preflight_only=False):
    criteria = load_criteria(criteria_path)
    if preflight_only:
        verify_prerequisite(criteria)
        obj = tlg.run_preflight(criteria_path)
        print("[c075] preflight=%s reason=%s" % (
            obj.get("status"), obj.get("reason")))
        return {"status": obj.get("status"),
                "artifact": criteria["preflight_contract"]["file"]}

    rt = criteria["runtime"]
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
        "endpoint": rt["endpoint"], "model": rt["model"],
        "profile_sha256": "", "cards_sha256": "", "token_ids_sha256": "",
        "model_sha256": rt["model_sha256"],
        "server_sha256": rt["server_sha256"],
        "preflight_sha256": "", "prerequisite_report_sha256": "",
        "chat_template_kwargs_sha256": _sha256_obj(rt["chat_template_kwargs"]),
        "sample_count": 0, "artifacts": art, "reason": "",
        "started_at": _now(),
    }
    try:
        verify_prerequisite(criteria)
        manifest["prerequisite_report_sha256"] = criteria[
            "prerequisite"]["report_sha256"]
        preflight, pf_sha = verify_preflight(criteria)
        manifest["preflight_sha256"] = pf_sha
        token_ids = preflight["resolved"]
        profile = tlg.load_profile(criteria["inputs"]["profile_path"])
        cards = tlg.load_cards(criteria["inputs"]["cards_dir"],
                               criteria["inputs"]["card_min_files"])
        specs = tlg.build_specs(criteria, profile, cards)
        if max_samples:
            specs = specs[:int(max_samples)]
        manifest["profile_sha256"] = _sha256_file(criteria["inputs"]["profile_path"])
        manifest["cards_sha256"] = tlg.cards_sha256(cards)
        manifest["sample_count"] = len(specs)
        manifest["token_ids_sha256"] = token_ids["sha256"]
        if dry_run:
            reason = "dry_run：只校验前置证据、判据、preflight 与输入，未调用模型"
            manifest["status"] = "NOT_RUN"
            manifest["reason"] = reason
            _atomic_write_json(art["manifest"], manifest)
            io.open(art["rows"], "w", encoding="utf-8").close()
            _atomic_write_json(art["report"], _empty_report(
                criteria, "NOT_RUN", reason, len(specs)))
            return {"status": "NOT_RUN", "reason": reason, "artifacts": art}
    except Exception as ex:
        reason = "preflight_fail_closed: %s: %s" % (type(ex).__name__, ex)
        manifest["status"] = "NOT_RUN"
        manifest["reason"] = reason
        _atomic_write_json(art["manifest"], manifest)
        io.open(art["rows"], "w", encoding="utf-8").close()
        _atomic_write_json(art["report"], _empty_report(
            criteria, "NOT_RUN", reason, 0))
        return {"status": "NOT_RUN", "reason": reason, "artifacts": art}

    rows = []
    with io.open(art["rows"], "w", encoding="utf-8") as rf:
        for si, spec in enumerate(specs):
            seed = _seed_base(criteria) + si
            row = {
                "sample_index": si, "bucket": spec["bucket"],
                "target_chars": spec["target_chars"],
                "prompt_sha256": _sha256_text(spec["prompt"]), "seed": seed,
                "text": "", "text_sha256": "", "reasoning": "",
                "reasoning_sha256": "", "measured_chars": None,
                "in_band": False, "eval_count": None,
                "prompt_eval_count": None, "elapsed_sec": 0.0,
                "critical": [], "error": "", "response_sha256": "",
            }
            t0 = time.time()
            try:
                res = call_completion(criteria, spec["prompt"],
                                      spec["max_tokens"], seed)
                row["text"] = res["text"]
                row["text_sha256"] = _sha256_text(res["text"])
                row["reasoning"] = res["reasoning"]
                row["reasoning_sha256"] = _sha256_text(res["reasoning"])
                row["eval_count"] = res["completion_tokens"]
                row["prompt_eval_count"] = res["prompt_tokens"]
                row["response_sha256"] = res["response_sha256"]
                row["measured_chars"] = tlg._measured_chars(res["text"])
                row["in_band"] = tlg._in_band(
                    row["measured_chars"], spec["target_chars"],
                    float(criteria["measurement"]["band_tolerance"]))
                row["critical"] = tlg._critical_for(
                    res["text"], criteria["inputs"]["profile_path"])
                if not res["text"].strip():
                    row["error"] = "empty_response"
            except Exception as ex:
                row["error"] = "%s: %s" % (type(ex).__name__, ex)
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
        "decision": decision,
        "sample_count": metrics["sample_count"],
        "completion_rate": metrics["completion_rate"],
        "api_error_rate": metrics["api_error_rate"],
        "artifact_completeness": metrics["artifact_completeness"],
        "reasoning_nonempty_rate": metrics["reasoning_nonempty_rate"],
        "hit_rate": metrics["hit_rate"],
        "mean_abs_error": metrics["mean_abs_error"],
        "observed_p25": metrics["observed_p25"],
        "observed_p50": metrics["observed_p50"],
        "observed_p75": metrics["observed_p75"],
        "by_bucket": metrics["by_bucket"],
        "measurement": criteria["measurement"],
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
    ap.add_argument("--max-samples", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--preflight-only", action="store_true")
    args = ap.parse_args()
    try:
        res = run(args.out, args.max_samples, args.dry_run, args.criteria,
                  args.preflight_only)
        print("[c075] status=%s reason=%s" % (
            res["status"], res.get("reason", "")))
        for k, v in (res.get("artifacts") or {}).items():
            print("  %s: %s" % (k, v))
    except GuideError as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
