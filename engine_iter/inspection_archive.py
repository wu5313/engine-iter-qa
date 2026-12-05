# -*- coding: utf-8 -*-
"""inspection_archive.py — 巡检清单定时生成与归档（P3-1，零第三方依赖）

P2 的 inspection.py 只生成当日清单，没人定时跑就不会产生历史。
本模块只负责「调用 inspection.build + 按日期归档」，不自动修复、不删旧文件。
"""
import argparse
import json
import os
import shutil
import sys
from datetime import datetime

import inspection

ARCHIVE_SUBDIR = "巡检归档"


def _now():
    return datetime.now()


def archive_root(out_dir, archive_dir=""):
    return os.path.abspath(archive_dir or os.path.join(out_dir or ".", ARCHIVE_SUBDIR))


def build_and_archive(out_dir, ledger_dir="", chapter_no=None, period="daily",
                      project_root="", archive_dir="", apply=True):
    """生成一份巡检清单并归档到 <archive_root>/<date>/。"""
    res = inspection.build(out_dir, ledger_dir, chapter_no, period, project_root)
    day = _now().strftime("%Y-%m-%d")
    root = archive_root(out_dir, archive_dir)
    dest_dir = os.path.join(root, day)
    dest = os.path.join(dest_dir, os.path.basename(res["file"]))
    if apply:
        os.makedirs(dest_dir, exist_ok=True)
        shutil.copy2(res["file"], dest)
    return {"source": res["file"], "archive": dest if apply else "",
            "period": period, "date": day, "applied": bool(apply), **res}


def auto(out_dir, ledger_dir="", chapter_no=None, project_root="",
         archive_dir="", weekday=None, apply=True):
    """每日巡检；周一同时生成周报。weekday 仅用于测试注入。"""
    wd = _now().weekday() if weekday is None else int(weekday)
    periods = ["daily"] + (["weekly"] if wd == 0 else [])
    return [build_and_archive(out_dir, ledger_dir, chapter_no, p,
                              project_root, archive_dir, apply)
            for p in periods]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["run", "auto"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--ledger-dir", default="")
    ap.add_argument("--chapter-no", type=int, default=None)
    ap.add_argument("--project-root", default="")
    ap.add_argument("--archive-root", default="")
    ap.add_argument("--period", choices=["daily", "weekly"], default="daily")
    args = ap.parse_args()
    if args.action == "auto":
        out = auto(args.out, args.ledger_dir, args.chapter_no,
                   args.project_root, args.archive_root)
    else:
        out = build_and_archive(args.out, args.ledger_dir, args.chapter_no,
                                args.period, args.project_root, args.archive_root)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
