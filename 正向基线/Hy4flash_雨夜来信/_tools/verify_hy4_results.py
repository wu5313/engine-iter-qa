# -*- coding: utf-8 -*-
r"""机械复核 Hy4 flash 正向语义回填结果（零依赖，fail-closed）。

复核口径：
1. 结果文件必须是合法 JSON 数组；
2. AF 任务包字段必须是 dimension/severity/title/detail/evidence；
   路由任务包字段必须是 severity/title/detail/evidence；
3. evidence 必须是对应任务包全文中的连续原文（可证伪）；
4. 统计 JSON 合法率、契约合法率、证据命中率、发现数/包、空包率、
   专家分布、AF 维度分布、严重度分布。
"""
from __future__ import unicode_literals

import collections
import io
import json
import os

BASE = r"D:\MoE-AI\正向基线\Hy4flash_雨夜来信"
RUN = os.path.join(BASE, "_data", "runs", "hy4_constrained")
TASKS = os.path.join(RUN, "tasks_flat")
RESULTS = os.path.join(BASE, "_data", "semantic", "hy4_flash", "hy4_constrained")
MANIFEST = os.path.join(RUN, "all_manifest.json")
AF_KEYS = {"dimension", "severity", "title", "detail", "evidence"}
ROUTE_KEYS = {"severity", "title", "detail", "evidence"}
SEVERITIES = {"critical", "warning", "info"}


def read(path):
    with io.open(path, encoding="utf-8-sig") as f:
        return f.read()


def is_af(name):
    return name.endswith("_AF.md")


def expert_of(name):
    stem = name[:-3]
    if stem.endswith("_AF"):
        return "AF"
    return stem.rsplit("_", 1)[-1]


