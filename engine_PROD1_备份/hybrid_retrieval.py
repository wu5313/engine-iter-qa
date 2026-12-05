# -*- coding: utf-8 -*-
"""hybrid_retrieval.py — 三路混合检索 + RRF 融合（MoE-K8AI A/2.0）

融合 NWM（arXiv 2607.05577）"查询条件混合检索"思想，零依赖实现：
  路1 BM25：字符 n-gram 精确词法召回（替代 retrieval.py 的裸 TF-IDF）
  路2 语义向量：semantic_vector 余弦召回（零依赖降级实现）
  路3 图谱邻接：temporal_kg 1-hop 扩展（图未建时显式标注未执行，不静默）

融合：RRF（Reciprocal Rank Fusion）score = Σ w_r / (k + rank_r)
  k=60 为标准值；w_r 由写作意图（action/introspection）调整：
  动感场景重图谱，内省场景重向量与摘要——对齐建议书 4.2"图谱不是万能"。

**能力边界（对抗式声明）**：
- 图谱路未建立 temporal_kg.json 时，该路显式返回 "graph_route_skipped"，不伪造命中。
- RRF 只做候选重排，不做唯一事实判定；确定性事实仍走 ledger。
- 语义路是词法向量降级实现，同义改写召回不到（见 semantic_vector）。

用法：
  python hybrid_retrieval.py query --index <向量索引> --body-dir <正文目录> \
      --query "灯油旧语" --chapter 118 --intent action
"""
import argparse
import glob
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict

from semantic_vector import tokenize, vectorize, cosine, search as vector_search

K1 = 1.5
B = 0.75
DEFAULT_RRF_K = 60
DEFAULT_WEIGHTS = {
    "action": {"bm25": 1.0, "vector": 0.7, "graph": 1.4},
    "introspection": {"bm25": 0.8, "vector": 1.3, "graph": 0.6},
    "default": {"bm25": 1.0, "vector": 1.0, "graph": 1.0},
}
INTENT_KEYWORDS = {
    "action": ["战斗", "对决", "斩杀", "追逐", "逃离", "突围"],
    "introspection": ["回想", "沉思", "自问", "心魔", "顿悟", "独白"],
}


def detect_intent(query, override=""):
    """按关键词判定写作意图；override 非空则优先。返回 action/introspection/default。"""
    if override in ("action", "introspection", "default"):
        return override
    for intent, words in INTENT_KEYWORDS.items():
        if any(w in (query or "") for w in words):
            return intent
    return "default"


def build_bm25(body_dir, pattern="第*章*.md", ngram=2):
    """构建 BM25 索引：{docs, df, avg_len, idf}。纯标准库。"""
    files = sorted(glob.glob(os.path.join(body_dir, pattern)))
    docs, df = [], defaultdict(int)
    for fp in files:
        m = re.search(r"第(\d+)章", os.path.basename(fp))
        if not m:
            continue
        try:
            with open(fp, encoding="utf-8-sig") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError):
            continue
        toks = tokenize(text, ngram)
        tf = Counter(toks)
        for t in tf:
            df[t] += 1
        docs.append({"chapter": int(m.group(1)), "file": os.path.basename(fp),
                     "len": len(toks), "tf": dict(tf)})
    n = len(docs) or 1
    if not docs:
        # fail-closed：0 章索引会让 BM25 路静默空转，必须显式告警
        import sys
        print("[BM25] 未索引到任何章节：pattern=%s 目录=%s。"
              "文件须含「第N章」字样；否则该路不产生召回。"
              % (pattern, body_dir), file=sys.stderr)
    avg = sum(d["len"] for d in docs) / n
    idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5))
           for t, d in df.items()}
    return {"docs": docs, "idf": idf, "avg_len": avg or 1, "ngram": ngram}


def bm25_search(index, query, top=8, exclude_chapter=0, chapter_safe=False):
    """BM25 打分召回。

    chapter_safe=True 时只召回章号 < exclude_chapter 的内容——
    写第 8 章绝不能读到第 100 章，否则自动接线 = 自动剧透。
    """
    qt = tokenize(query, index.get("ngram", 2))
    if not qt:
        return []
    avg = index.get("avg_len", 1)
    n = len(index.get("docs", []))
    out = []
    for d in index["docs"]:
        if chapter_safe:
            if exclude_chapter and d["chapter"] >= exclude_chapter:
                continue  # 当前章与所有未来章一律排除
        elif d["chapter"] == exclude_chapter:
            continue
        score = 0.0
        for t in set(qt):
            tf = d["tf"].get(t, 0)
            if not tf:
                continue
            idf = index["idf"].get(t, 0.0)
            denom = tf + K1 * (1 - B + B * d["len"] / avg)
            score += idf * (tf * (K1 + 1)) / denom if denom else 0.0
        if score > 0:
            out.append({"chapter": d["chapter"], "file": d["file"],
                        "score": round(score, 4), "route": "bm25"})
    out.sort(key=lambda x: -x["score"])
    return out[:top]


