# -*- coding: utf-8 -*-
"""trace_context.py — 全链路 trace id（C107-ITER / M13，零第三方依赖）。

trace id 由 chapter_no + timestamp + extra 短哈希确定性生成；同输入必得同 id。
start_trace() 在主链开始处写入 ContextVar，current_trace() 供后续工件读取。
trace_id 只作为 JSON 工件附加字段，不进入 findings/报告文本/退出码判断。
"""
from __future__ import unicode_literals

import contextlib
import contextvars
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime

CHANGE = "C107-ITER"
FORMAL_NAME = "trace_report_C{chapter:03d}.json"
_TRACE = contextvars.ContextVar("c107_trace_id", default="")
_ID_RE = re.compile(r"^c107-C\d{3}-[0-9a-f]{12}$")


def _as_timestamp(value):
    """规范化时间戳字符串；传入空值时取本地当前秒级 ISO。"""
    if value is None or value == "":
        return datetime.now().isoformat(timespec="seconds")
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    return str(value)


def make_trace_id(chapter_no, timestamp=None, extra=""):
    """确定性生成：chapter_no + timestamp + extra 的 sha256 前 12 位。"""
    chapter = int(chapter_no or 0)
    stamp = _as_timestamp(timestamp)
    payload = json.dumps(
        [CHANGE, chapter, stamp, str(extra or "")],
        ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
    return "c107-C%03d-%s" % (chapter, digest)


def is_valid(trace_id):
    return bool(_ID_RE.match(str(trace_id or "")))


def start_trace(chapter_no, timestamp=None, extra="", trace_id=""):
    """主链开始时启动/传播 trace；显式 trace_id 优先。"""
    tid = str(trace_id or "") or make_trace_id(chapter_no, timestamp, extra)
    _TRACE.set(tid)
    return tid


def current_trace():
    return _TRACE.get() or ""


@contextlib.contextmanager
def use_trace(trace_id):
    """在子上下文传播既有 trace id，退出后自动恢复。"""
    token = _TRACE.set(str(trace_id or current_trace()))
    try:
        yield _TRACE.get()
    finally:
        _TRACE.reset(token)


def attach(obj, trace_id=None, key="trace_id"):
    """返回带 trace_id 的新 dict；不修改入参。"""
    data = dict(obj) if isinstance(obj, dict) else {}
    data[key] = str(trace_id if trace_id is not None else current_trace())
    return data


def report_artifact(chapter_no, report_path, findings=None, blocks=None,
                    trace_id=None):
    """报告侧 JSON 工件；report.md 文本本体不变。"""
    return {
        "version": "1.0",
        "change": CHANGE,
        "trace_id": str(trace_id if trace_id is not None else current_trace()),
        "chapter": int(chapter_no or 0),
        "report": os.path.basename(str(report_path or "")),
        "report_path": str(report_path or ""),
        "findings": int(findings or 0),
        "blocks": int(blocks or 0),
    }


def _atomic_write_json(fp, obj):
    parent = os.path.dirname(os.path.abspath(fp))
    if parent:
        os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".trace_", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, fp)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return fp


def write_report_artifact(out_dir, chapter_no, report_path, findings=None,
                          blocks=None, trace_id=None):
    """落盘报告 trace 侧车工件，返回 (路径, 工件 dict)。"""
    obj = report_artifact(chapter_no, report_path, findings, blocks, trace_id)
    fp = os.path.join(out_dir or ".", FORMAL_NAME.format(
        chapter=int(chapter_no or 0)))
    _atomic_write_json(fp, obj)
    return fp, obj
