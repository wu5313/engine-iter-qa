# -*- coding: utf-8 -*-
"""inspection.py — 每日/每周巡检清单自动生成（零第三方依赖）

数据源：运行清单、成本账本、派生缓存状态、审校工单、误报样本、模型基线、
A/B 日志、文本看板统计。所有告警必须映射到外部方案 R01—R11 风险编号。
本模块只读运行产物并生成检查清单，不自动修复、不自动暂停任务。
"""
import argparse
import json
import os
import sys
from datetime import datetime

import cost_ledger
import memory_sync
import model_baseline
import moe_scheduler
import review_queue
import dashboard


def _date():
    return datetime.now().strftime("%Y-%m-%d")


def _check(ok, label, risk, detail=""):
    mark = "✅" if ok else "❌"
    return "- [%s] %s（%s）%s" % (mark, label, risk, ("：" + detail) if detail else "")


def build(out_dir, ledger_dir="", chapter_no=None, period="daily",
          project_root=""):
    if period not in ("daily", "weekly"):
        raise ValueError("period 只能是 daily 或 weekly")
    state = moe_scheduler.status_run(out_dir, chapter_no, project_root)
    manifests = state.get("manifest") or {}
    if isinstance(manifests, dict) and "status" in manifests:
        manifest_rows = [manifests]
    else:
        manifest_rows = list(manifests.values())
    failed = [r for r in manifest_rows if r.get("status") in ("failed", "blocked")]
    baseline = state.get("baseline") or {}
    cost = state.get("cost") or {}
    memory = state.get("memory") or {}
    review = state.get("review") or {}
    fp = state.get("false_positive") or {}
    ab = state.get("ab") or {}

    dash = None
    if ledger_dir and os.path.isdir(ledger_dir):
        dash = dashboard.build(ledger_dir, out_dir, chapter_no)
    else:
        dash = {"unresolved": 0, "overdue": 0}

    limit = int(cost.get("limit_chars", 0) or 0)
    cost_used = int(cost.get("chars_in", 0) or 0) + int(cost.get("chars_out", 0) or 0)
    cost_ok = (limit <= 0) or (cost_used <= limit)
    stale = int(memory.get("stale", 0) or 0)
    p0 = int(review.get("P0", 0) or 0)
    open_issues = int(review.get("open", 0) or 0)
    baseline_ok = bool(baseline.get("ok", True))

    lines = []
    lines.append("# %s巡检清单 · %s\n" % ("每日" if period == "daily" else "每周", _date()))
    lines.append("> 自动数据源：run_manifest / cost_ledger / memory_sync / review_queue / "
                 "model_baseline / ab_log / dashboard。本清单只提示，不自动修复。\n")
    lines.append("## 一、P0 阻断项\n")
    lines.append(_check(not failed, "失败或阻断任务数", "R03", str(len(failed))))
    lines.append(_check(baseline_ok, "模型与配置基线一致", "R10",
                        "、".join(baseline.get("changed", []))))
    lines.append(_check(cost_ok, "预算未超限", "R04",
                        "%s/%s" % (cost_used, limit or "未配置")))
    lines.append(_check(p0 == 0, "无未闭环硬冲突", "M4", str(p0)))

    lines.append("## 二、记忆与剧情\n")
    lines.append(_check(stale == 0, "派生缓存无 stale", "R02", str(stale)))
    lines.append(_check(dash.get("overdue", 0) == 0, "伏笔无超期", "R05",
                        str(dash.get("overdue", 0))))
    lines.append("- [ ] 抽样核对章节是否匹配本章规划节点（R05）\n")

    lines.append("## 三、质量与成本\n")
    lines.append(_check(open_issues <= 30, "审校工单未积压", "R09", str(open_issues)))
    lines.append("- [ ] 抽样 3—5 章比对风格基线（R08）\n")
    lines.append(_check(int(fp.get("total", 0) or 0) <= 50, "误报样本未失控", "R06",
                        str(fp.get("total", 0))))

    if period == "weekly":
        lines.append("## 四、周度复盘\n")
        lines.append("- [ ] 汇总本周 A/B 配置哈希与决策：%s\n" %
                     json.dumps(ab.get("decisions", {}), ensure_ascii=False))
        lines.append("- [ ] 汇总误报分布：%s\n" %
                     json.dumps(fp.get("by_risk", {}), ensure_ascii=False))
        lines.append("- [ ] 检查快照冷热归档计划（R11）\n")
        lines.append("- [ ] 检查分支清单与待合并项（R07）\n")

    name = "inspection_%s_%s.md" % (period, _date())
    fp_out = os.path.join(out_dir or ".", name)
    os.makedirs(out_dir or ".", exist_ok=True)
    with open(fp_out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return {"file": fp_out, "period": period, "p0_failed": len(failed),
            "baseline_ok": baseline_ok, "cost_ok": cost_ok,
            "stale": stale, "open_issues": open_issues, "p0_issues": p0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--ledger-dir", default="")
    ap.add_argument("--chapter-no", type=int, default=None)
    ap.add_argument("--period", choices=["daily", "weekly"], default="daily")
    ap.add_argument("--project-root", default="")
    args = ap.parse_args()
    print(json.dumps(build(args.out, args.ledger_dir, args.chapter_no,
                           args.period, args.project_root),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
