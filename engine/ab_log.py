# -*- coding: utf-8 -*-
"""ab_log.py — prompt/模型/检索策略 A/B 日志（零第三方依赖）

只记录可复现的运行指纹与指标，不自动判定"哪个更好"。
判定由人结合回归、样本阅读与成本共同做出。
"""
import argparse
import csv
import json
import os
import sys
from datetime import datetime

HEADER = ["run_id", "chapter_no", "config_hash", "baseline_hash", "variant_hash",
          "model", "metrics", "decision", "note", "timestamp"]


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _ensure(path):
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerow(HEADER)


def record(out_dir, chapter_no=0, config_hash="", baseline_hash="",
           variant_hash="", model="", metrics=None, decision="", note=""):
    _ensure(os.path.join(out_dir or ".", "ab_log.csv"))
    fp = os.path.join(out_dir or ".", "ab_log.csv")
    row = {
        "run_id": datetime.now().strftime("%Y%m%d%H%M%S") + "_" + str(chapter_no),
        "chapter_no": int(chapter_no or 0),
        "config_hash": config_hash or "",
        "baseline_hash": baseline_hash or "",
        "variant_hash": variant_hash or "",
        "model": model or "",
        "metrics": json.dumps(metrics or {}, ensure_ascii=False, sort_keys=True),
        "decision": decision or "",
        "note": note or "",
        "timestamp": _now(),
    }
    with open(fp, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HEADER)
        w.writerow(row)
    return row


def rows(out_dir, chapter_no=None):
    fp = os.path.join(out_dir or ".", "ab_log.csv")
    if not os.path.exists(fp):
        return []
    with open(fp, encoding="utf-8-sig", newline="") as f:
        rs = list(csv.DictReader(f))
    if chapter_no is None:
        return rs
    return [r for r in rs
            if int(r.get("chapter_no", 0) or 0) == int(chapter_no)]


def summary(out_dir, chapter_no=None):
    rs = rows(out_dir, chapter_no)
    out = {"total": len(rs), "decisions": {}, "config_hashes": []}
    for r in rs:
        d = r.get("decision", "") or "(empty)"
        out["decisions"][d] = out["decisions"].get(d, 0) + 1
        h = r.get("config_hash", "")
        if h and h not in out["config_hashes"]:
            out["config_hashes"].append(h)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["summary"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--chapter-no", type=int, default=None)
    args = ap.parse_args()
    print(json.dumps(summary(args.out, args.chapter_no), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
