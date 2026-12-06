# -*- coding: utf-8 -*-
"""k8_config.py — MoE-K8AI A/2.0 配置加载器（零第三方依赖）

集中读取 A/2.0 新增配置段，让每个键都有真实代码消费点，
避免"设了不生效"的静默失效。各模块通过 load() 取值，不各自散读 config。

第一性原理：配置的价值在于被消费。一个没有读取点的参数是死参数，
比没有这个参数更危险——它让人以为能力已启用。
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def load(config_path=None):
    """加载 config.json，返回解析后的 A/2.0 参数字典。"""
    path = config_path or os.path.join(HERE, "config.json")
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    semantic = cfg.get("semantic_vector") or {}
    hybrid = cfg.get("hybrid_retrieval") or {}
    temporal = cfg.get("temporal_kg") or {}
    transition = cfg.get("transition") or {}

    return {
        "version": (cfg.get("meta") or {}).get("version", ""),
        "product": (cfg.get("meta") or {}).get("name", ""),
        "semantic_enabled": bool(semantic.get("enabled", True)),
        "semantic_ngram": int(semantic.get("ngram", 2)),
        "semantic_top_k": int(semantic.get("top_k", 5)),
        "semantic_min_similarity": float(semantic.get("min_similarity", 0.02)),
        "hybrid_enabled": bool(hybrid.get("enabled", True)),
        "hybrid_rrf_k": int(hybrid.get("rrf_k", 60)),
        "hybrid_top_k": int(hybrid.get("top_k", 8)),
        "hybrid_route_weights": {
            "action": {
                "bm25": float((hybrid.get("route_weights") or {}).get("action", {}).get("bm25", 1.0)),
                "vector": float((hybrid.get("route_weights") or {}).get("action", {}).get("vector", 0.7)),
                "graph": float((hybrid.get("route_weights") or {}).get("action", {}).get("graph", 1.4)),
            },
            "introspection": {
                "bm25": float((hybrid.get("route_weights") or {}).get("introspection", {}).get("bm25", 0.8)),
                "vector": float((hybrid.get("route_weights") or {}).get("introspection", {}).get("vector", 1.3)),
                "graph": float((hybrid.get("route_weights") or {}).get("introspection", {}).get("graph", 0.6)),
            },
            "default": {
                "bm25": float((hybrid.get("route_weights") or {}).get("default", {}).get("bm25", 1.0)),
                "vector": float((hybrid.get("route_weights") or {}).get("default", {}).get("vector", 1.0)),
                "graph": float((hybrid.get("route_weights") or {}).get("default", {}).get("graph", 1.0)),
            },
        },
        "intent_keywords": {
            "action": list((hybrid.get("intent_keywords") or {}).get("action", [])),
            "introspection": list((hybrid.get("intent_keywords") or {}).get("introspection", [])),
        },
        "temporal_enabled": bool(temporal.get("enabled", True)),
        "temporal_store": str(temporal.get("store", "temporal_kg.json")),
        "temporal_max_hop": int(temporal.get("max_hop", 2)),
        # C137 DEF-C135-05：删除 transition_enabled 冗余副本——该键从未被任何
        # 生产模块消费，而原始 config.transition.enabled 已由 run_pipeline.py
        # 直接读取（单一真相源）。保留副本只会制造「设了不生效」的假象。
        "transition_block_on_forbidden": bool(transition.get("block_on_forbidden", True)),
    }


if __name__ == "__main__":
    p = load()
    print("产品：%s %s" % (p["product"], p["version"]))
    print("语义向量：ngram=%d top_k=%d min_sim=%.3f（稀疏向量，无固定维度）" % (
        p["semantic_ngram"], p["semantic_top_k"], p["semantic_min_similarity"]))
    print("混合检索：RRF k=%d top_k=%d" % (
        p["hybrid_rrf_k"], p["hybrid_top_k"]))
    print("时序图谱：store=%s max_hop=%d" % (
        p["temporal_store"], p["temporal_max_hop"]))
    print("场景约束：block_on_forbidden=%s" % p["transition_block_on_forbidden"])
