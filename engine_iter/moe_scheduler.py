# -*- coding: utf-8 -*-
"""moe_scheduler.py — MoE 调度总线（零第三方依赖）

定位：把用户自创 MoE 方案中的「确定性门控 + 共享台账 + 稀疏专家」提升为
资源调度控制面。它只产出计划、登记状态、检查预算、分流工单；
不写正文、不改规范事实、不自动调用模型。

产物（均在 <out>）：
  run_manifest.json  任务状态与 hash 幂等
  cost_ledger.csv    成本/资源账本（字符代理口径）
  memory_sync.csv    派生缓存 fresh/stale
  review_queue.csv   审校工单
"""
import argparse
import hashlib
import json
import os
import sys

import branch_scope
import context_budget
import cost_ledger
import memory_sync
import model_baseline
import ab_log
import review_queue
import run_manifest
from gate import Gate

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "config.json")


def load_config(path=None):
    fp = path or DEFAULT_CONFIG
    with open(fp, encoding="utf-8-sig") as f:
        return json.load(f)


def project_root_from_ledger(ledger_dir):
    """从台账目录推项目根；找不到就用当前目录，main 分支不改变既有路径。"""
    led = os.path.abspath(ledger_dir or "")
    if os.path.basename(led) in ("04_台账", "ledger"):
        return os.path.dirname(led)
    return led or os.getcwd()


