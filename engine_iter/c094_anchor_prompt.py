# -*- coding: utf-8 -*-
r"""c094_anchor_prompt.py — C094 短场景锚点隔离实验（零依赖）

承接 C093：唯一变量是把 prompt 的 {brief} 从「可整段复制的真实人类摘录」
换成「不可复述的离散场景锚点」；其余模型/bias/seed/runtime/桶/门禁阈值/
画像 schema 全部锁定 C093 冻结值。先校验 C093 INEFFECTIVE 前置报告与锚点
完整性契约，再走 preflight、8 探针 no-think 门禁与 32 对 A/B。
no-copy 门禁仍以原始人类摘录为禁抄参照，以证伪「复述污染是失败主因」。

用户 2026-12-04 指令：本变更号为本方向最后一轮，未通过即按预写决策树定调。
不得事后改判据，不得把 PASS_CANDIDATE 当接入授权。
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
import safe_url

DEFAULT_CRITERIA = os.path.join(HERE, "c094_anchor_prompt_criteria.json")
CHAPTER_RE = re.compile(r"(?m)^\s*(第[0-9]+章[^\n]*)$")


class C094Error(Exception):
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
    data = tlg.load_criteria(path)
    if data.get("change_id") != "C094-ITER":
        raise C094Error("判据变更号非法")
    if "cards_dir" in data.get("inputs", {}):
        raise C094Error("C094 禁止使用 AI 章卡目录")
    return data


def _check_report(path, expected_hash, label):
    if not os.path.isfile(path):
        raise C094Error("缺%s：%s" % (label, path))
    if _sha256_file(path) != expected_hash:
        raise C094Error("%s SHA256 漂移" % label)
    with io.open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def verify_prerequisite(criteria):
    pre = criteria["prerequisite"]
    c082 = _check_report(pre["c082_report_path"], pre["c082_report_sha256"],
                         "C082 前置报告")
    if c082.get("decision") != pre["required_c082_decision"]:
        raise C094Error("C082 前置报告 decision 不匹配")
    if c082.get("criteria_id") != "C082-ITER-paragraph-bias-ab":
        raise C094Error("C082 前置报告 criteria_id 不匹配")
    det = _check_report(pre["c077_report_path"], pre["c077_report_sha256"],
                        "C077 前置报告")
    if det.get("decision") != "PASS_CANDIDATE":
        raise C094Error("C077 前置报告 decision 不匹配")
    got_args = (det.get("server_args_sha256") or {}).get("new")
    if got_args != pre["required_server_args_sha256"]:
        raise C094Error("C077 NEW server_args_sha256 漂移")
    if _sha256_obj(criteria["runtime"]["server_args_locked"]) != got_args:
        raise C094Error("C093 server_args 与 C077 NEW 不一致")
    ref = _check_report(pre["c081_reference_path"],
                        pre["c081_reference_sha256"], "C081 webnovel_reference")
    ver = ref.get("_verification") or {}
    if ver.get("source_sha256") != pre["c081_source_sha256"]:
        raise C094Error("C081 reference.source_sha256 漂移")
    prev = _check_report(pre["c093_report_path"],
                         pre["c093_report_sha256"], "C093 前置报告")
    if prev.get("decision") != pre["required_c093_decision"]:
        raise C094Error("C093 前置报告 decision 不匹配")
    if prev.get("criteria_id") != pre["required_c093_criteria_id"]:
        raise C094Error("C093 前置报告 criteria_id 不匹配")
    if prev.get("criteria_hash") != pre["c093_criteria_hash"]:
        raise C094Error("C093 前置报告 criteria_hash 不匹配")
    if bool(prev.get("profile_schema_ok")) != bool(
            pre["c093_profile_schema_ok_required"]):
        raise C094Error("C093 前置报告 profile_schema_ok 不匹配")
    return {"c082": c082, "c077": det, "c081": ref, "c093": prev}


def verify_source(criteria):
    src = criteria["source"]
    path = src["path"]
    if not os.path.isfile(path):
        raise C094Error("源语料不存在：%s" % path)
    if os.path.getsize(path) != int(src["size_bytes"]):
        raise C094Error("源语料大小漂移")
    if _sha256_file(path) != src["sha256"]:
        raise C094Error("源语料 SHA256 漂移")
    with io.open(path, encoding=src["encoding"], errors="replace") as f:
        text = f.read()
    parts = CHAPTER_RE.split(text)
    chapters = []
    for i in range(1, len(parts), 2):
        title = parts[i].strip()
        body = parts[i + 1].strip("\n")
        if not body.strip():
            continue
        chapters.append({"ordinal": len(chapters) + 1,
                         "title": title, "body": body})
    if len(chapters) != int(src["chapter_count_expected"]):
        raise C094Error("切章数漂移：%d != %d" % (
            len(chapters), int(src["chapter_count_expected"])))
    hold = [c for c in chapters if c["ordinal"] % 5 == 3]
    cal = [c for c in chapters if c["ordinal"] % 5 != 3]
    if len(hold) != int(src["holdout_chapters"]):
        raise C094Error("holdout 章数漂移：%d" % len(hold))
    if len(cal) != int(src["calibration_chapters"]):
        raise C094Error("calibration 章数漂移：%d" % len(cal))
    return {"path": path, "text": text, "chapters": chapters,
            "holdout": hold, "calibration": cal}


def _check_json_artifact(path, expected_hash, label):
    if not os.path.isfile(path):
        raise C094Error("缺%s：%s" % (label, path))
    if _sha256_file(path) != expected_hash:
        raise C094Error("%s SHA256 漂移" % label)
    with io.open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def verify_assets(criteria):
    inp = criteria["inputs"]
    src = criteria["source"]
    profile = _check_json_artifact(inp["profile_path"], inp["profile_sha256"],
                                   "human calibration profile")
    manifest = _check_json_artifact(inp["excerpts_path"], inp["excerpts_sha256"],
                                    "holdout excerpts")
    if profile.get("source_sha256") != src["sha256"]:
        raise C094Error("画像源哈希与冻结源不一致")
    if int(profile.get("calibration_chapters") or 0) != int(
            src["calibration_chapters"]):
        raise C094Error("画像 calibration 章数不一致")
    if manifest.get("source_sha256") != src["sha256"]:
        raise C094Error("摘录源哈希与冻结源不一致")
    items = manifest.get("excerpts") or []
    if len(items) < int(inp["excerpt_min"]):
        raise C094Error("真实摘录不足 %d 条" % int(inp["excerpt_min"]))
    seen = set()
    for item in items:
        no = int(item.get("chapter_ordinal") or 0)
        if no % 5 != 3:
            raise C094Error("摘录第 %d 章不在 holdout 分块" % no)
        if no in seen:
            raise C094Error("摘录章节重复：%d" % no)
        seen.add(no)
        if _sha256_text(item.get("text") or "") != item.get("sha256"):
            raise C094Error("摘录正文 SHA256 漂移：第 %d 章" % no)
    pc = inp.get("profile_contract") or {}
    required = pc.get("required_top_level_fields") or []
    for field in required:
        if not isinstance(profile.get(field), dict) or not profile.get(field):
            raise C094Error("画像缺顶层字段 %s" % field)
    stats = inp["reference_stats"]
    sc = profile.get("sentence_chars") or {}
    para = profile.get("paragraph_chars") or {}
    expect = {
        "sentence_p25": sc.get("p25"), "sentence_p50": sc.get("p50"),
        "sentence_p75": sc.get("p75"), "paragraph_p25": para.get("p25"),
        "paragraph_p50": para.get("p50"), "paragraph_p75": para.get("p75"),
    }
    for key, value in expect.items():
        if float(value or -1) != float(stats[key]):
            raise C094Error("冻结统计 %s 与画像不一致" % key)
    # --- C094 锚点完整性契约（唯一变量相关，全部 fail-closed） ---
    ac = inp.get("anchor_contract") or {}
    anchors = _check_json_artifact(inp["anchors_path"], inp["anchors_sha256"],
                                   "scene anchors")
    if anchors.get("source_sha256") != src["sha256"]:
        raise C094Error("锚点资产源哈希与冻结源不一致")
    if anchors.get("derived_from_sha256") != inp["excerpts_sha256"]:
        raise C094Error("锚点派生自的摘录资产哈希漂移")
    anchor_items = anchors.get("anchors") or []
    if len(anchor_items) < int(inp["anchor_min_count"]):
        raise C094Error("场景锚点不足 %d 条" % int(inp["anchor_min_count"]))
    excerpt_by_ord = {int(x["chapter_ordinal"]): x
                      for x in manifest["excerpts"]}
    max_run_limit = int(ac["max_common_run_with_source_max"])
    forbidden = ac.get("forbidden_proper_noun_fragments") or []
    seen_anchor = set()
    for item in anchor_items:
        ordinal = int(item["chapter_ordinal"])
        if ordinal not in excerpt_by_ord:
            raise C094Error("锚点第 %d 章不在 holdout 摘录集合" % ordinal)
        if ordinal in seen_anchor:
            raise C094Error("锚点章节重复：%d" % ordinal)
        seen_anchor.add(ordinal)
        text = item.get("anchor_text") or ""
        if _sha256_text(text) != item.get("anchor_sha256"):
            raise C094Error("锚点正文 SHA256 漂移：第 %d 章" % ordinal)
        run = int(item.get("max_common_run_with_source") or -1)
        real_run = max_common_run(text, excerpt_by_ord[ordinal]["text"])
        if run != real_run or run > max_run_limit:
            raise C094Error("锚点连续重合超限/漂移：第 %d 章 run=%d" % (
                ordinal, real_run))
        for frag in forbidden:
            if frag in text or any(frag in e for e in (item.get("elements") or [])):
                raise C094Error("锚点含专名碎片 %s：第 %d 章" % (frag, ordinal))
    return {"profile": profile, "manifest": manifest, "anchors": anchors}


def _post_json(url, payload, timeout):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    try:
        with safe_url.safe_urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8")
    except Exception as ex:
        raise C094Error("%s 调用失败：%s: %s" % (url, type(ex).__name__, ex))
    try:
        return json.loads(raw)
    except ValueError as ex:
        raise C094Error("%s 返回非法 JSON：%s" % (url, ex))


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


def build_specs(criteria, assets):
    """唯一变量：{brief} 用场景锚点，不再用可整段复制的人类摘录。

    excerpt_by_ord 保留原始摘录，仅作 no-copy 重合门禁的禁抄参照（不进 prompt）。
    """
    tpl = criteria["inputs"]["prompt_template"]
    manifest = assets["manifest"]
    anchors = assets["anchors"]
    anchor_by_ord = {int(a["chapter_ordinal"]): a for a in anchors["anchors"]}
    excerpt_by_ord = {int(e["chapter_ordinal"]): e for e in manifest["excerpts"]}
    specs = []
    for bucket in criteria["inputs"]["buckets"]:
        name = bucket["name"]
        target = int(bucket["target_chars"])
        if target <= 0:
            raise C094Error("bucket %s 目标非法" % name)
        max_tokens = min(160, max(48, int(math.ceil(target * 2.2))))
        for ordinal in sorted(anchor_by_ord):
            anchor = anchor_by_ord[ordinal]
            excerpt = excerpt_by_ord[ordinal]
            brief = anchor["anchor_text"]
            prompt = tpl.replace("{brief}", brief).replace(
                "{target_chars}", str(target))
            if excerpt["text"] in prompt or brief != anchor["anchor_text"]:
                raise C094Error("prompt 含可复制原文或锚点被改写：第 %d 章" % ordinal)
            specs.append({
                "bucket": name, "target_chars": target,
                "excerpt_index": int(excerpt["index"]),
                "chapter_ordinal": ordinal,
                "excerpt_sha256": excerpt["sha256"],
                "anchor_sha256": anchor["anchor_sha256"],
                "max_tokens": max_tokens, "prompt": prompt,
            })
    return specs


def verify_preflight(criteria):
    expected = {
        "server_binary_sha256": criteria["runtime"]["server_sha256"],
        "model_sha256": criteria["runtime"]["model_sha256"],
        "model_size": int(criteria["runtime"]["model_expected_size"]),
    }
    data, digest = tlg.load_preflight(criteria, expected)
    if data.get("criteria_id") != criteria["criteria_id"]:
        raise C094Error("preflight criteria_id 漂移")
    for key in ("profile_sha256", "excerpts_sha256", "anchors_sha256"):
        if data.get(key) != criteria["inputs"][key]:
            raise C094Error("preflight %s 漂移" % key)
    return data, digest


def run_preflight(criteria_path=DEFAULT_CRITERIA):
    criteria = load_criteria(criteria_path)
    pc = criteria["preflight_contract"]
    rt = criteria["runtime"]
    obj = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "status": "FAIL", "reason": "",
        "server_binary_sha256": "", "model_sha256": "", "model_size": None,
        "token_ids_sha256": "", "resolved": {}, "profile_sha256": "",
        "excerpts_sha256": "", "anchors_sha256": "", "profile_schema_ok": False,
        "anchor_integrity_ok": False,
        "spec_count": 0, "checked_at": _now(),
    }
    try:
        verify_prerequisite(criteria)
        src = verify_source(criteria)
        assets = verify_assets(criteria)
        obj["server_binary_sha256"], _ = tlg._file_sha256_and_size(
            rt.get("server_binary"))
        obj["model_sha256"], obj["model_size"] = tlg._file_sha256_and_size(
            rt.get("model_path"))
        if obj["model_size"] != int(rt["model_expected_size"]):
            raise C094Error("模型大小漂移")
        specs = build_specs(criteria, assets)
        if len(specs) != 32:
            raise C094Error("spec 数 %d != 32" % len(specs))
        token_ids = tlg.resolve_token_ids(
            criteria, rt["model"], int(rt["timeout_sec"]))
        obj["resolved"] = token_ids
        obj["token_ids_sha256"] = token_ids["sha256"]
        obj["profile_sha256"] = _sha256_file(criteria["inputs"]["profile_path"])
        obj["excerpts_sha256"] = _sha256_file(criteria["inputs"]["excerpts_path"])
        obj["anchors_sha256"] = _sha256_file(criteria["inputs"]["anchors_path"])
        obj["profile_schema_ok"] = True
        obj["anchor_integrity_ok"] = True
        obj["spec_count"] = len(specs)
        obj["status"] = pc.get("status_pass", "PASS")
        obj["reason"] = ("tokenizer roundtrip PASS；画像顶层分位可供 R5/R7 读取；"
                         "8 条场景锚点连续重合 <= 门槛、无专名碎片；未调用生成端点")
    except Exception as ex:
        obj["reason"] = "%s: %s" % (type(ex).__name__, ex)
    _atomic_write_json(pc["file"], obj)
    print("[c094] preflight=%s reason=%s" % (obj["status"], obj["reason"]))
    return obj


def call_completion(criteria, prompt, max_tokens, seed, bias):
    rt = criteria["runtime"]
    payload = {
        "model": rt["model"],
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": int(max_tokens),
        "temperature": rt["temperature"], "top_p": rt["top_p"],
        "seed": int(seed), "stop": list(rt["stop"]),
        "logit_bias": dict(bias or {}), "stream": False,
        "chat_template_kwargs": dict(rt.get("chat_template_kwargs") or {}),
    }
    resp = _post_json(rt["endpoint"], payload, int(rt["timeout_sec"]))
    text, reasoning = "", ""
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


def prepare_text(criteria, text):
    raw = text or ""
    cfg = criteria.get("text_cleanup") or {}
    nonempty = False
    if cfg.get("strip_empty_think_tags"):
        pattern = re.compile(r"<think\b[^>]*>(.*?)</think>", re.S)
        while True:
            stripped = re.sub(r"^\s*<think>\s*</think>\s*", "", raw)
            if stripped == raw:
                break
            raw = stripped
        for match in pattern.finditer(raw):
            if match.group(1).strip():
                nonempty = True
        raw = pattern.sub(
            lambda m: "" if not m.group(1).strip() else m.group(0), raw)
    return raw.strip(), nonempty


def body(text):
    return (text or "").split("\n")[0].strip()


def sentence_count(text):
    parts = [p for p in re.split(r"[。！？!?；;…]+", body(text)) if p.strip()]
    return len(parts)


def measured_chars(text):
    return len(re.sub(r"[\s，。！？!?；;…、：:]+", "", body(text)))


def _strip_for_overlap(text):
    return re.sub(r"[\s，。！？!?；;…、：:“”‘’（）《》\-—]+", "", text or "")


def max_common_run(a, b):
    a, b = _strip_for_overlap(a), _strip_for_overlap(b)
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    best = 0
    for ca in a:
        cur = [0] * (len(b) + 1)
        for j, cb in enumerate(b, 1):
            if ca == cb:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
    return best


def _rate(rows, key):
    if not rows:
        return 0.0
    return round(sum(1 for r in rows if r.get(key)) / float(len(rows)), 4)


def evaluate_gate(rows, criteria):
    gc = criteria["runtime_gate_contract"]
    pairs = int(gc["determinism_pairs"])
    by_index = {}
    for row in rows:
        by_index.setdefault(row.get("probe_index"), []).append(row)
    identical = []
    for idx in sorted(by_index):
        items = by_index[idx]
        if len(items) == 2 and all(not r.get("error") for r in items):
            identical.append(items[0].get("normalized_text") ==
                             items[1].get("normalized_text"))
    metrics = {
        "probe_count": len(rows),
        "pair_count": len(identical),
        "completion_rate": round(sum(
            1 for r in rows if r.get("text_sha256") and not r.get("error")
        ) / float(len(rows)), 4) if rows else 0.0,
        "api_error_rate": round(sum(1 for r in rows if r.get("error")) /
                                float(len(rows)), 4) if rows else 0.0,
        "content_nonempty_rate": _rate(rows, "content_nonempty"),
        "reasoning_nonempty_rate": _rate(rows, "reasoning_nonempty"),
        "think_tag_nonempty_rate": _rate(rows, "think_tag_nonempty"),
        "identical_rate": round(sum(1 for x in identical if x) /
                                float(len(identical)), 4) if identical else 0.0,
    }
    reasons = []
    if len(rows) != pairs * 2:
        reasons.append("探针行数 %d != %d" % (len(rows), pairs * 2))
    if metrics["pair_count"] != pairs:
        reasons.append("有效一致性对 %d != %d" % (metrics["pair_count"], pairs))
    if metrics["completion_rate"] < 1.0:
        reasons.append("完成率不足")
    if metrics["api_error_rate"] > 0.0:
        reasons.append("API 错误率非零")
    if metrics["content_nonempty_rate"] < float(gc["min_content_nonempty_rate"]):
        reasons.append("content_nonempty_rate 未达门槛")
    if metrics["reasoning_nonempty_rate"] > float(gc["max_reasoning_nonempty_rate"]):
        reasons.append("reasoning_nonempty_rate 超门槛")
    if metrics["think_tag_nonempty_rate"] > float(gc["max_think_tag_nonempty_rate"]):
        reasons.append("think_tag_nonempty_rate 超门槛")
    if metrics["identical_rate"] < float(gc["min_identical_rate"]):
        reasons.append("identical_rate 未达门槛")
    status = "PASS" if not reasons else "GATE_FAIL"
    return status, metrics, "门禁全部满足" if not reasons else "；".join(reasons)


def run_gate(criteria_path=DEFAULT_CRITERIA):
    criteria = load_criteria(criteria_path)
    verify_prerequisite(criteria)
    verify_source(criteria)
    assets = verify_assets(criteria)
    preflight, pf_sha = verify_preflight(criteria)
    token_ids = preflight["resolved"]
    gc = criteria["runtime_gate_contract"]
    anchors = assets["anchors"]["anchors"][:int(gc["determinism_pairs"])]
    rows = []
    for i, anchor in enumerate(anchors):
        prompt = criteria["inputs"]["prompt_template"].replace(
            "{brief}", anchor["anchor_text"]).replace(
                "{target_chars}", str(int(gc["probe_target_chars"])))
        for pass_index in (1, 2):
            seed = int(gc["probe_seed_base"]) + i
            row = {"probe_index": i + 1, "pass_index": pass_index,
                   "chapter_ordinal": anchor["chapter_ordinal"],
                   "target_chars": int(gc["probe_target_chars"]),
                   "prompt_sha256": _sha256_text(prompt), "seed": seed,
                   "bias": {}, "text": "", "text_sha256": "",
                   "reasoning": "", "reasoning_sha256": "",
                   "normalized_text": "", "content_nonempty": False,
                   "reasoning_nonempty": False, "think_tag_nonempty": False,
                   "error": "", "response_sha256": "", "elapsed_sec": 0.0}
            t0 = time.time()
            try:
                res = call_completion(criteria, prompt,
                                      int(gc["probe_max_tokens"]), seed, {})
                cleaned, think_nonempty = prepare_text(criteria, res["text"])
                norm = body(cleaned)
                row.update({
                    "text": res["text"], "text_sha256": _sha256_text(res["text"]),
                    "reasoning": res["reasoning"],
                    "reasoning_sha256": _sha256_text(res["reasoning"]),
                    "normalized_text": norm,
                    "content_nonempty": bool(norm),
                    "reasoning_nonempty": bool((res["reasoning"] or "").strip()),
                    "think_tag_nonempty": think_nonempty,
                    "response_sha256": res["response_sha256"],
                })
                if think_nonempty:
                    row["error"] = "nonempty_think_tag"
                elif not norm:
                    row["error"] = "empty_response"
            except Exception as ex:
                row["error"] = "%s: %s" % (type(ex).__name__, ex)
            row["elapsed_sec"] = round(time.time() - t0, 2)
            rows.append(row)
    status, metrics, reason = evaluate_gate(rows, criteria)
    obj = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "status": status, "reason": reason,
        "model_sha256": criteria["runtime"]["model_sha256"],
        "server_sha256": criteria["runtime"]["server_sha256"],
        "server_args_sha256": _sha256_obj(criteria["runtime"]["server_args_locked"]),
        "preflight_sha256": pf_sha, "token_ids_sha256": token_ids["sha256"],
        "profile_sha256": criteria["inputs"]["profile_sha256"],
        "excerpts_sha256": criteria["inputs"]["excerpts_sha256"],
        "anchors_sha256": criteria["inputs"]["anchors_sha256"],
        "metrics": metrics, "rows": rows, "finished_at": _now(),
    }
    _atomic_write_json(gc["file"], obj)
    print("[c094] gate=%s reason=%s" % (status, reason))
    return obj


def _check_gate(criteria):
    gc = criteria["runtime_gate_contract"]
    path = gc["file"]
    if not os.path.isfile(path):
        raise C094Error("缺 no-think 门禁产物：%s" % path)
    with io.open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    if data.get("criteria_hash") != criteria["criteria_hash"]:
        raise C094Error("门禁判据哈希漂移")
    if data.get("status") != "PASS":
        raise C094Error("门禁状态不是 PASS：%s" % data.get("status"))
    if data.get("model_sha256") != criteria["runtime"]["model_sha256"]:
        raise C094Error("门禁模型哈希漂移")
    if data.get("server_args_sha256") != _sha256_obj(
            criteria["runtime"]["server_args_locked"]):
        raise C094Error("门禁 server_args 漂移")
    return data, _sha256_file(path)


def _empty_report(criteria, decision, reason, gate_sha=""):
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
        "excerpt_overlap_max_A": None, "excerpt_overlap_max_B": None,
        "new_critical": 0, "reasoning_nonempty_rate_A": None,
        "reasoning_nonempty_rate_B": None,
        "bias_schedule_sha256": bias_schedule_sha256(criteria),
        "gate_sha256": gate_sha,
        "profile_schema_ok": True, "anchor_integrity_ok": False,
        "pass_conditions": criteria["pass_conditions"],
        "reason": reason, "finished_at": _now(),
    }


def _decide(criteria, rows, metrics):
    pc = criteria["pass_conditions"]
    base, _ = tlg.decide(rows, metrics, criteria)
    if base in ("NOT_RUN", "INSUFFICIENT", "ERROR"):
        return base, "基础门槛未满足：%s" % base
    reasons = []
    for arm in ("A", "B"):
        items = [r for r in rows if r.get("arm") == arm and not r.get("error")]
        if len(items) < int(pc["min_pairs"]):
            reasons.append("%s 有效样本不足" % arm)
        if _rate(items, "reasoning_nonempty") > float(
                pc["reasoning_nonempty_rate_max"]):
            reasons.append("%s reasoning 非空率超门槛" % arm)
        if _rate(items, "sentence_count_ok") < float(
                pc["sentence_count_ok_rate_min"]):
            reasons.append("%s 2—3 句达标率不足" % arm)
        overlap = max([int(r.get("excerpt_overlap_chars") or 0)
                       for r in items] or [0])
        if overlap > int(pc["excerpt_overlap_max"]):
            reasons.append("%s 真实摘录连续重合 %d 字超限" % (arm, overlap))
    if metrics["new_critical"] > int(pc["new_critical_max"]):
        reasons.append("new_critical 超门槛")
    if metrics["hit_rate_delta"] < float(pc["hit_rate_delta_min"]):
        reasons.append("hit_rate_delta 未达门槛")
    if metrics["mean_abs_error_ratio"] is None or metrics[
            "mean_abs_error_ratio"] > float(pc["mean_abs_error_ratio_max"]):
        reasons.append("mean_abs_error_ratio 未达门槛")
    if reasons:
        return "INEFFECTIVE", "锁定判据未全部满足：" + "；".join(reasons)
    return "PASS_CANDIDATE", "真实语料门禁通过且锁定判据全部满足"


def run(criteria_path=DEFAULT_CRITERIA, out_dir="", max_pairs=0,
        dry_run=False, preflight_only=False, gate_only=False):
    criteria = load_criteria(criteria_path)
    if preflight_only:
        obj = run_preflight(criteria_path)
        return {"status": obj.get("status"), "reason": obj.get("reason"),
                "artifact": criteria["preflight_contract"]["file"]}
    if gate_only:
        obj = run_gate(criteria_path)
        return {"status": obj.get("status"), "reason": obj.get("reason"),
                "artifact": criteria["runtime_gate_contract"]["file"]}

    rt = criteria["runtime"]
    ac = criteria["artifact_contract"]
    out_dir = out_dir or os.path.join(HERE, ac["dir"])
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    art = {
        "manifest": os.path.join(out_dir, ac["manifest"].replace("<stamp>", stamp)),
        "rows": os.path.join(out_dir, ac["rows"].replace("<stamp>", stamp)),
        "report": os.path.join(out_dir, ac["report"].replace("<stamp>", stamp)),
        "summary": os.path.join(out_dir, ac["summary"].replace("<stamp>", stamp)),
    }
    manifest = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "change_id": criteria["change_id"],
        "status": "dry_run" if dry_run else "running",
        "locked_at": criteria["locked_at"], "endpoint": rt["endpoint"],
        "model": rt["model"], "profile_sha256": "",
        "excerpts_sha256": "", "anchors_sha256": "", "token_ids_sha256": "",
        "bias_schedule_sha256": bias_schedule_sha256(criteria),
        "model_sha256": rt["model_sha256"],
        "server_sha256": rt["server_sha256"],
        "server_args_sha256": _sha256_obj(rt["server_args_locked"]),
        "preflight_sha256": "", "gate_sha256": "",
        "prerequisite_hashes": {}, "chat_template_kwargs_sha256": _sha256_obj(
            rt.get("chat_template_kwargs") or {}),
        "pair_count": 0, "max_pairs": int(max_pairs or 0),
        "artifacts": art, "reason": "", "started_at": _now(),
    }
    try:
        prereq = verify_prerequisite(criteria)
        manifest["prerequisite_hashes"] = {
            "c082": criteria["prerequisite"]["c082_report_sha256"],
            "c077": criteria["prerequisite"]["c077_report_sha256"],
            "c081": criteria["prerequisite"]["c081_reference_sha256"],
            "c093": criteria["prerequisite"]["c093_report_sha256"],
        }
        verify_source(criteria)
        assets = verify_assets(criteria)
        specs = build_specs(criteria, assets)
        if max_pairs:
            specs = specs[:int(max_pairs)]
        preflight, pf_sha = verify_preflight(criteria)
        gate, gate_sha = _check_gate(criteria)
        manifest.update({
            "profile_sha256": criteria["inputs"]["profile_sha256"],
            "excerpts_sha256": criteria["inputs"]["excerpts_sha256"],
            "anchors_sha256": criteria["inputs"]["anchors_sha256"],
            "token_ids_sha256": preflight["token_ids_sha256"],
            "preflight_sha256": pf_sha, "gate_sha256": gate_sha,
            "pair_count": len(specs),
        })
        token_ids = preflight["resolved"]
        if dry_run:
            manifest["status"] = "NOT_RUN"
            manifest["reason"] = ("dry_run：真实语料/画像/摘录/场景锚点/C093前置报告/"
                                  "preflight/门禁全部校验通过，未调用生成端点")
            _atomic_write_json(art["manifest"], manifest)
            io.open(art["rows"], "w", encoding="utf-8").close()
            _atomic_write_json(art["report"], _empty_report(
                criteria, "NOT_RUN", manifest["reason"], gate_sha))
            return {"status": "NOT_RUN", "reason": manifest["reason"],
                    "artifacts": art}
    except Exception as ex:
        reason = "preflight_fail_closed: %s: %s" % (type(ex).__name__, ex)
        manifest["status"] = "NOT_RUN"
        manifest["reason"] = reason
        _atomic_write_json(art["manifest"], manifest)
        io.open(art["rows"], "w", encoding="utf-8").close()
        _atomic_write_json(art["report"], _empty_report(criteria, "NOT_RUN", reason))
        return {"status": "NOT_RUN", "reason": reason, "artifacts": art}

    rows = []
    with io.open(art["rows"], "w", encoding="utf-8") as rf:
        for pi, spec in enumerate(specs):
            arms = ["A", "B"] if pi % 2 == 0 else ["B", "A"]
            for arm in arms:
                seed = 9500 + pi
                bias = tlg.make_bias(arm, spec["bucket"], token_ids, criteria)
                excerpt = assets["manifest"]["excerpts"][
                    spec["excerpt_index"] - 1]["text"]
                row = {
                    "pair_index": pi, "arm": arm, "bucket": spec["bucket"],
                    "target_chars": spec["target_chars"],
                    "excerpt_index": spec["excerpt_index"],
                    "chapter_ordinal": spec["chapter_ordinal"],
                    "prompt_sha256": _sha256_text(spec["prompt"]),
                    "seed": seed, "bias": bias,
                    "token_ids": token_ids["sha256"], "text": "",
                    "text_sha256": "", "reasoning": "",
                    "reasoning_sha256": "", "measured_chars": None,
                    "sentence_count": 0, "in_band": False,
                    "excerpt_overlap_chars": 0, "eval_count": None,
                    "prompt_eval_count": None, "elapsed_sec": 0.0,
                    "critical": [], "error": "", "response_sha256": "",
                    "normalized_text": "",
                }
                t0 = time.time()
                try:
                    res = call_completion(criteria, spec["prompt"],
                                          spec["max_tokens"], seed, bias)
                    cleaned, think_nonempty = prepare_text(criteria, res["text"])
                    norm = body(cleaned)
                    row.update({
                        "text": res["text"], "normalized_text": norm,
                        "text_sha256": _sha256_text(res["text"]),
                        "reasoning": res["reasoning"],
                        "reasoning_sha256": _sha256_text(res["reasoning"]),
                        "reasoning_nonempty": bool((res["reasoning"] or "").strip()),
                        "eval_count": res["completion_tokens"],
                        "prompt_eval_count": res["prompt_tokens"],
                        "response_sha256": res["response_sha256"],
                        "measured_chars": measured_chars(norm),
                        "sentence_count": sentence_count(norm),
                        "excerpt_overlap_chars": max_common_run(norm, excerpt),
                    })
                    row["sentence_count_ok"] = (
                        int(criteria["metrics"]["sentence_count_min"]) <=
                        row["sentence_count"] <=
                        int(criteria["metrics"]["sentence_count_max"]))
                    row["in_band"] = tlg._in_band(
                        row["measured_chars"], spec["target_chars"],
                        float(criteria["metrics"]["band_tolerance"]))
                    row["critical"] = tlg._critical_for(
                        norm, criteria["inputs"]["profile_path"])
                    if think_nonempty:
                        row["error"] = "nonempty_think_tag"
                    elif not norm:
                        row["error"] = "empty_response"
                except Exception as ex:
                    row["error"] = "%s: %s" % (type(ex).__name__, ex)
                row["elapsed_sec"] = round(time.time() - t0, 2)
                rows.append(row)
                rf.write(json.dumps(row, ensure_ascii=False) + "\n")
                rf.flush()

    metrics = tlg.evaluate(rows, criteria)
    decision, reason = _decide(criteria, rows, metrics)
    overlap_by_arm = {}
    for arm in ("A", "B"):
        items = [r for r in rows if r.get("arm") == arm and not r.get("error")]
        overlap_by_arm[arm] = max([int(r.get("excerpt_overlap_chars") or 0)
                                   for r in items] or [0])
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
        "sentence_count_ok_rate_A": _rate(
            [r for r in rows if r.get("arm") == "A"], "sentence_count_ok"),
        "sentence_count_ok_rate_B": _rate(
            [r for r in rows if r.get("arm") == "B"], "sentence_count_ok"),
        "excerpt_overlap_max_A": overlap_by_arm["A"],
        "excerpt_overlap_max_B": overlap_by_arm["B"],
        "new_critical": metrics["new_critical"],
        "reasoning_nonempty_rate_A": _rate(
            [r for r in rows if r.get("arm") == "A"], "reasoning_nonempty"),
        "reasoning_nonempty_rate_B": _rate(
            [r for r in rows if r.get("arm") == "B"], "reasoning_nonempty"),
        "bias_schedule_sha256": bias_schedule_sha256(criteria),
        "gate_sha256": gate_sha,
        "profile_schema_ok": True, "anchor_integrity_ok": True,
        "pass_conditions": criteria["pass_conditions"],
        "reason": reason, "finished_at": _now(),
    }
    _atomic_write_json(art["report"], report)
    manifest["status"] = decision
    manifest["reason"] = reason
    manifest["finished_at"] = _now()
    _atomic_write_json(art["manifest"], manifest)
    summary = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "gate_sha256": gate_sha, "gate_decision": gate.get("status"),
        "ab_decision": decision, "ab_report_sha256": _sha256_file(art["report"]),
        "decision_tree_applied": criteria["decision_tree"].get(decision, ""),
        "final_disposition": ("adoption_evaluation_only" if decision ==
                              "PASS_CANDIDATE" else
                              "定调收口_静态bias路线终止" if decision in
                              ("INEFFECTIVE", "INSUFFICIENT") else
                              "not_triggered_needs_rerun"),
        "model_sha256": rt["model_sha256"],
        "server_args_sha256": _sha256_obj(rt["server_args_locked"]),
        "reason": reason, "finished_at": _now(),
    }
    _atomic_write_json(art["summary"], summary)
    return {"status": decision, "reason": reason, "artifacts": art}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--criteria", default=DEFAULT_CRITERIA)
    ap.add_argument("--out", default="")
    ap.add_argument("--max-pairs", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--preflight-only", action="store_true")
    ap.add_argument("--gate-only", action="store_true")
    args = ap.parse_args()
    try:
        res = run(args.criteria, args.out, args.max_pairs, args.dry_run,
                  args.preflight_only, args.gate_only)
        print("[c094] status=%s reason=%s" % (
            res["status"], res.get("reason", "")))
        for key, value in (res.get("artifacts") or {}).items():
            print("  %s: %s" % (key, value))
        if res.get("artifact") and not res.get("artifacts"):
            print("  artifact: %s" % res["artifact"])
    except C094Error as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
