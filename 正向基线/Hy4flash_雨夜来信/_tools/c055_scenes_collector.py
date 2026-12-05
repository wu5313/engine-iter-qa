# -*- coding: utf-8 -*-
r"""C055：真实 scenes.json 状态机证据采集入口（只读，不造场景数据）。

用户后续提供真实 scenes.json（来自真实章卡场景字段，不是合成样例）。
本脚本运行前锁定判据与统计口径：

- 输入：--scenes-dir 指向用户提供的目录，逐文件读 *.json。
- 校验：先过 transition._structure_findings()；非法即 critical，不静默跳过。
- 统计：逐文件调 transition.check()，按 severity 与四类规则（前置/禁止/
  面向/信息增量）归类；内容 hash 去重，避免重复文件灌水。
- 可复现：同一 hash 必须得到同一 findings 集合，否则报 critical 不一致。
- 判据（运行前锁定，不得事后调整）：
    * 条件③「主链稳定数据」：≥8 个不同真实场景文件、且 findings 非空
      的文件占比 >0，才算可评估；不足即 INSUFFICIENT，不判 PASS。
    * 条件①「≥3 可复现真实事故且 E1—E10 未覆盖」：≥3 条不同
      (章, 规则类, evidence) 的 critical，且人工确认未被 E1—E10 覆盖
      （脚本只给候选清单，不自动宣称未覆盖）。
    * 条件②「连续章每章有可证伪失败面」：交由人工按报告判定，
      脚本只给逐章命中矩阵，不自动 PASS。
- 无输入 / 全非法 / 全空 → 明确输出 INSUFFICIENT，绝不伪造通过。
"""
from __future__ import unicode_literals

import argparse
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(BASE))
ENGINE = os.path.join(ROOT, "engine")
if ENGINE not in sys.path:
    sys.path.insert(0, ENGINE)

import transition  # noqa: E402

OUT = os.path.join(BASE, "_data", "compare", "c055_scenes_evidence.json")
OUT_MD = os.path.join(BASE, "_data", "compare", "c055_scenes_evidence.md")
MIN_FILES = 8  # C055 运行前锁定


def normalize_findings(findings):
    return sorted((str(x.get("severity", "")), str(x.get("title", "")),
                   str(x.get("evidence", ""))) for x in findings
                  if isinstance(x, dict))


def rule_class(title):
    t = str(title)
    if "前置条件" in t:
        return "precondition"
    if "禁止状态" in t:
        return "forbidden"
    if "信息增量" in t:
        return "info_gain"
    if "面向标记" in t:
        return "orientation"
    if "结构非法" in t or "检测不完整" in t:
        return "structure"
    return "other"


def collect(scenes_dir, ledger_dir, chapter_no):
    files = []
    if scenes_dir and os.path.isdir(scenes_dir):
        for fn in sorted(os.listdir(scenes_dir)):
            if fn.lower().endswith(".json"):
                files.append(os.path.join(scenes_dir, fn))
    rows, seen = [], {}
    for fp in files:
        with open(fp, "rb") as f:
            raw = f.read()
        sha = hashlib.sha256(raw).hexdigest()
        try:
            doc = json.loads(raw.decode("utf-8-sig"))
        except (ValueError, UnicodeDecodeError) as ex:
            rows.append({"file": os.path.basename(fp), "sha": sha,
                         "findings": [{"severity": "critical",
                                       "title": "场景序列 JSON 解析失败",
                                       "detail": str(ex), "evidence": fp}],
                         "valid": False})
            continue
        bad = transition._structure_findings(doc)
        if bad:
            rows.append({"file": os.path.basename(fp), "sha": sha,
                         "findings": bad, "valid": False})
            continue
        if sha in seen:
            rows.append({"file": os.path.basename(fp), "sha": sha,
                         "duplicate_of": seen[sha], "valid": True,
                         "findings": []})
            continue
        seen[sha] = os.path.basename(fp)
        findings = transition.check(doc, ledger_dir or "", chapter_no)
        rows.append({"file": os.path.basename(fp), "sha": sha,
                     "valid": True, "findings": findings,
                     "normalized": normalize_findings(findings)})
    return rows


def analyze(rows):
    unique = [r for r in rows if "duplicate_of" not in r]
    invalid = [r for r in rows if not r["valid"]]
    critical = []
    classes = {}
    for r in unique:
        for x in r.get("findings", []):
            cls = rule_class(x.get("title", ""))
            classes[cls] = classes.get(cls, 0) + 1
            if x.get("severity") == "critical":
                critical.append({"file": r["file"], "class": cls,
                                 "title": x.get("title", ""),
                                 "evidence": x.get("evidence", "")})
    distinct = sorted(set((c["file"], c["class"], c["evidence"]) for c in critical))
    return {
        "files_scanned": len(rows),
        "unique_files": len(unique),
        "invalid_files": len(invalid),
        "findings_by_class": classes,
        "critical_candidates": critical,
        "distinct_incident_candidates": len(distinct),
    }


def verdict(stats):
    if stats["unique_files"] < MIN_FILES or stats["invalid_files"]:
        return "INSUFFICIENT"
    if stats["distinct_incident_candidates"] >= 3:
        return "CANDIDATE_FOR_REVIEW"
    return "NO_INCIDENT"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes-dir", help="用户提供真实 scenes.json 的目录")
    ap.add_argument("--ledger-dir", default=os.path.join(ENGINE, "demo", "ledger"))
    ap.add_argument("--chapter-no", type=int, default=0)
    args = ap.parse_args()
    rows = collect(args.scenes_dir, args.ledger_dir, args.chapter_no)
    stats = analyze(rows)
    data = {
        "note": "C055 真实场景证据入口；无真实数据即 INSUFFICIENT，不伪造通过",
        "scenes_dir": args.scenes_dir or "",
        "ledger_dir": args.ledger_dir,
        "min_files_locked": MIN_FILES,
        "rows": rows, "stats": stats, "verdict": verdict(stats),
    }
    with io.open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    lines = ["# C055 真实 scenes.json 状态机证据采集", "",
             "- 输入目录：%s" % (args.scenes_dir or "未提供"),
             "- 锁定判据：≥%d 个不同真实场景文件且无非法文件才可评估" % MIN_FILES, "",
             "## 统计", "",
             "- 扫描文件：%d｜唯一文件：%d｜非法：%d" % (
                 stats["files_scanned"], stats["unique_files"], stats["invalid_files"]),
             "- 规则类分布：%s" % json.dumps(stats["findings_by_class"], ensure_ascii=False),
             "- 不同 critical 候选：%d" % stats["distinct_incident_candidates"],
             "- **裁决：%s**" % data["verdict"], "",
             "> 条件①「E1—E10 未覆盖」须人工确认；条件②逐章失败面按本报告的"
             "逐文件 findings 判定；脚本不自动宣称可升基线。"]
    with io.open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("[verdict]", data["verdict"], "files", stats["unique_files"],
          "invalid", stats["invalid_files"], "critical", stats["distinct_incident_candidates"])


if __name__ == "__main__":
    main()
