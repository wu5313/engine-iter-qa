# -*- coding: utf-8 -*-
"""run_manifest.py — 章级任务清单与幂等状态（零第三方依赖）

解决的问题：长周期生成/质检中断后无法判断「这一章到底跑没跑完」，
重试又容易重复生成。本模块只记录状态，不执行任务、不写正文。

状态文件：<out>/run_manifest.json
章节 hash 由 Gate.plan().key 或 input_key() 生成；同 key 已完成即判 duplicate，
同 key 运行中判 resume；输入变化则覆盖旧记录并在 note 里留痕。
"""
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime

VERSION = 1
DONE = "done"
RUNNING = "running"
FAILED = "failed"
BLOCKED = "blocked"
DUPLICATE = "duplicate"


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _chapter_key(chapter_no):
    return str(int(chapter_no or 0))


def input_key(chapter_no, outline="", body="", ledger_dir="", extra=""):
    """由输入内容生成稳定短 hash，避免「看起来一样」的误判。"""
    payload = json.dumps([int(chapter_no or 0), outline or "", body or "",
                          ledger_dir or "", extra or ""],
                         ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def load(path):
    if not os.path.exists(path):
        return {"version": VERSION, "chapters": {}}
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("运行清单格式错误：%s" % path)
    data.setdefault("version", VERSION)
    data.setdefault("chapters", {})
    if not isinstance(data["chapters"], dict):
        raise ValueError("运行清单 chapters 必须是对象：%s" % path)
    return data


def save(path, data):
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".manifest_", suffix=".json", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return path


def begin(path, chapter_no, key, plan_hash="", note=""):
    """登记一次运行开始。返回 (action, record, manifest)。"""
    data = load(path)
    ch = _chapter_key(chapter_no)
    old = data["chapters"].get(ch)
    if old and old.get("key") == key and old.get("status") == DONE:
        return DUPLICATE, old, data
    if old and old.get("key") == key and old.get("status") == RUNNING:
        return "resume", old, data
    record = {
        "chapter_no": int(chapter_no or 0),
        "key": key,
        "plan_hash": plan_hash or "",
        "status": RUNNING,
        "created_at": old.get("created_at", _now()) if old else _now(),
        "updated_at": _now(),
        "attempt": int(old.get("attempt", 0)) + 1 if old else 1,
        "outputs": {},
        "findings": {},
        "notes": [],
    }
    if old and old.get("key") != key:
        record["notes"].append("输入变化：旧 key=%s 已由本次覆盖" % old.get("key"))
    if note:
        record["notes"].append(note)
    data["chapters"][ch] = record
    save(path, data)
    return "new", record, data


def finish(path, chapter_no, status=DONE, outputs=None, findings=None, note="",
           draft=False):
    """结束一次运行。findings 允许 dict 或 finding 列表。

    draft=True 表示本章 HOLD：产物不得作为后续章节 canon 注入（B7/C067-ITER）。
    """
    if status not in (DONE, FAILED, BLOCKED):
        raise ValueError("不支持的结束状态：%s" % status)
    data = load(path)
    ch = _chapter_key(chapter_no)
    rec = data["chapters"].get(ch)
    if not rec:
        rec = {"chapter_no": int(chapter_no or 0), "key": "", "status": status,
               "created_at": _now(), "attempt": 1, "outputs": {},
               "findings": {}, "notes": []}
        data["chapters"][ch] = rec
    if isinstance(findings, dict):
        summary = dict(findings)
    elif isinstance(findings, (list, tuple)):
        summary = {"total": len(findings)}
        for f in findings:
            if isinstance(f, dict):
                sev = f.get("severity", "unknown")
                summary[sev] = summary.get(sev, 0) + 1
    else:
        summary = {}
    rec["status"] = status
    # B7/C067-ITER：显式布尔标记，False 也要落盘——区分"未设草稿"与"草稿已清"。
    rec["draft"] = bool(draft)
    rec["updated_at"] = _now()
    if outputs:
        rec.setdefault("outputs", {}).update(outputs)
    if summary:
        rec["findings"] = summary
    if note:
        rec.setdefault("notes", []).append(note)
    save(path, data)
    return rec


def status(path, chapter_no=None):
    data = load(path)
    if chapter_no is None:
        return data["chapters"]
    return data["chapters"].get(_chapter_key(chapter_no))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["show", "finish"])
    ap.add_argument("--out", required=True, help="运行产物目录")
    ap.add_argument("--chapter-no", type=int, default=0)
    ap.add_argument("--status", default=DONE, choices=[DONE, FAILED, BLOCKED])
    ap.add_argument("--note", default="")
    args = ap.parse_args()
    fp = os.path.join(args.out, "run_manifest.json")
    if args.action == "show":
        print(json.dumps(status(fp, args.chapter_no or None),
                         ensure_ascii=False, indent=2))
    else:
        rec = finish(fp, args.chapter_no, args.status, note=args.note)
        print("已更新第 %d 章状态：%s" % (rec["chapter_no"], rec["status"]))


if __name__ == "__main__":
    main()
