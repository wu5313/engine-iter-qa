# -*- coding: utf-8 -*-
"""webnovel_panel.py — 项目内百分位评测面板（WebNovelBench 思路，零依赖）

WebNovelBench 用 8 维质量 + LLM-as-Judge + PCA 百分位。当前不能照搬其模型与
数据，故实现可审计的**确定性代理面板**：用本项目 2500 章（或指定语料）建参考
分布，对同题材草稿逐章算 8 维代理指标与百分位，语义判定仍由 AF 任务包回填。

不做"绝对好坏"判定，只回答：本章在项目分布中处于什么位置。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re

import slop_profile
import style_guard
from wordcount import count_chars

DIMS = ("开篇钩子", "主线推进", "节奏递进", "人设动机", "情绪价值",
        "文字质感", "结构完整", "长篇稳定")
# fit=越接近参考中位越好；low=越低越好；high=越高越好
DIRECTION = {"开篇钩子": "high", "主线推进": "fit", "节奏递进": "fit",
             "人设动机": "fit", "情绪价值": "fit", "文字质感": "low",
             "结构完整": "high", "长篇稳定": "fit"}
HOOK_SIGNALS = ("？", "！", "!", "……", "…")


def _median(values):
    if not values:
        return 0
    s = sorted(values)
    return s[len(s) // 2]


def _pct_rank(value, sorted_values):
    if not sorted_values:
        return 50.0
    below = sum(1 for x in sorted_values if x < value)
    equal = sum(1 for x in sorted_values if x == value)
    return round(100.0 * (below + 0.5 * equal) / len(sorted_values), 1)


def metrics(body, card_text="", chapter_no=0):
    body = body or ""
    chars = count_chars(body)
    sents = [s for s in (slop_profile.PUNCT.sub("", x)
                         for x in re.split(r"[。！？!?\n]+", body)) if s]
    paras = [p for p in re.split(r"\n\s*\n", body) if p.strip()]
    sent_len = [len(s) for s in sents]
    para_len = [len(slop_profile.PUNCT.sub("", p)) for p in paras]
    dialogue = body.count("“") + body.count('"')
    theme = sum(body.count(m) for m in slop_profile.THEME_MARKERS)
    conn = sum(body.count(m) for m in slop_profile.CONNECTORS)
    exclaim = body.count("！") + body.count("!")
    question = body.count("？") + body.count("?")
    tail = body[-120:]
    return {
        "chars": chars,
        "sentence_p50": float(_median(sent_len)),
        "paragraph_p50": float(_median(para_len)),
        "dialogue_per_paragraph": round(dialogue / max(len(paras), 1), 2),
        "theme_per_10k": round(theme * 10000.0 / max(chars, 1), 2),
        "connector_per_10k": round(conn * 10000.0 / max(chars, 1), 2),
        "emotion_per_10k": round((exclaim + question) * 10000.0 / max(chars, 1), 2),
        "hook_signal": 1 if any(s in tail for s in HOOK_SIGNALS) else 0,
        "complete": 1 if re.search(r"[。！？!?…”\"']\s*$", body.strip()) else 0,
    }


def _chapter_files(corpus):
    if os.path.isfile(corpus):
        return [corpus]
    out = []
    for root, _dirs, files in os.walk(corpus):
        for fn in sorted(files):
            if fn.endswith(".md") and re.search(r"第\s*\d+\s*章", fn):
                out.append(os.path.join(root, fn))
    return out


def build_reference(corpus_dir, out, genre=""):
    rows = []
    for fp in _chapter_files(corpus_dir):
        with io.open(fp, encoding="utf-8-sig", errors="replace") as f:
            body = f.read()
        m = metrics(body)
        m["file"] = os.path.basename(fp)
        rows.append(m)
    if not rows:
        raise ValueError("参考语料无「第N章」正文文件：%s" % corpus_dir)
    ref = {"genre": genre, "corpus": str(corpus_dir), "count": len(rows),
           "metrics": {}, "rows": rows}
    for key in rows[0]:
        if key == "file":
            continue
        ref["metrics"][key] = sorted(r[key] for r in rows)
    with io.open(out, "w", encoding="utf-8") as f:
        json.dump(ref, f, ensure_ascii=False, indent=2)
    return ref


def load_reference(path):
    with io.open(path, encoding="utf-8-sig") as f:
        ref = json.load(f)
    if not isinstance(ref, dict) or not ref.get("metrics"):
        raise ValueError("百分位参考文件无效：%s" % path)
    return ref


def _dimension_scores(m, ref):
    metric_map = {
        "开篇钩子": "hook_signal", "主线推进": "chars", "节奏递进": "sentence_p50",
        "人设动机": "dialogue_per_paragraph", "情绪价值": "emotion_per_10k",
        "文字质感": "theme_per_10k", "结构完整": "complete", "长篇稳定": "paragraph_p50",
    }
    out = []
    for dim in DIMS:
        key = metric_map[dim]
        arr = ref["metrics"].get(key) or []
        pct = _pct_rank(m.get(key, 0), arr)
        direction = DIRECTION[dim]
        if direction == "low":
            score = round(100 - pct, 1)
        elif direction == "high":
            score = pct
        else:
            score = round(100 - abs(pct - 50) * 2, 1)
        out.append({"dimension": dim, "metric": key, "percentile": pct,
                    "direction": direction, "score": score})
    return out


def score(body, ref, card_text="", chapter_no=0):
    m = metrics(body, card_text, chapter_no)
    dims = _dimension_scores(m, ref)
    composite = round(sum(d["score"] for d in dims) / float(len(dims)), 1)
    return {"chapter": chapter_no, "metrics": m, "dimensions": dims,
            "composite": composite,
            "_note": "确定性代理面板；语义维度须由 ai_flavor_guard AF 任务包回填"}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    b = sub.add_parser("build", help="用项目语料建百分位参考")
    b.add_argument("--corpus", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--genre", default="")
    s = sub.add_parser("score", help="对草稿打分")
    s.add_argument("--chapter", required=True)
    s.add_argument("--reference", required=True)
    s.add_argument("--chapter-no", type=int, default=1)
    s.add_argument("--out", default="")
    args = ap.parse_args()
    if args.cmd == "build":
        ref = build_reference(args.corpus, args.out, args.genre)
        print("参考分布：%d 章 → %s" % (ref["count"], args.out))
    elif args.cmd == "score":
        with io.open(args.chapter, encoding="utf-8-sig") as f:
            body = f.read()
        result = score(body, load_reference(args.reference), "", args.chapter_no)
        text = json.dumps(result, ensure_ascii=False, indent=2)
        if args.out:
            io.open(args.out, "w", encoding="utf-8").write(text)
        print("八维代理面板：composite=%s" % result["composite"])
        if args.out:
            print(text)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
