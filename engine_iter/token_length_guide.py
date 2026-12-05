# -*- coding: utf-8 -*-
r"""token_length_guide.py — 隔离的 Token 级长度指引实验（C070/C071，零依赖）

边界（第一性原理）：
  当前推理服务 OpenAI 兼容端点只支持请求级静态 `logit_bias`，不支持逐步
  logits processor。因此本模块不是 GLoBo 复刻，只验证「按目标句长桶施加
  静态 EOS / 句末标点 bias」是否有可证伪收益。判据与产物结构在运行前锁定；
  运行时校验哈希，改判据即 fail-closed。

  C070 默认使用冻结的 Ollama 判据。
  C071 通过 --criteria 显式加载 llama.cpp + MiniCPM5-1B 判据；若判据含
  preflight_contract，则必须先完成 tokenizer roundtrip preflight，之后才允许
  进入 A/B 生成。

不接主链、不改门禁、不改账单、不调用平台模型、不训练、不微调。
"""
from __future__ import unicode_literals

import argparse
import hashlib
import io
import json
import math
import os
import re
import sys
import tempfile
import time
import urllib.request
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import safe_url  # C103-ITER：统一 scheme 白名单，拒绝 file:// 与自定义 scheme

DEFAULT_CRITERIA = os.path.join(HERE, "token_length_guide_criteria.json")


class GuideError(Exception):
    """fail-closed：判据漂移、端点不可用、token 解析不确定等。"""


def _sha256_text(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_obj(obj):
    return _sha256_text(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                                   default=str))


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _atomic_write_text(fp, text):
    parent = os.path.dirname(os.path.abspath(fp))
    os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tlg_", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, fp)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return fp


