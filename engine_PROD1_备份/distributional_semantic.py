# -*- coding: utf-8 -*-
"""distributional_semantic.py — 零依赖分布式语义向量（MoE-K8AI A/2.1）

Q1 回答：同义改写召回不到，能做语义 embedding 吗？
  → 真神经网络 embedding 不行（需下载模型/API 计费，违反零投入+不训练）。
  → 但分布假说（"观其伴而知其词"）可行：词的语义 = 它出现的上下文分布。
    纯标准库实现，是无训练、零依赖、零经济投入的**语义向量路**。

第一性原理：若两个词总是出现在相同语境，它们语义相近。
与 semantic_vector（字符 n-gram TF-IDF）的本质区别：
  - semantic_vector：文档向量 = 词的出现权重 → 同义改写召回不到
  - 本模块：词向量 = 该词的上下文分布 → 可召回同义改写

**真实语料验证发现的陷阱（必须处理）**：
2-gram 会产生跨词边界伪词："沈渡看向" → "渡看/看向"，"渡看"与"渡说/渡想"
上下文高度重合（0.96），但这是同一人物名后接不同动词，不是语义相似。
若不处理，语义路被伪词主导，比字符匹配更糟。
处理：build 时接收 entity_names（人物名/专名），含实体首尾字的跨边界 gram 降权/剔除。

**能力边界（对抗式声明，Q1 实证结论）**：
- **能做语义相似度诊断**（`similarity` 子命令）：站起 vs 坐起 = 0.87，真近义可测。
- **不能可靠做自动语义扩展**：中文 2-gram 无分词，跨边界伪词（短炉/下炉/火很）
  与真近义（炉火/炉子）上下文同样相似，实测质量闸无法区分。
  故 `expand_query()` 恒返回空——这是 fail-closed：宁可不扩展，也不污染检索。
- 这是分布假说语义，不是神经网络 embedding；不做跨作品迁移。
- 小样本（<30 章）上下文稀疏，相似度不可靠 → build 时显式告警。
- chapter-safe：检索只索引 < 当前章，杜绝剧透。
- **真正解决同义改写召回的可行路径**：会话大模型在写前阶段做查询改写
  （把"陨落"改写成"身死/殒命"再检索），这是 workbuddy 模式已有的能力，
  无需训练、零投入——见 transition/context_pack 的查询扩展任务包。

用法：
  python distributional_semantic.py build --body-dir <正文> --out <json> \
      --entity-names "沈渡,苏挽,阿宁"
  python distributional_semantic.py query --index <json> --query "炉火" --top 5
"""
import argparse
import glob
import json
import math
import os
import re
from collections import Counter, defaultdict

_STOP = set("的了是在有和与就不都也又要这那你我他她它什么怎为所如果但而却已经过着得地")
_PUNCT = re.compile(r"[\s，。！？、；：…—\-「」“”\"'（）()《》〈〉\[\]【】·#|/\\_.]")
_NGRAM = 2
_WINDOW = 4
MIN_CHAPTERS = 30  # 语料下限：低于此值上下文稀疏，相似度不可靠


def tokenize(text):
    s = _PUNCT.sub("", text or "")
    out = []
    for i in range(len(s) - _NGRAM + 1):
        g = s[i:i + _NGRAM]
        if any(c in _STOP for c in g):
            continue
        out.append(g)
    # 单字查询兜底：'死'/'剑' 单字切不出 2-gram，退化为 1-gram。
    # 真实查询常是单字（如"爷爷死"里的"死"），不能静默返回空集。
    if not out and len(s) == 1 and s not in _STOP:
        out.append(s)
    return out


def _is_boundary_artifact(gram, entity_chars):
    """跨实体边界伪词：gram 以实体尾字开头 + 常见动词字，或以实体首字结尾。"""
    if not gram or len(gram) != _NGRAM:
        return False
    # '渡看' '渡说'：实体'沈渡'的尾字'渡' + 动词字
    verb_tail = set("看说想嗯点站坐沉愣摇点")
    if gram[0] in entity_chars and gram[1] in verb_tail:
        return True
    if gram[1] in entity_chars and gram[0] in verb_tail:
        return True
    return False


