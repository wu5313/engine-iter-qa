# -*- coding: utf-8 -*-
r"""session_precision.py — C097 主链显式工具：会话模型句级精度只读回放（零依赖）

承接 C096 PASS_CANDIDATE（用户 2026-12-05 明确授权「接入主链」）：把 C096 已验证的
「显式两句结构强制 + 字数精度」能力，作为独立工具接入 run_pipeline.py。

定位（与 --fix / --length-budget 完全一致的主链纪律）：
  * 只读回放已固化样本，不调用任何模型（local_model_calls=0 / generator=none）；
  * 不回写正式正文、不改 findings / 报告文本 / 退出码、不改 R1—R15 门禁；
  * 默认关闭，仅 --session-precision <samples.jsonl> 显式启用；
  * 产物为独立工件 session_precision_C*.json（独立 CLI 另产 s097_report.json）。

本模块不重写 C096 的测量/判定逻辑，直接调用 c096_sentence_force 的
load_samples / measure / aggregate / decide（C097 判据的 inputs/measurement/
pass_conditions 结构冻结自 C096），确保「接入」而非「另造」、裁判口径零漂移。
自身只新增：C097 判据校验、C096 前置锁定、只读回放 artifact 封装。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import token_length_guide as tlg
import c096_sentence_force as c096

DEFAULT_CRITERIA = os.path.join(HERE, "c097_session_precision_criteria.json")


class C097Error(Exception):
    pass


def _sha256_file(path):
    return tlg._sha256_file(path)


def _now():
    return tlg._now()


def _atomic_write_json(fp, obj):
    return tlg._atomic_write_json(fp, obj)


def load_criteria(path=DEFAULT_CRITERIA):
    """加载并校验 C097 判据：status + criteria_hash 由 tlg 校验，本层校验变更号。"""
    data = tlg.load_criteria(path)
    if data.get("change_id") != "C097-ITER":
        raise C097Error("判据变更号非法")
    if data.get("scope", {}).get("default_off") is not True:
        raise C097Error("判据必须声明 default_off=true")
    if data.get("scope", {}).get("gate_change") is not False:
        raise C097Error("判据必须声明 gate_change=false")
    return data


def _check_artifact(path, expected_hash, label, parse_json=True):
    if not os.path.isfile(path):
        raise C097Error("缺%s：%s" % (label, path))
    if _sha256_file(path) != expected_hash:
        raise C097Error("%s SHA256 漂移" % label)
    if not parse_json:
        return None
    with io.open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def verify_prerequisite(criteria):
    """锁定 C096 PASS_CANDIDATE 前置：report 哈希 + decision + criteria_hash + 样本哈希。"""
    pre = criteria["prerequisite"]
    rep = _check_artifact(pre["c096_report_path"],
                          pre["c096_report_sha256"], "C096 前置报告")
    if rep.get("decision") != pre["required_c096_decision"]:
        raise C097Error("C096 前置报告 decision 不匹配（需 %s）" % pre["required_c096_decision"])
    if rep.get("criteria_hash") != pre["c096_criteria_hash"]:
        raise C097Error("C096 前置报告 criteria_hash 漂移")
    _check_artifact(pre["c096_samples_path"], pre["c096_samples_sha256"],
                    "C096 前置样本", parse_json=False)
    return {"c096": rep}


def _resolve_samples(criteria, samples_path=None):
    """CLI 传入样本必须与判据锁定的 C096 样本哈希一致（防篡改/fail-closed）。"""
    pre = criteria["prerequisite"]
    locked_sha = pre["c096_samples_sha256"]
    if not samples_path:
        return pre["c096_samples_path"], locked_sha
    if not os.path.isfile(samples_path):
        raise C097Error("缺样本文件：%s" % samples_path)
    got = _sha256_file(samples_path)
    if got != locked_sha:
        raise C097Error("样本 SHA256 与判据锁定不一致（got=%s locked=%s），fail-closed"
                        % (got, locked_sha))
    return samples_path, got


def run_preflight(criteria_path=DEFAULT_CRITERIA, samples_path=None):
    """运行前门禁：判据自洽 + C096 前置锁定 + 样本哈希/结构契约（不测量）。"""
    criteria = load_criteria(criteria_path)
    verify_prerequisite(criteria)
    resolved, _ = _resolve_samples(criteria, samples_path)
    criteria["inputs"]["samples_path"] = resolved
    rows, samples_sha = c096.load_samples(criteria)
    return {
        "status": "PASS",
        "change_id": criteria["change_id"],
        "criteria_hash": criteria["criteria_hash"],
        "samples_sha256": samples_sha,
        "sample_count": len(rows),
        "reason": "判据自洽/C096 前置锁定/样本哈希与结构契约通过；本地模型调用 0，未测量",
    }


def replay(criteria_path=DEFAULT_CRITERIA, dry_run=False, samples_path=None):
    """只读回放：判据→前置→样本结构强制→测量→判定，返回纯 dict artifact。

    不写任何文件、不改任何主链状态；由调用方（run_pipeline._run_session_precision）
    决定落盘位置并注入 source/gate 快照。
    """
    criteria = load_criteria(criteria_path)
    ac = criteria["artifact_contract"]
    base = {
        "schema_version": criteria["schema_version"],
        "change_id": criteria["change_id"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "enabled_by": ac["enabled_by"],
        "model": dict(ac["model"]),
        "status": "failed",
        "reason": "",
    }
    try:
        verify_prerequisite(criteria)
        resolved, _ = _resolve_samples(criteria, samples_path)
        criteria["inputs"]["samples_path"] = resolved
        rows, samples_sha = c096.load_samples(criteria)
        base["samples_sha256"] = samples_sha
        if dry_run:
            base.update({"status": "NOT_RUN",
                         "reason": "dry_run：前置与样本结构契约通过，未做测量"})
            return base
    except Exception as ex:
        base.update({"status": "NOT_RUN",
                     "reason": "premeasure_fail_closed: %s: %s" % (type(ex).__name__, ex)})
        return base

    try:
        measured = c096.measure(criteria, rows)
        agg = c096.aggregate(criteria, measured)
        decision, reason = c096.decide(criteria, agg)
        base.update({
            "status": decision,
            "decision": decision,
            **agg,
            "decision_tree_applied": criteria["decision_tree"].get(decision, ""),
            "measured_by": {
                "checker": "c096_sentence_force",
                "checker_sha256": _sha256_file(os.path.join(HERE, "c096_sentence_force.py")),
                "adapter_sha256": _sha256_file(os.path.abspath(__file__)),
                "judge_separation": criteria["scope"]["judge_separation"],
            },
            "reason": reason,
        })
    except Exception as ex:
        base.update({"status": "ERROR",
                     "reason": "measure_fail_closed: %s: %s" % (type(ex).__name__, ex)})
    return base


def run(criteria_path=DEFAULT_CRITERIA, out_dir="", dry_run=False, samples_path=None):
    """独立 CLI 入口：落 s097_report.json（主链模式由 run_pipeline 落 C*.json）。"""
    criteria = load_criteria(criteria_path)
    ac = criteria["artifact_contract"]
    out_dir = out_dir or os.path.join(HERE, "output", "c097_session_precision")
    os.makedirs(out_dir, exist_ok=True)
    art = replay(criteria_path, dry_run, samples_path)
    art["finished_at"] = _now()
    art["pass_conditions"] = criteria["pass_conditions"]
    fp = _atomic_write_json(os.path.join(out_dir, "s097_report.json"), art)
    return {"status": art["status"], "reason": art.get("reason", ""), "report": fp}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--criteria", default=DEFAULT_CRITERIA)
    ap.add_argument("--out", default="")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--preflight", action="store_true")
    ap.add_argument("--samples", default="", help="待回放样本 jsonl（须与判据锁定样本哈希一致）")
    args = ap.parse_args()
    samples_path = args.samples or None
    try:
        if args.preflight:
            res = run_preflight(args.criteria, samples_path)
            print("[c097] preflight=%s reason=%s" % (res["status"], res["reason"]))
        else:
            res = run(args.criteria, args.out, args.dry_run, samples_path)
            print("[c097] status=%s reason=%s" % (res["status"], res.get("reason", "")))
            if res.get("report"):
                print("  report: %s" % res["report"])
    except C097Error as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