# 图谱语义匹配权重：字面重合为主，规则同义词为辅。
# Q2 结论：字面重合精确率高、语义匹配召回率高，二者不是二选一而是加权融合。
GRAPH_LITERAL_WEIGHT = 1.0
GRAPH_SEMANTIC_WEIGHT = 0.7


def _synonym_expansion(query, synonym_groups):
    """用可审计的规则同义词表做查询扩展（不用不可靠的统计扩展）。

    复用 auto_boundary.SYNONYM_GROUPS——同一张表已服务辐射同步 39 类修复，
    语义口径一致，避免两套同义词表互相打架。
    """
    expansions = []
    for canon, variants in synonym_groups:
        if canon in query:
            expansions.extend(variants)
        for v in variants:
            if v in query:
                expansions.append(canon)
    return expansions


def graph_search(kg_path, query, top=8, chapter=0, max_hop=1,
                 synonym_groups=None):
    """图谱路：字面重合 + 规则同义词语义匹配，双通道加权。

    - 字面通道：查询 n-gram 与边 subject/object 重合（精确率高）
    - 语义通道：同义词表扩展后的 n-gram 重合（召回率高，可审计）
    图不存在返回 skipped；两通道均无命中返回 empty，不伪造。
    """
    if not kg_path or not os.path.exists(kg_path):
        return [], "graph_route_skipped"
    try:
        with open(kg_path, encoding="utf-8") as f:
            kg = json.load(f)
    except (OSError, ValueError):
        return [], "graph_route_unreadable"

    if synonym_groups is None:
        try:
            from auto_boundary import SYNONYM_GROUPS as synonym_groups
        except (ImportError, ValueError):
            synonym_groups = []
    syn_terms = _synonym_expansion(query or "", synonym_groups)

    edges = kg.get("edges", [])
    qgrams = set(tokenize(query, 2))
    syngrams = set()
    for t in syn_terms:
        syngrams |= set(tokenize(t, 2))
    if not qgrams and not syngrams:
        return [], "graph_route_empty"

    hits = defaultdict(float)
    hit_kind = defaultdict(set)
    for e in edges:
        va = e.get("valid_at") or 0
        vi = e.get("invalid_at")
        if chapter and (va > chapter or (vi and vi < chapter)):
            continue  # chapter-safe：不引入未来/已失效事实
        text = "%s %s" % (e.get("subject", ""), e.get("object", ""))
        # 边文本同时生成 1-gram 与 2-gram：单字查询'死'需匹配边文本'殁'
        # 只切 2-gram 时"爷殁"里没有独立的"殁"，语义通道恒不命中。
        grams = set(tokenize(text, 2)) | set(tokenize(text, 1))
        lit = len(qgrams & grams) / len(qgrams) if qgrams else 0.0
        sem = len(syngrams & grams) / len(syngrams) if syngrams else 0.0
        if lit <= 0 and sem <= 0:
            continue
        score = GRAPH_LITERAL_WEIGHT * lit + GRAPH_SEMANTIC_WEIGHT * sem
        src = e.get("source_chapter") or va
        hits[src] = max(hits[src], score)
        if lit > 0:
            hit_kind[src].add("literal")
        if sem > 0:
            hit_kind[src].add("semantic")

    out = [{"chapter": ch, "file": "", "score": round(s, 4),
            "route": "graph", "match_kind": sorted(hit_kind[ch])}
           for ch, s in sorted(hits.items(), key=lambda x: -x[1])[:top]]
    return out, ("graph_route_ok" if out else "graph_route_empty")


def rrf_fuse(routes, weights=None, k=DEFAULT_RRF_K, top=8):
    """RRF 融合：score = Σ w_r / (k + rank_r)。rank 从 1 起。"""
    weights = weights or DEFAULT_WEIGHTS["default"]
    acc = defaultdict(float)
    detail = defaultdict(dict)
    for name, items in routes.items():
        w = weights.get(name, 1.0)
        for rank, item in enumerate(items, 1):
            ch = item["chapter"]
            acc[ch] += w / (k + rank)
            detail[ch][name] = {"rank": rank, "raw": item.get("score")}
    out = []
    for ch, score in acc.items():
        files = set()
        for items in routes.values():
            for it in items:
                if it["chapter"] == ch and it.get("file"):
                    files.add(it["file"])
        out.append({"chapter": ch, "file": "/".join(sorted(files)),
                    "rrf_score": round(score, 6), "route_scores": dict(detail[ch])})
    out.sort(key=lambda x: -x["rrf_score"])
    return out[:top]


