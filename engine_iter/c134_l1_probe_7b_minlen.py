# -*- coding: utf-8 -*-
"""C134-ITER：把 evidence 的最小长度从「事后判据」升级为「生成约束」。

三件事（用户原话逐条落地）：
1. A 臂在 ITEM.evidence 上加 `minLength: 8`，进语法层；V4 复跑改走 `call_full`。
   副作用同轮观察——空串被堵死后模型会另编形态，故新增 `no_problem_finding_rate`
   与 `invalid_reason` 分类计数，不能只看格式合法率上升。
2. 新增并列指标 `located_rate`（章号+行号定位），**门槛仍用严格子串口径**。
3. V4 不改：仍全量 33 包重跑、仍要求 33/33。

复用界线同 C133：判定函数一律来自 base（c132_l1_probe），编排在本文件。
与 C133 的差别只有一处：本轮是**两臂**（A=minLength，B=C133 原 schema），
因为「加 minLength 带来什么」必须在同一轮内做单变量对照。
"""
from __future__ import unicode_literals

import argparse
import copy
import io
import json
import os
import re
import sys
import time

import c132_l1_probe as base
import c133_l1_probe_7b as c133
import safe_url

base.MODEL = "qwen2.5:7b"
MODEL = base.MODEL
OUT_DIR = os.path.join("output", "c134_l1_probe_7b_minlen")
HERE = base.HERE

# 判据 design.located_metric：章号定位（第N章 / [行号] / [起-止]）。逐字对应判据。
LOCATED_RE = re.compile(r"第\s*\d{1,4}\s*章|\[\d{1,5}(?:\s*[-–]\s*\d{1,5})?\]")
# 判据 design.no_problem_metric（revision 1）：捕捉「用 findings 表达无问题」的语义失真形态。
# 必须做否定前缀排除，否则「未交代清楚」「前后不一致」这类**问题条目**会被误计。
NO_PROBLEM_PAT = re.compile(
    r"无明显|未发现|没有发现|不存在|无矛盾|一致|已交代|交代清楚|符合逻辑|没有问题|未见异常")
NEG_PREFIX = ("不", "未", "没有", "缺乏", "缺少", "并无")


def is_no_problem(text):
    """命中无问题措辞且未被否定前缀修饰，才算「这条 finding 其实在说没问题」。"""
    for m in NO_PROBLEM_PAT.finditer(text or ""):
        if m.group(0).startswith(NEG_PREFIX):
            return True
        pre = (text or "")[max(0, m.start() - 2):m.start()]
        if any(pre.endswith(n) for n in NEG_PREFIX):
            continue
        return True
    return False


def schema_minlen(n=8):
    """只改 evidence：{"type":"string"} → 加 minLength。其余逐字不动。"""
    s = copy.deepcopy(base.SCHEMA)
    for br in s["anyOf"]:
        it = br.get("properties", {}).get("findings", {}).get("items")
        if it:
            it["properties"]["evidence"] = {"type": "string", "minLength": n}
    return s


ARCH = [("schema_minlen8", schema_minlen(8)), ("schema_c133", base.SCHEMA)]


def measure(findings, pack_text):
    """在 base.evidence_check 之上补两个并列观测，不改严格口径。"""
    hits, approx, src, kinds = base.evidence_check(findings, pack_text)
    located = 0
    no_problem = 0
    lens = []
    for f in findings or []:
        ev = f.get("evidence") or ""
        lens.append(len(ev.strip()))
        title = f.get("title") or ""
        detail = f.get("detail") or ""
        if is_no_problem(title) or is_no_problem(detail):
            no_problem += 1
        if LOCATED_RE.search(ev):
            # 只统计「给了定位但严格口径不认」的
            found, _ = base.classify_evidence(f, pack_text)
            if not found:
                located += 1
    return {"evidence_hits": hits, "evidence_approx": approx,
            "evidence_sources": src, "evidence_kinds": kinds,
            "located": located, "no_problem": no_problem,
            "evidence_lens": lens}