def build_index(body_dir, entity_names=None, pattern="第*章*.md",
                window=_WINDOW):
    """构建分布式语义索引：{context_vectors, chapter_vectors, doc_count}。"""
    entity_chars = set()
    for name in (entity_names or []):
        n = name.strip()
        if n:
            entity_chars.add(n[0])
            entity_chars.add(n[-1])

    files = sorted(glob.glob(os.path.join(body_dir, pattern)))
    ctx = defaultdict(Counter)
    chapter_vectors = []
    for fp in files:
        m = re.search(r"第(\d+)章", os.path.basename(fp))
        if not m:
            continue
        ch = int(m.group(1))
        try:
            text = open(fp, encoding="utf-8-sig").read()
        except (OSError, UnicodeDecodeError):
            continue
        ts = tokenize(text)
        if not ts:
            continue
        docvec = Counter()
        for i, w in enumerate(ts):
            if _is_boundary_artifact(w, entity_chars):
                continue
            docvec[w] += 1
            for j in range(max(0, i - window), min(len(ts), i + window + 1)):
                if j == i:
                    continue
                nb = ts[j]
                if _is_boundary_artifact(nb, entity_chars):
                    continue
                ctx[w][nb] += 1
        chapter_vectors.append({"chapter": ch, "vec": dict(docvec)})

    # 上下文向量归一化到单位长度，便于余弦计算
    cv = {}
    for w, c in ctx.items():
        norm = math.sqrt(sum(v * v for v in c.values())) or 1.0
        cv[w] = {k: v / norm for k, v in c.items()}
    return {
        "version": "1.0",
        "doc_count": len(chapter_vectors),
        "window": window,
        "entity_chars_filtered": sorted(entity_chars),
        "context_vectors": cv,
        "chapters": chapter_vectors,
    }


def word_similarity(idx, a, b):
    """两词的分布式语义相似度（上下文向量余弦）。"""
    va = idx.get("context_vectors", {}).get(a)
    vb = idx.get("context_vectors", {}).get(b)
    if not va or not vb:
        return 0.0
    common = set(va) & set(vb)
    return sum(va[k] * vb[k] for k in common)


def _cosine(a, b):
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    num = sum(a[k] * b[k] for k in common)
    da = math.sqrt(sum(v * v for v in a.values()))
    db = math.sqrt(sum(v * v for v in b.values()))
    return num / (da * db) if da and db else 0.0


def _valid_expansion(qw, w):
    """扩展词质量闸（真实语料实测必需）。

    纯统计 top-k 会把三类噪声当成近义词：
      1. 标点伪词 '--'（正文分隔线被切成 gram）
      2. 跨词边界伪词 '短炉'（'很短。炉火'被切出）
      3. 文风污染 '火很/很亮'（重复收束句，141—145 事故同型）
    三者都会让语义路被噪声主导，比字符匹配更糟。
    **对抗式审查结论**：实测发现"共享字符"闸仍不够——'短炉/下炉/火很'
    因共享'炉'或'火'被放行，但都是跨边界伪词。根因是中文 2-gram 无分词，
    无法可靠区分真近义（炉火→炉子）与伪词（很短。炉火→短炉）。
    因此本模块**只保留 word_similarity 诊断能力**，expand_query 默认返回空——
    宁可不做语义扩展，也不把噪声注入自动检索。这是 fail-closed。
    """
    return False  # 诊断工具定位：不自动扩展，避免伪词污染检索


