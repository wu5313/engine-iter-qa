# -*- coding: utf-8 -*-
r"""audit_expert_contribution.py — 专家逐章 finding 贡献度审计（C099 ③，只读）

用户定义：统计每个专家「多少章实际产生了 finding」，把长期零贡献的降为按需路由，
而不是拍脑袋删。

口径（诚实标注）：
  * 数据源 = 产物中的 report_C*.md 表格「专家」列（E/G 编号），逐章解析；
  * 单位 = chapter_count_with_finding（产生过 ≥1 条 finding 的独立章数），不是 finding 次数；
  * 同一章多个诊断副本（diagnose_*/report_C008.md）按「章号去重」，只算一次独立章；
  * 降级决策树由判据锁定：仅当独立章数 >= min_chapters_for_downgrade（30）且某
    baseline 专家在全部章中 0 章产出 finding，才建议降为按需路由；样本不足则
    fail_closed_keep_config——只产候选清单不改 config，绝不拍脑袋删。

硬边界：只读。本脚本不改 config.json / 不改 baseline_experts / 不改 routing_rules。
降级是「建议 + 需用户确认」，是否落配置由用户依据报告决定并另起变更号。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CRITERIA = os.path.join(HERE, "c099_cost_and_expert_criteria.json")
DEFAULT_REPORT = os.path.join(HERE, "output", "c099_expert_contribution",
                              "expert_contribution.json")

# 表格行：| 级别 | 专家 | 发现 | 证据 |  —— 专家列是第二列，取 E/G/RG 编号
# C100：扩展 RG（release gate）以完整计数 per_report finding 行；baseline 降级只看 E 专家。
ROW_RE = re.compile(r"^\|\s*[^|]+\|\s*(E\d+|G\d+|RG)\s*\|", re.M)
CH_RE = re.compile(r"第\s*(\d+)\s*章")


def load_criteria(path=DEFAULT_CRITERIA):
    with io.open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    if data.get("change_id") not in ("C099-ITER", "C100-ITER"):
        raise ValueError("判据变更号非法")
    return data


def _discover_reports(root):
    reports = []
    for dp, _dirs, files in os.walk(root):
        for fn in files:
            if re.match(r"report_C\d+\.md$", fn):
                reports.append(os.path.join(dp, fn))
    return sorted(reports)


def audit(criteria=None, root=None, config=None):
    """逐章解析 report，统计每个专家在多少独立章产出 finding。只读。

    兼容两套判据：C099 用 expert_contribution_audit；C100 用 audit。
    root 优先显式入参，其次判据 sample.out_dir / audit.root，最后默认 output。
    """
    criteria = criteria or load_criteria()
    ace = criteria.get("expert_contribution_audit") or criteria.get("audit")
    if not ace:
        raise ValueError("判据缺 expert_contribution_audit/audit 段")
    cfg = config or {}
    if not cfg:
        with io.open(os.path.join(HERE, "config.json"), encoding="utf-8-sig") as f:
            cfg = json.load(f)
    baseline = list(cfg.get("baseline_experts") or [])
    if root is None:
        sample = criteria.get("sample") or {}
        if sample.get("out_dir"):
            root = os.path.join(HERE, sample["out_dir"])
        elif ace.get("root"):
            root = os.path.join(HERE, ace["root"])
        else:
            root = os.path.join(HERE, "output")

    # 章号 -> 该章出现过的专家集合（诊断副本按章号去重，合并）
    chapter_experts = defaultdict(set)
    per_report = []
    for fp in _discover_reports(root):
        with io.open(fp, encoding="utf-8") as f:
            text = f.read()
        m = CH_RE.search(text[:200])
        chapter = int(m.group(1)) if m else None
        experts = set(ROW_RE.findall(text))
        try:
            shown = os.path.relpath(fp, HERE)
        except ValueError:
            shown = os.path.abspath(fp)  # 跨盘符时回退绝对路径
        per_report.append({"file": shown,
                           "chapter": chapter, "experts": sorted(experts),
                           "finding_rows": len(ROW_RE.findall(text))})
        if chapter is not None:
            chapter_experts[chapter] |= experts
    chapters = sorted(chapter_experts)
    independent = len(chapters)

    # 每个 baseline 专家：在多少独立章产出 finding
    rows = []
    for code in baseline:
        hit_chapters = [ch for ch in chapters if code in chapter_experts[ch]]
        rows.append({"code": code, "is_baseline": True,
                     "chapter_count_with_finding": len(hit_chapters),
                     "chapters": hit_chapters,
                     "status": ("contributing" if hit_chapters else "zero_in_sample")})

    # C099 降级树在 ace 段内；C100 在判据顶层，两者都要兼容
    dtree = ace.get("downgrade_decision_tree") or criteria.get("downgrade_decision_tree")
    if not dtree:
        raise ValueError("判据缺 downgrade_decision_tree")
    min_ch = int(dtree["min_chapters_for_downgrade"])
    sample_ok = independent >= min_ch
    # 决策树：样本充分且 0 贡献才降级候选；否则 fail-closed 不改配置
    downgrade_candidates = []
    if sample_ok:
        for r in rows:
            if r["chapter_count_with_finding"] == 0:
                downgrade_candidates.append(r["code"])
    decision = ("data_sufficient_apply_downgrade" if sample_ok
                else "fail_closed_keep_config_insufficient_sample")

    dt = dtree
    return {
        "schema_version": "1.0",
        "change": criteria.get("change_id", "C099-ITER"),
        "mode": "read_only_per_chapter_finding_count",
        "criteria_hash": criteria["criteria_hash"],
        "data_source": "report_C*.md 表格「专家」列；诊断副本按章号去重",
        "unit": "chapter_count_with_finding（产生过≥1条 finding 的独立章数）",
        "independent_chapters": independent,
        "chapters": chapters,
        "min_chapters_for_downgrade": min_ch,
        "sample_sufficient": sample_ok,
        "baseline_experts": baseline,
        "experts": rows,
        "downgrade_candidates": downgrade_candidates,
        "decision": decision,
        "config_changed": False,
        "note": (ace.get("sample_note") or ace.get("noise_limitation") or
                 (criteria.get("sample") or {}).get("noise_limitation") or ""),
        "per_report": per_report,
        "recommendation": dt.get("on_insufficient_sample")
                          if not sample_ok else "样本充分：候选专家可降为按需路由",
    }


def write_report(report=None, path=DEFAULT_REPORT):
    report = report or audit()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--criteria", default=DEFAULT_CRITERIA)
    ap.add_argument("--out", default=DEFAULT_REPORT)
    args = ap.parse_args()
    criteria = load_criteria(args.criteria)
    rep = audit(criteria=criteria)
    fp = write_report(rep, args.out)
    print(json.dumps({"report": fp, "independent_chapters": rep["independent_chapters"],
                      "sample_sufficient": rep["sample_sufficient"],
                      "decision": rep["decision"],
                      "downgrade_candidates": rep["downgrade_candidates"]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