def run(endpoint, root, crit):
    packs = base.load_packs()
    log = {"meta": {
        "change_id": "C134-ITER", "criteria_hash": crit["criteria_hash"],
        "endpoint": endpoint, "model": MODEL, "options": base.OPTIONS,
        "arms": [a[0] for a in ARCH],
        "arms_note": "A=schema_minlen8（主判对象），B=schema_c133（同轮对照，不参与裁决）",
        "apparatus_from": "C132-ITER（判定函数全部 import；唯一差异是 A 臂 evidence 加 minLength=8）",
        "precheck": crit["design"]["apparatus_precheck"],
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
        rec = {"pack": p["pack"]}
        for name, schema in ARCH:
            r = c133.call_full(endpoint, p["text"], schema=schema)
            if r.get("api_error") is None and r.get("format_valid"):
                r.update(measure(r["findings"], p["text"]))
            rec[name] = r
        log["records"].append(rec)
        flush()
        a, b = rec["schema_minlen8"], rec["schema_c133"]
        print("[C134] %-22s A=%s/%s(%s,%.1fs) B=%s/%s(%s,%.1fs)" % (
            p["pack"], a.get("status"), a.get("n_findings"), a.get("done_reason"),
            a.get("elapsed_sec") or 0, b.get("status"), b.get("n_findings"),
            b.get("done_reason"), b.get("elapsed_sec") or 0))
        sys.stdout.flush()

    log["meta"]["backend"] = c133._backend(endpoint)

    # V4（用户明确「V4 不改」）：A 臂全量 33 包重跑，走 call_full 以留 invalid_reason
    det = {"checked": 0, "matched_status_n": 0, "matched_sha": 0, "sample": []}
    schema_a = schema_minlen(8)
    for p in packs:
        first = next(r for r in log["records"] if r["pack"] == p["pack"])["schema_minlen8"]
        again = c133.call_full(endpoint, p["text"], schema=schema_a)
        ok = (first.get("status") == again.get("status") and
              first.get("n_findings") == again.get("n_findings"))
        det["checked"] += 1
        det["matched_status_n"] += 1 if ok else 0
        det["matched_sha"] += 1 if first.get("output_sha256") == again.get("output_sha256") else 0
        if not ok:
            det["sample"].append({"pack": p["pack"], "first": first.get("status"),
                                  "again": again.get("status"),
                                  "first_n": first.get("n_findings"),
                                  "again_n": again.get("n_findings"),
                                  "again_invalid_reason": again.get("invalid_reason"),
                                  "again_output_full": (again.get("output_full")
                                                        or again.get("output_head"))})
    det["all_consistent"] = det["checked"] == len(packs) and \
        det["matched_status_n"] == det["checked"]
    log["determinism"] = det
    log["meta"]["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    flush()
    print("[C134] V4 全量：status+条数 %d/%d，sha256 %d/%d" % (
        det["matched_status_n"], det["checked"], det["matched_sha"], det["checked"]))


def _arm_summary(recs, key, n):
    A = {"n": n, "api_error": 0, "format_valid": 0, "self_consistent": 0, "abstain": 0,
         "no_finding": 0, "findings": 0, "truncated": 0, "looping": 0,
         "total_findings": 0, "evidence_hits": 0, "evidence_approx": 0,
         "located": 0, "no_problem": 0, "evidence_lens": [],
         "elapsed_sum": 0.0, "eval_sum": 0, "prompt_sum": 0,
         "invalid_reason_mix": {},
         "evidence_source_mix": {"body": 0, "ledger": 0, "instruction": 0,
                                 "vacuous": 0, "none": 0},
         "evidence_kind_mix": {}}
    for rec in recs:
        x = rec[key]
        if x.get("api_error"):
            A["api_error"] += 1
            continue
        if x.get("done_reason") == "length":
            A["truncated"] += 1
        if x.get("loop_detected"):
            A["looping"] += 1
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
        else:
            k = (x.get("invalid_reason") or "unknown").split(":")[0]
            A["invalid_reason_mix"][k] = A["invalid_reason_mix"].get(k, 0) + 1
        A["total_findings"] += x.get("n_findings", 0)
        A["evidence_hits"] += x.get("evidence_hits", 0)
        A["evidence_approx"] += x.get("evidence_approx", 0)
        A["located"] += x.get("located", 0)
        A["no_problem"] += x.get("no_problem", 0)
        A["evidence_lens"].extend(x.get("evidence_lens") or [])
        for kk, vv in (x.get("evidence_sources") or {}).items():
            A["evidence_source_mix"][kk] = A["evidence_source_mix"].get(kk, 0) + vv
        for kk, vv in (x.get("evidence_kinds") or {}).items():
            A["evidence_kind_mix"][kk] = A["evidence_kind_mix"].get(kk, 0) + vv
        A["elapsed_sum"] += x.get("elapsed_sec", 0.0)
        A["eval_sum"] += x.get("eval_count") or 0
        A["prompt_sum"] += x.get("prompt_eval_count") or 0
    for k in ("format_valid", "self_consistent", "abstain", "no_finding",
              "truncated", "looping"):
        A[k + "_rate"] = round(A[k] / n, 4) if n else 0.0
    tf = A["total_findings"]
    A["evidence_hit_rate"] = round(A["evidence_hits"] / tf, 4) if tf else None
    A["evidence_body_rate"] = (round(A["evidence_source_mix"]["body"] / tf, 4)
                               if tf else None)
    A["evidence_approx_rate"] = round(A["evidence_approx"] / tf, 4) if tf else None
    A["located_rate"] = round(A["located"] / tf, 4) if tf else None
    A["no_problem_finding_rate"] = round(A["no_problem"] / tf, 4) if tf else None
    A["elapsed_mean_sec"] = round(A["elapsed_sum"] / n, 2) if n else 0.0
    lens = sorted(A.pop("evidence_lens"))
    A["evidence_len_stats"] = {"min": lens[0] if lens else None,
                               "median": lens[len(lens) // 2] if lens else None,
                               "max": lens[-1] if lens else None,
                               "under_minlen_packs_findings": sum(1 for x in lens if x < 8)}
    A["self_consistent_rate_all_packs"] = A["self_consistent_rate"]
    A["self_consistent_rate_among_valid"] = (
        round(A["self_consistent"] / A["format_valid"], 4) if A["format_valid"] else None)
    return A


def analyze(root, crit):
    log = json.load(io.open(os.path.join(root, "run_log.json"), encoding="utf-8"))
    recs, n = log["records"], len(log["records"])
    A = _arm_summary(recs, "schema_minlen8", n)
    B = _arm_summary(recs, "schema_c133", n)
    det = log.get("determinism") or {}

    gates = [
        {"id": "V1", "ok": n == crit["sample"]["pack_count_expected"] and
                      A["api_error"] == 0 and B["api_error"] == 0,
         "detail": "两臂齐全：A %d 包 / B %d 包（应 %d）" % (
             n - A["api_error"], n - B["api_error"], crit["sample"]["pack_count_expected"])},
        {"id": "V2", "ok": A["api_error"] == 0 and B["api_error"] == 0,
         "detail": "api_error A=%d B=%d" % (A["api_error"], B["api_error"])},
        {"id": "V3", "ok": bool(log["meta"].get("models")),
         "detail": "模型：%s" % (log["meta"].get("models") or "未取到")},
        {"id": "V4", "ok": bool(det.get("all_consistent")),
         "detail": "A 臂全量 %s/%s 一致（status+条数），sha256 %s/%s" % (
             det.get("matched_status_n"), det.get("checked"),
             det.get("matched_sha"), det.get("checked"))},
        {"id": "V5", "ok": A["truncated_rate"] <= 0.20,
         "detail": "A 臂截断率 %.4f（B 臂 %.4f）" % (
             A["truncated_rate"], B["truncated_rate"])},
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

    # A/B 分叉面：同一个包两臂输出逐字节相同的个数。minLength 只在「模型本来就会
    # 给短 evidence」的包上真正 binding，其余包两臂应当完全相同——这条读数就是
    # 「minLength 到底改了多少」的最直接度量，且无额外模型调用。
    same = [r["pack"] for r in recs
            if r["schema_minlen8"].get("output_sha256") ==
            r["schema_c133"].get("output_sha256")]
    arms_same = {"identical_packs": len(same),
                 "identical_rate": round(len(same) / n, 4) if n else None,
                 "divergent_packs": [r["pack"] for r in recs if r["pack"] not in set(same)]}

    # 副作用对照：只报差值，不做显著性断言
    delta = {}
    for k in ("format_valid_rate", "abstain_rate", "no_finding_rate", "findings_rate",
              "evidence_hit_rate", "located_rate", "no_problem_finding_rate",
              "truncated_rate", "elapsed_mean_sec"):
        av, bv = A.get(k), B.get(k)
        delta[k] = (round(av - bv, 4) if isinstance(av, (int, float)) and
                    isinstance(bv, (int, float)) else None)

    summary = {"change_id": "C134-ITER", "criteria_hash": crit["criteria_hash"],
               "model": MODEL, "pack_count": n, "arms": [a[0] for a in ARCH],
               "validity_gates": gates, "valid": valid,
               "arm_schema_minlen8": A, "arm_schema_c133": B,
               "arms_same_output": arms_same,
               "delta_A_minus_B": delta,
               "constraint_enforced_among_valid": enforced,
               "verdict": verdict, "verdict_reason_codes": reasons,
               "backend": log["meta"].get("backend"),
               "sample_gaps": log["meta"].get("sample_gaps"), "determinism": det,
               "verdict_rule": {"format_valid_rate_min": 0.90,
                                "evidence_hit_rate_min": 0.80,
                                "abstain_rate_range": "(0,1)",
                                "truncated_rate_max": 0.20,
                                "located_rate": "不进门槛",
                                "no_problem_finding_rate": "纯观测，不进门槛",
                                "v4": "全量 33/33，不改"},
               "cost": {"local_inference": True, "billed_amount": 0,
                        "note": "本地推理无外部计费，不得伪造 usage"},
               "cannot_conclude": crit.get("cannot_conclude", []),
               "predicted_outcome": crit.get("predicted_outcome")}
    with io.open(os.path.join(root, "probe_summary.json"), "w",
                 encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="run", choices=("run", "analyze"))
    ap.add_argument("--endpoint", default="http://127.0.0.1:11435")
    ap.add_argument("--out-root", default=OUT_DIR)
    ap.add_argument("--criteria", default="c134_7b_minlen_criteria.json")
    args = ap.parse_args(argv)
    crit = json.load(io.open(os.path.join(HERE, args.criteria), encoding="utf-8"))
    root = os.path.join(HERE, args.out_root)
    if not os.path.isdir(root):
        os.makedirs(root)
    if args.mode == "run":
        run(args.endpoint, root, crit)
    s = analyze(root, crit)
    print("[C134] 裁决 %s（%s）" % (s["verdict"],
          ", ".join(s["verdict_reason_codes"]) or "全项达标"))
    print("[C134] A-B：格式 %s、弃答 %s、证据 %s、定位 %s、无问题条目 %s" % (
        s["delta_A_minus_B"]["format_valid_rate"],
        s["delta_A_minus_B"]["abstain_rate"],
        s["delta_A_minus_B"]["evidence_hit_rate"],
        s["delta_A_minus_B"]["located_rate"],
        s["delta_A_minus_B"]["no_problem_finding_rate"]))


if __name__ == "__main__":
    main()
