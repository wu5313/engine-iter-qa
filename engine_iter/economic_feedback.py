# -*- coding: utf-8 -*-
"""economic_feedback.py — M12 经济反馈只读加载与关联观察（C109-ITER，零依赖）。

第一性边界（来自 c109_economic_feedback_criteria.json，运行前冻结）：
  1. 只读正式文件名 <ledger_dir>/economic_feedback.jsonl；绝不读
     <ledger_dir>/_init/economic_feedback.jsonl.init（初始化骨架默认隔离）；
  2. 缺文件/空文件/坏行/缺必填字段一律显式标注，不臆造平台结果或收益；
  3. 只做「质量—过审—留存—收益」共现统计，no_causal_inference=true——
     共现不等于因果，不得据此断言质量提高导致留存/收益提高；
  4. 全部产出为 warning/info 软信号，critical/blocking 恒 False，
     不进 release_gate、不改 findings、不改报告文本、不改退出码；
  5. 只读：不写任何文件、不自动导入骨架、不联网、不调用模型。
"""
from __future__ import unicode_literals

import io
import json
import os

import token_length_guide

CHANGE = "C109-ITER"
DEFAULT_CRITERIA = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "c109_economic_feedback_criteria.json")


class EconomicFeedbackError(ValueError):
    """判据/输入非法。"""


def load_criteria(path=DEFAULT_CRITERIA):
    """读判据；判据哈希漂移即 fail-closed。"""
    with io.open(path, encoding="utf-8") as f:
        criteria = json.load(f)
    expected = criteria.get("criteria_hash")
    if not expected:
        raise EconomicFeedbackError("判据缺 criteria_hash")
    if token_length_guide.compute_criteria_hash(criteria) != expected:
        raise EconomicFeedbackError("判据哈希漂移，禁止运行")
    return criteria


def formal_path(ledger_dir, criteria=None):
    c = criteria or load_criteria()
    return os.path.join(ledger_dir or "", c["formal_name"])


def _read_rows(fp, criteria):
    """读正式文件；兼容逐行 JSONL 与单对象 {"rows":[...]}。"""
    rows, errors = [], []
    with io.open(fp, encoding="utf-8-sig") as f:
        text = f.read()
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return rows, errors
    if len(lines) == 1 and lines[0].startswith("{"):
        try:
            obj = json.loads(lines[0])
        except ValueError as ex:
            errors.append("第 1 行 JSON 解析失败：%s" % ex)
            return rows, errors
        if isinstance(obj, dict) and isinstance(obj.get("rows"), list):
            obj = obj["rows"]
        else:
            obj = [obj]
    else:
        obj = []
        for idx, line in enumerate(lines, 1):
            try:
                item = json.loads(line)
            except ValueError as ex:
                errors.append("第 %d 行 JSON 解析失败：%s" % (idx, ex))
                continue
            obj.append((idx, item))
        # 逐行模式下 obj 元素为 (idx,item)，统一成带行号的二元结构
        return _normalize(obj, criteria, errors, numbered=True)
    return _normalize(list(enumerate(obj, 1)), criteria, errors, numbered=True)


def _normalize(numbered_rows, criteria, errors, numbered=True):
    required = tuple(criteria["required_fields"])
    out = []
    for idx, item in numbered_rows:
        if not isinstance(item, dict):
            errors.append("第 %d 行不是 JSON 对象" % idx)
            continue
        missing = [k for k in required if item.get(k) in (None, "")]
        if missing:
            errors.append("第 %d 行缺必填字段：%s" % (idx, "、".join(missing)))
            continue
        out.append({"line": idx, "chapter": str(item.get("chapter")),
                    "platform_status": str(item.get("platform_status")),
                    "retention": item.get("retention"),
                    "revenue": item.get("revenue"),
                    "quality_band": str(item.get("quality_band") or ""),
                    "note": str(item.get("note") or "")})
    return out, errors


