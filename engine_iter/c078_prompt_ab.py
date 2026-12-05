# -*- coding: utf-8 -*-
r"""c078_prompt_ab.py — C078 提示单变量 A/B（零依赖）

在 C077 确认的新 server_args 下，只改变章卡 brief 中的负约束片段：
A 臂使用原 brief；B 臂仅删除“禁用=…；”片段，保留“必含=…”“信息锚点=…”正向锚点。
同模型、同运行参数、同 seed、空 bias、32 对交替出场。判据、前置证据哈希与
产物结构运行前锁定；漂移即 fail-closed。不接主链、不改门禁/账单、不训练、不微调。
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

DEFAULT_CRITERIA = os.path.join(HERE, "c078_prompt_ab_criteria.json")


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


def brief_transform_sha256(criteria):
    return _sha256_obj(criteria["inputs"]["brief_transform"])


def transform_brief(criteria, brief):
    """只删除反AI味约束行中的 禁用=…； 片段，其余字符逐字保留。"""
    rule = criteria["inputs"]["brief_transform"]
    if rule.get("a_arm") != "original_brief_unchanged":
        raise GuideError("brief_transform.a_arm 漂移")
    if rule.get("b_arm") != "remove_only_the_禁用_phrase_from_the_反AI味约束_line":
        raise GuideError("brief_transform.b_arm 漂移")
    lines = (brief or "").splitlines()
    out = []
    matched = 0
    for line in lines:
        if "反AI味约束" in line and "禁用=" in line:
            new_line, n = re.subn(r"禁用=[^；]*；", "", line)
            if n != 1 or new_line == line:
                raise GuideError("禁用片段无法唯一剥离")
            out.append(new_line)
            matched += 1
        else:
            out.append(line)
    if matched != 1:
        raise GuideError("反AI味约束禁用片段未命中唯一行")
    result = "\n".join(out)
    if not result.strip():
        raise GuideError("brief 转换后为空")
    return result


def verify_prerequisite(criteria):
    pre = criteria["prerequisite"]
    fp = pre["report_path"]
    if not os.path.isfile(fp):
        raise GuideError("缺 C077 前置报告：%s" % fp)
    if _sha256_file(fp) != pre["report_sha256"]:
        raise GuideError("C077 前置报告 SHA256 漂移")
    with io.open(fp, encoding="utf-8-sig") as f:
        data = json.load(f)
    if data.get("criteria_id") != pre["required_criteria_id"]:
        raise GuideError("C077 前置报告 criteria_id 不匹配")
    if data.get("criteria_hash") != pre["required_criteria_hash"]:
        raise GuideError("C077 前置报告 criteria_hash 不匹配")
    if data.get("decision") != pre["required_decision"]:
        raise GuideError("C077 前置报告 decision 不匹配：%s" % data.get("decision"))
    if float(data.get("new_identical_rate", 0.0)) < float(
            pre["required_new_identical_rate_min"]):
        raise GuideError("C077 NEW 逐字一致率未达门槛")
    got_args = (data.get("server_args_sha256") or {}).get("new")
    if got_args != pre["required_server_args_sha256"]:
        raise GuideError("C077 NEW server_args_sha256 漂移")
    return data


def verify_preflight(criteria):
    expected = {
        "server_binary_sha256": criteria["runtime"]["server_sha256"],
        "model_sha256": criteria["runtime"]["model_sha256"],
        "model_size": int(criteria["runtime"]["model_expected_size"]),
    }
    return tlg.load_preflight(criteria, expected)


def build_prompts(criteria, profile, cards):
    specs = tlg.build_specs(criteria, profile, cards)
    by_file = {c["file"]: c for c in cards}
    tpl = criteria["inputs"]["prompt_template"]
    pairs = []
    for spec in specs:
        card = by_file.get(spec["card"])
        if not card:
            raise GuideError("spec 引用缺章卡：%s" % spec["card"])
        b_brief = transform_brief(criteria, card["brief"])
        b_prompt = tpl.replace("{brief}", b_brief).replace(
            "{target_chars}", str(spec["target_chars"]))
        if b_prompt == spec["prompt"]:
            raise GuideError("B 臂提示与 A 臂相同，单变量未生效")
        pairs.append({
            "bucket": spec["bucket"], "target_chars": spec["target_chars"],
            "max_tokens": spec["max_tokens"],
            "a_prompt": spec["prompt"], "b_prompt": b_prompt,
            "a_brief_sha256": _sha256_text(card["brief"]),
            "b_brief_sha256": _sha256_text(b_brief),
        })
    return pairs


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
        "logit_bias": {},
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


def _reasoning_rate(rows, arm):
    items = [r for r in rows if r.get("arm") == arm and not r.get("error")]
    if not items:
        return 0.0
    return round(sum(1 for r in items if (r.get("reasoning") or "").strip())
                 / float(len(items)), 4)


def _empty_report(criteria, decision, reason, pair_count):
    pc = criteria["pass_conditions"]
    return {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "decision": decision, "pair_count": pair_count,
        "completion_rate": 0.0, "api_error_rate": 0.0,
        "hit_rate_A": None, "hit_rate_B": None, "hit_rate_delta": None,
        "mean_abs_error_A": None, "mean_abs_error_B": None,
        "mean_abs_error_ratio": None,
        "observed_p25_A": None, "observed_p25_B": None,
        "observed_p50_A": None, "observed_p50_B": None,
        "observed_p75_A": None, "observed_p75_B": None,
        "eval_count_ratio": None, "elapsed_ratio": None,
        "new_critical": 0, "reasoning_nonempty_rate_A": None,
        "reasoning_nonempty_rate_B": None,
        "brief_transform_sha256": brief_transform_sha256(criteria),
        "pass_conditions": pc, "reason": reason, "finished_at": _now(),
    }


def run(out_dir="", max_pairs=0, dry_run=False,
        criteria_path=DEFAULT_CRITERIA, preflight_only=False):
    criteria = load_criteria(criteria_path)
    if preflight_only:
        verify_prerequisite(criteria)
        obj = tlg.run_preflight(criteria_path)
        print("[c078] preflight=%s reason=%s" % (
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
    bt_sha = brief_transform_sha256(criteria)
    manifest = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "status": "dry_run" if dry_run else "running",
        "locked_at": criteria["locked_at"],
        "endpoint": rt["endpoint"], "model": rt["model"],
        "profile_sha256": "", "cards_sha256": "", "token_ids_sha256": "",
        "brief_transform_sha256": bt_sha,
        "model_sha256": rt["model_sha256"],
        "server_sha256": rt["server_sha256"],
        "server_args_sha256": _sha256_obj(rt["server_args_locked"]),
        "preflight_sha256": "", "prerequisite_report_sha256": "",
        "chat_template_kwargs_sha256": _sha256_obj(rt["chat_template_kwargs"]),
        "pair_count": 0, "artifacts": art, "reason": "", "started_at": _now(),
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
        pairs = build_prompts(criteria, profile, cards)
        if max_pairs:
            pairs = pairs[:int(max_pairs)]
        manifest["profile_sha256"] = _sha256_file(criteria["inputs"]["profile_path"])
        manifest["cards_sha256"] = tlg.cards_sha256(cards)
        manifest["pair_count"] = len(pairs)
        manifest["token_ids_sha256"] = token_ids["sha256"]
        if dry_run:
            reason = "dry_run：只校验前置证据、判据、preflight、brief 转换与输入，未调用模型"
            manifest["status"] = "NOT_RUN"
            manifest["reason"] = reason
            _atomic_write_json(art["manifest"], manifest)
            io.open(art["rows"], "w", encoding="utf-8").close()
            _atomic_write_json(art["report"], _empty_report(
                criteria, "NOT_RUN", reason, len(pairs)))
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
        for pi, pair in enumerate(pairs):
            arms = ["A", "B"] if pi % 2 == 0 else ["B", "A"]
            for arm in arms:
                prompt = pair["a_prompt"] if arm == "A" else pair["b_prompt"]
                brief_sha = pair["a_brief_sha256"] if arm == "A" else pair[
                    "b_brief_sha256"]
                seed = _seed_base(criteria) + pi
                row = {
                    "pair_index": pi, "arm": arm, "bucket": pair["bucket"],
                    "target_chars": pair["target_chars"],
                    "prompt_sha256": _sha256_text(prompt),
                    "brief_sha256": brief_sha, "seed": seed,
                    "bias": {}, "text": "", "text_sha256": "", "reasoning": "",
                    "reasoning_sha256": "", "measured_chars": None,
                    "in_band": False, "eval_count": None,
                    "prompt_eval_count": None, "elapsed_sec": 0.0,
                    "critical": [], "error": "", "response_sha256": "",
                }
                t0 = time.time()
                try:
                    res = call_completion(criteria, prompt,
                                          pair["max_tokens"], seed)
                    row["text"] = res["text"]
                    row["text_sha256"] = _sha256_text(res["text"])
                    row["reasoning"] = res["reasoning"]
                    row["reasoning_sha256"] = _sha256_text(res["reasoning"])
                    row["eval_count"] = res["completion_tokens"]
                    row["prompt_eval_count"] = res["prompt_tokens"]
                    row["response_sha256"] = res["response_sha256"]
                    row["measured_chars"] = tlg._measured_chars(res["text"])
                    row["in_band"] = tlg._in_band(
                        row["measured_chars"], pair["target_chars"],
                        float(criteria["metrics"]["band_tolerance"]))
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

    metrics = tlg.evaluate(rows, criteria)
    decision, reason = tlg.decide(rows, metrics, criteria)
    report = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "decision": decision, "pair_count": len(pairs),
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
        "new_critical": metrics["new_critical"],
        "reasoning_nonempty_rate_A": _reasoning_rate(rows, "A"),
        "reasoning_nonempty_rate_B": _reasoning_rate(rows, "B"),
        "brief_transform_sha256": bt_sha,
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
        print("[c078] status=%s reason=%s" % (
            res["status"], res.get("reason", "")))
        for k, v in (res.get("artifacts") or {}).items():
            print("  %s: %s" % (k, v))
    except GuideError as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
