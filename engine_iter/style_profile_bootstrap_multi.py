# -*- coding: utf-8 -*-
r"""多部作品 style_profile 候选标定（只读，不写台账、不改门禁）。

用途：从 N 部完本小说逐章实测句长/段长/CV 分位，产出候选分布表供人工裁决。
纪律（C043/C044/C066-ITER）：
1. 逐部标定，不混算——CV 是作品级变量，同为玄幻的两部相差 0.14。
2. 复用 engine/text_metrics 的切句与 pct/cv 口径，段长复用 slop_profile._paragraphs
   口径，避免与门禁口径漂移。
3. 只写候选 JSON 到 --out，绝不写任何项目 04_台账/style_profile.json。
4. 章节切分支持「第N章 / 第一章 / 第0001章」，与输入文件编码自动识别。

用法：
  python style_profile_bootstrap_multi.py \
    --work "斗破苍穹=C:/Users/wumeng/Downloads/斗破苍穹.txt" \
    --work "绝世武神=C:/Users/wumeng/Downloads/绝世武神.txt" \
    --out output/style_profile_candidates.json
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import text_metrics as tm
import slop_profile as sp

CHAPTER_RE = re.compile(
    r"^\s*(?:#{1,4}\s*|\*\*\s*)?第\s*"
    r"([0-9０-９一二三四五六七八九十百千零〇两]+)\s*章", re.M)

CN_DIGIT = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
            "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def _cn_to_int(s):
    """中文数字章号转 int；阿拉伯数字直接转；失败返回 None。"""
    s = s.strip()
    if s.isdigit():
        return int(s)
    if "十" in s:
        left, _, right = s.partition("十")
        tens = CN_DIGIT.get(left, 1) if left else 1
        ones = CN_DIGIT.get(right, 0) if right else 0
        return tens * 10 + ones
    total = 0
    for ch in s:
        if ch not in CN_DIGIT:
            return None
        total = total * 10 + CN_DIGIT[ch]
    return total or None


def decode_text(path):
    """按 utf-8-sig → gb18030 顺序解码，返回 (text, encoding)。"""
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    raise ValueError("编码无法识别（需 UTF-8 或 GB18030）：%s" % path)


def split_chapters(text):
    """切出章节列表 [(章号, 正文)]；无章标记时整篇作为 1 章。"""
    marks = []
    for m in CHAPTER_RE.finditer(text):
        no = _cn_to_int(m.group(1))
        if no is not None:
            marks.append((no, m.start(), m.end()))
    if not marks:
        return [(1, text)]
    out = []
    for i, (no, _start, end) in enumerate(marks):
        stop = marks[i + 1][1] if i + 1 < len(marks) else len(text)
        body = text[end:stop].strip()
        if body:
            out.append((no, body))
    return out


def measure_work(label, path, max_chapters=0):
    """逐章实测，返回该作品的候选统计。"""
    text, enc = decode_text(path)
    chapters = split_chapters(text)
    if max_chapters > 0:
        chapters = chapters[:max_chapters]
    per_chapter = []
    for no, body in chapters:
        prof = tm.profile(body)
        paras = [len(sp.PUNCT.sub("", p)) for p in sp._paragraphs(body)]
        paras = [p for p in paras if p > 0]
        # 语料格式校验：无双换行的连写文件会把整章当成 1 段，段长数值失真。
        # 判据：每章段数应 ≥ 句数的 10%；否则段长标 None，不输出假数值。
        para_ok = bool(paras) and len(paras) >= max(1, prof["n_sent"] * 0.1)
        per_chapter.append({
            "chapter": no,
            "chars": len(body),
            "sentence_p50": prof["p50"],
            "sentence_p25": prof["p25"],
            "sentence_p75": prof["p75"],
            "sentence_iqr": prof["iqr"],
            "sentence_cv": prof["cv"],
            "paragraph_p50": tm.pct(paras, .5) if para_ok else None,
            "paragraph_cv": tm.cv(paras) if para_ok else None,
            "paragraph_count": len(paras),
            "sentence_count": prof["n_sent"],
            "paragraph_format_ok": para_ok,
        })
    if not per_chapter:
        raise ValueError("未解析到任何章节：%s" % path)
    para_vals = [c["paragraph_p50"] for c in per_chapter
                 if c["paragraph_p50"] is not None]
    return {
        "label": label,
        "path": os.path.abspath(path),
        "encoding": enc,
        "chapters_used": len(chapters),
        "total_chars": sum(c["chars"] for c in per_chapter),
        "paragraph_format_ok_chapters": len(para_vals),
        "aggregate": {
            "sentence_p50": tm.pct([c["sentence_p50"] for c in per_chapter], .5),
            "sentence_p25_median": tm.pct([c["sentence_p25"] for c in per_chapter], .5),
            "sentence_p75_median": tm.pct([c["sentence_p75"] for c in per_chapter], .5),
            "sentence_cv_p05": tm.pct([c["sentence_cv"] for c in per_chapter], .05),
            "sentence_cv_p25": tm.pct([c["sentence_cv"] for c in per_chapter], .25),
            "sentence_cv_p50": tm.pct([c["sentence_cv"] for c in per_chapter], .5),
            "sentence_cv_p75": tm.pct([c["sentence_cv"] for c in per_chapter], .75),
            "sentence_cv_p95": tm.pct([c["sentence_cv"] for c in per_chapter], .95),
            "paragraph_p50": tm.pct(para_vals, .5) if para_vals else None,
        },
        "per_chapter": per_chapter,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", action="append", required=True,
                    help="作品名=绝对路径，可多次；如 --work 斗破苍穹=C:/x.txt")
    ap.add_argument("--out", required=True, help="候选 JSON 输出路径")
    ap.add_argument("--max-chapters", type=int, default=0,
                    help="每部最多取前 N 章（0=全部）")
    args = ap.parse_args()

    works = []
    for item in args.work:
        if "=" not in item:
            print("[错误] --work 格式应为 作品名=路径：%s" % item)
            return 2
        label, path = item.split("=", 1)
        works.append((label.strip(), path.strip()))

    results = []
    for label, path in works:
        if not os.path.isfile(path):
            print("[错误] 文件不存在：%s" % path)
            return 2
        try:
            r = measure_work(label, path, args.max_chapters)
        except (OSError, ValueError) as ex:
            print("[错误] %s：%s" % (label, ex))
            return 2
        results.append(r)
        a = r["aggregate"]
        bad_para = sum(1 for c in r["per_chapter"]
                       if not c["paragraph_format_ok"])
        para_txt = ("%.1f" % a["paragraph_p50"]) if a["paragraph_p50"] is not None else "不可测"
        print("[标定] %s：%d 章 / %d 字 ｜ 句长p50=%.1f 段长p50=%s "
              "CV p50=%.3f [%.3f,%.3f]%s" % (
                  label, r["chapters_used"], r["total_chars"],
                  a["sentence_p50"], para_txt,
                  a["sentence_cv_p50"], a["sentence_cv_p05"],
                  a["sentence_cv_p95"],
                  (" ｜ 段落格式异常 %d 章（连写无双换行，段长不可用）" % bad_para)
                  if bad_para else ""))

    payload = {
        "purpose": "style_profile 多部候选标定；只读产出，不写台账、不改门禁",
        "discipline": "逐部标定不混算；CV 是作品级变量；口径 engine/text_metrics",
        "works": results,
    }
    out = os.path.abspath(args.out)
    parent = os.path.dirname(out)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    with io.open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print("[产出] %s" % out)
    print("[警告] 候选仅供裁决：禁止直接复制进任何项目 04_台账/style_profile.json；"
          "启用须走变更登记与门禁复核。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
