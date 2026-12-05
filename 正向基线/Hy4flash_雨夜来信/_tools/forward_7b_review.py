# -*- coding: utf-8 -*-
"""正向 8 包语义回填机械复核（C031 v2，零依赖）。

复用逆向项目 semantic_ab_report 的 _parse_result/_load_body，
只替换任务包目录与结果目录，不改判定口径。
输出：_data/compare/forward_7b_review.json / .md
"""
from __future__ import unicode_literals

import collections
import importlib.util
import io
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
DATA = os.path.join(BASE, "_data")
COMPARE = os.path.join(DATA, "compare")
TASKS = os.path.join(COMPARE, "forward_7b_tasks")
RESULTS = os.path.join(DATA, "semantic", "local_7b")

REPORT_MODULE = r"D:\MoE-AI\原著小说\豪门宠婚_逆向工程\_tools\semantic_ab_report.py"

# 协议阈值（运行前写死）
GATE = {
    "json_valid_rate_min": 0.90,
    "evidence_hit_rate_min": 0.80,
    "findings_per_task_min": 0.50,
}


def _load_report_module():
    spec = importlib.util.spec_from_file_location("semantic_ab_report", REPORT_MODULE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    rep = _load_report_module()
    names = sorted(fn for fn in os.listdir(RESULTS) if fn.endswith(".result.md"))
    rows = []
    for name in names:
        body = rep._load_body(TASKS, name)
        row = rep._parse_result(os.path.join(RESULTS, name), body)
        row["task"] = name.replace(".result.md", "")
        rows.append(row)

    n = len(rows)
    valid = [r for r in rows if r.get("parsed")]
    ev_hits = sum(r.get("evidence_hits", 0) for r in rows)
    ev_total = sum(r.get("evidence_total", 0) for r in rows)
    findings = sum(r.get("findings", 0) for r in rows)

    metrics = {
        "tasks": n,
        "valid_json": len(valid),
        "valid_rate": round(len(valid) / float(n), 4) if n else 0.0,
        "findings": findings,
        "findings_per_task": round(findings / float(n), 2) if n else 0.0,
        "evidence_hits": ev_hits,
        "evidence_total": ev_total,
        "evidence_rate": round(ev_hits / float(ev_total), 4) if ev_total else 0.0,
    }
    checks = {
        "json_valid_rate": metrics["valid_rate"] >= GATE["json_valid_rate_min"],
        "evidence_from_body": metrics["evidence_rate"] >= GATE["evidence_hit_rate_min"],
        "non_empty_findings": metrics["findings_per_task"] >= GATE["findings_per_task_min"],
        "no_systemic_empty": bool(rows) and findings > 0,
    }
    decision = "工具任务达标候选" if all(checks.values()) else "不达标"
    out = {"model": "qwen2.5:7b", "backend": "核显 100% GPU",
           "metrics": metrics, "checks": checks, "decision": decision,
           "rows": rows}

    fp_json = os.path.join(COMPARE, "forward_7b_review.json")
    with io.open(fp_json, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    lines = ["# qwen2.5:7b 正向任务包回填复核（核显）", "",
             "裁决：**%s**" % decision, "",
             "| 判据 | 实测 | 阈值 | 结论 |", "|---|---:|---:|---|",
             "| JSON 合法率 | %.1f%% | ≥90%% | %s |" % (
                 metrics["valid_rate"] * 100, "通过" if checks["json_valid_rate"] else "未通过"),
             "| 证据逐字命中 | %.1f%% (%d/%d) | ≥80%% | %s |" % (
                 metrics["evidence_rate"] * 100, ev_hits, ev_total,
                 "通过" if checks["evidence_from_body"] else "未通过"),
             "| 发现数/包 | %.2f | ≥0.50 | %s |" % (
                 metrics["findings_per_task"], "通过" if checks["non_empty_findings"] else "未通过"),
             "| 系统性空结果 | %s | 否 | %s |" % (
                 "有" if not checks["no_systemic_empty"] else "无",
                 "通过" if checks["no_systemic_empty"] else "未通过"),
             "", "## 逐包", "", "| 包 | 合法 | 发现 | 证据命中 |", "|---|---|---:|---|"]
    for r in rows:
        lines.append("| %s | %s | %s | %d/%d |" % (
            r["task"], "是" if r.get("parsed") else "否",
            r.get("findings", 0),
            r.get("evidence_hits", 0), r.get("evidence_total", 0)))
    lines += ["", "对照基线：Hy4 flash 证据 41/41（100%）、发现/包 1.46；"
              "本地 7B 既有正向 5 包证据 100%。",
              "证据命中为规范化子串匹配，只证明引文来自正文，不证明判断正确。"]
    fp_md = os.path.join(COMPARE, "forward_7b_review.md")
    with io.open(fp_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(json.dumps({"decision": decision, "metrics": metrics, "checks": checks},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
