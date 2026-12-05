# -*- coding: utf-8 -*-
r"""统一句长 metrics 层（C040，零依赖）——诊断口径单一真相源。

背景（C039）：ASCII 双引号 `"` 残留会被 release_gate.PUNCT（只含中文引号）
当成独立句（长度 1），污染 P25/P50/P75/IQR/CV。实测不清洗会把 A/B 效果
从 9.7% 高估到 28.6%（近 3 倍）。

第一性原理：
1. 门禁口径（release_gate/style_guard）由 C030 冻结，实测判定零翻转，
   **不在本层修改**——改冻结契约的风险大于收益。
2. 诊断/研究口径必须统一且可复现：本模块提供 normalize_quotes /
   sentence_lengths / pct / iqr / cv，供 ai_flavor_guard 诊断证据、
   A/B 复核、未来修复器共用，避免"每个脚本一套切句口径"。
3. 明确标注：本层是**诊断口径**，与 release_gate 的判定口径并存且
   不得互相覆盖；两者差异在文档中显式声明，不静默混用。
"""
from __future__ import unicode_literals

import re

# 与 slop_profile.PUNCT 同口径（去标点后计字符）
PUNCT = re.compile(r"[。！？，、；：“”‘’（）《》\s…—\-]")
SENT_END = re.compile(r"[。！？!?\n]+")


def normalize_quotes(text):
    """ASCII 引号归一化为中文引号——消除长度 1 的假句。

    实测：43 份生成稿中仅 2 份含 ASCII 引号，归一化前后
    ai_flavor_guard 节奏判定与 release_gate R5 判定均零翻转，
    故只归一化诊断口径，不动门禁口径。
    """
    return (text or "").replace('"', "\u201c").replace("'", "\u2018")


def sentence_lengths(body, normalize=True):
    """句长序列（去标点后字符数）。normalize=True 时先归一化引号。"""
    text = normalize_quotes(body) if normalize else (body or "")
    return [len(PUNCT.sub("", s)) for s in SENT_END.split(text)
            if PUNCT.sub("", s)]


def pct(values, p):
    """线性插值分位数，与 release_gate._pct / style_guard._pct 同口径。"""
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 2)


def iqr(values):
    """四分位距 P75-P25；样本不足返回 None。"""
    p25, p75 = pct(values, .25), pct(values, .75)
    return round(p75 - p25, 2) if p25 is not None and p75 is not None else None


def cv(values):
    """变异系数（burstiness）；与 ai_flavor_guard._cv 同口径。"""
    if len(values) < 2:
        return 0.0
    mean = sum(values) / float(len(values))
    if mean <= 0:
        return 0.0
    var = sum((v - mean) ** 2 for v in values) / float(len(values))
    return round((var ** 0.5) / mean, 3)


def profile(body, normalize=True):
    """一次返回全部诊断指标，避免多处重复切句造成口径漂移。"""
    vals = sentence_lengths(body, normalize=normalize)
    p25, p50, p75 = pct(vals, .25), pct(vals, .5), pct(vals, .75)
    return {"n_sent": len(vals), "p25": p25, "p50": p50, "p75": p75,
            "iqr": iqr(vals), "cv": cv(vals)}
