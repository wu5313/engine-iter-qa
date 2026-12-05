# -*- coding: utf-8 -*-
"""semantic_vector.py — 零依赖语义向量路（MoE-K8AI A/2.0）

第一性原理：向量检索的价值 = 用低维稠密表示召回"字面不同但语义相关"的候选。
代价的真实来源不是"向量库软件"，而是：
  1. embedding 模型下载（数百 MB）+ 推理框架（torch/onnxruntime）——破坏零依赖；
  2. API embedding 按 token 计费——持续经济投入；
  3. 向量库（FAISS）依赖 numpy + C++ 编译——本机 numpy 不可用。

本项目约束：不训练/不微调/零依赖/零经济投入。三条路全被排除。
故本模块用"字符 n-gram 权重向量 + 余弦相似度"（与 voice.py 同口径）做**候选召回**：
- 不下载模型、不调 API、纯标准库；
- 吸纳 voice._cosine 已在 272 条回归中验收的余弦口径；
- 用 TF-IDF 权重替代裸词频，抑制"的/了/是"类高频字主导向量。

**能力边界（对抗式声明，必须显式）**：
- 本路是"确定性词法向量路"，不是语义 embedding。字面不重叠的同义改写（陨落→身死）召回不到。
- 它只产出**候选召回**，绝不确认唯一事实；确定性事实仍走 ledger 8 表。
- 真正的语义判定由会话大模型在任务包阶段完成（workbuddy 模式）。
- 因此本模块不得被描述为"实现了 vector embedding"——它是零依赖降级实现。

用法：
  python semantic_vector.py build --body-dir <正文目录> --out <索引json>
  python semantic_vector.py query --index <索引json> --query "灯油旧语" --top 5
"""
import argparse
import glob
import json
import math
import os
import re
from collections import Counter, defaultdict

# 与 voice._tokens 同口径：二字滑窗 + 标点/虚词剔除。复用而非另起一套，避免口径漂移。
_STOP = set("的了是在有和与就不都也又要这那你我他她它什么怎为所如果但而却已经过着得地")
_PUNCT = re.compile(r"[\s，。！？、；：…—「」“”\"'（）()《》〈〉\[\]【】·]")


def tokenize(text, ngram=2):
    """字符 n-gram 权重向量输入：二字滑窗，剔除虚词与标点。
    ngram=1 用于极短查询的兜底召回。"""
    s = _PUNCT.sub("", text or "")
    out = []
    for i in range(len(s) - ngram + 1):
        g = s[i:i + ngram]
        if any(c in _STOP for c in g):
            continue
        out.append(g)
    # 单字兜底：'死'/'剑' 单字切不出 2-gram，退化为 1-gram，避免静默空召回
    if not out and ngram == 2 and len(s) == 1 and s not in _STOP:
        out.append(s)
    return out


def vectorize(text, idf=None, ngram=2):
    """返回 {gram: tf*idf} 权重向量。idf 由 build 阶段统计提供。"""
    tf = Counter(tokenize(text, ngram))
    vec = {}
    for g, c in tf.items():
        weight = 1.0 + math.log(c)
        if idf:
            weight *= idf.get(g, 1.0)
        vec[g] = weight
    return vec


def cosine(a, b):
    """与 voice._cosine 完全一致的余弦口径（点积 / 模长积）。"""
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    num = sum(a[k] * b[k] for k in common)
    da = math.sqrt(sum(v * v for v in a.values()))
    db = math.sqrt(sum(v * v for v in b.values()))
    return num / (da * db) if da and db else 0.0


