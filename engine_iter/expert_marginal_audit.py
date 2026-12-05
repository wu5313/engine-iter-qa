# -*- coding: utf-8 -*-
"""expert_marginal_audit.py — 专家真实边际贡献审计（C129-ITER，只读）。

为什么必须单列一个工具（第一性）：
现有 `audit_expert_contribution.py` 把「报告里出现该专家编号的行」一律计为
「产生过 finding 的章」。但在 workbuddy 模式下，语义层专家每章都会写一条
`info` 级的**任务包占位行**（"语义检查已生成任务包…后回填结论"）或跳过提示
（"规则检查跳过"）。这些行不是检出，却被计成贡献。

后果是系统性的反向偏差：**不伪造占位行的专家（如 E11）看起来"零贡献"，
而每章伪造占位行的专家（E7/E10/E2/E3/E6）看起来"有贡献"**。据此做降级决策
等于奖励噪声、惩罚诚实。

本工具把两类行分开统计，只回答一个问题：**该专家在样本里真正检出过东西吗**。
它不改 `audit_expert_contribution.py` 的既有口径，也不改任何引擎行为，
产出独立工件，供人判断。

口径（诚实标注）：
  * 数据源 = report_C*.md 表格行；
  * 占位行 = 说明文本命中 PLACEHOLDER_MARKERS 之一（任务包/跳过/无发现/未登记）；
  * real_finding_chapters = 剔除占位行后仍有 ≥1 行的独立章数；
  * placeholder_chapters = 只有占位行的独立章数；
  * 不判断 finding 是否属"夹具噪音"（如 demo 台账↔玄幻正文错配），该判断须人读。

用法：
  python expert_marginal_audit.py --root output/c100_expert_samples \
      --out output/c129_expert_marginal/expert_marginal.json
"""
from __future__ import unicode_literals

import argparse
import collections
import glob
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__)) or "."

ROW_RE = re.compile(r"^\|\s*([^|]*?)\s*\|\s*(E\d+|G\d+|RG)\s*\|\s*([^|]*?)\s*\|")
CH_RE = re.compile(r"第\s*(\d+)\s*章")

PLACEHOLDER_MARKERS = ("语义检查已生成任务包", "规则检查跳过", "无发现",
                       "未登记", "无法判定", "未提供")

SEVERITY = (("拦截", "critical"), ("警告", "warning"), ("信息", "info"))


def _severity(cell):
    for marker, name in SEVERITY:
        if marker in cell:
            return name
    return "info"


def _is_placeholder(body):
    return any(m in body for m in PLACEHOLDER_MARKERS)


def parse_reports(root):
    """返回 (rows, per_report)。rows 元素：(chapter, code, severity, is_placeholder, body)"""
    rows, per_report = [], []
    for fp in sorted(glob.glob(os.path.join(root, "report_C*.md"))):
        with io.open(fp, encoding="utf-8") as f:
            text = f.read()
        m = CH_RE.search(text[:200])
        chapter = int(m.group(1)) if m else None
        n_rows = 0
        for line in text.splitlines():
            mm = ROW_RE.match(line)
            if not mm:
                continue
            sev_raw, code, body = mm.group(1), mm.group(2), mm.group(3)
            rows.append((chapter, code, _severity(sev_raw), _is_placeholder(body), body))
            n_rows += 1
        per_report.append({"file": os.path.relpath(fp, HERE) if fp.startswith(HERE)
                           else fp, "chapter": chapter, "rows": n_rows})
    return rows, per_report


def aggregate(rows):
    """按专家聚合真实/占位贡献。"""
    agg = {}
    for chapter, code, sev, ph, body in rows:
        d = agg.setdefault(code, {
            "code": code, "chapters_seen": set(), "real_chapters": set(),
            "placeholder_chapters": set(), "real_rows": 0, "placeholder_rows": 0,
            "real_by_severity": collections.Counter(),
            "placeholder_examples": []})
        if chapter is not None:
            d["chapters_seen"].add(chapter)
        if ph:
            d["placeholder_rows"] += 1
            if chapter is not None:
                d["placeholder_chapters"].add(chapter)
            if len(d["placeholder_examples"]) < 2:
                d["placeholder_examples"].append(body[:60])
        else:
            d["real_rows"] += 1
            d["real_by_severity"][sev] += 1
            if chapter is not None:
                d["real_chapters"].add(chapter)
    return agg


def audit(root, baseline_experts=(), all_experts=()):
    rows, per_report = parse_reports(root)
    agg = aggregate(rows)
    out = []
    codes = list(dict.fromkeys(list(all_experts) + list(agg.keys())))
    for code in codes:
        d = agg.get(code)
        real = sorted(d["real_chapters"]) if d else []
        ph = sorted(d["placeholder_chapters"]) if d else []
        if d and real:
            status = "real_contributing"
        elif d and ph:
            status = "placeholder_only"
        elif d:
            status = "seen_no_row"
        else:
            status = "absent_in_sample"
        out.append({
            "code": code,
            "is_baseline": code in list(baseline_experts),
            "chapters_seen": sorted(d["chapters_seen"]) if d else [],
            "chapter_count_real_finding": len(real),
            "chapter_count_placeholder_only": len(ph),
            "chapters_real": real,
            "real_rows": d["real_rows"] if d else 0,
            "placeholder_rows": d["placeholder_rows"] if d else 0,
            "real_by_severity": dict(d["real_by_severity"]) if d else {},
            "placeholder_examples": d["placeholder_examples"] if d else [],
            "status": status,
        })
    out.sort(key=lambda x: (-x["chapter_count_real_finding"], x["code"]))
    total_ph = sum(1 for r in rows if r[3])
    return {
        "schema_version": "1.0",
        "mode": "read_only_real_vs_placeholder",
        "unit": "chapter_count_real_finding（剔除任务包占位行后仍有≥1行的独立章数）",
        "root": os.path.relpath(root, HERE) if root.startswith(HERE) else root,
        "report_count": len(per_report),
        "row_count": len(rows),
        "placeholder_row_count": total_ph,
        "real_row_count": len(rows) - total_ph,
        "placeholder_markers": list(PLACEHOLDER_MARKERS),
        "experts": out,
        "per_report": per_report,
        "note": ("占位行不是检出。据此判断专家价值时还须剔除夹具噪音"
                 "（如 demo 台账与正文题材错配导致的恒定误报）；本工具不做该判断。"),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="专家真实边际贡献审计（只读）")
    ap.add_argument("--root", default=os.path.join(HERE, "output", "c100_expert_samples"))
    ap.add_argument("--out", default=os.path.join(
        HERE, "output", "c129_expert_marginal", "expert_marginal.json"))
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    args = ap.parse_args(argv)

    baseline, all_codes = [], []
    if os.path.isfile(args.config):
        with io.open(args.config, encoding="utf-8-sig") as f:
            cfg = json.load(f)
        baseline = list(cfg.get("baseline_experts") or [])
        all_codes = list((cfg.get("experts") or {}).keys())

    rep = audit(args.root, baseline, all_codes)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with io.open(args.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rep, ensure_ascii=False, indent=1) + "\n")

    real = [e["code"] for e in rep["experts"] if e["chapter_count_real_finding"]]
    ph_only = [e["code"] for e in rep["experts"] if e["status"] == "placeholder_only"]
    absent = [e["code"] for e in rep["experts"] if e["status"] == "absent_in_sample"]
    print(json.dumps({"report": args.out,
                      "rows": rep["row_count"],
                      "placeholder_rows": rep["placeholder_row_count"],
                      "real_contributing": real,
                      "placeholder_only": ph_only,
                      "absent_in_sample": absent},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
