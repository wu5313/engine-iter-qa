# -*- coding: utf-8 -*-
"""brief_freeze.py — 章 brief 哈希冻结与更正记录（B2 / C067-ITER，零依赖）

长河 v4.0 要求"章 brief 写完即冻结，带 hash；更正只追加记录，不覆盖"。
本模块只管登记与校验，不改章卡原文、不写规范事实。

存储：<ledger_dir>/brief_registry.jsonl（每行一条 JSON，append-only）
  - kind=freeze   首次冻结
  - kind=correction 更正：必须带 reason 与 old_hash，旧记录保留
"""
from __future__ import unicode_literals

import argparse
import hashlib
import io
import json
import os
import sys
import tempfile
from datetime import datetime

NAME = "brief_registry.jsonl"


def _now():
    return datetime.now().isoformat(timespec="seconds")


def hash_text(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def path_of(ledger_dir):
    return os.path.join(ledger_dir or "", NAME)


def load(ledger_dir):
    fp = path_of(ledger_dir)
    rows = []
    if not os.path.isfile(fp):
        return rows
    with io.open(fp, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def current(ledger_dir, chapter_no):
    """返回该章最后一条有效记录（freeze 或 correction）；无则 None。"""
    hit = None
    for r in load(ledger_dir):
        if int(r.get("chapter") or 0) == int(chapter_no or 0):
            hit = r
    return hit


def _append(ledger_dir, row):
    fp = path_of(ledger_dir)
    if ledger_dir:
        os.makedirs(ledger_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".brief_", suffix=".tmp",
                               dir=ledger_dir or ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        with open(fp, "ab") as out:
            with open(tmp, "rb") as inp:
                out.write(inp.read())
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return fp


def freeze(text, chapter_no, ledger_dir, source="", reason="initial", force=False):
    """登记冻结。已冻结且 hash 不同须显式 force/correct，不静默覆盖。"""
    if not ledger_dir:
        raise ValueError("必须指定台账目录，拒绝把冻结记录写到当前工作目录")
    h = hash_text(text)
    old = current(ledger_dir, chapter_no)
    if old and old.get("hash") == h:
        return {"status": "unchanged", "hash": h, "record": old}
    if old and not force:
        raise ValueError("第%d章已有冻结记录 hash=%s；更正请用 correct 并给 reason"
                         % (int(chapter_no or 0), old.get("hash", "")))
    row = {"kind": "freeze" if not old else "correction",
           "chapter": int(chapter_no or 0), "hash": h,
           "source": source or "", "reason": reason,
           "old_hash": old.get("hash") if old else None, "at": _now()}
    _append(ledger_dir, row)
    return {"status": "registered", "hash": h, "record": row}


def correct(text, chapter_no, ledger_dir, reason, source=""):
    if not reason or not str(reason).strip():
        raise ValueError("更正必须给出 reason，拒绝无理由覆盖")
    return freeze(text, chapter_no, ledger_dir, source=source,
                  reason="correction:" + str(reason).strip(), force=True)


def check(text, chapter_no, ledger_dir):
    """供主链调用：无登记/未配置返回 no_registry；hash 不同返回 mismatch。"""
    fp = path_of(ledger_dir)
    h = hash_text(text)
    if not ledger_dir or not os.path.isfile(fp):
        return {"status": "no_registry", "hash": h, "expected": None}
    rec = current(ledger_dir, chapter_no)
    if not rec:
        return {"status": "unregistered", "hash": h, "expected": None}
    if rec.get("hash") != h:
        return {"status": "mismatch", "hash": h, "expected": rec.get("hash")}
    return {"status": "frozen", "hash": h, "expected": h,
            "kind": rec.get("kind"), "reason": rec.get("reason")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["freeze", "correct", "check"])
    ap.add_argument("--card", help="章卡或 brief 文件路径")
    ap.add_argument("--chapter-no", type=int, default=1)
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--reason", default="")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if not args.card or not os.path.isfile(args.card):
        ap.error("需要 --card 指向存在的章卡文件")
    with io.open(args.card, encoding="utf-8-sig") as f:
        text = f.read()
    try:
        if args.action == "freeze":
            res = freeze(text, args.chapter_no, args.ledger_dir,
                         source=os.path.basename(args.card),
                         reason=args.reason or "initial", force=args.force)
        elif args.action == "correct":
            res = correct(text, args.chapter_no, args.ledger_dir,
                          args.reason, os.path.basename(args.card))
        else:
            res = check(text, args.chapter_no, args.ledger_dir)
    except ValueError as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
