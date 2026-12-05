# -*- coding: utf-8 -*-
"""C061 CPU 控制变量实验复核（零依赖，口径完全复用 forward_7b_review）。

与核显基线唯一差异是结果目录；判定函数与阈值直接复用同一报告模块，
不新写匹配逻辑——避免两套口径造成「本地达标」假象。

用法：
  python cpu_control_review.py --results <结果目录> --criteria <锁定判据.json>
"""
from __future__ import unicode_literals

import argparse
import importlib.util
import io
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
COMPARE = os.path.join(BASE, "_data", "compare")
TASKS = os.path.join(COMPARE, "forward_7b_tasks")
REVIEW_MODULE = os.path.join(HERE, "forward_7b_review.py")


def _load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def evaluate(results_dir, criteria):
    rev = _load_module(REVIEW_MODULE, "forward_7b_review")
    rep = rev._load_report_module()
    names = sorted(fn for fn in os.listdir(results_dir)
                   if fn.endswith(".result.md"))
    rows = []
    for name in names:
        body = rep._load_body(TASKS, name)
        row = rep._parse_result(os.path.join(results_dir, name), body)
        row["task"] = name.replace(".result.md", "")
        rows.append(row)
    n = len(rows)
    valid = [r for r in rows if r.get("parsed")]
    ev_hits = sum(r.get("evidence_hits", 0) for r in rows)
    ev_total = sum(r.get("evidence_total", 0) for r in rows)
    findings = sum(r.get("findings", 0) for r in rows)
    gate = criteria["criteria"]
    m = {
        "tasks": n,
        "valid_json": len(valid),
        "valid_rate": round(len(valid) / float(n), 4) if n else 0.0,
        "findings": findings,
        "findings_per_task": round(findings / float(n), 4) if n else 0.0,
        "evidence_hits": ev_hits,
        "evidence_total": ev_total,
        "evidence_rate": round(ev_hits / float(ev_total), 4) if ev_total else 0.0,
    }
    checks = {
        "json_valid": m["valid_rate"] >= gate["json_valid_min"],
        "evidence": m["evidence_rate"] >= gate["evidence_rate_min"],
        "finding_density": m["findings_per_task"] >= gate["finding_per_task_min"],
        "no_empty": m["valid_json"] == n and n > 0,
        "batch_latency": None,  # 由运行汇总补充
    }
    passed = all(v for v in checks.values() if v is not None)
    return {"metrics": m, "checks": checks, "passed": passed, "rows": rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", required=True)
    ap.add_argument("--criteria", required=True)
    ap.add_argument("--elapsed-sec", type=float, default=0.0)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    with io.open(args.criteria, encoding="utf-8") as f:
        criteria = json.load(f)
    out = evaluate(args.results, criteria)
    out["elapsed_sec"] = args.elapsed_sec
    out["sec_per_task"] = round(args.elapsed_sec / max(1, out["metrics"]["tasks"]), 2)
    gate = criteria["criteria"]
    out["checks"]["batch_latency"] = (
        out["sec_per_task"] <= gate["batch_sec_per_task_max"])
    out["passed"] = all(out["checks"].values())
    out["verdict"] = ("PASS 具备备份通道能力，执行接入"
                      if out["passed"] else "FAIL 本地无能力，不接入")
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if args.out:
        with io.open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
