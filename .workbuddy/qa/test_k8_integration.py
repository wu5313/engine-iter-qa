# -*- coding: utf-8 -*-
"""MoE-K8AI A/2.0 融合模块集成测试（零第三方依赖口径）

覆盖：semantic_vector / hybrid_retrieval / temporal_kg / transition /
override_ledger / k8_config。所有测试用临时目录，不触碰作品台账。
"""
import json
import os
import sys

import pytest

ENGINE = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "engine"))
if ENGINE not in sys.path:
    sys.path.insert(0, ENGINE)

import k8_config
import semantic_vector as sv
import hybrid_retrieval as hr
import temporal_kg as tkg
import transition
import override_ledger as ov


def _body(tmp_path, chapters):
    d = tmp_path / "body"
    d.mkdir()
    for ch, text in chapters.items():
        (d / ("第%04d章_测试.md" % ch)).write_text(text, encoding="utf-8")
    return str(d)


# ---------- k8_config ----------

def test_config_loads_product_and_sections():
    p = k8_config.load()
    assert p["product"] == "MoE-K8AI"
    assert p["version"].startswith("A/2")
    assert p["semantic_ngram"] == 2
    assert p["hybrid_rrf_k"] == 60
    assert p["temporal_max_hop"] == 2
    assert p["transition_block_on_forbidden"] is True
    assert set(p["hybrid_route_weights"]) == {"action", "introspection", "default"}


# ---------- semantic_vector ----------

def test_semantic_vector_build_and_query(tmp_path):
    body = _body(tmp_path, {
        1: "少年在炉火旁打铁，铁锤落下火星四溅，他想起爷爷说过的话。",
        2: "她独自坐在窗前沉思，回忆那年夏天的约定，心中五味杂陈。",
        3: "山巅对决，剑光如虹，两人交手三百回合不分胜负。",
    })
    idx = sv.build_index(body)
    assert idx["doc_count"] == 3
    hits = sv.search(idx, "炉火打铁 铁锤", top=3)
    assert hits
    assert all(h["route"] == "vector" for h in hits)


def test_semantic_vector_exclude_chapter_and_threshold(tmp_path):
    body = _body(tmp_path, {1: "铁锤与炉火", 2: "剑光与对决"})
    idx = sv.build_index(body)
    hits = sv.search(idx, "铁锤", top=5, exclude_chapter=1)
    assert all(h["chapter"] != 1 for h in hits)
    strict = sv.search(idx, "铁锤", top=5, min_similarity=0.99)
    assert strict == []


def test_zero_chapter_index_is_explicit(tmp_path, capsys):
    d = tmp_path / "empty"
    d.mkdir()
    (d / "chapter.md").write_text("无章号文件", encoding="utf-8")
    idx = sv.build_index(str(d))
    assert idx["doc_count"] == 0
    err = capsys.readouterr().err
    assert "未索引到任何章节" in err
    bm = hr.build_bm25(str(d))
    assert bm["docs"] == []
    assert "未索引到任何章节" in capsys.readouterr().err


def test_semantic_cosine_matches_voice_formula():
    assert sv.cosine({"a": 1, "b": 2}, {"a": 1, "b": 2}) == pytest.approx(1.0)
    assert sv.cosine({"a": 1}, {"b": 1}) == pytest.approx(0.0)
    assert sv.cosine({}, {"a": 1}) == 0.0


