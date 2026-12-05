# -*- coding: utf-8 -*-
"""platform_profile.py — 平台档案与可改编性字段（B5 / C067-ITER，零依赖）

长河 v4.0 的 M11 要求"平台 AI 含量硬门 + 可改编性从规划阶段设计"。
本模块只做**结构与观察**，不做硬门：当前用户语料 AI 侧 23 章未达 D2 门槛 30
（C066-ITER 预检 FAIL），阈值未校准时上线硬门属于假精确。

产物：04_台账/platform_profile.json（显式 init 才写）、
      04_台账/adaptability.jsonl（单元蓝图字段，append-only）
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import sys
from datetime import datetime

NAME = "platform_profile.json"
ADAPT_NAME = "adaptability.jsonl"
PLATFORMS = ("番茄", "起点", "晋江")
REQUIRED_UNIT_FIELDS = ("visual_scene", "hook_form", "character_oneline")


def template(platform="番茄"):
    if platform not in PLATFORMS:
        raise ValueError("未知平台：%s；可选 %s" % (platform, "/".join(PLATFORMS)))
    return {
        "version": "1.0",
        "platform": platform,
        "ai_content_threshold": None,
        "threshold_status": "uncalibrated",
        "hard_gate_enabled": False,
        "adaptability": {
            "visual_scene_per_units": 3,
            "hook_forms": ["未完成动作", "未说出口的话", "即时冲突"],
            "character_oneline_required": True,
        },
        "note": "阈值须由通过 D1—D5 预检的 slop_profile 校准后另行授权启用；"
                "未校准时硬门保持关闭，避免假精确",
    }


def load(ledger_dir):
    fp = os.path.join(ledger_dir or "", NAME)
    if not os.path.isfile(fp):
        return None
    try:
        with io.open(fp, encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def init(ledger_dir, platform="番茄", force=False):
    if not ledger_dir:
        raise ValueError("必须指定台账目录")
    fp = os.path.join(ledger_dir, NAME)
    if os.path.exists(fp) and not force:
        raise ValueError("平台档案已存在：%s；覆盖须显式 --force" % fp)
    os.makedirs(ledger_dir, exist_ok=True)
    data = template(platform)
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return fp


def validate_unit(payload):
    """单元蓝图三字段必填；缺字段返回原因列表，不猜测内容。"""
    p = payload if isinstance(payload, dict) else {}
    missing = []
    for key in REQUIRED_UNIT_FIELDS:
        val = p.get(key)
        if val is None or val == "" or val is False:
            missing.append(key)
    return missing


def record_unit(ledger_dir, payload):
    missing = validate_unit(payload)
    if missing:
        raise ValueError("单元蓝图缺必填字段：%s" % "、".join(missing))
    if not ledger_dir:
        raise ValueError("必须指定台账目录")
    os.makedirs(ledger_dir, exist_ok=True)
    row = dict(payload)
    row["at"] = datetime.now().isoformat(timespec="seconds")
    fp = os.path.join(ledger_dir, ADAPT_NAME)
    with io.open(fp, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return fp


def describe(profile):
    if not profile:
        return "未配置平台档案（不启用平台硬门）"
    return ("平台=%s；AI阈值=%s；状态=%s；硬门=%s；可改编性字段=%s" % (
        profile.get("platform"), profile.get("ai_content_threshold"),
        profile.get("threshold_status"), profile.get("hard_gate_enabled"),
        "/".join(REQUIRED_UNIT_FIELDS)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["init", "describe", "check-unit", "record-unit"])
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--platform", default="番茄")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--json", default="", help="单元蓝图 JSON 或包含 JSON 的文件路径")
    args = ap.parse_args()
    try:
        if args.action == "init":
            print("平台档案：%s" % init(args.ledger_dir, args.platform, args.force))
        elif args.action == "describe":
            print(describe(load(args.ledger_dir)))
        else:
            if not args.json:
                ap.error("check-unit/record-unit 需要 --json")
            if os.path.isfile(args.json):
                with io.open(args.json, encoding="utf-8-sig") as f:
                    payload = json.load(f)
            else:
                payload = json.loads(args.json)
            if args.action == "check-unit":
                miss = validate_unit(payload)
                print("单元蓝图：%s" % ("缺字段 " + "、".join(miss) if miss
                                    else "三字段齐全"))
                sys.exit(1 if miss else 0)
            print("已登记：%s" % record_unit(args.ledger_dir, payload))
    except (OSError, ValueError) as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