def build_index(body_dir, pattern="第*章*.md", ngram=2):
    """索引每章正文，返回含 idf 与逐章向量的 JSON 结构。"""
    files = sorted(glob.glob(os.path.join(body_dir, pattern)))
    docs = []
    df = defaultdict(int)
    for fp in files:
        m = re.search(r"第(\d+)章", os.path.basename(fp))
        if not m:
            continue
        try:
            with open(fp, encoding="utf-8-sig") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError):
            continue
        toks = set(tokenize(text, ngram))
        for t in toks:
            df[t] += 1
        docs.append({
            "chapter": int(m.group(1)),
            "file": os.path.basename(fp),
            "tokens": len(toks),
        })
    n = len(docs) or 1
    if not docs:
        # fail-closed：0 章索引会让后续查询全部静默返回空，必须显式告知
        import sys
        print("[语义向量] 未索引到任何章节：pattern=%s 目录=%s。"
              "文件须含「第N章」字样（如 第0008章_标题.md），否则索引为空。"
              % (pattern, body_dir), file=sys.stderr)
    idf = {g: math.log(1 + n / (1 + d)) for g, d in df.items()}
    # 二次遍历算 TF-IDF 向量（向量较大但零依赖，纯 JSON 存储）
    for d in docs:
        fp = os.path.join(body_dir, d["file"])
        try:
            with open(fp, encoding="utf-8-sig") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError):
            d["vector"] = {}
            continue
        d["vector"] = vectorize(text, idf, ngram)
    return {"ngram": ngram, "doc_count": len(docs),
            "idf": dict(idf), "docs": docs}


def search(index, query, top=5, exclude_chapter=0, min_similarity=0.02,
           idf=None, chapter_safe=False):
    """按余弦相似度召回候选章。idf 不传则用索引内的 idf。

    chapter_safe=True 时只召回章号 < exclude_chapter 的内容（防剧透）。
    """
    idf = idf if idf is not None else index.get("idf", {})
    qv = vectorize(query, idf, index.get("ngram", 2))
    if not qv:
        return []
    out = []
    for d in index.get("docs", []):
        if chapter_safe:
            if exclude_chapter and d["chapter"] >= exclude_chapter:
                continue  # 当前章与所有未来章一律排除
        elif d["chapter"] == exclude_chapter:
            continue
        sim = cosine(qv, d.get("vector", {}))
        if sim < min_similarity:
            continue
        out.append({"chapter": d["chapter"], "file": d["file"],
                    "score": round(sim, 4), "route": "vector"})
    out.sort(key=lambda x: -x["score"])
    return out[:top]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["build", "query"])
    ap.add_argument("--body-dir", help="build：正文目录")
    ap.add_argument("--pattern", default="第*章*.md")
    ap.add_argument("--ngram", type=int, default=2)
    ap.add_argument("--index", help="query：索引 JSON")
    ap.add_argument("--query", help="query：查询词")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--min-similarity", type=float, default=0.02)
    ap.add_argument("--out", help="build：索引输出路径")
    args = ap.parse_args()
    if args.action == "build":
        if not args.body_dir or not args.out:
            ap.error("build 需要 --body-dir 和 --out")
        idx = build_index(args.body_dir, args.pattern, args.ngram)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(idx, f, ensure_ascii=False)
        print("语义向量索引完成：%d 章，%d 个 n-gram → %s" % (
            idx["doc_count"], len(idx["idf"]), args.out))
    else:
        if not args.index:
            ap.error("query 需要 --index")
        idx = json.load(open(args.index, encoding="utf-8"))
        import k8_config
        k8 = k8_config.load()
        ngram = idx.get("ngram", k8["semantic_ngram"])
        if not k8["semantic_enabled"]:
            print("语义向量路已在 config 中禁用；本次查询不执行。")
            return
        top = args.top if args.top != 5 else k8["semantic_top_k"]
        min_sim = (args.min_similarity if args.min_similarity != 0.02
                   else k8["semantic_min_similarity"])
        # 强制索引的 ngram 口径与配置一致（不一致时显式提示）
        if ngram != k8["semantic_ngram"]:
            print("提示：索引 ngram=%d 与配置 %d 不一致，按索引口径查询。" % (
                ngram, k8["semantic_ngram"]))
        for r in search(idx, args.query or "", top=top,
                        min_similarity=min_sim):
            print("C%03d  vector_sim=%.4f  %s" % (
                r["chapter"], r["score"], r["file"]))
        print("注：本路为零依赖降级实现（词法向量），非语义 embedding；"
              "同义改写召回不到属已知边界。")


if __name__ == "__main__":
    main()