def hybrid_query(bm25_index, vec_index, query, chapter=0, intent="default",
                 kg_path=None, top=8, rrf_k=DEFAULT_RRF_K, weights=None,
                 chapter_safe=True):
    """完整三路查询。返回 (结果列表, 元信息含未执行路段)。

    chapter_safe 默认 True：只召回章号 < chapter 的内容。写第 N 章时绝不能
    读到第 N 章及之后的内容——否则三路检索一旦自动接线就等于自动剧透。
    """
    w = weights or DEFAULT_WEIGHTS.get(intent, DEFAULT_WEIGHTS["default"])
    r_bm = bm25_search(bm25_index, query, top=top, exclude_chapter=chapter,
                       chapter_safe=chapter_safe)
    r_vec = vector_search(vec_index, query, top=top, exclude_chapter=chapter,
                          chapter_safe=chapter_safe)
    r_graph, graph_status = graph_search(kg_path, query, top=top, chapter=chapter)
    routes = {"bm25": r_bm, "vector": r_vec, "graph": r_graph}
    fused = rrf_fuse(routes, weights=w, k=rrf_k, top=top)
    meta = {
        "intent": intent,
        "weights": w,
        "route_counts": {k: len(v) for k, v in routes.items()},
        "graph_status": graph_status,
        "chapter_safe": chapter_safe,
        "max_chapter_exclusive": chapter if chapter_safe else 0,
        "note": "三路均为候选召回；语义路为零依赖降级实现，事实以台账为准。",
    }
    return fused, meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["build", "query"])
    ap.add_argument("--body-dir", help="build：正文目录")
    ap.add_argument("--index", help="query：向量索引 JSON")
    ap.add_argument("--bm25-index", help="query：BM25 索引 JSON（不传则现场构建）")
    ap.add_argument("--query", help="query：查询词")
    ap.add_argument("--chapter", type=int, default=0)
    ap.add_argument("--intent", default="")
    ap.add_argument("--kg", help="temporal_kg.json 路径")
    ap.add_argument("--no-chapter-safe", action="store_true",
                    help="关闭章安全（仅诊断用；默认只召回章号 < --chapter 的内容）")
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--out", help="build：BM25 索引输出")
    args = ap.parse_args()
    if args.action == "build":
        if not args.body_dir or not args.out:
            ap.error("build 需要 --body-dir 和 --out")
        idx = build_bm25(args.body_dir)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(idx, f, ensure_ascii=False)
        print("BM25 索引完成：%d 章 → %s" % (len(idx["docs"]), args.out))
    else:
        if not args.index or not args.query:
            ap.error("query 需要 --index 和 --query")
        vec = json.load(open(args.index, encoding="utf-8"))
        bm = (json.load(open(args.bm25_index, encoding="utf-8"))
              if args.bm25_index and os.path.exists(args.bm25_index)
              else build_bm25(os.path.dirname(args.index) or "."))
        # 读取 A/2.0 配置：RRF k、top_k、意图权重与关键词均由 config 驱动
        import k8_config
        k8 = k8_config.load()
        global INTENT_KEYWORDS
        INTENT_KEYWORDS = k8["intent_keywords"] or INTENT_KEYWORDS
        top = args.top if args.top != 8 else k8["hybrid_top_k"]
        intent = detect_intent(args.query, args.intent)
        fused, meta = hybrid_query(
            bm, vec, args.query, args.chapter, intent, args.kg, top,
            k8["hybrid_rrf_k"], k8["hybrid_route_weights"].get(intent),
            chapter_safe=not args.no_chapter_safe)
        print("意图：%s ｜ 权重：%s ｜ 图谱路：%s ｜ 章安全：%s（章号<%d）" % (
            intent, meta["weights"], meta["graph_status"],
            "开" if meta["chapter_safe"] else "关", args.chapter))
        print("各路命中：%s" % meta["route_counts"])
        for r in fused:
            print("C%03d  rrf=%.6f  %s" % (
                r["chapter"], r["rrf_score"], r["file"]))
        if not fused:
            print("（无命中）")


if __name__ == "__main__":
    main()