def load(ledger_dir, criteria=None):
    """只读正式 economic_feedback.jsonl；返回显式状态，不臆造数据。"""
    c = criteria or load_criteria()
    fp = formal_path(ledger_dir, c)
    base = {
        "change": CHANGE,
        "criteria_hash": c.get("criteria_hash"),
        "status": "not_available",
        "available": False,
        "source": fp,
        "skeleton_name": c["skeleton_name"],
        "skeleton_isolated": True,
        "rows": [],
        "count": 0,
        "errors": [],
        "no_causal_inference": True,
        "critical": False,
        "blocking": False,
        "in_release_gate": False,
        "reason": "formal economic_feedback.jsonl absent",
    }
    if not os.path.isfile(fp):
        return base
    try:
        rows, errors = _read_rows(fp, c)
    except (OSError, ValueError) as ex:
        base.update({"status": "invalid", "available": True,
                     "errors": ["读取失败：%s" % ex],
                     "reason": "formal economic_feedback.jsonl unreadable"})
        return base
    base.update({"available": True, "rows": rows, "count": len(rows),
                 "errors": errors})
    if errors:
        base.update({"status": "invalid",
                     "reason": "formal economic_feedback.jsonl has bad rows"})
    elif not rows:
        base.update({"status": "empty",
                     "reason": "formal economic_feedback.jsonl has no valid rows"})
    else:
        base.update({"status": "ok",
                     "reason": "formal economic_feedback.jsonl loaded"})
    return base


def associate(loaded, criteria=None):
    """共现观察：只统计同章各维度共现次数，明确不推断因果。

    输入是 load() 的结果；输出仅计数与 per_chapter 摘要，软信号。
    """
    c = criteria or load_criteria()
    result = {
        "change": CHANGE,
        "criteria_hash": c.get("criteria_hash"),
        "status": (loaded or {}).get("status", "not_available"),
        "source": (loaded or {}).get("source", ""),
        "method": "cooccurrence_only",
        "no_causal_inference": True,
        "per_chapter": [],
        "cooccurrence_counts": {},
        "warnings": [],
        "severity": "info",
        "critical": False,
        "blocking": False,
        "in_release_gate": False,
        "changes_findings": False,
        "changes_exit_code": False,
    }
    if not isinstance(loaded, dict) or loaded.get("status") != "ok":
        result["reason"] = "no valid formal data; association skipped"
        return result
    for err in loaded.get("errors", []):
        result["warnings"].append("正式数据坏行：" + err)
    cooc = result["cooccurrence_counts"]
    for row in loaded.get("rows", []):
        band = row.get("quality_band") or "unlabeled"
        status = row.get("platform_status") or "unknown"
        retained = row.get("retention")
        revenue = row.get("revenue")
        summary = {
            "chapter": row.get("chapter"),
            "quality_band": band,
            "platform_status": status,
            "retention": retained,
            "revenue_present": revenue is not None,
        }
        result["per_chapter"].append(summary)
        key = "%s|%s" % (band, status)
        cooc[key] = cooc.get(key, 0) + 1
        if retained is not None:
            key_r = "%s|retained_present" % band
            cooc[key_r] = cooc.get(key_r, 0) + 1
        if revenue is not None:
            key_v = "%s|revenue_present" % band
            cooc[key_v] = cooc.get(key_v, 0) + 1
    if result["warnings"]:
        result["severity"] = "warning"
    result["reason"] = "cooccurrence observed; causal inference forbidden"
    return result


def describe(criteria=None):
    """人类可读边界描述，供 dashboard/文档引用。"""
    c = criteria or load_criteria()
    s = c["soft_signal"]
    return ("经济反馈只读关联：formal=%s | 骨架隔离=%s | 只关联不推断因果 | "
            "severity=%s | critical=%s | blocking=%s | 进门禁=%s"
            % (c["formal_name"], c["scope"]["skeleton_isolated"],
               s["severity"], str(s["critical"]).lower(),
               str(s["blocking"]).lower(), str(s["in_release_gate"]).lower()))