def _plan_hash(plan):
    raw = json.dumps(plan, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def build_plan(chapter_no, outline, body, ledger_dir="", cfg=None,
               config_path=None):
    """调用既有 Gate.plan()，再附资源预算；不复制路由逻辑。"""
    cfg = cfg or load_config(config_path)
    config_path = config_path or DEFAULT_CONFIG
    gate = Gate(config_path, ledger_dir or None)
    plan = gate.plan(outline, body, chapter_no=chapter_no, ledger_dir=ledger_dir)
    moe_cfg = cfg.get("moe_scheduler") or {}
    context_cfg = cfg.get("context") or {}
    limit = int(context_cfg.get("inject_budget_chars", 80000) or 80000)
    plan["resources"] = {
        "context_budget_chars": limit,
        "context_reserve_ratio": float(moe_cfg.get("context_reserve_ratio", 0.15)),
        "cost_limit_per_chapter": int(moe_cfg.get("cost_limit_per_chapter", 0) or 0),
        "review_warn_limit": int(moe_cfg.get("review_warn_limit", 30) or 30),
        "downgrade_order": list(moe_cfg.get("downgrade_order")
                                or context_budget.DEFAULT_DEGRADE_ORDER),
    }
    plan["scheduler"] = {
        "enabled": bool(moe_cfg.get("enabled", True)),
        "plan_hash": _plan_hash(plan),
        "managed_files": ["run_manifest.json", "cost_ledger.csv",
                          "memory_sync.csv", "review_queue.csv",
                          "false_positive_samples.csv", "model_baseline.json",
                          "ab_log.csv"],
    }
    return plan


def _sections(outline, body):
    return [
        {"name": "章卡", "chars": len(outline or ""), "protected": True},
        {"name": "正文", "chars": len(body or ""), "protected": True},
        {"name": "检索召回", "chars": 0, "protected": False},
        {"name": "软校验", "chars": 0, "protected": False},
    ]


def start_run(chapter_no, outline, body, ledger_dir, out_dir,
              cfg=None, config_path=None, project_root=""):
    """登记一次调度开始；不执行专家，不改写正文。"""
    cfg = cfg or load_config(config_path)
    plan = build_plan(chapter_no, outline, body, ledger_dir, cfg, config_path)
    root = project_root or project_root_from_ledger(ledger_dir)
    out_dir = branch_scope.scope_dir(root, out_dir or ".")
    os.makedirs(out_dir, exist_ok=True)
    if not plan["scheduler"]["enabled"]:
        return {"status": "disabled", "plan": plan,
                "reason": "config.moe_scheduler.enabled=false"}
    manifest_fp = os.path.join(out_dir, "run_manifest.json")
    cost_fp = os.path.join(out_dir, "cost_ledger.csv")
    action, rec, _ = run_manifest.begin(
        manifest_fp, chapter_no, plan["key"],
        plan_hash=plan["scheduler"]["plan_hash"])
    budget = context_budget.from_config(cfg, _sections(outline, body))
    status = action
    detail = ""
    if budget["fail_closed"]:
        status = "blocked"
        detail = "上下文硬保护段超限：%s" % "、".join(budget["fail_closed_sections"])
    if status != "blocked":
        cost_ok, cost_info = cost_ledger.check(
            cost_fp, chapter_no,
            limit_chars=plan["resources"]["cost_limit_per_chapter"])
        if not cost_ok:
            status = "blocked"
            detail = "成本代理阈值超限：%s/%s" % (
                cost_info.get("used_chars"), cost_info.get("limit_chars"))
    baseline = model_baseline.check(cfg, out_dir, strict=True)
    if status != "blocked" and not baseline.get("ok", True):
        status = "blocked"
        detail = "模型基线已变更：%s" % "、".join(baseline.get("changed", []))
    cost_ledger.append(
        cost_fp, chapter_no=chapter_no, module="moe_scheduler.start",
        chars_in=plan["inputs"]["outline_chars"] + plan["inputs"]["body_chars"],
        chars_out=0, model="", elapsed_sec=0.0, status=status, note=detail)
    if status == "blocked":
        rec = run_manifest.finish(manifest_fp, chapter_no, run_manifest.BLOCKED,
                                  note=detail)
    return {
        "status": status,
        "detail": detail,
        "plan": plan,
        "budget": budget,
        "baseline": baseline,
        "manifest": rec,
        "branch": branch_scope.current(root),
        "paths": {"manifest": manifest_fp, "cost": cost_fp,
                  "memory": os.path.join(out_dir, "memory_sync.csv"),
                  "review": os.path.join(out_dir, "review_queue.csv")},
    }


def mark_memory(chapter_no, out_dir, kind, item_id, source_hash,
                derived_target, source_ledger="", note=""):
    """只登记派生缓存状态；规范事实字段由 memory_sync.fail-closed 拒绝。"""
    return memory_sync.mark(os.path.join(out_dir, "memory_sync.csv"),
                            chapter_no, kind, item_id, source_hash,
                            derived_target, source_ledger=source_ledger,
                            note=note)


def finish_run(chapter_no, out_dir, findings, hold=False, cfg=None,
               outputs=None, note="", project_root=""):
    """结束运行并把 warning/critical finding 落入审校工单。"""
    cfg = cfg or load_config()
    moe_cfg = cfg.get("moe_scheduler") or {}
    root = project_root or project_root_from_ledger("")
    out_dir = branch_scope.scope_dir(root, out_dir or ".")
    review_fp = os.path.join(out_dir, "review_queue.csv")
    added = 0
    for f in findings or []:
        if not isinstance(f, dict):
            continue
        if f.get("severity") not in ("critical", "warning"):
            continue
        _row, created = review_queue.add(review_fp, f, chapter_no)
        if created:
            added += 1
    memo = "hold=%s" % bool(hold)
    if note:
        memo += "；" + note
    rec = run_manifest.finish(os.path.join(out_dir, "run_manifest.json"),
                              chapter_no, run_manifest.DONE, outputs=outputs,
                              findings=findings, note=memo,
                              draft=bool(hold))  # B7/C067-ITER
    rev = review_queue.summary(review_fp, chapter_no)
    limit = int(moe_cfg.get("review_warn_limit", 30) or 30)
    fp_summary = review_queue.false_positive_summary(review_fp, chapter_no)
    fp = model_baseline.fingerprint(cfg)
    ab = ab_log.record(
        out_dir, chapter_no=chapter_no, config_hash=fp["overall"],
        baseline_hash=(model_baseline.load(out_dir) or {}).get("overall", ""),
        variant_hash="",
        model=(cfg.get("model_tiers") or {}).get("standard", {}).get("model", ""),
        metrics={"hold": bool(hold), "findings": rec.get("findings", {}),
                 "review": rev},
        decision="hold" if hold else "pass", note=note)
    return {"manifest": rec, "review": rev, "issues_added": added,
            "review_backlog_alert": rev["open"] > limit,
            "review_warn_limit": limit, "false_positive": fp_summary,
            "ab_run_id": ab["run_id"]}


def status_run(out_dir, chapter_no=None, project_root=""):
    root = project_root or project_root_from_ledger("")
    out_dir = branch_scope.scope_dir(root, out_dir or ".")
    return {
        "manifest": run_manifest.status(os.path.join(out_dir, "run_manifest.json"),
                                        chapter_no),
        "cost": cost_ledger.summary(os.path.join(out_dir, "cost_ledger.csv"),
                                    chapter_no),
        "memory": memory_sync.summarize(os.path.join(out_dir, "memory_sync.csv"),
                                        chapter_no),
        "review": review_queue.summary(os.path.join(out_dir, "review_queue.csv"),
                                       chapter_no),
        "false_positive": review_queue.false_positive_summary(
            os.path.join(out_dir, "review_queue.csv"), chapter_no),
        "baseline": model_baseline.check(load_config(), out_dir, strict=False),
        "ab": ab_log.summary(out_dir, chapter_no),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["plan", "start", "finish", "status"])
    ap.add_argument("--chapter", help="正文路径（plan/start）")
    ap.add_argument("--outline", help="章纲路径（plan/start）")
    ap.add_argument("--chapter-no", type=int, default=0)
    ap.add_argument("--ledger-dir", default="")
    ap.add_argument("--project-root", default="", help="项目根目录，用于分支缓存隔离")
    ap.add_argument("--out", default="")
    ap.add_argument("--findings", help="findings JSON 路径（finish）")
    ap.add_argument("--hold", action="store_true")
    ap.add_argument("--config", help="config.json 路径")
    args = ap.parse_args()

    body, outline = "", ""
    if args.action in ("plan", "start"):
        if not args.chapter or not os.path.isfile(args.chapter):
            ap.error("plan/start 需要 --chapter 指向存在的正文文件")
        with open(args.chapter, encoding="utf-8-sig") as f:
            body = f.read()
        if args.outline and os.path.isfile(args.outline):
            with open(args.outline, encoding="utf-8-sig") as f:
                outline = f.read()

    if args.action == "plan":
        out = build_plan(args.chapter_no, outline, body, args.ledger_dir,
                         config_path=args.config)
    elif args.action == "start":
        out = start_run(args.chapter_no, outline, body, args.ledger_dir,
                        args.out or os.path.join(HERE, "output"),
                        config_path=args.config, project_root=args.project_root)
    elif args.action == "finish":
        findings = []
        if args.findings:
            with open(args.findings, encoding="utf-8-sig") as f:
                loaded = json.load(f)
            findings = loaded.get("findings", loaded) if isinstance(loaded, dict) else loaded
        out = finish_run(args.chapter_no, args.out or os.path.join(HERE, "output"),
                         findings, hold=args.hold, cfg=load_config(args.config),
                         project_root=args.project_root)
    else:
        out = status_run(args.out or os.path.join(HERE, "output"),
                         args.chapter_no or None, project_root=args.project_root)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
