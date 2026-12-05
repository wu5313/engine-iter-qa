# -*- coding: utf-8 -*-
"""review_queue.py — 审校工单轻量流转（零第三方依赖）

解决的问题：机器 check 产生 finding 后没有状态，人工确认/驳回/同步无痕，
下一轮还会重复报同一问题。本模块把 finding 转成可追踪工单，仅此而已。

优先级：critical=P0 阻塞，warning=P2 软疑点，info=P3 日志。
不自动修改正文/台账；状态流转全部显式。
"""
import argparse
import contextlib
import csv
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime

try:
    import fcntl  # POSIX
except ImportError:  # Windows
    fcntl = None
try:
    import msvcrt  # Windows
except ImportError:  # POSIX
    msvcrt = None

HEADER = ["issue_id", "chapter_no", "risk_id", "severity", "priority",
          "title", "finding", "status", "owner", "decision",
          "created_at", "updated_at"]
FP_HEADER = ["sample_id", "issue_id", "chapter_no", "risk_id", "severity",
             "title", "finding", "decision", "owner", "created_at"]
OPEN = "open"
ALLOWED_STATUS = {OPEN, "confirmed", "rejected", "synced", "closed"}
PRIORITY = {"critical": "P0", "warning": "P2", "info": "P3"}


def _now():
    return datetime.now().isoformat(timespec="seconds")


@contextlib.contextmanager
def _file_lock(path, timeout=30.0):
    """跨进程互斥锁（零第三方依赖）：POSIX 用 flock，Windows 用 msvcrt 字节锁。

    add()/transition() 是 read-modify-write，多个进程并发写同一 queue 时
    会互相覆盖导致工单丢失（实测 12 并发只留 1 条）。锁交给 OS 在进程
    退出时自动释放，不留陈旧锁文件；锁文件本身是旁路文件，不进验收数据。
    Windows 用非阻塞锁 + 短重试，避免依赖 msvcrt.LK_LOCK 的固定等待粒度。
    """
    fp = path + ".lock"
    # msvcrt 只能锁「已存在的字节」；用文件大小判定初始化，避免读取被他人锁住的字节。
    try:
        need_init = os.path.getsize(fp) < 1
    except OSError:
        need_init = True
    if need_init:
        with open(fp, "a") as init:
            init.write("0")
    deadline = time.monotonic() + timeout
    with open(fp, "a+") as fh:
        locked = False
        if fcntl is not None:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            locked = True
        else:
            fh.seek(0)
            while True:
                try:
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    locked = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.01)
        try:
            yield
        finally:
            if locked:
                if fcntl is not None:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                else:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)


def _ensure(path):
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerow(HEADER)


def _read(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _write(path, rows):
    _ensure(path)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HEADER)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in HEADER})


def _fp_path(queue_path):
    return os.path.join(os.path.dirname(os.path.abspath(queue_path)),
                        "false_positive_samples.csv")


def _append_false_positive(queue_path, row, decision):
    fp = _fp_path(queue_path)
    sample_id = hashlib.sha256(
        ("%s|%s" % (row.get("issue_id", ""), decision or "")).encode("utf-8")
    ).hexdigest()[:12]
    exists = False
    if os.path.exists(fp):
        with open(fp, encoding="utf-8-sig", newline="") as f:
            exists = any(r.get("sample_id") == sample_id
                         for r in csv.DictReader(f))
    if exists:
        return False
    parent = os.path.dirname(fp)
    if parent:
        os.makedirs(parent, exist_ok=True)
    need_header = not os.path.exists(fp)
    sample = {
        "sample_id": sample_id,
        "issue_id": row.get("issue_id", ""),
        "chapter_no": row.get("chapter_no", ""),
        "risk_id": row.get("risk_id", ""),
        "severity": row.get("severity", ""),
        "title": row.get("title", ""),
        "finding": row.get("finding", ""),
        "decision": decision or "",
        "owner": row.get("owner", ""),
        "created_at": _now(),
    }
    with open(fp, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FP_HEADER)
        if need_header:
            w.writeheader()
        w.writerow(sample)
    return True


