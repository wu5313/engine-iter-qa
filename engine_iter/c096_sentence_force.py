# -*- coding: utf-8 -*-
r"""c096_sentence_force.py — C096 显式句数强制验证（零依赖）

承接 C095：会话模型字数精度达标（命中 0.875/误差 3.69 字）但 16 段均只写
1 句、2—3 句达标率 0。C096 唯一变量=显式句数强制：样本结构化为恰好 2 句
独立字段（sentences=[s1,s2]），由本脚本在 load_samples 阶段结构强制校验——
每句非空、以句末标点结尾、内部无句末标点、拼接等于 text、拼接后 sentence_count==2。
字数/no-copy/critical/裁判分离/规模沿用 C095。生成方不参与判定。

边界：会话模型为 API 模型，无逐 token logits 访问，本轮测的是生成结果级
长度/结构精度。CV/分位为诊断项（单样本 2 句 << 55 句门槛），不作裁决门槛。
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
import c094_anchor_prompt as c094
import sentence_rhythm_profile as srp
import release_gate

DEFAULT_CRITERIA = os.path.join(HERE, "c096_sentence_force_criteria.json")


class C096Error(Exception):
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
    if data.get("change_id") != "C096-ITER":
        raise C096Error("判据变更号非法")
    return data


def _check_artifact(path, expected_hash, label):
    if not os.path.isfile(path):
        raise C096Error("缺%s：%s" % (label, path))
    if _sha256_file(path) != expected_hash:
        raise C096Error("%s SHA256 漂移" % label)
    with io.open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def verify_prerequisite(criteria):
    pre = criteria["prerequisite"]
    c095rep = _check_artifact(pre["c095_report_path"],
                              pre["c095_report_sha256"], "C095 前置报告")
    if c095rep.get("decision") != pre["required_c095_decision"]:
        raise C096Error("C095 前置报告 decision 不匹配")
    if c095rep.get("criteria_hash") != pre["c095_criteria_hash"]:
        raise C096Error("C095 前置报告 criteria_hash 不匹配")
    _check_artifact(pre["c094_report_path"], pre["c094_report_sha256"],
                    "C094 前置报告")
    _check_artifact(pre["c092h_profile_path"], pre["c092h_profile_sha256"],
                    "C092H 画像")
    _check_artifact(pre["c092h_excerpts_path"], pre["c092h_excerpts_sha256"],
                    "C092H 摘录")
    _check_artifact(pre["c094_anchors_path"], pre["c094_anchors_sha256"],
                    "C094 场景锚点")
    return {"c095": c095rep}


def _verify_sentence_structure(contract, row, sid):
    """C096 唯一变量：结构强制恰好 2 句，每句以句末标点结尾且内部无句末标点。"""
    sc = contract["sentence_structure"]
    terms = tuple(sc["terminal_punctuation"])
    sents = row.get("sentences")
    if not isinstance(sents, list) or len(sents) != int(contract["sentences_exact_count"]):
        raise C096Error("样本 %s 句数结构非法：需恰好 %d 句" % (
            sid, int(contract["sentences_exact_count"])))
    for i, s in enumerate(sents):
        if not isinstance(s, str) or not s.strip():
            raise C096Error("样本 %s 第 %d 句为空" % (sid, i + 1))
        if not s.rstrip().endswith(terms):
            raise C096Error("样本 %s 第 %d 句未以句末标点结尾" % (sid, i + 1))
        core = s.rstrip()[:-1]  # 去掉句末标点
        if any(t in core for t in terms):
            raise C096Error("样本 %s 第 %d 句内部含句末标点" % (sid, i + 1))
    if "".join(sents) != (row.get("text") or ""):
        raise C096Error("样本 %s 拼接文本与 text 不一致" % sid)
    # 用工程既有 sentence_count 复核拼接后确为 2 句
    import c094_anchor_prompt as c094
    n = c094.sentence_count("".join(sents))
    if n != int(contract["sentences_exact_count"]):
        raise C096Error("样本 %s 拼接后 sentence_count=%d != 2" % (sid, n))


def load_samples(criteria):
    """只读固化样本，校验契约；样本哈希在 report 中记录以供追溯。"""
    inp = criteria["inputs"]
    path = inp["samples_path"]
    if not os.path.isfile(path):
        raise C096Error("缺样本文件：%s" % path)
    contract = inp["sample_contract"]
    required = contract["required_fields"]
    rows = []
    seen = set()
    with io.open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError as ex:
                raise C096Error("样本第 %d 行非法 JSON：%s" % (lineno, ex))
            for key in required:
                if key not in row:
                    raise C096Error("样本第 %d 行缺字段 %s" % (lineno, key))
            sid = str(row["sample_id"])
            if contract["no_duplicate_sample_id"] and sid in seen:
                raise C096Error("样本 ID 重复：%s" % sid)
            seen.add(sid)
            text = row["text"] or ""
            if _sha256_text(text) != row["text_sha256"]:
                raise C096Error("样本 %s 正文 SHA256 漂移" % sid)
            if "\n" in text:
                raise C096Error("样本 %s 正文含换行（非单段）" % sid)
            # --- C096 唯一变量：显式句数结构强制 ---
            _verify_sentence_structure(contract, row, sid)
            ordinal = int(row["anchor_ordinal"])
            if ordinal % 5 != 3:
                raise C096Error("样本 %s 锚点章 %d 不在 holdout" % (sid, ordinal))
            bucket = row["bucket"]
            bt = [b for b in inp["buckets"] if b["name"] == bucket]
            if not bt:
                raise C096Error("样本 %s bucket 非法：%s" % (sid, bucket))
            if int(row["target_chars"]) != int(bt[0]["target_chars"]):
                raise C096Error("样本 %s target_chars 与桶不一致" % sid)
            rows.append(row)
    expected = int(inp["samples_count_expected"])
    if len(rows) != expected:
        raise C096Error("样本数 %d != %d" % (len(rows), expected))
    # 每桶条数校验
    for b in inp["buckets"]:
        got = sum(1 for r in rows if r["bucket"] == b["name"])
        if got != int(b["count"]):
            raise C096Error("桶 %s 样本数 %d != %d" % (
                b["name"], got, int(b["count"])))
    return rows, _sha256_file(path)


def _excerpt_by_ordinal(criteria):
    ex = _check_artifact(criteria["inputs"]["excerpt_reference"]["path"],
                         criteria["inputs"]["excerpt_reference"]["sha256"],
                         "禁抄参照摘录")
    return {int(e["chapter_ordinal"]): e["text"] for e in ex["excerpts"]}


def _critical_for(text, criteria):
    """用 release_gate.check 对单段正文做 full-book 规则检查。"""
    cfg = {"quality_rules": {"release_gate": {"enabled": True}}}
    profile_path = criteria["inputs"]["profile_path"]
    try:
        import tempfile
        with tempfile.TemporaryDirectory(prefix="c096_ledger_") as led:
            with io.open(profile_path, "rb") as src, \
                    io.open(os.path.join(led, "style_profile.json"), "wb") as dst:
                dst.write(src.read())
            fs = release_gate.check(text or "", "", 1, cfg, led) or []
        return sorted({str(f.get("title") or "") for f in fs
                       if isinstance(f, dict) and f.get("severity") == "critical"})
    except Exception as ex:
        return ["CHECK_ERROR:%s" % type(ex).__name__]


def _pct(values, q):
    return tlg._pct(values, q)


def measure(criteria, rows):
    """逐条客观测量；生成方不参与判定。"""
    tol = float(criteria["measurement"]["band_tolerance"])
    ex_map = _excerpt_by_ordinal(criteria)
    measured = []
    for r in rows:
        text = r["text"]
        mc = c094.measured_chars(text)
        sc = c094.sentence_count(text)
        target = int(r["target_chars"])
        in_band = target * (1 - tol) <= mc <= target * (1 + tol)
        overlap = c094.max_common_run(text, ex_map[int(r["anchor_ordinal"])])
        crit = _critical_for(text, criteria)
        measured.append({
            "sample_id": r["sample_id"], "bucket": r["bucket"],
            "target_chars": target, "measured_chars": mc,
            "sentence_count": sc, "in_band": in_band,
            "sentence_count_ok": (int(criteria["measurement"]["sentence_count_min"])
                                  <= sc <= int(criteria["measurement"]["sentence_count_max"])),
            "structure_ok": (sc == int(criteria["inputs"]["sample_contract"]["sentences_exact_count"])),
            "excerpt_overlap_chars": overlap, "critical": crit,
            "text_sha256": r["text_sha256"],
        })
    return measured


def aggregate(criteria, measured):
    n = len(measured)
    hits = [m["in_band"] for m in measured]
    sc_ok = [m["sentence_count_ok"] for m in measured]
    errs = [abs(m["measured_chars"] - m["target_chars"]) for m in measured]
    vals = [m["measured_chars"] for m in measured]
    overlaps = [m["excerpt_overlap_chars"] for m in measured]
    crit_count = sum(len(m["critical"]) for m in measured)
    by_bucket = {}
    for b in criteria["inputs"]["buckets"]:
        items = [m for m in measured if m["bucket"] == b["name"]]
        by_bucket[b["name"]] = {
            "n": len(items),
            "hit_rate": round(sum(1 for m in items if m["in_band"]) / float(len(items)), 4) if items else 0.0,
            "mean_abs_error": round(sum(abs(m["measured_chars"] - m["target_chars"]) for m in items) / float(len(items)), 2) if items else None,
            "sentence_count_ok_rate": round(sum(1 for m in items if m["sentence_count_ok"]) / float(len(items)), 4) if items else 0.0,
        }
    # CV/分位诊断：按 bucket 汇总 observed 分位，仅趋势参考
    rhythm = {
        "status": "diagnostic_only_not_a_pass_gate",
        "reason": "单样本 2—3 句 << 55 句门槛，sentence_rhythm_profile.evaluate 返回 insufficient",
        "by_bucket_observed_chars": {
            b["name"]: {
                "p25": _pct([m["measured_chars"] for m in measured if m["bucket"] == b["name"]], .25),
                "p50": _pct([m["measured_chars"] for m in measured if m["bucket"] == b["name"]], .5),
                "p75": _pct([m["measured_chars"] for m in measured if m["bucket"] == b["name"]], .75),
            } for b in criteria["inputs"]["buckets"]
        },
    }
    structure_ok = [m.get("structure_ok", False) for m in measured]
    return {
        "sample_count": n,
        "sentence_structure_ok_rate": round(sum(structure_ok) / float(n), 4) if n else 0.0,
        "hit_rate": round(sum(hits) / float(n), 4) if n else 0.0,
        "mean_abs_error": round(sum(errs) / float(n), 2) if n else None,
        "observed_p25": _pct(vals, .25), "observed_p50": _pct(vals, .5),
        "observed_p75": _pct(vals, .75),
        "sentence_count_ok_rate": round(sum(sc_ok) / float(n), 4) if n else 0.0,
        "excerpt_overlap_max": max(overlaps) if overlaps else 0,
        "new_critical": crit_count,
        "by_bucket": by_bucket,
        "rhythm_diagnostic": rhythm,
    }


def decide(criteria, agg):
    pc = criteria["pass_conditions"]
    reasons = []
    if agg["sample_count"] < int(pc["min_samples"]):
        reasons.append("样本数不足")
    if agg.get("sentence_structure_ok_rate", 0.0) < float(pc["sentence_structure_ok_rate_min"]):
        reasons.append("句数结构达标率 %.4f 未达门槛 %.2f" % (
            agg.get("sentence_structure_ok_rate", 0.0), float(pc["sentence_structure_ok_rate_min"])))
    if agg["hit_rate"] < float(pc["hit_rate_min"]):
        reasons.append("命中率 %.4f 未达门槛 %.2f" % (agg["hit_rate"], float(pc["hit_rate_min"])))
    if agg["sentence_count_ok_rate"] < float(pc["sentence_count_ok_rate_min"]):
        reasons.append("2—3 句达标率 %.4f 未达门槛 %.2f" % (
            agg["sentence_count_ok_rate"], float(pc["sentence_count_ok_rate_min"])))
    if agg["mean_abs_error"] is None or agg["mean_abs_error"] > float(pc["mean_abs_error_max"]):
        reasons.append("平均绝对误差 %.2f 超门槛 %.1f" % (
            agg["mean_abs_error"] or -1, float(pc["mean_abs_error_max"])))
    if agg["excerpt_overlap_max"] > int(pc["excerpt_overlap_max"]):
        reasons.append("禁抄参照连续重合 %d 字超限" % agg["excerpt_overlap_max"])
    if agg["new_critical"] > int(pc["new_critical_max"]):
        reasons.append("new_critical %d 超门槛" % agg["new_critical"])
    if reasons:
        return "INEFFECTIVE", "会话模型未达冻结精度门槛：" + "；".join(reasons)
    return "PASS_CANDIDATE", "会话模型生成结果级精度达到冻结门槛（仅采纳评估，非接入授权）"


def run(criteria_path=DEFAULT_CRITERIA, out_dir="", dry_run=False):
    criteria = load_criteria(criteria_path)
    ac = criteria["artifact_contract"]
    out_dir = out_dir or os.path.join(HERE, ac["dir"])
    os.makedirs(out_dir, exist_ok=True)
    try:
        verify_prerequisite(criteria)
        rows, samples_sha = load_samples(criteria)
        if dry_run:
            return {"status": "NOT_RUN", "reason": "dry_run：前置与样本契约通过，未做测量", "samples_sha256": samples_sha}
    except Exception as ex:
        reason = "premeasure_fail_closed: %s: %s" % (type(ex).__name__, ex)
        report = {
            "schema_version": criteria["schema_version"],
            "criteria_id": criteria["criteria_id"],
            "criteria_hash": criteria["criteria_hash"],
            "decision": "NOT_RUN", "reason": reason,
            "pass_conditions": criteria["pass_conditions"],
            "finished_at": _now(),
        }
        _atomic_write_json(os.path.join(out_dir, ac["report"]), report)
        return {"status": "NOT_RUN", "reason": reason}

    measured = measure(criteria, rows)
    agg = aggregate(criteria, measured)
    decision, reason = decide(criteria, agg)
    report = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "decision": decision,
        "samples_sha256": samples_sha,
        "checker_sha256": _sha256_file(os.path.abspath(__file__)),
        **agg,
        "pass_conditions": criteria["pass_conditions"],
        "decision_tree_applied": criteria["decision_tree"].get(decision, ""),
        "reason": reason, "finished_at": _now(),
    }
    _atomic_write_json(os.path.join(out_dir, ac["report"]), report)
    summary = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "ab_decision": decision,
        "report_sha256": _sha256_file(os.path.join(out_dir, ac["report"])),
        "samples_sha256": samples_sha,
        "reason": reason, "finished_at": _now(),
    }
    _atomic_write_json(os.path.join(out_dir, ac["summary"]), summary)
    return {"status": decision, "reason": reason, "report": os.path.join(out_dir, ac["report"])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--criteria", default=DEFAULT_CRITERIA)
    ap.add_argument("--out", default="")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    try:
        res = run(args.criteria, args.out, args.dry_run)
        print("[c096] status=%s reason=%s" % (res["status"], res.get("reason", "")))
        if res.get("report"):
            print("  report: %s" % res["report"])
    except C096Error as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