def test_semantic_no_embedding_dependency():
    import ast
    with open(os.path.join(ENGINE, "semantic_vector.py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    for banned in ("numpy", "torch", "sentence_transformers", "faiss"):
        assert banned not in imported


# ---------- hybrid_retrieval ----------

def test_bm25_and_rrf_fusion(tmp_path):
    body = _body(tmp_path, {
        1: "炉火打铁，铁锤落下，火星四溅。",
        2: "山巅对决，剑光如虹，生死一战。",
    })
    bm = hr.build_bm25(body)
    hits = hr.bm25_search(bm, "剑光对决", top=5)
    assert hits
    assert hits[0]["chapter"] == 2
    routes = {"bm25": hits, "vector": [], "graph": []}
    fused = hr.rrf_fuse(routes, k=60, top=5)
    assert fused[0]["chapter"] == hits[0]["chapter"]
    assert "bm25" in fused[0]["route_scores"]


def test_rrf_weights_change_ranking():
    routes = {
        "bm25": [{"chapter": 1, "score": 9, "route": "bm25"}],
        "vector": [{"chapter": 2, "score": 8, "route": "vector"}],
    }
    a = hr.rrf_fuse(routes, weights={"bm25": 5, "vector": 1}, k=60)
    b = hr.rrf_fuse(routes, weights={"bm25": 1, "vector": 5}, k=60)
    assert a[0]["chapter"] == 1
    assert b[0]["chapter"] == 2


def test_intent_detection():
    assert hr.detect_intent("山巅决战斩杀对手") == "action"
    assert hr.detect_intent("他沉思回忆当年") == "introspection"
    assert hr.detect_intent("今天天气不错") == "default"
    assert hr.detect_intent("任意", "action") == "action"


def test_graph_route_skipped_when_absent(tmp_path):
    out, status = hr.graph_search(str(tmp_path / "none.json"), "CHR001", chapter=10)
    assert out == []
    assert status == "graph_route_skipped"


def test_graph_route_partial_query_matches(tmp_path):
    """真实查询只给部分关键词，不得因整串包含过严而空转。"""
    import temporal_kg as tkg
    kgf = str(tmp_path / "kg.json")
    g = tkg.empty_graph()
    tkg.add_edge(g, "EVENT-T030", "发生于", "爷爷殁，筑基，过第一问", 30, 30)
    tkg.save(kgf, g)
    out, status = hr.graph_search(kgf, "爷爷殁 筑基", chapter=145)
    assert status == "graph_route_ok"
    assert out and out[0]["chapter"] == 30
    assert out[0]["score"] == 1.0


def test_graph_semantic_via_synonym_table(tmp_path):
    """Q2：'死'通过规则同义词表命中'殁'，禁用同义词则零命中。"""
    import temporal_kg as tkg
    kgf = str(tmp_path / "kg.json")
    g = tkg.empty_graph()
    tkg.add_edge(g, "E1", "发生于", "爷爷殁，筑基，过第一问", 30, 30)
    tkg.save(kgf, g)
    groups = [("死", ["亡", "殁", "故去"])]
    with_syn, s1 = hr.graph_search(kgf, "死", chapter=100, synonym_groups=groups)
    assert s1 == "graph_route_ok"
    assert with_syn[0]["chapter"] == 30
    assert "semantic" in with_syn[0]["match_kind"]
    without, s2 = hr.graph_search(kgf, "死", chapter=100, synonym_groups=[])
    assert s2 == "graph_route_empty"
    assert without == []


def test_graph_literal_and_semantic_coexist(tmp_path):
    import temporal_kg as tkg
    kgf = str(tmp_path / "kg.json")
    g = tkg.empty_graph()
    tkg.add_edge(g, "E1", "发生于", "爷爷殁，筑基", 30, 30)
    tkg.save(kgf, g)
    groups = [("死", ["殁"])]
    lit, _ = hr.graph_search(kgf, "爷爷殁", chapter=100, synonym_groups=groups)
    sem, _ = hr.graph_search(kgf, "死", chapter=100, synonym_groups=groups)
    assert "literal" in lit[0]["match_kind"]
    assert "semantic" in sem[0]["match_kind"]
    assert lit[0]["score"] > sem[0]["score"]  # 字面精确率高于语义


def test_single_char_query_not_empty():
    import temporal_kg as tkg
    assert tkg.parse_chapter("") == 0
    from semantic_vector import tokenize
    assert tokenize("死", 2) == ["死"]
    assert tokenize("爷爷", 2) == ["爷爷"]


def test_graph_route_chapter_safe(tmp_path):
    import temporal_kg as tkg
    kgf = str(tmp_path / "kg.json")
    g = tkg.empty_graph()
    tkg.add_edge(g, "E1", "发生于", "旧事", 20, 20, invalid_at=25)
    tkg.save(kgf, g)
    assert hr.graph_search(kgf, "旧事", chapter=30)[0] == []
    assert hr.graph_search(kgf, "旧事", chapter=22)[1] == "graph_route_ok"


def test_chapter_safe_blocks_future_spoilers(tmp_path):
    """写第5章时不得召回第10/15章——自动接线若漏此即自动剧透。"""
    body = _body(tmp_path, {
        3: "炉火打铁初学剑",
        10: "山巅对决剑光生死斗决赛",
        15: "夺魁未认决战终局",
    })
    bm = hr.build_bm25(body)
    vec = sv.build_index(body)
    safe, meta = hr.hybrid_query(bm, vec, "剑光生死斗决赛", chapter=5,
                                 chapter_safe=True)
    assert all(r["chapter"] < 5 for r in safe)
    assert meta["chapter_safe"] is True
    assert meta["max_chapter_exclusive"] == 5
    unsafe, _ = hr.hybrid_query(bm, vec, "剑光生死斗决赛", chapter=5,
                                chapter_safe=False)
    assert any(r["chapter"] >= 5 for r in unsafe)


def test_bm25_and_vector_chapter_safe_direct():
    idx = {"docs": [
        {"chapter": 3, "file": "a", "len": 3, "tf": {"剑": 2}},
        {"chapter": 10, "file": "b", "len": 3, "tf": {"剑": 2}},
    ], "idf": {"剑": 1.0}, "avg_len": 3, "ngram": 2}
    assert all(d["chapter"] < 5 for d in hr.bm25_search(
        idx, "剑", chapter_safe=True, exclude_chapter=5))
    vidx = {"docs": [
        {"chapter": 3, "file": "a", "vector": {"剑": 1.0}},
        {"chapter": 10, "file": "b", "vector": {"剑": 1.0}},
    ], "idf": {}, "ngram": 2}
    assert all(d["chapter"] < 5 for d in sv.search(
        vidx, "剑", chapter_safe=True, exclude_chapter=5))


def test_hybrid_query_full(tmp_path):
    body = _body(tmp_path, {1: "炉火打铁", 2: "剑光对决"})
    bm = hr.build_bm25(body)
    vec = sv.build_index(body)
    fused, meta = hr.hybrid_query(bm, vec, "剑光对决", chapter=0,
                                  intent="action", kg_path=None, top=5)
    assert meta["graph_status"] == "graph_route_skipped"
    assert meta["intent"] == "action"
    assert meta["weights"]["graph"] > meta["weights"]["vector"]
    assert isinstance(fused, list)


# ---------- temporal_kg ----------

def test_temporal_kg_chapter_safe(tmp_path):
    g = tkg.empty_graph()
    tkg.add_edge(g, "CHR001", "知晓", "秘密X", valid_at=12, source_chapter=12)
    tkg.add_edge(g, "CHR001", "持有", "钥匙", valid_at=5, invalid_at=10,
                 source_chapter=5)
    before = tkg.query(g, chapter=11, subject="CHR001")
    assert all(e["object"] != "秘密X" for e in before)
    after = tkg.query(g, chapter=30, subject="CHR001")
    assert any(e["object"] == "秘密X" for e in after)
    assert not any(e["object"] == "钥匙" for e in after)  # 已失效


def test_temporal_kg_multi_hop(tmp_path):
    g = tkg.empty_graph()
    tkg.add_edge(g, "CHR001", "知晓", "CHR002", 5, 5)
    tkg.add_edge(g, "CHR002", "持有", "密信", 6, 6)
    hops = tkg.multi_hop(g, chapter=10, start="CHR001", depth=2)
    assert len(hops[1]) == 1
    assert any(e["object"] == "密信" for e in hops[2])


def test_temporal_kg_knowledge_boundary():
    g = tkg.empty_graph()
    tkg.add_edge(g, "CHR001", "知晓", "甲", 3, 3)
    tkg.add_edge(g, "CHR001", "知晓", "乙", 20, 20)
    assert tkg.knowledge_boundary(g, 10, "CHR001") == ["甲"]
    assert set(tkg.knowledge_boundary(g, 25, "CHR001")) == {"甲", "乙"}


def test_parse_chapter_real_world_formats():
    assert tkg.parse_chapter("10-17") == 10
    assert tkg.parse_chapter("第12章") == 12
    assert tkg.parse_chapter("12章") == 12
    assert tkg.parse_chapter("") == 0
    assert tkg.parse_chapter(None) == 0
    assert tkg.parse_chapter("无章号") == 0


def test_import_handles_range_chapter(tmp_path):
    """真实台账出现过 '10-17' 跨章事件，不得抛 ValueError。"""
    led = tmp_path / "04_台账"
    led.mkdir()
    (led / "timeline.csv").write_text(
        "ID,叙事年份,主角修龄,触发事件,章号,可见性\n"
        "EVT001,剑纪,今,跨章大战十至十七章,10-17,known\n",
        encoding="utf-8")
    g = tkg.empty_graph()
    n = tkg.import_ledger(g, str(led))
    assert n == 1
    assert g["edges"][0]["valid_at"] == 10


def test_temporal_kg_import_from_demo_ledger():
    led = os.path.join(ENGINE, "demo", "ledger")
    if not os.path.isdir(led):
        pytest.skip("demo ledger 不存在")
    g = tkg.empty_graph()
    n = tkg.import_ledger(g, led)
    assert n >= 0
    assert isinstance(g["edges"], list)


# ---------- transition ----------

def test_transition_precondition_and_postcondition(tmp_path):
    doc = {"chapter": 8, "scenes": [
        {"scene_id": "S1", "orientation": "action",
         "preconditions": [], "postconditions": ["获得线索L"],
         "forbidden_states": [], "info_gain": "得知线索"},
        {"scene_id": "S2", "orientation": "introspection",
         "preconditions": ["获得线索L"], "postconditions": [],
         "forbidden_states": [], "info_gain": "揭示动机"},
    ]}
    fs = transition.check(doc, ledger_dir="", chapter=8)
    assert not any("前置条件" in f["title"] for f in fs)


def test_transition_unmet_precondition():
    doc = {"scenes": [{"scene_id": "S1", "preconditions": ["凭空条件XYZ"]}]}
    fs = transition.check(doc, ledger_dir="", chapter=1)
    assert any("前置条件" in f["title"] for f in fs)


def test_transition_forbidden_blocking_obey_config():
    doc = {"scenes": [{
        "scene_id": "S1", "postconditions": ["CHR001死亡"],
        "forbidden_states": ["CHR001死亡"],
    }]}
    fs = transition.check(doc, ledger_dir="", chapter=1, block_on_forbidden=True)
    assert any(f["severity"] == "critical" for f in fs)
    soft = transition.check(doc, ledger_dir="", chapter=1, block_on_forbidden=False)
    assert all(f["severity"] != "critical" for f in soft)


def test_transition_orientation_missing_info_gain():
    doc = {"scenes": [{"scene_id": "S1", "orientation": "action"}]}
    fs = transition.check(doc, ledger_dir="", chapter=1)
    assert any("信息增量" in f["title"] for f in fs)


# ---------- override_ledger ----------

def test_override_add_check_apply(tmp_path):
    led = str(tmp_path)
    ov.add(led, "CFG-001", "新规则", 120, "主编", "卷纲第4章", "旧规则")
    acts = ov.active_overrides(led, chapter=130)
    assert acts["CFG-001"] == "新规则"
    assert "CFG-001" not in ov.active_overrides(led, chapter=100)
    valid, history = ov.apply_to_rules(led, 130, ["CFG-001", "CFG-002"])
    assert valid == ["CFG-002"]
    assert "CFG-001" in history[0]


def test_override_append_only(tmp_path):
    led = str(tmp_path)
    a = ov.add(led, "R1", "V1", 5, "A")
    b = ov.add(led, "R1", "V2", 9, "B")
    assert a["编号"] != b["编号"]
    assert len(ov.history(led, "R1")) == 2
    assert ov.active_overrides(led, 10)["R1"] == "V2"  # 后生效覆盖旧值


def test_override_requires_dir(tmp_path):
    with pytest.raises(FileNotFoundError):
        ov.add(str(tmp_path / "nope"), "R1", "V", 1, "A")


def _demo_ledger():
    from ledger import Ledger
    return Ledger(os.path.join(ENGINE, "demo", "ledger"))


def test_context_pack_injects_retrieval_section():
    import context_pack as cp
    cfg = {"quality_rules": {"ban_words": {}, "inject_budget_chars": 80000},
           "context": {"inject_mode": "full"}}
    hits = [{"chapter": 3, "file": "C3.md", "rrf_score": 0.03,
             "route_scores": {"bm25": {"rank": 1}}}]
    meta = {"status": "ok", "graph_status": "graph_route_skipped"}
    pack = cp.build_pack(cfg, _demo_ledger(), {}, 9, "章纲", for_generation=True,
                         retrieval_hits=hits, retrieval_meta=meta)
    titles = [s["title"] for s in pack["sections"]]
    assert any("相关前文定位" in t for t in titles)
    sec = [s for s in pack["sections"] if "相关前文定位" in s["title"]][0]
    assert "C3.md" in sec["text"]
    assert "graph_route_skipped" in sec["text"]


def test_context_pack_reports_retrieval_error():
    import context_pack as cp
    cfg = {"quality_rules": {"ban_words": {}, "inject_budget_chars": 80000},
           "context": {"inject_mode": "full"}}
    pack = cp.build_pack(cfg, _demo_ledger(), {}, 9, "章纲", for_generation=True,
                         retrieval_meta={"status": "error", "reason": "测试故障"})
    sec = [s for s in pack["sections"] if "检索未执行" in s["title"]]
    assert len(sec) == 1
    assert "测试故障" in sec[0]["text"]


def test_auto_retrieve_is_importable():
    import run_pipeline
    assert callable(run_pipeline.auto_retrieve)


def test_distributional_semantic_fail_closed():
    """Q1 结论：自动扩展必须 fail-closed，诊断相似度仍可用。"""
    import distributional_semantic as ds
    idx = {"context_vectors": {"炉火": {"炉": 1.0}, "炉子": {"炉": 1.0}}}
    assert ds.expand_query(idx, "炉火") == {"炉火": []}
    sim_idx = {"context_vectors": {
        "站起": {"起": 1.0, "坐": 0.5}, "坐起": {"起": 1.0, "坐": 0.5}}}
    assert ds.word_similarity(sim_idx, "站起", "坐起") > 0.9


def test_no_legacy_dependency_in_new_modules():
    import ast
    banned = {"numpy", "torch", "faiss", "sentence_transformers", "chromadb"}
    for name in ("semantic_vector", "hybrid_retrieval", "temporal_kg",
                 "transition", "override_ledger", "k8_config",
                 "distributional_semantic"):
        with open(os.path.join(ENGINE, name + ".py"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        assert not (imported & banned), "%s 引入了禁用依赖：%s" % (
            name, imported & banned)
