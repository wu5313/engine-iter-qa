# -*- coding: utf-8 -*-
r"""C043：CV 目标带跨作品稳健性审计（只读，零依赖）。

按 C041 完全相同的章节切分（含 hash 去重）与 text_metrics 口径，
对两部同题材人类完本逐章统计 CV / P25 / IQR，检验单作品标定是否过拟合。

只读取源 TXT，不写回、不复制、不修改。产物写入项目 _data/compare/。
"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = r"D:\MoE-AI\engine"
sys.path.insert(0, ENGINE)

import text_metrics as tm  # noqa: E402

DESKTOP = r"C:\Users\wumeng\Desktop"
# C043 追加玄幻题材：第二部同为都市言情，只能证单作品过拟合；
# 真正的跨题材验证需不同题材人类完本，用户指定《绝世武神》（2500 章）。
# C046 追加第二部玄幻《大奉打更人》（913 章）——补上「单一玄幻作品不足以
# 标定题材」的边界，同时作为新玄幻项目的目标风格语料源。
SOURCES = [
    ("豪门宠婚，爵少你别闹",
     os.path.join(DESKTOP, "豪门宠婚，爵少你别闹.txt"), "都市言情"),
    ("爱如死局，无路可逃",
     os.path.join(DESKTOP, "爱如死局，无路可逃.txt"), "都市言情"),
    ("绝世武神", r"D:\Workbuddy\写作库\原著小说\绝世武神.md", "玄幻"),
    ("大奉打更人", os.path.join(DESKTOP, "大奉打更人.txt"), "玄幻"),
    # C047 追加第三部玄幻《斗破苍穹》，检验「CV 作品级变量」是否三样本稳健。
    ("斗破苍穹", os.path.join(DESKTOP, "斗破苍穹.txt"), "玄幻"),
]
OUT = os.path.join(BASE, "_data", "compare", "c043_cv_crosswork.json")

# 兼容三种章节格式，前四部实测互不干扰：
#   TXT「第1章 ...」、MD「## 第0001章 ...」、中文数字「第一章 ...」。
# #{0,6} 为可选 Markdown 标题前缀；章号同时接受阿拉伯与中文数字。
CHAPTER_RE = re.compile(
    r"^[ \t]*#{0,6}[ \t]*第\s*([\d〇零一二三四五六七八九十百千两]+)\s*章[ \t]*(.*)$",
    re.M)
WS_RE = re.compile(r"\s+")
WATERMARK_RE = re.compile(r"(友情提醒|请阅读正版|请收藏|手机阅读)")


def load(fp):
    """与 reverse_parse.canonical_sections 同口径：UTF-8 优先，GB18030 回退。"""
    with open(fp, "rb") as f:
        raw = f.read()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("gb18030")


def canonical(text):
    """返回 (唯一章正文列表, 原始段数, 水印剔除数)；含正文 hash 去重。"""
    marks = list(CHAPTER_RE.finditer(text))
    sections, excluded = [], 0
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = text[m.end():end]
        norm = WS_RE.sub("", body)
        if len(norm) < 80 and WATERMARK_RE.search(body):
            excluded += 1
            continue
        sections.append((body, hashlib.sha256(norm.encode("utf-8")).hexdigest()))
    seen = {}
    for body, digest in sections:
        if digest not in seen:
            seen[digest] = body
    return list(seen.values()), len(sections), excluded


def describe(vals):
    vals = sorted(vals)
    if not vals:
        return {}
    return {"n": len(vals), "min": round(vals[0], 3),
            "p05": tm.pct(vals, .05), "p25": tm.pct(vals, .25),
            "p50": tm.pct(vals, .50), "p75": tm.pct(vals, .75),
            "p95": tm.pct(vals, .95), "max": round(vals[-1], 3),
            "mean": round(sum(vals) / float(len(vals)), 3)}


def pearson(xs, ys):
    n = len(xs)
    if not n or len(ys) != n:
        return None
    mx, my = sum(xs) / float(n), sum(ys) / float(n)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = (sum((x - mx) ** 2 for x in xs) *
           sum((y - my) ** 2 for y in ys)) ** .5
    return round(num / den, 3) if den else None


def audit(label, fp, genre=""):
    chapters, raw, excluded = canonical(load(fp))
    rows = []
    for body in chapters:
        vals = tm.sentence_lengths(body)
        if len(vals) < 20:
            continue
        rows.append({"cv": tm.cv(vals), "p25": tm.pct(vals, .25),
                     "iqr": tm.iqr(vals)})
    cvs = [r["cv"] for r in rows]
    n = len(cvs)
    return {
        "label": label, "genre": genre, "source": fp, "read_only": True,
        "raw_sections": raw, "excluded_sections": excluded,
        "unique_chapters": len(chapters), "chapters_used": n,
        "cv": describe(cvs),
        "p25": describe([r["p25"] for r in rows]),
        "iqr": describe([r["iqr"] for r in rows]),
        "corr_cv_iqr": pearson(cvs, [r["iqr"] for r in rows]),
        "corr_cv_p25": pearson(cvs, [r["p25"] for r in rows]),
        "coverage": {
            "cv_band_0.61_0.70": round(
                sum(1 for c in cvs if .61 <= c <= .70) / float(n) * 100, 1),
            "cv_safe_0.55_0.78": round(
                sum(1 for c in cvs if .55 <= c <= .78) / float(n) * 100, 1),
            "cv_ge_0.66": round(
                sum(1 for c in cvs if c >= .66) / float(n) * 100, 1),
        },
    }


def main():
    out = {"note": "只读人类语料；口径与 C041 c041_cv_calibrate.py 完全一致",
           "sources": []}
    for label, fp, genre in SOURCES:
        if not os.path.isfile(fp):
            raise SystemExit("[fail-closed] 源语料缺失：%s" % fp)
        row = audit(label, fp, genre)
        out["sources"].append(row)
        print("[%s] %s: raw=%d excl=%d uniq=%d used=%d" % (
            genre, label, row["raw_sections"], row["excluded_sections"],
            row["unique_chapters"], row["chapters_used"]))
        for key in ("cv", "p25", "iqr"):
            d = row[key]
            print("  %-4s p25=%s p50=%s p75=%s mean=%s" % (
                key, d["p25"], d["p50"], d["p75"], d["mean"]))
        print("  corr(CV,IQR)=%s corr(CV,P25)=%s coverage=%s" % (
            row["corr_cv_iqr"], row["corr_cv_p25"], row["coverage"]))
    with io.open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("[out]", OUT)


if __name__ == "__main__":
    main()