def issue_id(chapter_no, title, finding=""):
    raw = json.dumps([int(chapter_no or 0), str(title or ""), str(finding or "")],
                     ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def add(path, finding, chapter_no=0, risk_id="", owner=""):
    """把一条 finding 加入工单；同 chapter+title+finding 幂等。"""
    if not isinstance(finding, dict):
        raise ValueError("finding 必须是 dict")
    sev = str(finding.get("severity", "info"))
    if sev not in PRIORITY:
        sev = "info"
    title = str(finding.get("title", ""))
    detail = str(finding.get("detail", ""))
    iid = issue_id(chapter_no, title, detail)
    with _file_lock(path):
        rows = _read(path)
        for r in rows:
            if r.get("issue_id") == iid:
                return r, False
        row = {
            "issue_id": iid,
            "chapter_no": int(chapter_no or 0),
            "risk_id": risk_id or finding.get("risk_id", "M4"),
            "severity": sev,
            "priority": PRIORITY[sev],
            "title": title,
            "finding": detail,
            "status": OPEN,
            "owner": owner or "",
            "decision": "",
            "created_at": _now(),
            "updated_at": _now(),
        }
        rows.append(row)
        _write(path, rows)
    return row, True


def transition(path, issue_id_value, status, decision="", owner=""):
    if status not in ALLOWED_STATUS:
        raise ValueError("不支持的工单状态：%s" % status)
    if status == "rejected" and not str(decision or "").strip():
        raise ValueError("驳回必须填写理由，避免把误报样本静默丢弃")
    with _file_lock(path):
        rows = _read(path)
        for r in rows:
            if r.get("issue_id") == str(issue_id_value):
                before_status = r.get("status", "")
                r["status"] = status
                r["updated_at"] = _now()
                if decision:
                    r["decision"] = decision
                if owner:
                    r["owner"] = owner
                _write(path, rows)
                if status == "rejected" and before_status != "rejected":
                    _append_false_positive(path, r, decision)
                return r
    raise KeyError("工单不存在：%s" % issue_id_value)


def summary(path, chapter_no=None):
    rows = _read(path)
    if chapter_no is not None:
        rows = [r for r in rows
                if int(r.get("chapter_no", 0) or 0) == int(chapter_no)]
    out = {"total": len(rows), "open": 0, "confirmed": 0, "rejected": 0,
           "synced": 0, "closed": 0, "P0": 0, "P2": 0, "P3": 0}
    for r in rows:
        if r.get("status") in out:
            out[r["status"]] += 1
        if r.get("priority") in out:
            out[r["priority"]] += 1
    return out


def issues(path):
    """公开读取工单行，供白名单落地工具在写入时重验状态。

    不返回副本以外的内容；调用方只能读，状态流转仍走 transition()。
    """
    return _read(path)


def false_positive_samples(path, chapter_no=None):
    fp = _fp_path(path)
    if not os.path.exists(fp):
        return []
    with open(fp, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if chapter_no is None:
        return rows
    return [r for r in rows
            if int(r.get("chapter_no", 0) or 0) == int(chapter_no)]


def false_positive_summary(path, chapter_no=None):
    rows = false_positive_samples(path, chapter_no)
    out = {"total": len(rows), "by_severity": {}, "by_risk": {}}
    for r in rows:
        sev = r.get("severity", "unknown")
        risk = r.get("risk_id", "unknown")
        out["by_severity"][sev] = out["by_severity"].get(sev, 0) + 1
        out["by_risk"][risk] = out["by_risk"].get(risk, 0) + 1
    return out


def extract_phrases(text):
    """从 finding 文案中抽取候选短语；落地工具也用它复核冲突工单。"""
    found = re.findall(r"[「“]([^」”]{2,12})[」”]", text or "")
    found += re.findall(r"(?:表达|短语|套语)[:：]\s*([^；;，,]{2,12})", text or "")
    return [p.strip() for p in found if p.strip()]


def whitelist_candidates(path, chapter_no=None):
    """逐样本抽取短语候选（不去重），保留每个来源的 issue_id。

    落地工具必须看到同一短语的全部来源：白名单是全局放行，若只看到第一条
    误报样本，另一条仍被确认为真问题的来源就会被静默忽略。
    """
    out = []
    for r in false_positive_samples(path, chapter_no):
        text = " ".join([r.get("title", ""), r.get("finding", "")])
        for p in extract_phrases(text):
            out.append({"phrase": p, "issue_id": r.get("issue_id", ""),
                        "chapter_no": r.get("chapter_no", "")})
    return out


def suggest_whitelist(path, chapter_no=None):
    """按短语去重的候选清单（人工查看用），不自动写 config。"""
    out = []
    seen = set()
    for c in whitelist_candidates(path, chapter_no):
        if c["phrase"] in seen:
            continue
        seen.add(c["phrase"])
        out.append(c)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["summary", "transition", "fp-summary", "whitelist"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--issue-id")
    ap.add_argument("--status", default="confirmed")
    ap.add_argument("--decision", default="")
    ap.add_argument("--chapter-no", type=int, default=None)
    args = ap.parse_args()
    fp = os.path.join(args.out, "review_queue.csv")
    if args.action == "summary":
        print(json.dumps(summary(fp, args.chapter_no), ensure_ascii=False, indent=2))
    elif args.action == "fp-summary":
        print(json.dumps(false_positive_summary(fp, args.chapter_no),
                         ensure_ascii=False, indent=2))
    elif args.action == "whitelist":
        print(json.dumps(suggest_whitelist(fp, args.chapter_no),
                         ensure_ascii=False, indent=2))
    else:
        row = transition(fp, args.issue_id, args.status, args.decision)
        print(json.dumps(row, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
