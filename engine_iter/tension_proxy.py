# -*- coding: utf-8 -*-
r"""tension_proxy.py — M7 情节与张力轻量观测代理（C106-ITER，零第三方依赖）

边界声明（先读）：
本模块**不是** COLM 2026《Spoiler Alert》100-Endings 的张力真值，也不实现
"每句生成 100 个续写再测悬念/熵"的计量。真值方案在 i7+16G+核显本机上意味着
单章约 10^4 次模型调用，成本不可控，D2 档明确不融合。这里只提供**确定性、
可证伪、零模型调用**的文本统计代理：它把可观测的表层信号（句长变异、转折/
反转信号词密度、情绪词密度、段落长度变异）映射为 0-1 分数，供人工横向观察，
不进 release_gate 门禁、不产 critical、不代表"张力已测得"。

第一性原理：叙事张力由不确定性、唤醒度与节奏突变共同构成；这些 latent 量无法
在零模型预算下直接观测，但会在文本表层留下可复现的统计痕迹。四项信号分别对应
节奏突变（sentence_cv / paragraph_cv）、不确定性翻转（turn）、情绪唤醒（emotion）。
用有界归一化 + 固定权重做线性复合，保证同一输入必得同一输出，且每个分量都能被
人工反证（例如高转折密度但无情绪的说明书不会被判成高张力）。

用法：analyze(body, chapter_no=0) -> dict。
"""
from __future__ import unicode_literals

import re

import text_metrics

VERSION = "1.0"

# C106-ITER: 边界标注是返回值的一部分，调用方不得剥离。
BOUNDARY = {
    "method": "deterministic_proxy",
    "not_100_endings": True,
    "model_calls": 0,
    "verdict": "observation_only",
}

# 固定权重与归一化上限：所有分量均落到 [0, 1]，总分亦在 [0, 1]。
WEIGHTS = {
    "sentence_cv": 0.35,
    "turn_density": 0.25,
    "emotion_density": 0.25,
    "paragraph_cv": 0.15,
}
CAPS = {
    "sentence_cv": 0.90,
    "turn_density": 1.20,
    "emotion_density": 3.00,
    "paragraph_cv": 0.80,
}

# 转折 / 反转 / 意外信号：优先匹配长词，避免"惊"与"惊喜"重复计数。
TURN_WORDS = (
    "没想到", "出乎意料", "与此同时", "突如其来", "话说回来", "一瞬间",
    "突然", "忽然", "猛地", "倏地", "霎时", "转眼", "却", "然而", "但是",
    "竟", "居然", "原来", "偏偏", "终于", "结果", "反倒", "反而",
)
EMOTION_WORDS = (
    "恐惧", "惊慌", "愤怒", "绝望", "不安", "焦躁", "担心", "颤抖",
    "紧张", "危险", "危机", "血", "死", "逃", "追", "杀", "泪", "哭",
    "笑", "惊喜", "愤怒", "怒吼", "失败", "胜利", "孤独", "后悔",
)


def _compile(words):
    """长词优先的非重叠匹配，保证计数可复现。"""
    ordered = sorted(set(words), key=lambda w: (-len(w), w))
    return re.compile("|".join(re.escape(w) for w in ordered))


_TURN_RE = _compile(TURN_WORDS)
_EMOTION_RE = _compile(EMOTION_WORDS)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_SPACE_RE = re.compile(r"\s+")


def _bounded(raw, cap):
    if not cap or raw <= 0:
        return 0.0
    return round(min(raw / float(cap), 1.0), 4)


def _grade(score, sample_ok):
    if not sample_ok:
        return "insufficient"
    if score < 0.25:
        return "low"
    if score < 0.50:
        return "medium"
    if score < 0.75:
        return "high"
    return "very_high"


def analyze(body, chapter_no=0):
    """返回确定性张力代理观测值；不读模型、不写文件、不改门禁。"""
    text = body or ""
    cjk = len(_CJK_RE.findall(text))
    chars = cjk or len(_SPACE_RE.sub("", text))
    sentences = text_metrics.sentence_lengths(text)
    paragraphs = [len(_SPACE_RE.sub("", line))
                  for line in text.split("\n") if line.strip()]

    cv_sent = text_metrics.cv(sentences)
    cv_para = text_metrics.cv(paragraphs) if len(paragraphs) >= 2 else 0.0
    turn_hits = len(_TURN_RE.findall(text))
    emotion_hits = len(_EMOTION_RE.findall(text))
    turn_density = round(turn_hits * 100.0 / chars, 4) if chars else 0.0
    emotion_density = round(emotion_hits * 100.0 / chars, 4) if chars else 0.0

    raw = {
        "sentence_cv": cv_sent,
        "turn_density": turn_density,
        "emotion_density": emotion_density,
        "paragraph_cv": cv_para,
    }
    norm = {k: _bounded(raw[k], CAPS[k]) for k in WEIGHTS}
    score = round(sum(WEIGHTS[k] * norm[k] for k in WEIGHTS), 4)
    sample_ok = bool(chars >= 80 and len(sentences) >= 3 and len(paragraphs) >= 2)

    signals = {
        "sentence_cv": cv_sent,
        "sentence_cv_norm": norm["sentence_cv"],
        "turn_hits": turn_hits,
        "turn_density_per_100_chars": turn_density,
        "turn_density_norm": norm["turn_density"],
        "emotion_hits": emotion_hits,
        "emotion_density_per_100_chars": emotion_density,
        "emotion_density_norm": norm["emotion_density"],
        "paragraph_cv": cv_para,
        "paragraph_cv_norm": norm["paragraph_cv"],
        "chars": chars,
        "sentences": len(sentences),
        "paragraphs": len(paragraphs),
    }
    details = {
        k: {"raw": raw[k], "normalized": norm[k],
            "cap": CAPS[k], "weight": WEIGHTS[k]}
        for k in WEIGHTS
    }

    out = {
        "version": VERSION,
        "chapter": int(chapter_no or 0),
        "status": "proxy_available" if chars else "insufficient",
        "score": score,
        "grade": _grade(score, sample_ok),
        "sample_ok": sample_ok,
        "signals": signals,
        "components": details,
        "weights": dict(WEIGHTS),
        "sample_note": ("样本充足，可作为观测值横向比较" if sample_ok
                        else "样本不足：只留原始信号，grade=insufficient"),
        "note": ("确定性观测代理，不是 100-Endings 张力真值；零模型调用；"
                 "不进门禁、不产 critical、可被反证"),
        "boundary": dict(BOUNDARY),
    }
    # 顶层重复边界键，方便调用方直接读取，不依赖嵌套层级。
    out.update(dict(BOUNDARY))
    return out
