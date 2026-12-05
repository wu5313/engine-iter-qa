# -*- coding: utf-8 -*-
r"""c080_critical_scope_diagnosis.py — C079 critical 口径冲突诊断（零依赖）

不生成文本、不调用模型、不修改 C079 产物。只读 C079 报告与行文件，按运行前
冻结的两套 critical 口径（full_book_profile / single_sentence_structural）重算
A/B critical 差，并用 C079 已锁定的长度主指标给出诊断标签。结论只说明测量
口径冲突，不放宽门禁、不授权接入、不训练、不微调。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import token_length_guide as tlg

DEFAULT_CRITERIA = os.path.join(HERE, "c080_critical_scope_criteria.json")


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
    return tlg.load_criteria(path)


def scope_sha256(criteria):
    return _sha256_obj({
        "critical_scopes": criteria["critical_scopes"],
        "full_book_intervals": criteria["scope_sources"]["full_book_intervals"],
    })


def source_hashes(criteria):
    src = criteria["scope_sources"]
    out = {}
    for key, path_key, hash_key in (
            ("release_gate", "release_gate_path", "release_gate_sha256"),
            ("style_profile", "style_profile_path", "style_profile_sha256")):
        path = src[path_key]
        if not os.path.isfile(path):
            raise GuideError("口径来源文件缺失：%s" % path)
        got = _sha256_file(path)
        if got != src[hash_key]:
            raise GuideError("口径来源 SHA256 漂移：%s" % key)
        out[key] = got
    return out


def verify_prerequisite(criteria):
    pre = criteria["prerequisite"]
    rp = pre["report_path"]
    lp = pre["rows_path"]
    if not os.path.isfile(rp):
        raise GuideError("缺 C079 前置报告：%s" % rp)
    if _sha256_file(rp) != pre["report_sha256"]:
        raise GuideError("C079 前置报告 SHA256 漂移")
    if not os.path.isfile(lp):
        raise GuideError("缺 C079 前置行文件：%s" % lp)
    if _sha256_file(lp) != pre["rows_sha256"]:
        raise GuideError("C079 前置行文件 SHA256 漂移")
    with io.open(rp, encoding="utf-8-sig") as f:
        report = json.load(f)
    if report.get("criteria_id") != pre["required_criteria_id"]:
        raise GuideError("C079 前置报告 criteria_id 不匹配")
    if report.get("criteria_hash") != pre["required_criteria_hash"]:
        raise GuideError("C079 前置报告 criteria_hash 不匹配")
    if report.get("decision") != pre["required_decision"]:
        raise GuideError("C079 前置报告 decision 不匹配：%s" % report.get("decision"))
    if float(report.get("completion_rate", 0.0)) < float(
            pre["required_completion_rate_min"]):
        raise GuideError("C079 前置报告完成率不足")
    if float(report.get("api_error_rate", 1.0)) > float(
            pre["required_api_error_rate_max"]):
        raise GuideError("C079 前置报告错误率超门槛")
    if int(report.get("pair_count", 0)) < int(pre["required_pair_count_min"]):
        raise GuideError("C079 前置报告对数不足")
    return report


def read_rows(path):
    rows = []
    with io.open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                row = json.loads(line)
                for key in ("pair_index", "arm", "bucket", "target_chars",
                            "critical", "text_sha256", "measured_chars",
                            "in_band"):
                    if key not in row:
                        raise GuideError("C079 行缺字段：%s" % key)
                rows.append(row)
    return rows


def classify(critical, scope, criteria):
    prefixes = list(scope.get("exclude_prefixes") or [])
    if scope.get("include_all_others") is not True:
        raise GuideError("口径必须保留未排除规则")
    items = list(critical or [])

    def is_excluded(value):
        text = str(value)
        return any(text.startswith(p) or text.startswith("[%s]" % p)
                   for p in prefixes)

    excluded = [x for x in items if is_excluded(x)]
    kept = [x for x in items if not is_excluded(x)]
    return kept, excluded


def _critical_count(rows, arm, key):
    return sum(len(r.get(key) or []) for r in rows if r.get("arm") == arm)


def analyze(criteria, report, rows):
    scope = criteria["critical_scopes"]["single_sentence_structural"]
    diag_rows = []
    for r in rows:
        kept, excluded = classify(r["critical"], scope, criteria)
        diag_rows.append({
            "pair_index": r["pair_index"], "arm": r["arm"],
            "bucket": r["bucket"], "target_chars": r["target_chars"],
            "c079_critical": list(r["critical"] or []),
            "full_book_critical": list(r["critical"] or []),
            "single_sentence_critical": kept,
            "excluded_prefixes": sorted({str(x).split("]")[0] + "]"
                                         for x in excluded}),
            "excluded_count": len(excluded),
            "text_sha256": r["text_sha256"],
            "measured_chars": r["measured_chars"],
            "in_band": r["in_band"],
        })
    fa = _critical_count(diag_rows, "A", "full_book_critical")
    fb = _critical_count(diag_rows, "B", "full_book_critical")
    sa = _critical_count(diag_rows, "A", "single_sentence_critical")
    sb = _critical_count(diag_rows, "B", "single_sentence_critical")
    excluded_total = sum(r["excluded_count"] for r in diag_rows)
    hit_delta = report.get("hit_rate_delta")
    ratio = report.get("mean_abs_error_ratio")
    c079_pc = report.get("pass_conditions") or {}
    if "hit_rate_delta_min" not in c079_pc or "mean_abs_error_ratio_max" not in c079_pc:
        raise GuideError("C079 报告缺长度主指标门槛")
    # 门槛来自 C079 报告内已冻结的 pass_conditions，并由报告 SHA256 绑定；
    # 这里只做诊断重算，不改判据。
    lengths_ok = (hit_delta is not None and ratio is not None
                  and float(hit_delta) >= float(c079_pc["hit_rate_delta_min"])
                  and float(ratio) <= float(c079_pc["mean_abs_error_ratio_max"]))
    ok = lengths_ok and sb - sa == 0
    decision = "SCOPE_DIAGNOSTIC_PASS" if ok else "SCOPE_DIAGNOSTIC_FAIL"
    return diag_rows, {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "decision": decision,
        "diagnosis": criteria["scope"]["diagnosis_question"],
        "row_count": len(diag_rows),
        "c079_decision": report.get("decision"),
        "hit_rate_delta": hit_delta,
        "mean_abs_error_ratio": ratio,
        "full_book_critical_A": fa, "full_book_critical_B": fb,
        "full_book_new_critical": fb - fa,
        "single_sentence_critical_A": sa, "single_sentence_critical_B": sb,
        "single_sentence_new_critical": sb - sa,
        "excluded_total": excluded_total,
        "excluded_prefixes": list(scope["exclude_prefixes"]),
        "scope_sha256": scope_sha256(criteria),
        "source_hashes": source_hashes(criteria),
        "pass_rule": criteria["diagnosis"]["pass_rule"],
        "reason": "单句结构口径 critical 差为 0 且 C079 长度主指标达标"
                  if ok else "结构口径 critical 差或长度主指标未达冻结要求",
        "finished_at": _now(),
    }


def _empty_report(criteria, decision, reason):
    return {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "diagnosis": criteria["scope"]["diagnosis_question"],
        "row_count": 0, "c079_decision": None,
        "hit_rate_delta": None, "mean_abs_error_ratio": None,
        "full_book_critical_A": None, "full_book_critical_B": None,
        "full_book_new_critical": None,
        "single_sentence_critical_A": None,
        "single_sentence_critical_B": None,
        "single_sentence_new_critical": None,
        "excluded_total": None,
        "excluded_prefixes": list(criteria["critical_scopes"][
            "single_sentence_structural"]["exclude_prefixes"]),
        "scope_sha256": scope_sha256(criteria),
        "source_hashes": {},
        "pass_rule": criteria["diagnosis"]["pass_rule"],
        "reason": reason, "decision": decision, "finished_at": _now(),
    }


def run(out_dir="", dry_run=False, criteria_path=DEFAULT_CRITERIA):
    criteria = load_criteria(criteria_path)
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
        "c079_report_sha256": criteria["prerequisite"]["report_sha256"],
        "c079_rows_sha256": criteria["prerequisite"]["rows_sha256"],
        "source_hashes": {}, "scope_sha256": scope_sha256(criteria),
        "row_count": 0, "artifacts": art, "reason": "", "started_at": _now(),
    }
    try:
        report = verify_prerequisite(criteria)
        hashes = source_hashes(criteria)
        manifest["source_hashes"] = hashes
        rows = read_rows(criteria["prerequisite"]["rows_path"])
        manifest["row_count"] = len(rows)
        if dry_run:
            reason = "dry_run：只校验 C079 前置证据、口径来源与行文件，未重判"
            manifest["status"] = "NOT_RUN"
            manifest["reason"] = reason
            _atomic_write_json(art["manifest"], manifest)
            io.open(art["rows"], "w", encoding="utf-8").close()
            _atomic_write_json(art["report"],
                               _empty_report(criteria, "NOT_RUN", reason))
            return {"status": "NOT_RUN", "reason": reason, "artifacts": art}
    except Exception as ex:
        reason = "preflight_fail_closed: %s: %s" % (type(ex).__name__, ex)
        manifest["status"] = "NOT_RUN"
        manifest["reason"] = reason
        _atomic_write_json(art["manifest"], manifest)
        io.open(art["rows"], "w", encoding="utf-8").close()
        _atomic_write_json(art["report"],
                           _empty_report(criteria, "NOT_RUN", reason))
        return {"status": "NOT_RUN", "reason": reason, "artifacts": art}

    diag_rows, result = analyze(criteria, report, rows)
    with io.open(art["rows"], "w", encoding="utf-8") as f:
        for row in diag_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    _atomic_write_json(art["report"], result)
    manifest["status"] = result["decision"]
    manifest["reason"] = result["reason"]
    manifest["finished_at"] = _now()
    _atomic_write_json(art["manifest"], manifest)
    return {"status": result.get("decision"), "reason": result["reason"],
            "artifacts": art}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--criteria", default=DEFAULT_CRITERIA)
    ap.add_argument("--out", default="")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    try:
        res = run(args.out, args.dry_run, args.criteria)
        print("[c080] status=%s reason=%s" % (
            res["status"], res.get("reason", "")))
        for k, v in (res.get("artifacts") or {}).items():
            print("  %s: %s" % (k, v))
    except GuideError as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
