# -*- coding: utf-8 -*-
"""从完本小说反推项目阈值的只读测量器。

原则：
1. 只读语料与 config.json，不改 engine，不写项目正文目录；
2. 所有输出为可观测量（成品分布），不声称能反推作者的写作过程或首稿；
3. 跨章重复采用每隔 4 字取样，避免 2000+ 章全量 ngram 占用过高内存；
   取样口径写入输出，防止被误读为全量精确值。

用法：python measure_novel.py
"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
import re
import statistics
import collections

BASE = r"D:\Workbuddy\写作库"
SRC = os.path.join(BASE, "原著小说", "绝世武神.md")
CFG = os.path.join(BASE, "engine", "config.json")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "measures.json")

HEAD = re.compile(r"^## 第(\d+)章[ \t]*(.*)$", re.M)
HAN = re.compile(r"[\u4e00-\u9fff]")
NGRAM = 8
STRIDE = 4
# 与 engine/repetition.py PUNCT / min_sentence_chars 同口径
PUNCT_RE = re.compile(r"[。！？，、；：“”‘’（）《》\s…—\-]")
MIN_SENT = 12


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 2)


def describe(values):
    if not values:
        return {}
    return {
        "n": len(values),
        "min": min(values), "p05": pct(values, .05), "p25": pct(values, .25),
        "p50": pct(values, .50), "p75": pct(values, .75),
        "p90": pct(values, .90), "p95": pct(values, .95), "p99": pct(values, .99),
        "max": max(values), "mean": round(statistics.fmean(values), 2),
    }


def main():
    text = io.open(SRC, encoding="utf-8-sig").read()
    cfg = json.load(io.open(CFG, encoding="utf-8-sig"))
    marks = list(HEAD.finditer(text))
    chapters = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = text[m.end():end]
        no = int(m.group(1))
        chapters.append((no, m.group(2).strip(), body))

    numbers = [c[0] for c in chapters]
    dup = [n for n, k in collections.Counter(numbers).items() if k > 1]
    gaps = sorted(set(range(min(numbers), max(numbers) + 1)) - set(numbers))

    ban = cfg["quality_rules"]["ban_words"]
    max_par = cfg["quality_rules"]["max_par_len"]
    routing = cfg["routing_rules"]
    contains_phrases = []
    category_words = []
    for r in routing:
        for p in r.get("when_contains", []):
            if p not in contains_phrases:
                contains_phrases.append(p)
        for p in r.get("default_words", []):
            if p not in category_words:
                category_words.append(p)
    conflicts = cfg["quality_rules"]["state_conflict_pairs"]

    length_all, han_all, ratio_all = [], [], []
    para_cnt, para_max, para_over, dialogue_ratio = [], [], [], []
    ban_hits = {w: [] for w in ban}
    ban_total = {w: 0 for w in ban}
    contains_hits = {p: 0 for p in contains_phrases}
    category_hits = {p: 0 for p in category_words}
    conflict_hits = {c["ledger_has"] + "+" + c["body_has"]: 0 for c in conflicts}
    ngram_chapters = collections.defaultdict(set)
    sentence_chapters = collections.defaultdict(set)
    intra_dup_counts = []
    first_para_over = 0

    for no, title, body in chapters:
        compact = re.sub(r"\s+", "", body)
        han = len(HAN.findall(body))
        length_all.append(len(compact))
        han_all.append(han)
        ratio_all.append(round(han / float(len(compact)), 4) if compact else 0.0)

        paras = [p.strip() for p in body.splitlines() if p.strip() and not p.startswith("#")]
        paras = [re.sub(r"\s+", "", p) for p in paras]
        lens = [len(p) for p in paras] or [0]
        para_cnt.append(len(paras))
        para_max.append(max(lens))
        over = sum(1 for x in lens if x > max_par)
        para_over.append(over)
        if over:
            first_para_over += 1
        opens = body.count("“")
        dialogue_ratio.append(round(opens / float(max(1, len(paras))), 3))

        for w in ban:
            c = body.count(w)
            ban_hits[w].append(c)
            ban_total[w] += c

        for p in contains_phrases:
            if p in body:
                contains_hits[p] += 1
        for p in category_words:
            if p in body:
                category_hits[p] += 1
        for c in conflicts:
            if c["ledger_has"] in body and c["body_has"] in body:
                conflict_hits[c["ledger_has"] + "+" + c["body_has"]] += 1

        sents = [PUNCT_RE.sub("", s).strip()
                 for s in re.split(r"[。！？\n]", body)]
        sents = [s for s in sents if len(s) >= MIN_SENT]
        sc = collections.Counter(sents)
        intra_dup_counts.append(sum(v - 1 for v in sc.values() if v > 1))
        for s in set(sents):
            sentence_chapters[s].add(no)

        norm = "".join(HAN.findall(body))
        for i in range(0, len(norm) - NGRAM + 1, STRIDE):
            gram = norm[i:i + NGRAM]
            ngram_chapters[gram].add(no)

    chapter_bins = []
    for lo, hi in [(1, 50), (51, 100), (101, 150), (151, 200), (201, 300),
                   (301, 500), (501, 800), (801, 1200), (1201, 1800), (1801, 2600)]:
        seg = [length_all[i] for i, c in enumerate(chapters) if lo <= c[0] <= hi]
        if seg:
            chapter_bins.append({
                "range": "%d-%d" % (lo, hi), "n": len(seg),
                "p10": pct(seg, .10), "p50": pct(seg, .50), "p90": pct(seg, .90),
            })

    ban_result = {}
    for w, thr in ban.items():
        vals = ban_hits[w]
        density = [round(v * 10000.0 / max(1, length_all[i]), 3)
                   for i, v in enumerate(vals)]
        ban_result[w] = {
            "threshold": thr,
            "chapters_over_threshold": sum(1 for v in vals if v > thr),
            "pct_chapters_over": round(100.0 * sum(1 for v in vals if v > thr) / len(vals), 2),
            "max_in_chapter": max(vals),
            "total": ban_total[w],
            "per_10k_chars": round(ban_total[w] * 10000.0 / sum(length_all), 3),
            "count_distribution": {k: describe(vals)[k]
                                   for k in ("p50", "p75", "p90", "p95", "p99")},
            "density_per_10k_distribution": {k: describe(density)[k]
                                             for k in ("p50", "p75", "p90", "p95", "p99")},
        }

    cross = collections.Counter()
    examples = collections.defaultdict(list)
    for gram, chs in ngram_chapters.items():
        k = len(chs)
        if k >= 2:
            cross[k] += 1
            if k >= 6 and len(examples[k]) < 8:
                examples[k].append({"gram": gram, "chapters": k})

    out = {
        "source": SRC,
        "config_version": cfg["meta"]["version"],
        "method": {
            "chapter_split": "^## 第(\\d+)章 标题",
            "char_count": "去空白后码点（含标点），与 wordcount.count_chars 同口径",
            "han_count": "[\\u4e00-\\u9fff] 码点，与 wordcount.count_han 同口径",
            "ngram": NGRAM, "ngram_stride": STRIDE,
            "ngram_note": "每隔 4 个汉字取一个 8 字窗口，跨章重复为抽样下界，不是全量精确值",
        },
        "chapters": {
            "count": len(chapters), "min_no": min(numbers), "max_no": max(numbers),
            "duplicate_numbers": dup, "missing_numbers": gaps[:50],
            "titles_sample": [c[1] for c in chapters[:5]],
        },
        "length": describe(length_all),
        "han_length": describe(han_all),
        "han_ratio": describe(ratio_all),
        "paragraphs": {
            "per_chapter": describe(para_cnt),
            "max_par_len_in_chapter": describe(para_max),
            "over_220_count_per_chapter": describe(para_over),
            "pct_chapters_with_any_over_220": round(100.0 * first_para_over / len(chapters), 2),
            "configured_max_par_len": max_par,
            "dialogue_open_per_paragraph": describe(dialogue_ratio),
        },
        "length_by_chapter_range": chapter_bins,
        "ban_words": ban_result,
        "routing_contains_hits": {
            p: {"chapters": k, "pct": round(100.0 * k / len(chapters), 2)}
            for p, k in contains_hits.items()
        },
        "routing_category_word_hits": {
            p: {"chapters": k, "pct": round(100.0 * k / len(chapters), 2)}
            for p, k in category_hits.items()
        },
        "state_conflict_cooccurrence": conflict_hits,
        "exact_sentence_repeat": {
            "min_sentence_chars": MIN_SENT,
            "intra_chapter_dup_counts": describe(intra_dup_counts),
            "pct_chapters_with_intra_dup": round(
                100.0 * sum(1 for v in intra_dup_counts if v > 0) / len(intra_dup_counts), 2),
            "unique_sentences": len(sentence_chapters),
            "appearing_in_2plus_chapters": sum(1 for v in sentence_chapters.values() if len(v) >= 2),
            "appearing_in_3plus_chapters": sum(1 for v in sentence_chapters.values() if len(v) >= 3),
            "appearing_in_6plus_chapters": sum(1 for v in sentence_chapters.values() if len(v) >= 6),
            "top_examples": [
                {"sentence": s[:60], "chapters": len(v)}
                for s, v in sorted(sentence_chapters.items(),
                                   key=lambda kv: -len(kv[1]))[:8]
                if len(v) >= 2
            ],
        },
        "cross_chapter_ngram": {
            "unique_sampled": len(ngram_chapters),
            "appearing_in_2plus_chapters": sum(v for k, v in cross.items() if k >= 2),
            "appearing_in_3plus_chapters": sum(v for k, v in cross.items() if k >= 3),
            "appearing_in_6plus_chapters": sum(v for k, v in cross.items() if k >= 6),
            "histogram_2to10": {str(k): cross[k] for k in range(2, 11)},
            "examples_6plus": sorted(examples.get(6, []), key=lambda x: -x["chapters"])[:8],
        },
    }
    with io.open(OUT, "w", encoding="utf-8") as f:
        f.write(json.dumps(out, ensure_ascii=False, indent=2))
    print("[out] %s" % OUT)
    print("chapters=%d length_p50=%s han_p50=%s" % (
        len(chapters), out["length"]["p50"], out["han_length"]["p50"]))


if __name__ == "__main__":
    main()