def _atomic_write_json(fp, obj):
    return _atomic_write_text(
        fp, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def compute_criteria_hash(data):
    # C102-ITER: superseded_by 是"历史数字已被 quality_gate.demo_baseline 取代"
    # 的只读索引标注，不是判据实质内容，与 criteria_hash 一样排除在哈希外。
    # 这样历史判据哈希与 output/c100_expert_samples/batch_manifest.json 等
    # 冻结证据保持不变（30 份判据哈希逐一核对零漂移）。
    d = dict(data or {})
    d.pop("criteria_hash", None)
    d.pop("superseded_by", None)
    return hashlib.sha256(json.dumps(d, ensure_ascii=False, sort_keys=True,
                                     default=str).encode("utf-8")).hexdigest()


def load_criteria(path=DEFAULT_CRITERIA):
    if not os.path.isfile(path):
        raise GuideError("缺判据文件：%s" % path)
    with io.open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise GuideError("判据文件必须是 JSON 对象")
    if data.get("status") != "locked_before_running":
        raise GuideError("判据状态不是 locked_before_running，拒绝运行")
    got = data.get("criteria_hash") or ""
    exp = compute_criteria_hash(data)
    if got != exp:
        raise GuideError("判据哈希不匹配（stored=%s computed=%s），拒绝运行" % (got, exp))
    return data


def _post_json(url, payload, timeout):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    try:
        # C103-ITER：经 safe_urlopen 校验 scheme/host 后再访问，避免裸 urlopen。
        with safe_url.safe_urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8")
    except Exception as ex:
        raise GuideError("%s 调用失败：%s: %s" % (url, type(ex).__name__, ex))
    try:
        return json.loads(raw)
    except ValueError as ex:
        raise GuideError("%s 返回非法 JSON：%s" % (url, ex))


def resolve_token_ids(criteria, model, timeout):
    """按模型词表解析 EOS/句末标点 token id；不确定即 fail-closed。"""
    tr = criteria["token_resolution"]
    tokenize_url = criteria["runtime"]["tokenize_endpoint"]
    detok_url = criteria["runtime"]["detokenize_endpoint"]
    tokenize_extra = dict(tr.get("tokenize_request_extra") or {})
    detok_extra = dict(tr.get("detokenize_request_extra") or {})
    detok_norm = dict(tr.get("detokenize_normalize") or {})

    def _normalize_detok(value):
        if not isinstance(value, str) or not detok_norm.get("strip"):
            return value
        return value.strip()

    resolved = {"eos_candidates": [], "punctuation": [], "unresolved": []}

    def one(candidate):
        err = None
        for key in tr.get("tokenize_request_keys", ["prompt"]):
            payload = {"model": model}
            payload[key] = candidate
            payload.update(tokenize_extra)
            try:
                resp = _post_json(tokenize_url, payload, timeout)
            except GuideError as ex:
                err = str(ex)
                continue
            toks = resp.get("tokens") if isinstance(resp, dict) else None
            if isinstance(toks, list) and len(toks) == 1 and isinstance(toks[0], int):
                tid = toks[0]
                back = None
                for rk in tr.get("detokenize_response_keys", ["text"]):
                    dpayload = {"model": model, "tokens": [tid]}
                    dpayload.update(detok_extra)
                    try:
                        dresp = _post_json(detok_url, dpayload, timeout)
                    except GuideError:
                        continue
                    if isinstance(dresp, dict) and rk in dresp:
                        back = dresp[rk]
                        break
                if _normalize_detok(back) != _normalize_detok(candidate):
                    err = "detokenize roundtrip mismatch: %r != %r" % (back, candidate)
                    continue
                return tid
            err = "tokenize result is not single token: %r" % (toks,)
        raise GuideError("token %r 解析失败：%s" % (candidate, err))

    for cand in tr.get("eos_candidates", []):
        try:
            tid = one(cand)
            resolved["eos_candidates"].append({"text": cand, "id": tid})
        except GuideError:
            resolved["unresolved"].append({"text": cand, "reason": "not_single_or_roundtrip"})
    if not resolved["eos_candidates"]:
        raise GuideError("EOS token 无法唯一解析；拒绝静态 logit_bias 实验")

    for cand in tr.get("punctuation_candidates", []):
        try:
            tid = one(cand)
            resolved["punctuation"].append({"text": cand, "id": tid})
        except GuideError:
            resolved["unresolved"].append({"text": cand, "reason": "not_single_or_roundtrip"})
    if len(resolved["punctuation"]) < int(tr.get("min_punctuation_ids", 2)):
        raise GuideError("句末标点 token 解析不足 %d 个" % tr.get("min_punctuation_ids", 2))

    resolved["model"] = model
    resolved["sha256"] = _sha256_obj(resolved)
    return resolved


def load_profile(path):
    if not os.path.isfile(path):
        raise GuideError("风格画像不存在：%s" % path)
    with io.open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    sc = (data or {}).get("sentence_chars") or {}
    vals = {}
    for key in ("p25", "p50", "p75"):
        try:
            vals[key] = float(sc[key])
        except (KeyError, TypeError, ValueError):
            raise GuideError("风格画像缺 sentence_chars.%s" % key)
    if not (0 < vals["p25"] < vals["p50"] < vals["p75"]):
        raise GuideError("句长分位非法：%r" % vals)
    return vals


def _card_brief(text):
    keep = []
    for line in (text or "").splitlines():
        if any(k in line for k in ("场景预算", "信息锚点", "出场人物",
                                   "反AI味约束", "情绪曲线", "本章目标")):
            keep.append(line.strip())
    if keep:
        return "\n".join(keep[:6])
    return re.sub(r"\s+", " ", (text or "").strip())[:400]


def load_cards(cards_dir, min_files):
    if not os.path.isdir(cards_dir):
        raise GuideError("章卡目录不存在：%s" % cards_dir)
    files = sorted(f for f in os.listdir(cards_dir)
                   if f.endswith(".md") and re.search(r"第\s*\d+\s*章", f))
    if len(files) < int(min_files):
        raise GuideError("真实章卡不足 %d 份：%d" % (min_files, len(files)))
    cards = []
    for fn in files:
        fp = os.path.join(cards_dir, fn)
        with io.open(fp, encoding="utf-8-sig") as f:
            text = f.read()
        cards.append({"file": fn, "sha256": _sha256_text(text),
                      "brief": _card_brief(text)})
    return cards


def cards_sha256(cards):
    return _sha256_obj([{"file": c["file"], "sha256": c["sha256"]} for c in cards])


def _file_sha256_and_size(path):
    if not path or not os.path.isfile(path):
        raise GuideError("文件不存在：%s" % path)
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def run_preflight(criteria_path=DEFAULT_CRITERIA):
    """生成前隔离验证：只调用 tokenizer/detokenizer，不做任何生成。"""
    criteria = load_criteria(criteria_path)
    pc = criteria.get("preflight_contract")
    if not pc:
        raise GuideError("判据未定义 preflight_contract，拒绝 preflight")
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
        obj["server_binary_sha256"], _ = _file_sha256_and_size(
            rt.get("server_binary"))
        obj["model_sha256"], obj["model_size"] = _file_sha256_and_size(
            rt.get("model_path"))
        expected_size = rt.get("model_expected_size")
        if expected_size is not None and obj["model_size"] != int(expected_size):
            raise GuideError("模型大小 %d != 锁定值 %d" % (
                obj["model_size"], int(expected_size)))
        profile = load_profile(criteria["inputs"]["profile_path"])
        cards = load_cards(criteria["inputs"]["cards_dir"],
                           criteria["inputs"]["card_min_files"])
        specs = build_specs(criteria, profile, cards)
        token_ids = resolve_token_ids(
            criteria, rt["model"], int(rt["timeout_sec"]))
        obj["resolved"] = token_ids
        obj["token_ids_sha256"] = token_ids["sha256"]
        obj["profile_sha256"] = _sha256_file(criteria["inputs"]["profile_path"])
        obj["cards_sha256"] = cards_sha256(cards)
        obj["spec_count"] = len(specs)
        obj["status"] = pc.get("status_pass", "PASS")
        obj["reason"] = "tokenizer roundtrip PASS；未调用生成端点"
    except Exception as ex:
        obj["reason"] = "%s: %s" % (type(ex).__name__, ex)
    _atomic_write_json(fp, obj)
    return obj


def load_preflight(criteria, expected):
    """读取并校验 preflight；任何缺字段、漂移或失败均 fail-closed。"""
    pc = criteria.get("preflight_contract")
    if not pc:
        return None, ""
    fp = pc["file"]
    if not os.path.isfile(fp):
        raise GuideError("缺 preflight 产物：%s" % fp)
    with io.open(fp, encoding="utf-8-sig") as f:
        data = json.load(f)
    for key in pc.get("required_fields", []):
        if key not in data:
            raise GuideError("preflight 缺字段：%s" % key)
    if data.get("status") != pc.get("status_pass", "PASS"):
        raise GuideError("preflight 状态不是 %s：%s" % (
            pc.get("status_pass", "PASS"), data.get("status")))
    if data.get("criteria_hash") != criteria.get("criteria_hash"):
        raise GuideError("preflight 判据哈希漂移")
    for key in ("server_binary_sha256", "model_sha256", "model_size"):
        if data.get(key) != expected.get(key):
            raise GuideError("preflight %s 漂移：%r != %r" % (
                key, data.get(key), expected.get(key)))
    tid_sha = data.get("token_ids_sha256")
    resolved = data.get("resolved")
    if not tid_sha or not isinstance(resolved, dict):
        raise GuideError("preflight 缺 token_ids_sha256 或 resolved")
    base = dict(resolved)
    base.pop("sha256", None)
    if _sha256_obj(base) != tid_sha:
        raise GuideError("preflight token_ids_sha256 与 resolved 不一致")
    return data, _sha256_file(fp)


def build_specs(criteria, profile, cards):
    tpl = criteria["inputs"]["prompt_template"]
    specs = []
    for bucket in criteria["inputs"]["buckets"]:
        name = bucket["name"]
        source = bucket["source"]
        if source not in profile:
            raise GuideError("bucket %s 引用未知分位 %s" % (name, source))
        target = int(round(profile[source] * float(bucket["factor"])))
        if target <= 0:
            raise GuideError("bucket %s 目标非法" % name)
        max_tokens = min(160, max(32, int(math.ceil(target * 1.6))))
        for ci, card in enumerate(cards):
            prompt = tpl.replace("{brief}", card["brief"]).replace(
                "{target_chars}", str(target))
            specs.append({"bucket": name, "target_chars": target,
                          "card": card["file"], "card_sha256": card["sha256"],
                          "max_tokens": max_tokens, "prompt": prompt})
    return specs


def _first_sentence(text):
    s = (text or "").strip()
    if not s:
        return ""
    parts = re.split(r"(?<=[。！？!?；;…])", s)
    return next((p for p in parts if p.strip()), "")


def _measured_chars(text):
    import release_gate as rg
    s = _first_sentence(text)
    return len(re.sub(r"\s+", "", rg.PUNCT.sub("", s)))


def _pct(values, q):
    vals = sorted(v for v in values if isinstance(v, (int, float)))
    if not vals:
        return None
    k = (len(vals) - 1) * float(q)
    lo, hi = int(k), min(int(k) + 1, len(vals) - 1)
    return round(vals[lo] + (vals[hi] - vals[lo]) * (k - lo), 2)


def _in_band(measured, target, tol):
    return target * (1 - tol) <= measured <= target * (1 + tol)


def _critical_for(text, profile_path):
    import release_gate as rg
    cfg = {"quality_rules": {"release_gate": {"enabled": True}}}
    try:
        with tempfile.TemporaryDirectory(prefix="tlg_ledger_") as led:
            with io.open(profile_path, "rb") as src, \
                    io.open(os.path.join(led, "style_profile.json"), "wb") as dst:
                dst.write(src.read())
            fs = rg.check(text or "", "", 1, cfg, led) or []
        return sorted({str(f.get("title") or "") for f in fs
                       if isinstance(f, dict) and f.get("severity") == "critical"})
    except Exception as ex:
        return ["CHECK_ERROR:%s" % type(ex).__name__]


def make_bias(arm, bucket, token_ids, criteria):
    if arm == "A":
        return {}
    sched = criteria["bias_schedule"].get(bucket)
    if not sched:
        raise GuideError("bias_schedule 缺 bucket：%s" % bucket)
    out = {str(token_ids["eos_candidates"][0]["id"]): int(sched["eos"])}
    for row in token_ids["punctuation"]:
        out[str(row["id"])] = int(sched["punct"])
    return out


def call_completion(criteria, model, prompt, max_tokens, seed, bias, timeout):
    rt = criteria["runtime"]
    payload = {
        "model": model, "prompt": prompt, "stream": False,
        "max_tokens": int(max_tokens), "temperature": rt["temperature"],
        "top_p": rt["top_p"], "seed": int(seed),
        "stop": list(rt["stop"]), "logit_bias": dict(bias or {}),
    }
    resp = _post_json(rt["endpoint"], payload, timeout)
    choices = resp.get("choices") if isinstance(resp, dict) else None
    text = ""
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        text = choices[0].get("text") or ""
    usage = resp.get("usage") if isinstance(resp, dict) else {}
    usage = usage if isinstance(usage, dict) else {}
    return {
        "text": text,
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "response_sha256": _sha256_obj(resp),
    }


def evaluate(rows, criteria):
    pc = criteria["pass_conditions"]
    by = {"A": [], "B": []}
    for r in rows:
        if r.get("arm") in by and not r.get("error"):
            by[r["arm"]].append(r)
    tol = float(criteria["metrics"]["band_tolerance"])
    out = {}
    for arm, items in by.items():
        hits = [1 if r.get("in_band") else 0 for r in items]
        errs = [abs(float(r["measured_chars"]) - float(r["target_chars"]))
                for r in items if isinstance(r.get("measured_chars"), (int, float))]
        vals = [r["measured_chars"] for r in items
                if isinstance(r.get("measured_chars"), (int, float))]
        evals = [r["eval_count"] for r in items
                 if isinstance(r.get("eval_count"), (int, float)) and r["eval_count"] > 0]
        elapsed = [r["elapsed_sec"] for r in items]
        out[arm] = {
            "n": len(items),
            "hit_rate": round(sum(hits) / float(len(hits)), 4) if hits else 0.0,
            "mean_abs_error": round(sum(errs) / float(len(errs)), 2) if errs else None,
            "observed_p25": _pct(vals, .25), "observed_p50": _pct(vals, .5),
            "observed_p75": _pct(vals, .75),
            "mean_eval_count": round(sum(evals) / float(len(evals)), 1) if evals else None,
            "mean_elapsed": round(sum(elapsed) / float(len(elapsed)), 2) if elapsed else None,
            "critical_count": sum(len(r.get("critical") or []) for r in items),
        }
    a, b = out["A"], out["B"]
    out["hit_rate_delta"] = round(b["hit_rate"] - a["hit_rate"], 4)
    out["mean_abs_error_ratio"] = (
        round(b["mean_abs_error"] / a["mean_abs_error"], 4)
        if a["mean_abs_error"] and b["mean_abs_error"] is not None else None)
    out["eval_count_ratio"] = (
        round(b["mean_eval_count"] / a["mean_eval_count"], 4)
        if a["mean_eval_count"] and b["mean_eval_count"] else None)
    out["elapsed_ratio"] = (
        round(b["mean_elapsed"] / a["mean_elapsed"], 4)
        if a["mean_elapsed"] and b["mean_elapsed"] else None)
    out["new_critical"] = max(0, b["critical_count"] - a["critical_count"])
    total = len(rows)
    out["completion_rate"] = round(
        sum(1 for r in rows if r.get("text") and not r.get("error")) / float(total), 4
    ) if total else 0.0
    out["api_error_rate"] = round(
        sum(1 for r in rows if r.get("error")) / float(total), 4) if total else 0.0
    out["artifact_completeness"] = round(
        sum(1 for r in rows if r.get("text_sha256")) / float(total), 4) if total else 0.0
    out["pass_conditions"] = pc
    return out


def decide(rows, metrics, criteria):
    pc = criteria["pass_conditions"]
    if not rows:
        return "NOT_RUN", "无有效样本"
    if len(rows) < int(pc["min_pairs"]):
        return "INSUFFICIENT", "样本 %d < 锁定门槛 %d" % (len(rows), pc["min_pairs"])
    if metrics["api_error_rate"] > float(pc["api_error_rate_max"]):
        return "ERROR", "API 错误率 %.3f > %.3f" % (
            metrics["api_error_rate"], pc["api_error_rate_max"])
    if metrics["completion_rate"] < float(pc["completion_rate"]):
        return "ERROR", "完成率 %.3f < %.3f" % (
            metrics["completion_rate"], pc["completion_rate"])
    if metrics["artifact_completeness"] < float(pc["artifact_completeness"]):
        return "ERROR", "产物完整率不足"
    ok = (
        metrics["hit_rate_delta"] >= float(pc["hit_rate_delta_min"])
        and metrics["mean_abs_error_ratio"] is not None
        and metrics["mean_abs_error_ratio"] <= float(pc["mean_abs_error_ratio_max"])
        and metrics["new_critical"] <= int(pc["new_critical_max"])
    )
    return ("PASS_CANDIDATE", "锁定判据全部满足") if ok else (
        "INEFFECTIVE", "锁定判据未全部满足")


def _empty_report(criteria, decision, reason):
    pc = criteria["pass_conditions"]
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
        "new_critical": 0, "pass_conditions": pc, "reason": reason,
        "finished_at": _now(),
    }


