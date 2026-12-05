# -*- coding: utf-8 -*-
"""sentence_rhythm_profile.py — 章节功能分档句长节奏画像（C086-ITER，只读）。

只从 `04_台账/sentence_rhythm_by_chapter_type.json` 精确读取正式画像；
绝不读取 `04_台账/_init/` 骨架。默认不参与 R1—R15，不改门禁、不接主链。
`evaluate()` 按用户文档给出诊断结论：样本不足时只提示，不下硬结论。
"""
from __future__ import unicode_literals

import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import init_data
import text_metrics as tm

FORMAL_NAME = "sentence_rhythm_by_chapter_type.json"
CORPUS_FORMAL_NAME = "sentence_rhythm_by_chapter_type_corpus.json"
XUANHUAN_FORMAL_NAME = "sentence_rhythm_by_chapter_type_xuanhuan.json"
MIN_SENTENCES = 55
QUANTILE_TOLERANCE = 0.15
WIDTH_FACTOR = 1.2
CONSECUTIVE_DIFF_MAX = 8
FRAGMENT_MAX = 8
LONG_MIN = 35
TIER_ALIASES = {
    "tension": ("紧张", "冲突", "爽点", "打斗", "追逐", "高潮"),
    "atmosphere": ("氛围", "情绪", "描写", "抒情", "环境"),
    "normal": ("常规", "叙事", "推进", "过渡", "日常"),
}
_SENT_SPLIT = re.compile(r"[。！？!?；;…]+")
_STRIP = re.compile(r"[\s，。！？!?；;…、：:“”\"'‘’（）()《》\[\]{}—-]+")


def _load(ledger_dir, name, strict, rule_name):
    """按精确文件名只读正式画像；缺文件/非法返回 None，strict=True 显式抛错。"""
    path = os.path.join(ledger_dir or "", name)
    if not os.path.isfile(path):
        if strict:
            raise ValueError("缺正式分档画像：%s" % path)
        return None
    try:
        with io.open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        if strict:
            raise ValueError("分档画像读取失败：%s" % exc)
        return None
    errs = validate_data(data, rule_name)
    if errs:
        if strict:
            raise ValueError("分档画像非法：" + "；".join(errs))
        return None
    return data


def load(ledger_dir, strict=False):
    """读取用户摘要型正式画像（C086）。"""
    return _load(ledger_dir, FORMAL_NAME, strict,
                 "sentence_rhythm_by_chapter_type")


def load_corpus(ledger_dir, strict=False):
    """读取原始语料重算型正式画像（C087）；与 C086 文件互不覆盖。"""
    return _load(ledger_dir, CORPUS_FORMAL_NAME, strict,
                 "sentence_rhythm_by_chapter_type_corpus")


def load_xuanhuan(ledger_dir, strict=False):
    """读取 C091 玄幻专用正式画像；不与 C086/C087 文件互相覆盖。"""
    return _load(ledger_dir, XUANHUAN_FORMAL_NAME, strict,
                 "sentence_rhythm_by_chapter_type_xuanhuan")


def validate_data(data, rule_name="sentence_rhythm_by_chapter_type"):
    rule = init_data.RULES.get(rule_name) or {}
    errs = []
    if not isinstance(data, dict):
        return ["画像必须是对象"]
    for section in rule.get("required_sections", []):
        if section not in data:
            errs.append("缺字段 %s" % section)
    tiers = data.get("tiers") or {}
    if not isinstance(tiers, dict):
        return errs + ["tiers 必须是对象"]
    factor = float(rule.get("width_factor", WIDTH_FACTOR))
    for tier in rule.get("tier_names", []):
        obj = tiers.get(tier)
        if not isinstance(obj, dict):
            errs.append("缺分档 %s" % tier)
            continue
        for field in rule.get("required_tier_fields", []):
            if field not in obj or obj[field] in (None, ""):
                errs.append("分档 %s 缺字段 %s" % (tier, field))
        if any(("分档 %s 缺字段" % tier) in e for e in errs):
            continue
        try:
            p25, p50, p75 = float(obj["p25"]), float(obj["p50"]), float(obj["p75"])
        except (TypeError, ValueError):
            errs.append("分档 %s 分位非法" % tier)
            continue
        if not (p25 < p50 < p75):
            errs.append("分档 %s 必须满足 P25 < P50 < P75" % tier)
        if (p75 - p25) + 1e-9 < factor * p50:
            errs.append("分档 %s 宽度不足 %.1f < %.1f" % (tier, p75 - p25, factor * p50))
        cv = obj.get("cv_target")
        if (not isinstance(cv, list) or len(cv) != 2
                or not all(isinstance(x, (int, float)) for x in cv)
                or not (0 <= cv[0] <= cv[1] <= 1)):
            errs.append("分档 %s cv_target 非法" % tier)
            continue
        warn = obj.get("cv_warn_below")
        hard = obj.get("cv_hard_below")
        if (not isinstance(warn, (int, float))
                or not isinstance(hard, (int, float))):
            errs.append("分档 %s CV 门槛非法" % tier)
        elif not (0 <= hard <= warn <= cv[0]):
            errs.append("分档 %s 必须满足 hard <= warn <= cv_target 下限" % tier)
        if "cv_hard_absolute_floor" in rule and isinstance(
                hard, (int, float)):
            floor = float(rule["cv_hard_absolute_floor"])
            if hard < floor:
                errs.append("分档 %s CV 硬值 %.2f 低于绝对下限 %.2f" % (
                    tier, hard, floor))
    return errs


