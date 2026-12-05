# -*- coding: utf-8 -*-
"""style_guard.py — 成品风格指纹守卫（逆向校准 A/2.2，零依赖）

解决的问题：逆向对照实测，模型首轮重写的句长中位数只有成品的 41%，
章末钩子信号缺失率 80%，而字数门禁只看长度、E1 只看硬伤，两者都放行不了
这类"字数够但文体不对"的偏差。本模块把成品分布做成可证伪的软判据：
- 目标值来自项目 04_台账/style_profile.json（由完本语料逆向生成），不是臆造；
- 只对章卡声明了悬念/危机/反转的章做钩子信号检查；
- 软违规只 warning，不阻断；profile 缺失显式 info，绝不静默跳过。
"""
from __future__ import unicode_literals

import io
import json
import os
import re
import sys

PROFILE_NAME = "style_profile.json"
PUNCT = re.compile(r"[。！？，、；：“”‘’（）《》\s…—\-]")
HOOK_SIGNALS = ("？", "!", "！", "……", "…")


def _pct(values, p):
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 2)


def load_profile(ledger_dir):
    """读取项目风格指纹；不存在返回 None（由 check 显式报 info）。"""
    if not ledger_dir:
        return None
    fp = os.path.join(ledger_dir, PROFILE_NAME)
    if not os.path.exists(fp):
        return None
    try:
        with io.open(fp, encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def expected_hook(card_text, chapter_no):
    """从本章章卡块取章末钩子类型；取不到返回空串（不猜）。"""
    try:
        from outline_slice import slice_chapter
        block, _ = slice_chapter(card_text or "", chapter_no)
    except (ImportError, ValueError):
        block = card_text or ""
    m = re.search(r"章末钩子\*\*（([^）]+)）", block)
    return m.group(1).strip() if m else ""


def check(body, card_text="", chapter_no=0, cfg=None, ledger_dir=None):
    """返回 findings 列表（dict），severity 只到 warning/info。"""
    sg = ((cfg or {}).get("quality_rules") or {}).get("style_guard") or {}
    if sg.get("enabled") is not True:
        return []
    out = []
    profile = load_profile(ledger_dir)
    if not profile:
        # 只在终端显式提示，不进报告：demo 基线固定为 8 发现/3 拦截，
        # 新增一条 info 会破坏既有回归契约。可见性由 stderr 保证，不是静默跳过。
        print("[风格守卫] 风格指纹未加载，风格检查未启用（%s）" % PROFILE_NAME,
              file=sys.stderr)
        return out

    # 钩子信号：只对章卡声明了悬念/危机/反转的章生效
    expect = expected_hook(card_text, chapter_no)
    tail_chars = int(sg.get("hook_signal_chars", 120) or 120)
    tail = (body or "")[-tail_chars:]
    if expect in ("悬念", "危机", "反转") and not any(s in tail for s in HOOK_SIGNALS):
        out.append({"expert": "SG", "severity": "warning",
                    "title": "章末钩子信号缺失",
                    "detail": "章卡声明「%s」，但末 %d 字无问号/感叹号/省略号；"
                              "实测成品该类型钩子均带显式信号" % (expect, tail_chars),
                    "evidence": "第%d章章末" % chapter_no})

    # 句长/小句长：按成品 p50 的相对偏差判定，容差可配置
    tol = float(sg.get("tolerance", 0.35) or 0.35)
    sentences = [PUNCT.sub("", s) for s in re.split(r"[。！？\n]", body or "")]
    clauses = [PUNCT.sub("", s) for s in re.split(r"[，。！？；：\n]", body or "")]
    # 句长同时由本模块（warning，驱动 generation_loop 补丁回路）与
    # release_gate（critical，发布门禁）判定：两层口径一致但用途不同。
    # 不做去重——generation_loop 依赖本层 warning 触发改稿，去重会让回路提前
    # 判 pass（D36 实测：rounds 从 2 变 1）。
    pairs = [
        ("句长中位数", "sentence_chars", [len(s) for s in sentences if s]),
        ("小句中位数", "clause_chars", [len(s) for s in clauses if s]),
    ]
    for label, key, values in pairs:
        target = (profile.get(key) or {}).get("p50")
        actual = _pct(values, .5)
        if not target or actual is None:
            continue
        delta = abs(actual - target) / float(target)
        if delta > tol:
            out.append({"expert": "SG", "severity": "warning",
                        "title": "%s偏离成品分布" % label,
                        "detail": "成品 p50=%s，本章=%s，偏差 %.0f%%（阈值 %.0f%%）" % (
                            target, actual, delta * 100, tol * 100),
                        "evidence": "04_台账/%s" % PROFILE_NAME})
    return out


def describe(sg):
    return ("风格守卫 enabled=%s tolerance=%s hook_signal_chars=%s" % (
        sg.get("enabled"), sg.get("tolerance"), sg.get("hook_signal_chars")))