def _write_not_run_artifacts(art, manifest, criteria, decision, reason):
    manifest["status"] = decision
    manifest["reason"] = reason
    _atomic_write_json(art["manifest"], manifest)
    io.open(art["rows"], "w", encoding="utf-8").close()
    _atomic_write_json(art["report"], _empty_report(criteria, decision, reason))


def run(out_dir="", max_pairs=0, dry_run=False, criteria_path=DEFAULT_CRITERIA):
    criteria = load_criteria(criteria_path)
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
        "status": "running" if not dry_run else "dry_run",
        "locked_at": criteria["locked_at"],
        "endpoint": rt["endpoint"], "model": rt["model"],
        "profile_sha256": "", "cards_sha256": "", "token_ids_sha256": "",
        "server_binary_sha256": "", "model_sha256": "", "model_size": None,
        "preflight_sha256": "", "preflight_status": "not_required",
        "pair_count": 0, "max_pairs": int(max_pairs or 0),
        "artifacts": art, "reason": "",
        "started_at": _now(),
    }

    preflight = None
    if criteria.get("preflight_contract"):
        try:
            bin_sha, _ = _file_sha256_and_size(rt.get("server_binary"))
            model_sha, model_size = _file_sha256_and_size(rt.get("model_path"))
            expected = {
                "server_binary_sha256": bin_sha,
                "model_sha256": model_sha,
                "model_size": model_size,
            }
            preflight, pf_sha = load_preflight(criteria, expected)
            manifest.update({
                "server_binary_sha256": bin_sha,
                "model_sha256": model_sha,
                "model_size": model_size,
                "preflight_sha256": pf_sha,
                "preflight_status": preflight.get("status", ""),
                "token_ids_sha256": preflight.get("token_ids_sha256", ""),
            })
        except Exception as ex:
            reason = "preflight_fail_closed: %s: %s" % (type(ex).__name__, ex)
            _write_not_run_artifacts(art, manifest, criteria, "NOT_RUN", reason)
            return {"decision": "NOT_RUN", "manifest": art["manifest"],
                    "rows": art["rows"], "report": art["report"], "reason": reason}

    try:
        profile = load_profile(criteria["inputs"]["profile_path"])
        cards = load_cards(criteria["inputs"]["cards_dir"],
                           criteria["inputs"]["card_min_files"])
        specs = build_specs(criteria, profile, cards)
        if max_pairs:
            specs = specs[:int(max_pairs)]
        manifest["profile_sha256"] = _sha256_file(criteria["inputs"]["profile_path"])
        manifest["cards_sha256"] = cards_sha256(cards)
        manifest["pair_count"] = len(specs)
        if dry_run:
            reason = "dry_run：只校验判据与输入，未调用模型"
            _write_not_run_artifacts(art, manifest, criteria, "NOT_RUN", reason)
            return {"decision": "NOT_RUN", "manifest": art["manifest"],
                    "rows": art["rows"], "report": art["report"], "reason": reason}

        if preflight is not None:
            token_ids = preflight["resolved"]
        else:
            token_ids = resolve_token_ids(criteria, rt["model"], int(rt["timeout_sec"]))
        manifest["token_ids_sha256"] = token_ids["sha256"]
    except Exception as ex:
        reason = "%s: %s" % (type(ex).__name__, ex)
        _write_not_run_artifacts(art, manifest, criteria, "NOT_RUN", reason)
        return {"decision": "NOT_RUN", "manifest": art["manifest"],
                "rows": art["rows"], "report": art["report"], "reason": reason}

    rows = []
    with io.open(art["rows"], "w", encoding="utf-8") as rf:
        for pi, spec in enumerate(specs):
            arms = ["A", "B"] if pi % 2 == 0 else ["B", "A"]
            for arm in arms:
                seed = 1000 + pi
                bias = make_bias(arm, spec["bucket"], token_ids, criteria)
                row = {
                    "pair_index": pi, "arm": arm, "bucket": spec["bucket"],
                    "target_chars": spec["target_chars"],
                    "prompt_sha256": _sha256_text(spec["prompt"]),
                    "seed": seed, "bias": bias, "token_ids": token_ids["sha256"],
                    "text": "", "text_sha256": "", "measured_chars": None,
                    "in_band": False, "eval_count": None,
                    "prompt_eval_count": None, "elapsed_sec": 0.0,
                    "critical": [], "error": "",
                }
                t0 = time.time()
                try:
                    res = call_completion(criteria, rt["model"], spec["prompt"],
                                          spec["max_tokens"], seed, bias,
                                          int(rt["timeout_sec"]))
                    row["text"] = res["text"]
                    row["text_sha256"] = _sha256_text(res["text"])
                    row["eval_count"] = res["completion_tokens"]
                    row["prompt_eval_count"] = res["prompt_tokens"]
                    row["measured_chars"] = _measured_chars(res["text"])
                    row["in_band"] = _in_band(
                        row["measured_chars"], spec["target_chars"],
                        float(criteria["metrics"]["band_tolerance"]))
                    row["critical"] = _critical_for(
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
    decision, reason = decide(rows, metrics, criteria)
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
        "new_critical": metrics["new_critical"],
        "pass_conditions": criteria["pass_conditions"],
        "reason": reason, "finished_at": _now(),
    }
    _atomic_write_json(art["report"], report)
    manifest["status"] = decision
    manifest["reason"] = reason
    manifest["finished_at"] = _now()
    _atomic_write_json(art["manifest"], manifest)
    return {"decision": decision, "manifest": art["manifest"],
            "rows": art["rows"], "report": art["report"], "reason": reason}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--criteria", default=DEFAULT_CRITERIA,
                    help="冻结判据文件；默认 token_length_guide_criteria.json")
    ap.add_argument("--out", default="", help="产物目录")
    ap.add_argument("--max-pairs", type=int, default=0,
                    help="仅用于 smoke test；少于锁定 30 对时结果只能 INSUFFICIENT")
    ap.add_argument("--dry-run", action="store_true",
                    help="只校验判据与输入，不调用模型")
    ap.add_argument("--preflight-only", action="store_true",
                    help="只做 tokenizer roundtrip 与文件哈希验证，不做生成")
    args = ap.parse_args()
    try:
        if args.preflight_only:
            obj = run_preflight(args.criteria)
            print("[token_length_guide] preflight=%s reason=%s" % (
                obj.get("status"), obj.get("reason")))
            print("  artifact: %s" % load_criteria(args.criteria)[
                "preflight_contract"]["file"])
            return
        res = run(args.out, args.max_pairs, args.dry_run, args.criteria)
        print("[token_length_guide] decision=%s reason=%s" % (
            res["decision"], res["reason"]))
        for k in ("manifest", "rows", "report"):
            if res.get(k):
                print("  %s: %s" % (k, res[k]))
    except GuideError as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