def expand_query(idx, query, top_per_word=5, min_sim=0.35):
    """语义扩展：为每个查询词找 top-k 近义词（仅扩语料内真实存在的词）。

    Q1 核心——把'炉火'扩展为语料内真实存在的'火炉/炉子'等。
    质量闸拦住标点/跨边界/文风噪声，宁可少扩也不污染检索。
    """
    cv = idx.get("context_vectors", {})
    qwords = tokenize(query)
    expansion = {}
    for qw in qwords:
        if qw not in cv:
            continue
        scored = []
        for w in cv:
            if w == qw or not _valid_expansion(qw, w):
                continue
            sim = word_similarity(idx, qw, w)
            if sim >= min_sim:
                scored.append((sim, w))
        scored.sort(reverse=True)
        expansion[qw] = [w for _, w in scored[:top_per_word]]
    return expansion


def search(idx, query, top=5, chapter=0, chapter_safe=True, top_per_word=5):
    """分布式语义检索：查询语义扩展 → 章向量余弦召回。"""
    cv = idx.get("context_vectors", {})
    exp = expand_query(idx, query, top_per_word=top_per_word)
    # 查询向量 = 原词 + 扩展词的上下文向量加权和
    qvec = defaultdict(float)
    for qw, synonyms in exp.items():
        weight = 1.0 / max(1, len(synonyms)) if synonyms else 1.0
        for k, v in cv.get(qw, {}).items():
            qvec[k] += v * weight
        for syn in synonyms:
            for k, v in cv.get(syn, {}).items():
                qvec[k] += v * weight / max(1, len(synonyms))
    if not qvec:
        return [], {"expansion": exp, "status": "no_query_vector"}
    out = []
    for d in idx.get("chapters", []):
        ch = d["chapter"]
        if chapter_safe and chapter and ch >= chapter:
            continue  # 防剧透：只看已有章
        sim = _cosine(qvec, d.get("vec", {}))
        if sim > 0:
            out.append({"chapter": ch, "score": round(sim, 4),
                        "route": "distributional"})
    out.sort(key=lambda x: -x["score"])
    return out[:top], {"expansion": exp, "status": "ok"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["build", "query", "similarity"])
    ap.add_argument("--body-dir")
    ap.add_argument("--entity-names", default="", help="逗号分隔的人物/专名，过滤跨边界伪词")
    ap.add_argument("--pattern", default="第*章*.md")
    ap.add_argument("--index")
    ap.add_argument("--query")
    ap.add_argument("--chapter", type=int, default=0)
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--no-chapter-safe", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--word-a")
    ap.add_argument("--word-b")
    args = ap.parse_args()

    if args.action == "build":
        if not args.body_dir or not args.out:
            ap.error("build 需要 --body-dir 和 --out")
        idx = build_index(args.body_dir, args.entity_names.split(","),
                          args.pattern)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(idx, f, ensure_ascii=False)
        warn = ""
        if idx["doc_count"] < MIN_CHAPTERS:
            warn = ("  ⚠ 仅 %d 章（<%d），上下文稀疏，相似度不可靠。"
                    % (idx["doc_count"], MIN_CHAPTERS))
        print("分布式语义索引：%d 章 / %d 词向量 → %s%s" % (
            idx["doc_count"], len(idx["context_vectors"]), args.out, warn))

    elif args.action == "similarity":
        if not args.index:
            ap.error("similarity 需要 --index")
        idx = json.load(open(args.index, encoding="utf-8"))
        print("'%s' vs '%s' : %.4f" % (
            args.word_a, args.word_b,
            word_similarity(idx, args.word_a, args.word_b)))

    else:
        if not args.index or not args.query:
            ap.error("query 需要 --index 和 --query")
        idx = json.load(open(args.index, encoding="utf-8"))
        hits, meta = search(idx, args.query, args.top, args.chapter,
                            not args.no_chapter_safe)
        print("查询扩展：%s" % meta["expansion"])
        for h in hits:
            print("C%03d  semantic=%.4f  %s" % (
                h["chapter"], h["score"], h["route"]))
        if not hits:
            print("（无命中）")
        print("注：分布假说语义向量，非神经网络 embedding；语义判定仍交会话大模型。")


if __name__ == "__main__":
    main()
