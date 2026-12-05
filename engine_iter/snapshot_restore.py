# -*- coding: utf-8 -*-
"""snapshot_restore.py — 快照冷库恢复到热库（P3-2，零第三方依赖）

归档只进不出不算闭环；恢复必须可预览、可追溯、可回滚。
本模块从 archive_log.jsonl 定位归档版本，apply=True 才恢复；恢复前备份当前热库文件，
冷库副本保留不删除。任何写入都有 restore_log.jsonl。
"""
import argparse
import json
import os
import shutil
import sys
from datetime import datetime

import snapshot_policy

RESTORE_LOG = "restore_log.jsonl"


def _now():
    return datetime.now().isoformat(timespec="seconds")


def load_log(cold_root):
    fp = os.path.join(cold_root or ".", "archive_log.jsonl")
    if not os.path.exists(fp):
        return []
    rows = []
    with open(fp, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows


def plan(cold_root, name="", file_key="", latest=True):
    """预览恢复候选；不写文件。"""
    cold = os.path.abspath(cold_root or ".")
    rows = load_log(cold)
    filtered = [r for r in rows
                if (not name or r.get("name") == name)
                and (not file_key or r.get("file_key") == file_key)]
    filtered = [r for r in filtered
                if r.get("status") == "archived"
                and os.path.exists(r.get("destination", ""))
                and r.get("source")]
    if latest and filtered:
        filtered = [filtered[-1]]
    selected = []
    for r in filtered:
        selected.append({"name": r.get("name"), "file_key": r.get("file_key"),
                         "source": r.get("destination"),
                         "target": r.get("source"),
                         "target_exists": os.path.exists(r.get("source", "")),
                         "archived_at": r.get("timestamp", "")})
    return {"cold_root": cold, "candidates": len(filtered),
            "selected": selected, "log": os.path.join(cold, RESTORE_LOG)}


def restore(cold_root, name="", file_key="", apply=False, backup_dir=""):
    """apply=False 只预览；apply=True 备份当前热库文件后复制恢复。"""
    pr = plan(cold_root, name, file_key)
    results = []
    log_fp = pr["log"]
    for item in pr["selected"]:
        item = dict(item)
        item["status"] = "planned"
        item["backup"] = ""
        if apply:
            try:
                target = item["target"]
                os.makedirs(os.path.dirname(target), exist_ok=True)
                if os.path.exists(target):
                    backup_root = os.path.abspath(
                        backup_dir or os.path.join(os.path.dirname(cold_root or "."),
                                                   "restore_backup"))
                    bak = os.path.join(backup_root, item["file_key"] or "unknown",
                                       "%s.%s" % (item["name"] or "version",
                                                  datetime.now().strftime("%Y%m%d_%H%M%S")))
                    os.makedirs(os.path.dirname(bak), exist_ok=True)
                    shutil.copy2(target, bak)
                    item["backup"] = bak
                shutil.copy2(item["source"], target)
                item["status"] = "restored"
                os.makedirs(os.path.dirname(log_fp), exist_ok=True)
                with open(log_fp, "a", encoding="utf-8") as f:
                    f.write(json.dumps({**item, "timestamp": _now()},
                                       ensure_ascii=False) + "\n")
            except Exception as ex:
                item["status"] = "error"
                item["detail"] = str(ex)
        results.append(item)
    return {"cold_root": pr["cold_root"], "applied": bool(apply),
            "count": len(results), "results": results, "log": log_fp}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["plan", "restore"])
    ap.add_argument("--cold-root", required=True)
    ap.add_argument("--name", default="")
    ap.add_argument("--file-key", default="")
    ap.add_argument("--backup-dir", default="")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    if args.action == "plan":
        out = plan(args.cold_root, args.name, args.file_key)
    else:
        out = restore(args.cold_root, args.name, args.file_key,
                      args.apply, args.backup_dir)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
