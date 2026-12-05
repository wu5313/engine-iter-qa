# -*- coding: utf-8 -*-
"""retrieval.py — 轻量原文检索（零第三方依赖）

解决的问题：伏笔回收时找到埋设章的**原文措辞**，让回收与埋设严格呼应。
体系内已明确边界：RAG 擅长找相似段落，不擅长确认唯一事实——
确定性事实仍走台账，本模块只做「原文呼应」与「前文复用」两类查询。

实现：字符 n-gram 倒排索引 + TF-IDF 打分，纯标准库。
中文无需分词（用 2-gram / 3-gram 切分），避免引入 jieba 等依赖。

用法：
  python retrieval.py build --body-dir <正文目录> --out <索引json>
  python retrieval.py search --index <索引json> --query "灯油 留锋 旧语" --top 5
  python retrieval.py recall --index <索引json> --hint <表层提示> --chapter N --top 3
"""
import argparse
import glob
import json
import os
import re
from collections import defaultdict

GRAM = 2
STOP = set("的了是在和与有个不这他那我你为对中就都而及与之其")


def tokenize(text):
    """中文字符 n-gram + 英文数字词，去停用字。"""
    text = re.sub(r"\s+", "", text or "")
    tokens = []
    for ch in text:
        if ch in STOP:
            continue
    # 连续中文串切 n-gram
    for seg in re.findall(r"[\u4e00-\u9fa5]{2,}", text):
        seg = "".join(c for c in seg if c not in STOP)
        for i in range(len(seg) - GRAM + 1):
            tokens.append(seg[i:i + GRAM])
    for w in re.findall(r"[A-Za-z0-9]{2,}", text):
        tokens.append(w.lower())
    return tokens


def build_index(body_dir, pattern="第*章_*.md"):
    """索引每章正文，返回 {docs, df, avg_len}。"""
    docs = []
    df = defaultdict(int)
    files = sorted(glob.glob(os.path.join(body_dir, pattern)))
    for fp in files:
        m = re.search(r"第(\d+)章", os.path.basename(fp))
        if not m:
            continue
        text = open(fp, encoding="utf-8-sig").read()
        toks = tokenize(text)
        tf = defaultdict(int)
        for t in toks:
            tf[t] += 1
        for t in tf:
            df[t] += 1
        docs.append({"chapter": int(m.group(1)), "file": os.path.basename(fp),
                     "tokens": len(toks), "tf": dict(tf)})
    return {"docs": docs, "df": dict(df),
            "avg_len": sum(d["tokens"] for d in docs) / len(docs) if docs else 1}


def _score(query_tokens, doc, idx, exclude_chapter=0):
    """TF-IDF 打分；exclude_chapter 用于排除当前章自身。"""
    if doc["chapter"] == exclude_chapter:
        return 0.0
    import math
    n = len(idx["docs"])
    total = sum(idx["df"].values()) or 1
    s = 0.0
    for t in set(query_tokens):
        if t not in doc["tf"]:
            continue
        tf = doc["tf"][t]
        idf = math.log(1 + n / (1 + idx["df"].get(t, 0)))
        s += (1 + math.log(tf)) * idf
    return s / max(1, doc["tokens"] ** 0.5)


def search(index, query, top=5, exclude_chapter=0):
    qt = tokenize(query)
    if not qt:
        return []
    scored = [(_score(qt, d, index, exclude_chapter), d) for d in index["docs"]]
    scored = [(s, d) for s, d in scored if s > 0]
    scored.sort(key=lambda x: -x[0])
    out = []
    for s, d in scored[:top]:
        out.append({"chapter": d["chapter"], "file": d["file"], "score": round(s, 3)})
    return out


def recall(index, hint, chapter, top=3):
    """伏笔回收专用：按表层提示找埋设章原文候选，排除当前章。"""
    return search(index, hint, top=top, exclude_chapter=chapter)


def excerpt(fp, query, width=60):
    """从文件中取与 query 最相关的原文片段。"""
    text = open(fp, encoding="utf-8-sig").read()
    qt = tokenize(query)
    best, best_i, best_n = -1, 0, 0
    for i in range(0, len(text) - width, max(1, width // 2)):
        seg = text[i:i + width * 2]
        hit = sum(1 for t in qt if t in seg)
        if hit > best:
            best, best_i, best_n = hit, i, hit
    if best <= 0:
        return text[:width]
    return text[max(0, best_i - width // 2):best_i + width].replace("\n", " ")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["build", "search", "recall"])
    ap.add_argument("--body-dir", help="build：正文目录")
    ap.add_argument("--index", help="search/recall：索引 JSON")
    ap.add_argument("--query", help="search：查询词")
    ap.add_argument("--hint", help="recall：伏笔表层提示")
    ap.add_argument("--chapter", type=int, default=0, help="recall：当前章号（排除自身）")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--out", help="build：索引输出路径")
    args = ap.parse_args()

    if args.action == "build":
        if not args.body_dir or not args.out:
            ap.error("build 需要 --body-dir 和 --out")
        idx = build_index(args.body_dir)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(idx, f, ensure_ascii=False)
        print("索引完成：%d 章，%d 个词项 → %s" % (
            len(idx["docs"]), len(idx["df"]), args.out))
    else:
        if not args.index:
            ap.error("需要 --index")
        idx = json.load(open(args.index, encoding="utf-8"))
        if args.action == "search":
            rs = search(idx, args.query or "", top=args.top)
        else:
            rs = recall(idx, args.hint or "", args.chapter, top=args.top)
        for r in rs:
            print("C%03d  score=%.3f  %s" % (r["chapter"], r["score"], r["file"]))


if __name__ == "__main__":
    main()
