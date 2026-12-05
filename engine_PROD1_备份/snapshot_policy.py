# -*- coding: utf-8 -*-
"""snapshot_policy.py — 快照保留策略与冷热归档（零第三方依赖）

解决的问题：版本快照长期累积会拖慢读写、膨胀存储；但快照属于回退证据，
不得直接删除。本模块只做"热库保留 + 冷库归档"，不删除任何文件。

热库规则：最近 N 版 + 永久标签（节点/永久/卷末/终局）保留；
其余版本移动到冷目录，并写 archive_log.jsonl 留痕。
"""
import argparse
import json
import os
import re
import shutil
import sys
from datetime import datetime

STAMP = re.compile(r"^(\d+)_(.+)\.txt$")
PERMANENT_MARKERS = ("永久", "节点", "卷末", "终局")
DEFAULT_KEEP = 3


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _cold_root(root, cold_root=""):
    return os.path.abspath(cold_root or os.path.join(root, ".versions_cold"))


def _version_dirs(root):
    out = []
    for base, dirs, _files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".git", "质检任务")]
        if os.path.basename(base) == ".versions":
            for name in sorted(os.listdir(base)):
                fp = os.path.join(base, name)
                if os.path.isdir(fp):
                    out.append(fp)
    return out


def plan(root, keep_recent=DEFAULT_KEEP):
    """生成归档计划；不移动文件。"""
    keep_recent = max(1, int(keep_recent or DEFAULT_KEEP))
    entries = []
    for vd in _version_dirs(root):
        versions = []
        for fn in sorted(os.listdir(vd)):
            m = STAMP.match(fn)
            if not m:
                continue
            label = m.group(2)
            versions.append({"name": fn, "seq": int(m.group(1)), "label": label,
                             "permanent": any(x in label for x in PERMANENT_MARKERS),
                             "path": os.path.join(vd, fn)})
        versions.sort(key=lambda x: x["seq"])
        keep = set(v["name"] for v in versions[-keep_recent:])
        keep.update(v["name"] for v in versions if v["permanent"])
        for v in versions:
            if v["name"] not in keep:
                entries.append({**v, "file_key": os.path.basename(vd)})
    return {"root": os.path.abspath(root), "keep_recent": keep_recent,
            "archive_count": len(entries), "entries": entries}


def archive(root, plan_result=None, cold_root="", apply=False):
    """执行冷热归档。apply=False 只预览；apply=True 时移动并留痕。"""
    pr = plan_result or plan(root)
    cold = _cold_root(root, cold_root)
    log_fp = os.path.join(cold, "archive_log.jsonl")
    results = []
    for e in pr["entries"]:
        dest_dir = os.path.join(cold, e["file_key"])
        dest = os.path.join(dest_dir, e["name"])
        item = {"source": e["path"], "destination": dest, "file_key": e["file_key"],
                "status": "planned"}
        if apply:
            try:
                os.makedirs(dest_dir, exist_ok=True)
                if os.path.exists(dest):
                    raise FileExistsError("冷库已存在同名版本：%s" % dest)
                shutil.move(e["path"], dest)
                item["status"] = "archived"
                os.makedirs(os.path.dirname(log_fp), exist_ok=True)
                with open(log_fp, "a", encoding="utf-8") as f:
                    f.write(json.dumps({**item, "timestamp": _now()},
                                       ensure_ascii=False) + "\n")
            except Exception as ex:
                item["status"] = "error"
                item["detail"] = str(ex)
        results.append(item)
    return {"root": pr["root"], "cold_root": cold, "applied": bool(apply),
            "count": len(results), "results": results, "log": log_fp}


def stats(root, cold_root=""):
    cold = _cold_root(root, cold_root)
    hot = sum(len([f for f in os.listdir(d) if STAMP.match(f)])
              for d in _version_dirs(root))
    archived = 0
    if os.path.isdir(cold):
        for base, _dirs, files in os.walk(cold):
            if os.path.basename(base) != "archive_log.jsonl":
                archived += len([f for f in files if STAMP.match(f)])
    return {"hot_versions": hot, "cold_versions": archived,
            "cold_root": cold}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["plan", "archive", "stats"])
    ap.add_argument("--root", required=True, help="项目根目录")
    ap.add_argument("--cold-root", default="")
    ap.add_argument("--keep-recent", type=int, default=DEFAULT_KEEP)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    if args.action == "plan":
        out = plan(args.root, args.keep_recent)
    elif args.action == "archive":
        out = archive(args.root, plan(args.root, args.keep_recent),
                      args.cold_root, args.apply)
    else:
        out = stats(args.root, args.cold_root)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