def resolve_tier(label):
    text = str(label or "")
    for tier in ("tension", "atmosphere", "normal"):
        if tier in text.lower() or any(k in text for k in TIER_ALIASES[tier]):
            return tier
    return "normal"


def _sentence_lengths(text):
    out = []
    for part in _SENT_SPLIT.split(text or ""):
        cleaned = _STRIP.sub("", part)
        if cleaned:
            out.append(len(cleaned))
    return out


def evaluate(text, tier_label="", data=None, ledger_dir=""):
    """章节级节奏诊断；样本 <55 句时状态为 insufficient，不下硬结论。"""
    if data is None:
        data = load(ledger_dir)
    if not data:
        return {"status": "not_measured", "reason": "缺正式分档画像"}
    tier = resolve_tier(tier_label)
    spec = (data.get("tiers") or {}).get(tier)
    if not isinstance(spec, dict):
        return {"status": "not_measured", "reason": "缺分档 %s" % tier}
    lengths = _sentence_lengths(text)
    n = len(lengths)
    out = {"tier": tier, "sample_sentences": n,
           "sample_ok": n >= MIN_SENTENCES,
           "target": spec, "lengths": lengths}
    if n < MIN_SENTENCES:
        out.update({"status": "insufficient",
                    "reason": "句子数 %d < %d，分位/CV 只能参考，不作硬判" % (
                        n, MIN_SENTENCES)})
        return out
    p25, p50, p75 = (tm.pct(lengths, .25), tm.pct(lengths, .5),
                     tm.pct(lengths, .75))
    cv = tm.cv(lengths)
    width_ok = (p75 - p25) >= WIDTH_FACTOR * p50
    quantile_ok = all(abs(v - spec[k]) <= spec[k] * QUANTILE_TOLERANCE
                      for v, k in ((p25, "p25"), (p50, "p50"), (p75, "p75")))
    hard_ok = cv >= float(spec["cv_hard_below"])
    warn_ok = cv >= float(spec["cv_warn_below"])
    target_ok = spec["cv_target"][0] <= cv <= spec["cv_target"][1]
    suspicious = 0
    for i in range(n - 2):
        if (abs(lengths[i + 1] - lengths[i]) < CONSECUTIVE_DIFF_MAX
                and abs(lengths[i + 2] - lengths[i + 1]) < CONSECUTIVE_DIFF_MAX):
            suspicious += 1
    fragment_rate = sum(1 for x in lengths if x <= FRAGMENT_MAX) / float(n)
    long_count = sum(1 for x in lengths if x >= LONG_MIN)
    out.update({
        "p25": p25, "p50": p50, "p75": p75, "cv": round(cv, 4),
        "width_ok": width_ok, "quantile_ok": quantile_ok,
        "cv_hard_ok": hard_ok, "cv_warn_ok": warn_ok, "cv_target_ok": target_ok,
        "suspicious_windows": suspicious, "fragment_rate": round(fragment_rate, 4),
        "long_sentence_count": long_count,
    })
    if not (width_ok and quantile_ok and hard_ok):
        out.update({"status": "fail", "reason": "宽度/分位/CV 硬门槛未通过"})
    elif not (warn_ok and target_ok):
        out.update({"status": "warn", "reason": "CV 低于目标带"})
    elif suspicious or fragment_rate < (1.0 / 7.0) or fragment_rate > 0.25 \
            or long_count < 2:
        out.update({"status": "warn", "reason": "局部节奏或极端句存在性待改写"})
    else:
        out.update({"status": "pass", "reason": "分档节奏诊断通过"})
    return out
