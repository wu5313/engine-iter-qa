# -*- coding: utf-8 -*-
"""slop_profile.py — Antislop 式套语画像（零第三方依赖，黑盒降级版）

解决的问题：番茄官方低质治理明确把「AI粗制滥造」「开篇结尾句式重复堆砌、
模板化拼接」「流水账式叙事」「词藻堆砌、句式呆板」列为风险。完整 Antislop
Sampler/FTPO 需要 logits 或训练访问，当前 workbuddy 模式拿不到；本模块只做
可落地的降级版：用**人类基线语料 vs 模型稿**统计过度复现的短语、句首、句尾、
模板连接词与节奏均匀度，产出可消费的 slop_profile.json。

不宣称能判定「是否 AI 生成」，只输出可证伪的风格风险候选。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import math
import os
import re

CHUNK = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]+")
SENT_SPLIT = re.compile(r"[。！？!?\n]+")
PUNCT = re.compile(r"[\s，。！？!?、；：""''（）《》…—-]", re.U)

THEME_MARKERS = ("这就是", "或许", "所谓", "原来", "终于明白", "说到底",
                 "显然", "无疑", "归根结底", "所谓成长")
CONNECTORS = ("就在这时", "紧接着", "随后", "下一刻", "与此同时", "片刻之后",
              "不一会儿", "然后", "忽然间", "骤然间")


def _docs(path):
    """路径可以是单文件或目录；目录递归取 .md/.txt。"""
    if not path:
        return []
    if os.path.isfile(path):
        return [path]
    if not os.path.isdir(path):
        return []
    out = []
    for root, _dirs, files in os.walk(path):
        for fn in sorted(files):
            if fn.lower().endswith((".md", ".txt")):
                out.append(os.path.join(root, fn))
    return out


def _read(paths):
    chunks = []
    for fp in paths:
        try:
            with io.open(fp, encoding="utf-8-sig") as f:
                chunks.append(f.read())
        except (OSError, UnicodeDecodeError):
            continue
    return "\n".join(chunks)


def _grams(text, n):
    for chunk in CHUNK.findall(text):
        if len(chunk) < n:
            continue
        for i in range(len(chunk) - n + 1):
            yield chunk[i:i + n]


def _sentences(text):
    out = []
    for s in SENT_SPLIT.split(text):
        s = PUNCT.sub("", s)
        if s:
            out.append(s)
    return out


def _paragraphs(text):
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def _count(text, words):
    return sum(text.count(w) for w in words)


def _pct(values, p):
    if not values:
        return 0
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 2)


def _cv(values):
    if len(values) < 2:
        return 0.0
    mean = sum(values) / float(len(values))
    if mean <= 0:
        return 0.0
    var = sum((v - mean) ** 2 for v in values) / float(len(values))
    return round(math.sqrt(var) / mean, 3)


def _per10k(count, chars):
    return round(count * 10000.0 / max(chars, 1), 2)


def _feature_map(text, n=6):
    chars = len(PUNCT.sub("", text))
    from collections import Counter
    grams = Counter(_grams(text, n))
    sents = _sentences(text)
    openers = Counter(s[:2] for s in sents if len(s) >= 4)
    closers = Counter(s[-4:] for s in sents if len(s) >= 6)
    return {
        "chars": chars,
        "grams": grams,
        "openers": openers,
        "closers": closers,
        "sentence_lengths": [len(s) for s in sents],
        "paragraph_lengths": [len(PUNCT.sub("", p)) for p in _paragraphs(text)],
        "theme": _count(text, THEME_MARKERS),
        "connector": _count(text, CONNECTORS),
        "sentences": len(sents),
        "paragraphs": len(_paragraphs(text)),
    }


def _candidate_list(ai_counter, human_counter, ai_chars, human_chars,
                    ratio_min, min_ai_per_10k, top):
    out = []
    for word, count in ai_counter.items():
        ai_rate = _per10k(count, ai_chars)
        if ai_rate < min_ai_per_10k:
            continue
        human_rate = _per10k(human_counter.get(word, 0), human_chars)
        ratio = round(ai_rate / max(human_rate, 0.01), 2)
        if ratio < ratio_min:
            continue
        out.append({"text": word, "ai_per_10k": ai_rate,
                    "human_per_10k": human_rate, "ratio": ratio})
    out.sort(key=lambda x: (x["ratio"], x["ai_per_10k"]), reverse=True)
    return out[:top]


def build(human_path, ai_path, genre="", out=None, n=6, top=60,
          ratio_min=2.0, min_ai_per_10k=1.0):
    """从人类基线与模型稿构建 slop_profile；out 为目录时写 slop_profile.json。"""
    human_text = _read(_docs(human_path))
    ai_text = _read(_docs(ai_path))
    if not human_text or not ai_text:
        raise ValueError("人类基线或模型稿为空：human=%d chars, ai=%d chars" % (
            len(human_text), len(ai_text)))
    h, a = _feature_map(human_text, n), _feature_map(ai_text, n)
    profile = {
        "genre": genre,
        "source": {"human": str(human_path), "ai": str(ai_path), "ngram": n},
        "docs": {"human": len(_docs(human_path)), "ai": len(_docs(ai_path))},
        "phrases": _candidate_list(a["grams"], h["grams"], a["chars"], h["chars"],
                                   ratio_min, min_ai_per_10k, top),
        "openers": _candidate_list(a["openers"], h["openers"], a["chars"], h["chars"],
                                   ratio_min, min_ai_per_10k, min(top, 30)),
        "closers": _candidate_list(a["closers"], h["closers"], a["chars"], h["chars"],
                                   ratio_min, min_ai_per_10k, min(top, 30)),
        "metrics": {
            "human_sentence_cv": _cv(h["sentence_lengths"]),
            "ai_sentence_cv": _cv(a["sentence_lengths"]),
            "human_sentence_p50": _pct(h["sentence_lengths"], .5),
            "ai_sentence_p50": _pct(a["sentence_lengths"], .5),
            "human_paragraph_cv": _cv(h["paragraph_lengths"]),
            "ai_paragraph_cv": _cv(a["paragraph_lengths"]),
            "human_theme_per_10k": _per10k(h["theme"], h["chars"]),
            "ai_theme_per_10k": _per10k(a["theme"], a["chars"]),
            "human_connector_per_10k": _per10k(h["connector"], h["chars"]),
            "ai_connector_per_10k": _per10k(a["connector"], a["chars"]),
        },
        "thresholds": {"ratio_min": ratio_min, "min_ai_per_10k": min_ai_per_10k},
        "_note": "候选风险画像，不判定作者身份；须由 ai_flavor_guard 消费并回灌。",
    }
    if out:
        fp = out if out.endswith(".json") else os.path.join(out, "slop_profile.json")
        os.makedirs(os.path.dirname(os.path.abspath(fp)), exist_ok=True)
        with io.open(fp, "w", encoding="utf-8") as f:
            json.dump(profile, f, ensure_ascii=False, indent=2)
    return profile


def load(ledger_dir):
    if not ledger_dir:
        return {}
    fp = os.path.join(ledger_dir, "slop_profile.json")
    if not os.path.exists(fp):
        return {}
    try:
        with io.open(fp, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("build", help="从人类基线与AI稿构建套语画像")
    p.add_argument("--human", required=True, help="人类基线文件或目录")
    p.add_argument("--ai", required=True, help="AI稿文件或目录")
    p.add_argument("--genre", default="")
    p.add_argument("--out", required=True, help="输出 json 文件或台账目录")
    p.add_argument("--n", type=int, default=6)
    p.add_argument("--top", type=int, default=60)
    p.add_argument("--ratio-min", type=float, default=2.0)
    p.add_argument("--min-ai-per-10k", type=float, default=1.0)
    sub.add_parser("show", help="显示当前台账的套语画像摘要").add_argument(
        "--ledger-dir", required=True)
    args = ap.parse_args()
    if args.cmd == "build":
        prof = build(args.human, args.ai, args.genre, args.out, args.n, args.top,
                     args.ratio_min, args.min_ai_per_10k)
        print("套语画像：短语 %d ｜ 句首 %d ｜ 句尾 %d ｜ 节奏CV %.3f→%.3f" % (
            len(prof["phrases"]), len(prof["openers"]), len(prof["closers"]),
            prof["metrics"]["human_sentence_cv"], prof["metrics"]["ai_sentence_cv"]))
    elif args.cmd == "show":
        prof = load(args.ledger_dir)
        if not prof:
            print("套语画像：未加载")
        else:
            print("套语画像：%s ｜ 短语 %d ｜ 句首 %d ｜ 句尾 %d" % (
                prof.get("genre") or "未标注", len(prof.get("phrases") or []),
                len(prof.get("openers") or []), len(prof.get("closers") or [])))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
