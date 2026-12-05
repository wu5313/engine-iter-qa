# -*- coding: utf-8 -*-
r"""c082_paragraph_bias_ab.py — C082 段落级降幅 bias A/B（零依赖）

承接 C080 口径诊断与 C081 人类参考分布导入：把任务从单句改为 2—3 句段落，
使 full_book_profile 的 R3/R5/R7 不再因任务结构必然触发；唯一变量仍为 B 臂
静态 bias 表。判据、四重前置证据、token 回环与产物结构运行前锁定；漂移即
fail-closed。不接主链、不改门禁/账单、不训练、不微调。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import math
import os
import re
import sys
import time
import urllib.request
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import token_length_guide as tlg
import text_metrics as tm
import safe_url

DEFAULT_CRITERIA = os.path.join(HERE, "c082_paragraph_bias_ab_criteria.json")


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


def bias_schedule_sha256(criteria):
    return _sha256_obj(criteria["bias_contract"]["frozen_schedule"])


def _check_report(path, expected_hash, label):
    if not os.path.isfile(path):
        raise GuideError("缺%s：%s" % (label, path))
    if _sha256_file(path) != expected_hash:
        raise GuideError("%s SHA256 漂移" % label)
    with io.open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def verify_prerequisite(criteria):
    pre = criteria["prerequisite"]
    c080 = _check_report(pre["c080_report_path"], pre["c080_report_sha256"],
                         "C080 前置报告")
    if c080.get("decision") != pre["required_c080_decision"]:
        raise GuideError("C080 前置报告 decision 不匹配")
    c079 = _check_report(pre["c079_report_path"], pre["c079_report_sha256"],
                         "C079 前置报告")
    if c079.get("decision") != "INEFFECTIVE":
        raise GuideError("C079 前置报告 decision 不匹配")
    det = _check_report(pre["determinism_report_path"],
                        pre["determinism_report_sha256"], "C077 前置报告")
    if det.get("decision") != "PASS_CANDIDATE":
        raise GuideError("C077 前置报告 decision 不匹配")
    got = (det.get("server_args_sha256") or {}).get("new")
    if got != pre["required_server_args_sha256"]:
        raise GuideError("C077 NEW server_args_sha256 漂移")
    if _sha256_obj(criteria["runtime"]["server_args_locked"]) != got:
        raise GuideError("C082 server_args 与 C077 NEW 不一致")

    ref_path = pre["reference_path"]
    ref = _check_report(ref_path, pre["reference_sha256"], "webnovel_reference")
    ver = ref.get("_verification") or {}
    if ver.get("source_sha256") != pre["reference_source_sha256"]:
        raise GuideError("webnovel_reference.source_sha256 漂移")
    src = criteria["inputs"]["reference_stats"]["corpus"]
    if not os.path.isfile(src) or _sha256_file(src) != pre[
            "reference_source_sha256"]:
        raise GuideError("人类语料源文件 SHA256 漂移")
    stats = criteria["inputs"]["reference_stats"]
    if int(ref.get("count") or 0) != int(stats["chapters"]):
        raise GuideError("参考语料章数与冻结统计不一致")
    metrics = ref.get("metrics") or {}
    p25 = tm.pct(metrics.get("paragraph_p50") or [], .25)
    p50 = tm.pct(metrics.get("paragraph_p50") or [], .5)
    p75 = tm.pct(metrics.get("paragraph_p50") or [], .75)
    s50 = tm.pct(metrics.get("sentence_p50") or [], .5)
    if (p25, p50, p75, s50) != (stats["paragraph_p25"], stats["paragraph_p50"],
                                stats["paragraph_p75"], stats["sentence_p50"]):
        raise GuideError("参考语料分位与冻结统计不一致")
    if _sha256_file(criteria["inputs"]["profile_path"]) != criteria[
            "inputs"]["profile_sha256"]:
        raise GuideError("style_profile SHA256 漂移")
    return {"c080": c080, "c079": c079, "c077": det, "reference": ref}


def verify_bias_contract(criteria):
    bc = criteria["bias_contract"]
    sched = bc.get("frozen_schedule") or {}
    expected = {
        "lt_p25": {"eos": 4, "punct": 3},
        "at_p25": {"eos": 3, "punct": 2},
        "at_p50": {"eos": 0, "punct": 0},
        "at_p75": {"eos": -1, "punct": -1},
    }
    if sched != expected:
        raise GuideError("bias_schedule 与 C082 冻结表不一致")
    if bc.get("a_arm_bias") != {}:
        raise GuideError("A 臂 bias 必须为空")
    if bc.get("source") != "C079 reduced table, unchanged":
        raise GuideError("bias 表来源描述漂移")
    return True


def verify_preflight(criteria):
    expected = {
        "server_binary_sha256": criteria["runtime"]["server_sha256"],
        "model_sha256": criteria["runtime"]["model_sha256"],
        "model_size": int(criteria["runtime"]["model_expected_size"]),
    }
    return tlg.load_preflight(criteria, expected)


def run_preflight(criteria_path=DEFAULT_CRITERIA):
    """C082 专用 tokenizer 预检；复用 C082 段落目标，不调用生成端点。

    通用 tlg.run_preflight 使用 style_profile 的扁平分位键构造 spec，
    与 C082 显式 target_chars + webnovel_reference 代理分位不兼容。
    这里只替换 spec 构造来源，判据字段、server/model 哈希、token 回环、
    产物字段与 fail-closed 规则保持不变。
    """
    criteria = load_criteria(criteria_path)
    pc = criteria["preflight_contract"]
    rt = criteria["runtime"]
    fp = pc["file"]
    obj = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "status": "FAIL",
        "reason": "",
        "server_binary_sha256": "",
        "model_sha256": "",
        "model_size": None,
        "token_ids_sha256": "",
        "resolved": {},
        "checked_at": _now(),
    }
    try:
        obj["server_binary_sha256"], _ = tlg._file_sha256_and_size(
            rt.get("server_binary"))
        obj["model_sha256"], obj["model_size"] = tlg._file_sha256_and_size(
            rt.get("model_path"))
        expected_size = rt.get("model_expected_size")
        if expected_size is not None and obj["model_size"] != int(expected_size):
            raise GuideError("模型大小 %d != 锁定值 %d" % (
                obj["model_size"], int(expected_size)))
        cards = tlg.load_cards(criteria["inputs"]["cards_dir"],
                               criteria["inputs"]["card_min_files"])
        specs = build_specs(criteria, cards)
        token_ids = tlg.resolve_token_ids(
            criteria, rt["model"], int(rt["timeout_sec"]))
        obj["resolved"] = token_ids
        obj["token_ids_sha256"] = token_ids["sha256"]
        obj["profile_sha256"] = _sha256_file(criteria["inputs"]["profile_path"])
        obj["cards_sha256"] = tlg.cards_sha256(cards)
        obj["spec_count"] = len(specs)
        obj["status"] = pc.get("status_pass", "PASS")
        obj["reason"] = "tokenizer roundtrip PASS；未调用生成端点；spec 来源为 C082 显式段落目标"
    except Exception as ex:
        obj["reason"] = "%s: %s" % (type(ex).__name__, ex)
    _atomic_write_json(fp, obj)
    return obj


def build_specs(criteria, cards):
    tpl = criteria["inputs"]["prompt_template"]
    specs = []
    for bucket in criteria["inputs"]["buckets"]:
        name = bucket["name"]
        target = int(bucket["target_chars"])
        if target <= 0:
            raise GuideError("bucket %s 目标非法" % name)
        max_tokens = min(160, max(48, int(math.ceil(target * 2.2))))
        for card in cards:
            prompt = tpl.replace("{brief}", card["brief"]).replace(
                "{target_chars}", str(target))
            specs.append({"bucket": name, "target_chars": target,
                          "card": card["file"], "card_sha256": card["sha256"],
                          "max_tokens": max_tokens, "prompt": prompt})
    return specs


def call_completion(criteria, prompt, max_tokens, seed, bias):
    rt = criteria["runtime"]
    payload = {
        "model": rt["model"],
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": int(max_tokens),
        "temperature": rt["temperature"],
        "top_p": rt["top_p"],
        "seed": int(seed),
        "stop": list(rt["stop"]),
        "logit_bias": dict(bias or {}),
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
    return {"text": text, "reasoning": reasoning,
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "response_sha256": _sha256_obj(resp)}


def _body(text):
    return (text or "").split("\n")[0].strip()


def _prepare_text(criteria, text):
    """按判据清洗 no-think 残留标签；非空思考块 fail-closed。"""
    raw = text or ""
    cfg = criteria.get("text_cleanup") or {}
    if cfg.get("strip_empty_think_tags"):
        pattern = re.compile(r"<think\b[^>]*>(.*?)</think>", re.S)
        while True:
            stripped = re.sub(r"^\s*<think>\s*</think>\s*", "", raw)
            if stripped == raw:
                break
            raw = stripped
        for match in pattern.finditer(raw):
            if match.group(1).strip():
                return "", True
        raw = pattern.sub(
            lambda m: "" if not m.group(1).strip() else m.group(0), raw)
    return raw.strip(), False


def _body_for(criteria, text):
    cleaned, _ = _prepare_text(criteria, text)
    return _body(cleaned)


def _sentence_count(text):
    body = _body(text)
    parts = [p for p in re.split(r"[。！？!?；;…]+", body) if p.strip()]
    return len(parts)


def _measured_chars(text):
    body = _body(text)
    return len(re.sub(r"[\s，。！？!?；;…、：:]+", "", body))


def _rate(rows, arm, key):
    items = [r for r in rows if r.get("arm") == arm and not r.get("error")]
    if not items:
        return 0.0
    return round(sum(1 for r in items if r.get(key)) / float(len(items)), 4)


def _reasoning_rate(rows, arm):
    return _rate(rows, arm, "reasoning_nonempty")


def _decide(criteria, rows, metrics):
    pc = criteria["pass_conditions"]
    base, _ = tlg.decide(rows, metrics, criteria)
    if base == "NOT_RUN":
        return base, "无有效样本"
    if base == "INSUFFICIENT":
        return base, "样本不足"
    if base == "ERROR":
        return base, "完成率/错误率/产物完整率未达冻结门槛"
    reasons = []
    if metrics["A"]["n"] < int(pc["min_pairs"]) or metrics["B"]["n"] < int(
            pc["min_pairs"]):
        reasons.append("A/B 有效样本不足")
    for arm in ("A", "B"):
        if _reasoning_rate(rows, arm) > float(pc["reasoning_nonempty_rate_max"]):
            reasons.append("%s reasoning 非空率超门槛" % arm)
        if _rate(rows, arm, "sentence_count_ok") < float(
                pc["sentence_count_ok_rate_min"]):
            reasons.append("%s 2—3 句达标率不足" % arm)
    if metrics["new_critical"] > int(pc["new_critical_max"]):
        reasons.append("new_critical 超门槛")
    if metrics["hit_rate_delta"] < float(pc["hit_rate_delta_min"]):
        reasons.append("hit_rate_delta 未达门槛")
    if metrics["mean_abs_error_ratio"] is None or metrics[
            "mean_abs_error_ratio"] > float(pc["mean_abs_error_ratio_max"]):
        reasons.append("mean_abs_error_ratio 未达门槛")
    if reasons:
        return "INEFFECTIVE", "锁定判据未全部满足：" + "；".join(reasons)
    return "PASS_CANDIDATE", "锁定判据全部满足且段落结构达标"


def _empty_report(criteria, decision, reason):
    return {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "decision": decision, "pair_count": 0,
        "completion_rate": 0.0, "api_error_rate": 0.0,
        "hit_rate_A": None, "hit_rate_B": None, "hit_rate_delta": None,
        "mean_abs_error_A": None, "mean_abs_error_B": None,
        "mean_abs_error_ratio": None,
        "observed_p25_A": None, "observed_p25_B": None,
        "observed_p50_A": None, "observed_p50_B": None,
        "observed_p75_A": None, "observed_p75_B": None,
        "eval_count_ratio": None, "elapsed_ratio": None,
        "sentence_count_ok_rate_A": None, "sentence_count_ok_rate_B": None,
        "new_critical": 0, "reasoning_nonempty_rate_A": None,
        "reasoning_nonempty_rate_B": None,
        "bias_schedule_sha256": bias_schedule_sha256(criteria),
        "pass_conditions": criteria["pass_conditions"],
        "reason": reason, "finished_at": _now(),
    }


def run(out_dir="", max_pairs=0, dry_run=False,
        criteria_path=DEFAULT_CRITERIA, preflight_only=False):
    criteria = load_criteria(criteria_path)
    if preflight_only:
        verify_prerequisite(criteria)
        verify_bias_contract(criteria)
        obj = run_preflight(criteria_path)
        print("[c082] preflight=%s reason=%s" % (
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
    bs_sha = bias_schedule_sha256(criteria)
    manifest = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "status": "dry_run" if dry_run else "running",
        "locked_at": criteria["locked_at"],
        "endpoint": rt["endpoint"], "model": rt["model"],
        "profile_sha256": "", "cards_sha256": "", "token_ids_sha256": "",
        "reference_sha256": criteria["prerequisite"]["reference_sha256"],
        "bias_schedule_sha256": bs_sha,
        "model_sha256": rt["model_sha256"],
        "server_sha256": rt["server_sha256"],
        "server_args_sha256": _sha256_obj(rt["server_args_locked"]),
        "preflight_sha256": "", "prerequisite_hashes": {},
        "chat_template_kwargs_sha256": _sha256_obj(rt["chat_template_kwargs"]),
        "pair_count": 0, "max_pairs": int(max_pairs or 0),
        "artifacts": art, "reason": "", "started_at": _now(),
    }
    try:
        verify_prerequisite(criteria)
        verify_bias_contract(criteria)
        manifest["prerequisite_hashes"] = {
            "c080": criteria["prerequisite"]["c080_report_sha256"],
            "c079": criteria["prerequisite"]["c079_report_sha256"],
            "c077": criteria["prerequisite"]["determinism_report_sha256"],
            "reference": criteria["prerequisite"]["reference_sha256"],
            "source": criteria["prerequisite"]["reference_source_sha256"],
        }
        preflight, pf_sha = verify_preflight(criteria)
        manifest["preflight_sha256"] = pf_sha
        token_ids = preflight["resolved"]
        cards = tlg.load_cards(criteria["inputs"]["cards_dir"],
                               criteria["inputs"]["card_min_files"])
        specs = build_specs(criteria, cards)
        if max_pairs:
            specs = specs[:int(max_pairs)]
        manifest["profile_sha256"] = _sha256_file(criteria["inputs"]["profile_path"])
        manifest["cards_sha256"] = tlg.cards_sha256(cards)
        manifest["pair_count"] = len(specs)
        manifest["token_ids_sha256"] = token_ids["sha256"]
        if dry_run:
            reason = "dry_run：只校验四重前置、判据、preflight、bias 表与输入，未调用模型"
            manifest["status"] = "NOT_RUN"
            manifest["reason"] = reason
            _atomic_write_json(art["manifest"], manifest)
            io.open(art["rows"], "w", encoding="utf-8").close()
            _atomic_write_json(art["report"], _empty_report(
                criteria, "NOT_RUN", reason))
            return {"status": "NOT_RUN", "reason": reason, "artifacts": art}
    except Exception as ex:
        reason = "preflight_fail_closed: %s: %s" % (type(ex).__name__, ex)
        manifest["status"] = "NOT_RUN"
        manifest["reason"] = reason
        _atomic_write_json(art["manifest"], manifest)
        io.open(art["rows"], "w", encoding="utf-8").close()
        _atomic_write_json(art["report"], _empty_report(
            criteria, "NOT_RUN", reason))
        return {"status": "NOT_RUN", "reason": reason, "artifacts": art}

    rows = []
    with io.open(art["rows"], "w", encoding="utf-8") as rf:
        for pi, spec in enumerate(specs):
            arms = ["A", "B"] if pi % 2 == 0 else ["B", "A"]
            for arm in arms:
                seed = _seed_base(criteria) + pi
                bias = tlg.make_bias(arm, spec["bucket"], token_ids, criteria)
                row = {
                    "pair_index": pi, "arm": arm, "bucket": spec["bucket"],
                    "target_chars": spec["target_chars"],
                    "prompt_sha256": _sha256_text(spec["prompt"]),
                    "seed": seed, "bias": bias,
                    "token_ids": token_ids["sha256"], "text": "",
                    "text_sha256": "", "reasoning": "", "reasoning_sha256": "",
                    "measured_chars": None, "sentence_count": 0,
                    "in_band": False, "eval_count": None,
                    "prompt_eval_count": None, "elapsed_sec": 0.0,
                    "critical": [], "error": "", "response_sha256": "",
                }
                t0 = time.time()
                try:
                    res = call_completion(criteria, spec["prompt"],
                                          spec["max_tokens"], seed, bias)
                    cleaned, think_tag_nonempty = _prepare_text(
                        criteria, res["text"])
                    body = _body(cleaned)
                    count = _sentence_count(body)
                    row["text"] = res["text"]
                    row["normalized_text"] = body
                    row["text_sha256"] = _sha256_text(res["text"])
                    row["reasoning"] = res["reasoning"]
                    row["reasoning_sha256"] = _sha256_text(res["reasoning"])
                    row["reasoning_nonempty"] = bool((res["reasoning"] or "").strip())
                    row["eval_count"] = res["completion_tokens"]
                    row["prompt_eval_count"] = res["prompt_tokens"]
                    row["response_sha256"] = res["response_sha256"]
                    row["measured_chars"] = _measured_chars(body)
                    row["sentence_count"] = count
                    row["sentence_count_ok"] = (
                        int(criteria["metrics"]["sentence_count_min"]) <= count
                        <= int(criteria["metrics"]["sentence_count_max"]))
                    row["in_band"] = tlg._in_band(
                        row["measured_chars"], spec["target_chars"],
                        float(criteria["metrics"]["band_tolerance"]))
                    row["critical"] = tlg._critical_for(
                        body, criteria["inputs"]["profile_path"])
                    if think_tag_nonempty:
                        row["error"] = "nonempty_think_tag"
                    elif not body.strip():
                        row["error"] = "empty_response"
                except Exception as ex:
                    row["error"] = "%s: %s" % (type(ex).__name__, ex)
                row["elapsed_sec"] = round(time.time() - t0, 2)
                rows.append(row)
                rf.write(json.dumps(row, ensure_ascii=False) + "\n")
                rf.flush()

    metrics = tlg.evaluate(rows, criteria)
    decision, reason = _decide(criteria, rows, metrics)
    report = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "decision": decision, "pair_count": len(specs),
        "completion_rate": metrics["completion_rate"],
        "api_error_rate": metrics["api_error_rate"],
        "hit_rate_A": metrics["A"]["hit_rate"],
        "hit_rate_B": metrics["B"]["hit_rate"],
        "hit_rate_delta": metrics["hit_rate_delta"],
        "mean_abs_error_A": metrics["A"]["mean_abs_error"],
        "mean_abs_error_B": metrics["B"]["mean_abs_error"],
        "mean_abs_error_ratio": metrics["mean_abs_error_ratio"],
        "observed_p25_A": metrics["A"]["observed_p25"],
        "observed_p25_B": metrics["B"]["observed_p25"],
        "observed_p50_A": metrics["A"]["observed_p50"],
        "observed_p50_B": metrics["B"]["observed_p50"],
        "observed_p75_A": metrics["A"]["observed_p75"],
        "observed_p75_B": metrics["B"]["observed_p75"],
        "eval_count_ratio": metrics["eval_count_ratio"],
        "elapsed_ratio": metrics["elapsed_ratio"],
        "sentence_count_ok_rate_A": _rate(rows, "A", "sentence_count_ok"),
        "sentence_count_ok_rate_B": _rate(rows, "B", "sentence_count_ok"),
        "new_critical": metrics["new_critical"],
        "reasoning_nonempty_rate_A": _reasoning_rate(rows, "A"),
        "reasoning_nonempty_rate_B": _reasoning_rate(rows, "B"),
        "bias_schedule_sha256": bs_sha,
        "pass_conditions": criteria["pass_conditions"],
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
    ap.add_argument("--max-pairs", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--preflight-only", action="store_true")
    args = ap.parse_args()
    try:
        res = run(args.out, args.max_pairs, args.dry_run, args.criteria,
                  args.preflight_only)
        print("[c082] status=%s reason=%s" % (
            res["status"], res.get("reason", "")))
        for k, v in (res.get("artifacts") or {}).items():
            print("  %s: %s" % (k, v))
    except GuideError as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
