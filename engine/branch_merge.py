# -*- coding: utf-8 -*-
"""branch_merge.py — 分支合并清单（零第三方依赖）

解决的问题：分支试写后，不能让机器自动把分支记忆写回主线台账，否则会污染共享表征。
本模块只比较分支与 main 的运行产物，生成人工确认清单；确认结果也只落盘留痕。
它不写八表台账、不改正文、不自动合并事实。
"""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime

import branch_scope
from ledger import LEDGER_FIELDS

TRACKED = ["run_manifest.json", "cost_ledger.csv", "memory_sync.csv",
           "review_queue.csv", "false_positive_samples.csv",
           "model_baseline.json", "ab_log.csv"]
SEPARATOR = "\n"


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _hash(fp):
    if not os.path.exists(fp):
        return ""
    h = hashlib.sha256()
    with open(fp, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _diff_files(main_dir, branch_dir):
    rows = []
    for name in TRACKED:
        a, b = os.path.join(main_dir, name), os.path.join(branch_dir, name)
        ha, hb = _hash(a), _hash(b)
        if ha == hb and not ha:
            status = "both_absent"
        elif ha == hb:
            status = "same"
        elif not ha:
            status = "branch_only"
        elif not hb:
            status = "main_only"
        else:
            status = "changed"
        rows.append({"file": name, "main_hash": ha, "branch_hash": hb,
                     "status": status})
    return rows


def plan(project_root, branch, out_dir, chapter_no=None):
    bid = branch_scope.validate(branch)
    if bid == branch_scope.MAIN:
        raise ValueError("main 不参与分支合并")
    data = branch_scope.load(project_root)
    if bid not in data["branches"]:
        raise KeyError("分支不存在：%s" % bid)
    root = os.path.abspath(project_root or ".")
    main_dir = branch_scope.scope_dir(root, out_dir, branch_scope.MAIN)
    branch_dir = branch_scope.scope_dir(root, out_dir, bid)
    diffs = _diff_files(main_dir, branch_dir)
    ledger_fp = os.path.join(root, "04_台账")
    if not os.path.isdir(ledger_fp):
        ledger_fp = os.path.join(root, "ledger")
    ledger_hashes = {t: _hash(os.path.join(ledger_fp, t + ".csv"))
                     for t in LEDGER_FIELDS}

    lines = ["# 分支合并清单 · %s\n" % bid,
             "> 本清单只供人工确认。系统不会把分支记忆、正文或事实字段写回主线。\n",
             "## 一、运行产物差异\n",
             "| 文件 | main | 分支 | 状态 |",
             "| --- | --- | --- | --- |"]
    for r in diffs:
        lines.append("| %s | %s | %s | %s |" % (
            r["file"], r["main_hash"] or "—", r["branch_hash"] or "—", r["status"]))
    lines.append("\n## 二、人工确认项\n")
    lines.append("- [ ] 确认差异文件是否应保留到主线（逐项填写理由）\n")
    lines.append("- [ ] 确认分支新增的审校工单是否已复核\n")
    lines.append("- [ ] 确认派生缓存是否需要刷新（用 memory_sync apply，不手改台账）\n")
    lines.append("- [ ] 确认是否保留 branch_scope 记录；合并不等于删除分支\n")
    lines.append("- [ ] **禁止自动写回八表事实字段**（境界/伤势/成长阶段/实际回收章）\n")
    lines.append("\n## 三、当前规范台账指纹\n")
    for name, digest in ledger_hashes.items():
        lines.append("- %s.csv：%s" % (name, digest or "不存在"))

    name = "merge_plan_%s.md" % bid
    fp_out = os.path.join(branch_dir, name)
    with open(fp_out, "w", encoding="utf-8") as f:
        f.write(SEPARATOR.join(lines))
    return {"file": fp_out, "branch": bid, "parent": data["branches"][bid].get("parent"),
            "diffs": diffs, "chapter_no": chapter_no, "ledger_hashes": ledger_hashes}


def confirm(project_root, branch, out_dir, decisions, owner=""):
    """记录人工确认结论；只写确认文件，不改台账。"""
    bid = branch_scope.validate(branch)
    branch_dir = branch_scope.scope_dir(os.path.abspath(project_root or "."),
                                        out_dir or ".", bid)
    os.makedirs(branch_dir, exist_ok=True)
    fp = os.path.join(branch_dir, "merge_confirmation.json")
    payload = {"branch": bid, "decisions": decisions or {}, "owner": owner or "",
               "confirmed_at": _now(), "writes_ledger": False}
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return fp, payload


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["plan", "confirm"])
    ap.add_argument("--project", required=True)
    ap.add_argument("--branch", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--chapter-no", type=int, default=None)
    ap.add_argument("--decisions", help="confirm 用 JSON 路径")
    ap.add_argument("--owner", default="")
    args = ap.parse_args()
    if args.action == "plan":
        out = plan(args.project, args.branch, args.out, args.chapter_no)
    else:
        decisions = {}
        if args.decisions:
            with open(args.decisions, encoding="utf-8-sig") as f:
                decisions = json.load(f)
        fp, out = confirm(args.project, args.branch, args.out, decisions,
                          args.owner)
        out = {"file": fp, **out}
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
