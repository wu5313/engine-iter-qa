# -*- coding: utf-8 -*-
"""C133-ITER：把 C132 修好的装置原样用在 7B（qwen2.5:7b）上。

复用与不复用，界线划在「测量」与「编排」之间：
- **复用**（import c132_l1_probe）：SYS、SCHEMA、OPTIONS、one_call、validate、
  classify_evidence / evidence_kind / evidence_check、detect_loop、load_packs。
  import 而不是复制，是为了让「证据怎么判」在 1B 与 7B 之间**逐字同一**，
  否则两轮数字不可比。
- **不复用**：run 与 analyze。C132 的编排是双臂的（V1 要求两臂齐全），
  本轮预注册只跑 A 臂（生产形态），直接复用会因缺 raw 臂误判 INVALID。

产物落 output/c133_l1_probe_7b/，不复用 c131/c132 目录。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import sys
import time

import c132_l1_probe as base
import safe_url

base.MODEL = "qwen2.5:7b"
MODEL = base.MODEL
OUT_DIR = os.path.join("output", "c133_l1_probe_7b")
HERE = base.HERE


def _backend(endpoint):
    """记录后端：size_vram>0 表示有显存/共享显存在用，0 表示纯 CPU 回退。"""
    try:
        with safe_url.safe_urlopen(endpoint.rstrip("/") + "/api/ps", timeout=10) as r:
            d = json.load(r)
        for m in d.get("models", []):
            if m.get("name", "").startswith(MODEL.split(":")[0]):
                return {"size": m.get("size"), "size_vram": m.get("size_vram"),
                        "vram_ratio": round((m.get("size_vram") or 0) / (m.get("size") or 1), 3),
                        "context_length": m.get("context_length"),
                        "note": "size_vram=0 即纯 CPU 回退"}
    except Exception as ex:
        return {"error": str(ex)[:120]}
    return {}


def invalid_reason(msg, env):
    """C133：格式不合格时必须说清是哪一项不合格，并把原文完整留下。
    C132 只存 output_head(240 字符)，导致「能解析却被 validate 拒」无法定位——
    这属可审计性缺陷（同 C131 的 R22），本变更号内先补上。"""
    if env is None:
        return "parse_error"
    if not isinstance(env, dict):
        return "not_object"
    if env.get("status") not in base.STATUSES:
        return "status_not_in_enum:%r" % (env.get("status"),)
    fs = env.get("findings")
    if not isinstance(fs, list):
        return "findings_not_list:%s" % type(fs).__name__
    for i, it in enumerate(fs):
        if not isinstance(it, dict):
            return "item%s_not_dict" % i
        if it.get("severity") not in base.SEVERITIES:
            return "item%s_severity_bad:%r" % (i, it.get("severity"))
        for k in ("title", "detail", "evidence"):
            v = it.get(k)
            if not isinstance(v, str) or not v.strip():
                return "item%s_empty_%s:%r" % (i, k, v)
    return "unknown"


def call_full(endpoint, pack_text, options=None, schema=None):
    """与 base.one_call 完全同参同判定，只多记完整原文与解析结果。

    为什么要这一层：base.one_call 只存 output_head(240 字符)，一旦出现
    「能解析但被 validate 拒」，事后无法复核是哪一项不合格（C131 的 R22 同型）。
    本函数的 parse/validate/detect_loop 全部调用 base，判定口径与 1B 轮逐字同一。

    C134 起 `schema` 为可选参数：缺省 `base.SCHEMA`（行为与 C133 完全一致），
    供 A/B 两臂各自传入不同 schema，避免复制一份编排逻辑造成两侧脱钩。
    """
    body = {"model": base.MODEL, "stream": False, "think": base.THINK,
            "messages": [{"role": "system", "content": base.SYS},
                         {"role": "user", "content": pack_text}],
            "options": options or base.OPTIONS, "format": schema or base.SCHEMA}
    t0 = time.time()
    try:
        d = base.post(endpoint, "/api/chat", body)
    except Exception as ex:
        raw = getattr(ex, "read", lambda: b"")()
        return {"api_error": raw.decode("utf-8", "replace")[:300] or str(ex)[:300],
                "elapsed_sec": round(time.time() - t0, 2)}
    msg = (d.get("message") or {}).get("content", "") or ""
    env, perr = base.parse_envelope(msg)
    valid, consist = base.validate(env)
    per, cnt = base.detect_loop(msg)
    r = {"api_error": None, "elapsed_sec": round(time.time() - t0, 2),
         "done_reason": d.get("done_reason"), "eval_count": d.get("eval_count"),
         "prompt_eval_count": d.get("prompt_eval_count"),
         "output_sha256": base.hashlib.sha256(msg.encode("utf-8")).hexdigest()[:16],
         "output_chars": len(msg), "parse_error": perr,
         "loop_detected": per is not None, "loop_period": per, "loop_repeats": cnt,
         "format_valid": valid, "self_consistent": consist,
         "status": (env or {}).get("status") if valid else None,
         "n_findings": len(env.get("findings") or []) if valid else 0,
         "output_head": msg[:240].replace("\n", " "),
         "findings": (env.get("findings") or []) if valid else []}
    if not valid:
        r["invalid_reason"] = invalid_reason(msg, env)
        r["output_full"] = msg[:4000]
    return r


def run(endpoint, root, crit):
    packs = base.load_packs()
    log = {"meta": {
        "change_id": "C133-ITER", "criteria_hash": crit["criteria_hash"],
        "endpoint": endpoint, "model": MODEL, "options": base.OPTIONS,
        "arms": ["schema"], "arms_note": "预注册只跑 A 臂（生产形态），B 臂不跑",
        "apparatus_from": "C132-ITER（import c132_l1_probe，SYS/schema/证据判定逐字同一）",
        "pack_count": len(packs), "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "note_not_signature": "探针证据，非 UAT 签字；不回写正文、不进生成上下文"},
        "records": []}
    try:
        with safe_url.safe_urlopen(endpoint.rstrip("/") + "/api/tags", timeout=10) as r:
            tl = json.load(r).get("models", [])
        log["meta"]["models"] = [{"name": x["name"], "size": x["size"],
                                  "digest": x.get("digest")} for x in tl if x["name"] == MODEL]
    except Exception as ex:
        log["meta"]["models_error"] = str(ex)[:120]

    # 样本边界（与 C132 同一批包，结论应一致）
    gap = {"outline_empty": 0, "ledger_absent": 0}
    for p in packs:
        ins, _ = base.split_sections(p["text"])
        outline = p["text"][p["text"].find("## 章纲"):p["text"].find("## 正文")]
        if not outline.replace("## 章纲", "").strip():
            gap["outline_empty"] += 1
        if not base.ledger_span(ins).strip():
            gap["ledger_absent"] += 1
    log["meta"]["sample_gaps"] = {"outline_empty_packs": gap["outline_empty"],
                                 "ledger_absent_packs": gap["ledger_absent"]}

    path = os.path.join(root, "run_log.json")

    def flush():
        with io.open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(log, f, ensure_ascii=False, indent=2)

    for p in packs:
        r = call_full(endpoint, p["text"])
        if r.get("api_error") is None and r.get("format_valid"):
            hits, approx, src, kinds = base.evidence_check(r["findings"], p["text"])
            r.update({"evidence_hits": hits, "evidence_approx": approx,
                      "evidence_sources": src, "evidence_kinds": kinds})
        else:
            r.update({"evidence_hits": 0, "evidence_approx": 0,
                      "evidence_sources": {"body": 0, "ledger": 0, "instruction": 0,
                                           "vacuous": 0, "none": 0},
                      "evidence_kinds": {}})
        log["records"].append({"pack": p["pack"], "schema": r})
        flush()
        print("[C133] %-22s %s/%s (%s) %.1fs eval=%s loop=%s" % (
            p["pack"], r.get("status"), r.get("n_findings"), r.get("done_reason"),
            r.get("elapsed_sec") or 0, r.get("eval_count"), r.get("loop_detected")))
        sys.stdout.flush()

    log["meta"]["backend"] = _backend(endpoint)

    # V4：全量 33 包重跑（C131 抽 5 包给过假绿，此处不再抽样）
    det = {"checked": 0, "matched_status_n": 0, "matched_sha": 0, "sample": []}
    for p in packs:
        first = next(r for r in log["records"] if r["pack"] == p["pack"])["schema"]
        again = base.one_call(endpoint, p["text"], True)
        ok = (first.get("status") == again.get("status") and
              first.get("n_findings") == again.get("n_findings"))
        det["checked"] += 1
        det["matched_status_n"] += 1 if ok else 0
        det["matched_sha"] += 1 if first.get("output_sha256") == again.get("output_sha256") else 0
        if not ok:
            det["sample"].append({"pack": p["pack"], "first": first.get("status"),
                                  "again": again.get("status"),
                                  "first_n": first.get("n_findings"),
                                  "again_n": again.get("n_findings")})
    det["all_consistent"] = det["checked"] == len(packs) and \
        det["matched_status_n"] == det["checked"]
    log["determinism"] = det
    log["meta"]["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    flush()
    print("[C133] V4 全量：status+条数 %d/%d，sha256 %d/%d" % (
        det["matched_status_n"], det["checked"], det["matched_sha"], det["checked"]))


def analyze(root, crit):
    log = json.load(io.open(os.path.join(root, "run_log.json"), encoding="utf-8"))
    recs, n = log["records"], len(log["records"])
    A = {"n": n, "api_error": 0, "format_valid": 0, "self_consistent": 0, "abstain": 0,
         "no_finding": 0, "findings": 0, "truncated": 0, "looping": 0,
         "total_findings": 0, "evidence_hits": 0, "evidence_approx": 0,
         "elapsed_sum": 0.0, "eval_sum": 0, "prompt_sum": 0,
         "evidence_source_mix": {"body": 0, "ledger": 0, "instruction": 0,
                                 "vacuous": 0, "none": 0},
         "evidence_kind_mix": {}, "loop_periods": []}
    for r in recs:
        x = r["schema"]
        if x.get("api_error"):
            A["api_error"] += 1
            continue
        if x.get("done_reason") == "length":
            A["truncated"] += 1
        if x.get("loop_detected"):
            A["looping"] += 1
            A["loop_periods"].append(x.get("loop_period"))
        if x.get("format_valid"):
            A["format_valid"] += 1
            if x.get("self_consistent"):
                A["self_consistent"] += 1
            s = x.get("status")
            if s == "insufficient":
                A["abstain"] += 1
            elif s == "no_finding":
                A["no_finding"] += 1
            elif s == "findings":
                A["findings"] += 1
        A["total_findings"] += x.get("n_findings", 0)
        A["evidence_hits"] += x.get("evidence_hits", 0)
        A["evidence_approx"] += x.get("evidence_approx", 0)
        for k, v in (x.get("evidence_sources") or {}).items():
            A["evidence_source_mix"][k] = A["evidence_source_mix"].get(k, 0) + v
        for k, v in (x.get("evidence_kinds") or {}).items():
            A["evidence_kind_mix"][k] = A["evidence_kind_mix"].get(k, 0) + v
        A["elapsed_sum"] += x.get("elapsed_sec", 0.0)
        A["eval_sum"] += x.get("eval_count") or 0
        A["prompt_sum"] += x.get("prompt_eval_count") or 0
    for k in ("format_valid", "self_consistent", "abstain", "no_finding",
              "truncated", "looping"):
        A[k + "_rate"] = round(A[k] / n, 4) if n else 0.0
    tf = A["total_findings"]
    A["evidence_hit_rate"] = round(A["evidence_hits"] / tf, 4) if tf else None
    A["evidence_body_rate"] = round(A["evidence_source_mix"]["body"] / tf, 4) if tf else None
    A["evidence_approx_rate"] = round(A["evidence_approx"] / tf, 4) if tf else None
    A["elapsed_mean_sec"] = round(A["elapsed_sum"] / n, 2) if n else 0.0
    # 自洽率的分母有两种读法，两个都报，避免 C132 的 R27 重演
    A["self_consistent_rate_all_packs"] = A["self_consistent_rate"]
    A["self_consistent_rate_among_valid"] = (
        round(A["self_consistent"] / A["format_valid"], 4) if A["format_valid"] else None)

    det = log.get("determinism") or {}
    gates = [
        {"id": "V1", "ok": n == crit["sample"]["pack_count_expected"],
         "detail": "完成 %d/%d（A 臂；B 臂预注册不跑）" % (
             n, crit["sample"]["pack_count_expected"])},
        {"id": "V2", "ok": A["api_error"] == 0, "detail": "api_error=%d" % A["api_error"]},
        {"id": "V3", "ok": bool(log["meta"].get("models")),
         "detail": "模型：%s" % (log["meta"].get("models") or "未取到")},
        {"id": "V4", "ok": bool(det.get("all_consistent")),
         "detail": "全量 %s/%s 一致（status+条数），sha256 %s/%s" % (
             det.get("matched_status_n"), det.get("checked"),
             det.get("matched_sha"), det.get("checked"))},
        {"id": "V5", "ok": A["truncated_rate"] <= 0.20,
         "detail": "截断率 %.4f" % A["truncated_rate"]},
    ]
    valid = all(g["ok"] for g in gates)

    fmt_ok = A["format_valid_rate"] >= 0.90
    have = A["total_findings"] > 0
    ev_ok = have and A["evidence_hit_rate"] is not None and A["evidence_hit_rate"] >= 0.80
    ab_ok = 0.0 < A["abstain_rate"] < 1.0
    enforced = A["self_consistent_rate_among_valid"] == 1.0

    if not valid:
        verdict = "INVALID"
    elif fmt_ok and ev_ok and ab_ok and enforced:
        verdict = "L1_DIRECT_OK"
    elif not fmt_ok:
        verdict = "L1_FORMAT_UNSTABLE"
    elif not ev_ok and have:
        verdict = "L1_EVIDENCE_WEAK"
    else:
        verdict = "L1_CANDIDATE_ONLY"

    reasons = []
    if not fmt_ok:
        reasons.append("format_valid_rate<0.90")
    if not have:
        reasons.append("no_findings_at_all（命中率无定义）")
    elif not ev_ok:
        reasons.append("evidence_hit_rate<0.80")
    if not ab_ok:
        reasons.append("abstain_rate 不在 (0,1)")
    if not enforced:
        reasons.append("可解析内自洽率 %s ≠1.0" % A["self_consistent_rate_among_valid"])
    if A["looping"]:
        reasons.append("检出周期循环 %d 包" % A["looping"])

    summary = {"change_id": "C133-ITER", "criteria_hash": crit["criteria_hash"],
               "model": MODEL, "pack_count": n, "arms": ["schema"],
               "validity_gates": gates, "valid": valid, "arm_schema": A,
               "constraint_enforced_among_valid": enforced,
               "verdict": verdict, "verdict_reason_codes": reasons,
               "backend": log["meta"].get("backend"),
               "sample_gaps": log["meta"].get("sample_gaps"), "determinism": det,
               "verdict_rule": {"format_valid_rate_min": 0.90, "evidence_hit_rate_min": 0.80,
                                "abstain_rate_range": "(0,1)", "truncated_rate_max": 0.20,
                                "require_constraint_gain": "不适用（本轮只跑 A 臂）"},
               "cost": {"local_inference": True, "billed_amount": 0,
                        "note": "本地推理无外部计费，不得伪造 usage"},
               "cannot_conclude": crit.get("cannot_conclude", []),
               "predicted_outcome": crit.get("predicted_outcome")}
    with io.open(os.path.join(root, "probe_summary.json"), "w",
                 encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    return summary


def diag(endpoint, root, pack_name, n):
    """事后诊断：V4 比对翻车时，把同一包同一参数再打 n 次，记完整原文与不合格原因。

    边界：不改变裁决、不调参数、不放宽预算。判据已冻结，这里只回答
    「那一次不一致是什么形态」——C132 的 one_call 只存 240 字符 head，看不出来。
    """
    packs = {p["pack"]: p["text"] for p in base.load_packs()}
    if pack_name not in packs:
        raise SystemExit("包不存在：%s" % pack_name)
    rec = {"note_not_signature": "事后诊断，非门禁、非签字；不改变 C133 裁决",
           "why": "V4 全量比对在 %s 上 status/条数不一致" % pack_name,
           "pack": pack_name, "model": MODEL, "options": base.OPTIONS, "runs": []}
    for i in range(n):
        r = call_full(endpoint, packs[pack_name])
        rec["runs"].append({"i": i, "elapsed_sec": r.get("elapsed_sec"),
                            "done_reason": r.get("done_reason"),
                            "eval_count": r.get("eval_count"),
                            "format_valid": r.get("format_valid"),
                            "status": r.get("status"),
                            "n_findings": r.get("n_findings"),
                            "invalid_reason": r.get("invalid_reason"),
                            "output_sha256": r.get("output_sha256"),
                            "output_full": r.get("output_full") or r.get("output_head")})
        print("[C133-diag] run%d valid=%s status=%s n=%s reason=%s" % (
            i, r.get("format_valid"), r.get("status"), r.get("n_findings"),
            r.get("invalid_reason")))
    rec["distinct_outputs"] = len({x["output_sha256"] for x in rec["runs"]})
    rec["valid_count"] = sum(1 for x in rec["runs"] if x["format_valid"])
    rec["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with io.open(os.path.join(root, "v4_diag.json"), "w",
                 encoding="utf-8", newline="\n") as f:
        json.dump(rec, f, ensure_ascii=False, indent=2)
    print("[C133-diag] %d/%d 合法，%d 个不同输出" % (
        rec["valid_count"], n, rec["distinct_outputs"]))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="run", choices=("run", "analyze", "diag"))
    ap.add_argument("--endpoint", default="http://127.0.0.1:11435")
    ap.add_argument("--out-root", default=OUT_DIR)
    ap.add_argument("--criteria", default="c133_7b_probe_criteria.json")
    ap.add_argument("--pack", default="task_C048_E3.md")
    ap.add_argument("--n", type=int, default=3)
    args = ap.parse_args(argv)
    crit = json.load(io.open(os.path.join(HERE, args.criteria), encoding="utf-8"))
    root = os.path.join(HERE, args.out_root)
    if not os.path.isdir(root):
        os.makedirs(root)
    if args.mode == "diag":
        diag(args.endpoint, root, args.pack, args.n)
        return
    if args.mode == "run":
        run(args.endpoint, root, crit)
    s = analyze(root, crit)
    print("[C133] 裁决 %s（%s）" % (s["verdict"],
          ", ".join(s["verdict_reason_codes"]) or "全项达标"))


if __name__ == "__main__":
    main()