def main():
    with io.open(MANIFEST, encoding="utf-8-sig") as f:
        manifest = json.load(f)
    rows = []
    for name in manifest["tasks"]:
        task_fp = os.path.join(TASKS, name)
        result_fp = os.path.join(RESULTS, name.replace(".md", ".result.md"))
        row = {"task": name, "expert": expert_of(name), "json_valid": False,
               "contract_valid": False, "findings": 0, "evidence_hits": 0,
               "errors": []}
        if not os.path.isfile(task_fp):
            row["errors"].append("任务包不存在")
            rows.append(row)
            continue
        task_text = read(task_fp)
        if not os.path.isfile(result_fp):
            row["errors"].append("结果文件不存在")
            rows.append(row)
            continue
        raw = read(result_fp)
        try:
            findings = json.loads(raw)
        except Exception as exc:
            row["errors"].append("JSON非法:%s" % exc)
            rows.append(row)
            continue
        if not isinstance(findings, list):
            row["errors"].append("顶层不是数组")
            rows.append(row)
            continue
        row["json_valid"] = True
        row["findings"] = len(findings)
        need = AF_KEYS if is_af(name) else ROUTE_KEYS
        contract_ok = True
        for idx, item in enumerate(findings):
            if not isinstance(item, dict):
                row["errors"].append("第%d条不是对象" % (idx + 1))
                contract_ok = False
                continue
            keys = set(item.keys())
            if keys != need:
                row["errors"].append("第%d条字段不符:%s" % (
                    idx + 1, sorted(keys)))
                contract_ok = False
            if item.get("severity") not in SEVERITIES:
                row["errors"].append("第%d条severity非法" % (idx + 1))
                contract_ok = False
            for key in ("title", "detail", "evidence"):
                if not isinstance(item.get(key), str) or not item.get(key).strip():
                    row["errors"].append("第%d条%s为空" % (idx + 1, key))
                    contract_ok = False
            if "dimension" in need and not item.get("dimension"):
                row["errors"].append("第%d条dimension为空" % (idx + 1))
                contract_ok = False
            if isinstance(item.get("evidence"), str) and item["evidence"] in task_text:
                row["evidence_hits"] += 1
            else:
                row["errors"].append("第%d条evidence非原文连续串" % (idx + 1))
        row["contract_valid"] = contract_ok and not any(
            e.startswith(("第", "字段")) for e in row["errors"])
        rows.append(row)

    total = len(rows)
    json_valid = sum(1 for r in rows if r["json_valid"])
    contract_valid = sum(1 for r in rows if r["contract_valid"])
    findings_total = sum(r["findings"] for r in rows)
    evidence_total = sum(r["findings"] for r in rows)
    hits = sum(r["evidence_hits"] for r in rows)
    empty = sum(1 for r in rows if r["findings"] == 0)
    by_expert = collections.OrderedDict()
    by_dimension = collections.Counter()
    by_severity = collections.Counter()

    for name in manifest["tasks"]:
        result_fp = os.path.join(RESULTS, name.replace(".md", ".result.md"))
        if not os.path.isfile(result_fp):
            continue
        try:
            findings = json.loads(read(result_fp))
        except Exception:
            continue
        exp = expert_of(name)
        slot = by_expert.setdefault(exp, {"tasks": 0, "findings": 0, "hits": 0})
        slot["tasks"] += 1
        slot["findings"] += len(findings)
        for item in findings:
            if not isinstance(item, dict):
                continue
            if "dimension" in item:
                by_dimension[item["dimension"]] += 1
            if item.get("severity") in SEVERITIES:
                by_severity[item["severity"]] += 1
            if isinstance(item.get("evidence"), str) and item["evidence"] in read(
                    os.path.join(TASKS, name)):
                slot["hits"] += 1

    def rate(a, b):
        return round(a * 1.0 / b, 4) if b else 0.0

    report = {
        "model": "Hy4 flash（当前 WorkBuddy 会话模型）",
        "variant": "hy4_constrained",
        "task_total": total,
        "json_valid_rate": rate(json_valid, total),
        "contract_valid_rate": rate(contract_valid, total),
        "evidence_hit_rate": rate(hits, evidence_total),
        "findings_per_task": round(findings_total * 1.0 / total, 3),
        "empty_task_rate": rate(empty, total),
        "by_expert": by_expert,
        "by_dimension": dict(by_dimension),
        "by_severity": dict(by_severity),
        "rows": rows,
    }
    out_json = os.path.join(RESULTS, "verify_report.json")
    out_md = os.path.join(RESULTS, "verify_report.md")
    with io.open(out_json, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    lines = [
        "# Hy4 flash 正向语义回填机械复核",
        "",
        "- 模型：%s" % report["model"],
        "- 变体：%s" % report["variant"],
        "- 任务包：%d（AF 8 / 路由 20）" % total,
        "- JSON 合法率：%.1f%%" % (report["json_valid_rate"] * 100),
        "- 契约合法率：%.1f%%" % (report["contract_valid_rate"] * 100),
        "- 证据逐字命中率：%.1f%%（%d/%d）" % (
            report["evidence_hit_rate"] * 100, hits, evidence_total),
        "- 发现数/包：%.2f" % report["findings_per_task"],
        "- 空包率：%.1f%%" % (report["empty_task_rate"] * 100),
        "",
        "## 按专家",
        "",
        "| 专家 | 任务数 | 发现数 | 证据命中 |",
        "|---|---:|---:|---:|",
    ]
    for exp, slot in by_expert.items():
        lines.append("| %s | %d | %d | %d |" % (
            exp, slot["tasks"], slot["findings"], slot["hits"]))
    lines.extend(["", "## 严重度分布", ""])
    for sev in ("critical", "warning", "info"):
        lines.append("- %s：%d" % (sev, by_severity.get(sev, 0)))
    lines.extend(["", "## AF 维度分布", ""])
    for dim, cnt in sorted(by_dimension.items()):
        lines.append("- %s：%d" % (dim, cnt))
    bad = [r for r in rows if r["errors"]]
    lines.extend(["", "## 异常", ""])
    if not bad:
        lines.append("- 无")
    else:
        for r in bad:
            lines.append("- %s：%s" % (r["task"], "；".join(r["errors"])))
    with io.open(out_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("[verify] %s" % out_json)
    print("[verify] %s" % out_md)
    print("[verify] json=%.1f%% contract=%.1f%% evidence=%.1f%% findings/task=%.2f" % (
        report["json_valid_rate"] * 100, report["contract_valid_rate"] * 100,
        report["evidence_hit_rate"] * 100, report["findings_per_task"]))
    if bad:
        print("[verify] 异常任务数：%d" % len(bad))


if __name__ == "__main__":
    main()
