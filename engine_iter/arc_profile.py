# -*- coding: utf-8 -*-
"""arc_profile.py — 人物弧线档案只读加载器（C107-ITER / M6，零第三方依赖）。

边界：
  1. 只读正式文件名 <ledger_dir>/arc.jsonl；不读 04_台账/_init/arc.jsonl.init；
  2. 无正式档案返回 not_available，不伪造数据、不自动导入；
  3. 弧线错位/字段不全只产 warning 软信号，critical/blocking 永远为 False
     （C3 阻断不启用）；本模块不写文件、不改 findings、不改退出码。
"""
from __future__ import unicode_literals

import json
import os

CHANGE = "C107-ITER"
FORMAL_NAME = "arc.jsonl"
SKELETON_NAME = "arc.jsonl.init"
REQUIRED_FIELDS = ("角色", "阶段", "价值观", "动机", "关系状态")
STAGE_ORDER = ("起步", "成长", "转折", "成熟", "终局")
SOFT_SEVERITY = "warning"


def formal_path(ledger_dir):
    return os.path.join(ledger_dir or "", FORMAL_NAME)


def _read_rows(fp):
    rows, errors = [], []
    with open(fp, encoding="utf-8-sig") as f:
        text = f.read()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return rows, errors
    # JSONL 是正式口径；整文件为单对象且含 rows 时只作兼容读取（仍须正式文件名）。
    if len(lines) == 1 and lines[0].startswith("{"):
        try:
            obj = json.loads(lines[0])
        except ValueError as ex:
            errors.append("第 1 行 JSON 解析失败：%s" % ex)
            return rows, errors
        if isinstance(obj, dict) and isinstance(obj.get("rows"), list):
            return [r for r in obj["rows"] if isinstance(r, dict)], errors
        rows.append(obj)
        return rows, errors
    for idx, line in enumerate(lines, 1):
        try:
            obj = json.loads(line)
        except ValueError as ex:
            errors.append("第 %d 行 JSON 解析失败：%s" % (idx, ex))
            continue
        if isinstance(obj, dict):
            rows.append(obj)
        else:
            errors.append("第 %d 行不是 JSON 对象" % idx)
    return rows, errors


def load(ledger_dir):
    """只读正式 arc.jsonl；缺文件/空文件/坏行均显式标注，不读 _init。"""
    fp = formal_path(ledger_dir)
    base = {
        "change": CHANGE,
        "status": "not_available",
        "available": False,
        "source": fp,
        "skeleton_name": SKELETON_NAME,
        "rows": [],
        "count": 0,
        "errors": [],
        "reason": "formal arc.jsonl absent",
    }
    if not os.path.isfile(fp):
        return base
    try:
        rows, errors = _read_rows(fp)
    except (OSError, ValueError) as ex:
        base.update({"status": "invalid", "available": True,
                     "errors": ["读取失败：%s" % ex],
                     "reason": "formal arc.jsonl unreadable"})
        return base
    base.update({"available": True, "rows": rows, "count": len(rows),
                 "errors": errors})
    if errors:
        base.update({"status": "invalid", "reason": "formal arc.jsonl has bad rows"})
    elif not rows:
        base.update({"status": "empty", "reason": "formal arc.jsonl has no rows"})
    else:
        base.update({"status": "ok", "reason": "formal arc.jsonl loaded"})
    return base


def check_alignment(ledger_dir, rows=None):
    """弧线错位软信号；critical/blocking 恒 False。"""
    loaded = load(ledger_dir)
    source_rows = loaded["rows"] if rows is None else [
        r for r in (rows or []) if isinstance(r, dict)]
    result = {
        "change": CHANGE,
        "status": loaded["status"],
        "source": loaded["source"],
        "severity": "info",
        "critical": False,
        "blocking": False,
        "warnings": [],
        "errors": list(loaded["errors"]),
        "warnings_count": 0,
        "boundary": "C3 阻断不启用：错位仅 warning 软信号",
    }
    if loaded["status"] == "not_available":
        result["reason"] = "formal arc.jsonl absent"
        return result
    for err in loaded["errors"]:
        result["warnings"].append("档案坏行：" + err)
    last_stage = {}
    seen = set()
    for idx, row in enumerate(source_rows, 1):
        label = str(row.get("角色") or "未命名角色")
        missing = [k for k in REQUIRED_FIELDS if not row.get(k)]
        if missing:
            result["warnings"].append(
                "第 %d 行 %s 缺字段：%s" % (idx, label, "、".join(missing)))
        if row.get("mismatch") or row.get("错位") or row.get("arc_misaligned"):
            result["warnings"].append("第 %d 行 %s 标记弧线错位" % (idx, label))
        stage = str(row.get("阶段") or "")
        if stage:
            key = (label, stage)
            if key in seen:
                result["warnings"].append(
                    "第 %d 行 %s 阶段重复：%s" % (idx, label, stage))
            seen.add(key)
            if stage in STAGE_ORDER and label in last_stage:
                prev = last_stage[label]
                if STAGE_ORDER.index(stage) < STAGE_ORDER.index(prev):
                    result["warnings"].append(
                        "第 %d 行 %s 阶段倒退：%s → %s" % (idx, label, prev, stage))
            last_stage[label] = stage
    result["warnings_count"] = len(result["warnings"])
    if result["warnings"]:
        result["status"] = "warning"
        result["severity"] = SOFT_SEVERITY
        result["reason"] = "arc alignment has soft warnings only"
    else:
        result["reason"] = "arc alignment ok"
    return result


def finding(result):
    """把软信号转成 finding；无可信号时返回 None，绝不返回 critical。"""
    if not isinstance(result, dict) or not result.get("warnings"):
        return None
    return {
        "expert": "ARC",
        "severity": SOFT_SEVERITY,
        "title": "[ARC] 弧线错位软信号（%d）" % result["warnings_count"],
        "detail": "；".join(result["warnings"][:5]),
        "evidence": "arc_profile.check_alignment/%s" % result.get("source", ""),
        "critical": False,
        "blocking": False,
    }
