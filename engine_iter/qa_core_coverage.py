# -*- coding: utf-8 -*-
"""E4 核心模块覆盖率提升（零运行时依赖，仅 pytest 为开发依赖）。

覆盖 config_check / context_pack / moe_scheduler / release_gate / report /
wordcount / run_pipeline 七个生产模块的纯函数与关键分支。
断言全部独立于被测函数：期望值来自测试内硬编码、手工计算的哈希/统计或
独立写入的夹具，不用被测函数输出反证自身；所有产物落 pytest 临时目录。
运行：python -m coverage run -m pytest qa_core_coverage.py -q
"""
from __future__ import unicode_literals

import ast
import contextlib
import copy
import hashlib
import io
import json
import os
import pathlib
import shutil
import sys
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import config_check  # noqa: E402
import context_pack  # noqa: E402
import moe_scheduler  # noqa: E402
import release_gate  # noqa: E402
import report  # noqa: E402
import run_pipeline  # noqa: E402
import wordcount  # noqa: E402

CORE = ("config_check.py", "context_pack.py", "moe_scheduler.py",
        "release_gate.py", "report.py", "run_pipeline.py", "wordcount.py")


@pytest.fixture
def tmp_path():
    """模块自有临时目录，替代 pytest TempPathFactory。

    Windows 宿主会在 pytest 回收历史 garbage-* 目录时触发 safe-delete trash
    失败并向 stderr 打印与测试无关的噪音；本 fixture 用标准库
    TemporaryDirectory 在 OS 临时目录内创建/关闭 per-test 目录，不产生
    pytest garbage 回收，也不吞任何 stderr。
    """
    with tempfile.TemporaryDirectory(prefix="qa_core_coverage_") as folder:
        yield pathlib.Path(folder)


def _write(fp, text):
    os.makedirs(os.path.dirname(os.path.abspath(fp)), exist_ok=True)
    with io.open(fp, "w", encoding="utf-8") as f:
        f.write(text)
    return fp


def _write_json(fp, obj):
    return _write(fp, json.dumps(obj, ensure_ascii=False, indent=2))


def _read(fp):
    with io.open(fp, encoding="utf-8") as f:
        return f.read()


def _read_json(fp):
    with io.open(fp, encoding="utf-8-sig") as f:
        return json.load(f)


def _sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ===========================================================================
# config_check.py
# ===========================================================================

def test_config_flatten_covers_opaque_meta_nested_and_list_paths():
    tree = {
        "meta": {"name": "书名"},
        "_hidden": 1,
        "ban_words": ["词"],
        "routing_rules": [{"when_contains": ["战斗"], "activate": ["E7"]}],
        "nested": {"leaf": 2},
        "note": "说明",
    }
    got = config_check.flatten(tree)
    assert got == [
        ("meta.name", "name"),
        ("ban_words", "ban_words"),
        ("routing_rules", "routing_rules"),
        ("routing_rules[].when_contains", "when_contains"),
        ("routing_rules[].activate", "activate"),
        ("nested.leaf", "leaf"),
        ("note", "note"),
    ]
    # 纯标量列表按顶层键整体审计，内层标量不产生路径
    assert config_check.flatten({"plain": [1, 2]}) == [("plain", "plain")]
    assert config_check.flatten([]) == []


def test_config_key_positions_ignore_docstrings_and_comments():
    src = '''"""live_doc 只在文档字符串里"""
def f():
    """dead_doc 只是说明文字"""
    cfg["live_a"]
    cfg.get("live_b")
    cfg.setdefault("live_c")
    cfg.pop("live_d")
    # dead_comment 只在注释里
'''
    found = config_check._key_positions(ast.parse(src))
    assert sorted(found) == ["live_a", "live_b", "live_c", "live_d"]
    assert found["live_a"][0][1] == "subscript"
    assert found["live_b"][0][1] == "get"
    assert found["live_c"][0][1] == "setdefault"
    assert found["live_d"][0][1] == "pop"


def test_config_audit_temp_dir_reports_dead_key_and_skips_syntax_error(tmp_path):
    _write_json(tmp_path / "config.json", {
        "meta": {"name": "n"}, "note": "x", "ban_words": ["w"],
        "used_key": 1, "dead_key": 2, "sect": {"used_nested": 3},
    })
    _write(tmp_path / "code.py", '''"""dead_key 文档串不算引用"""
cfg["used_key"]
cfg["used_nested"]
cfg["ban_words"]
# dead_key 注释不算引用
''')
    _write(tmp_path / "broken.py", "def broken(:\n")
    rows = config_check.audit(str(tmp_path))
    by_path = {r["path"]: r for r in rows}
    assert set(by_path) == {"ban_words", "used_key", "dead_key", "sect.used_nested"}
    assert by_path["dead_key"]["used"] is False
    assert by_path["dead_key"]["where"] == []
    for key in ("used_key", "used_nested", "ban_words"):
        row = by_path[key if key != "used_nested" else "sect.used_nested"]
        assert row["used"] is True
        assert row["where"][0].startswith("code.py:")


def test_config_main_quiet_dead_and_clean_branches(monkeypatch, capsys, tmp_path):
    _write_json(tmp_path / "config.json", {"dead_key": 1})
    _write(tmp_path / "code.py", "# dead_key 只在注释\n")
    monkeypatch.setattr(config_check, "HERE", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["config_check.py", "--quiet"])
    with pytest.raises(SystemExit) as exc:
        config_check.main()
    assert exc.value.code == 1
    out = capsys.readouterr().out
    assert "疑似死参数 1" in out and "✗ dead_key" in out

    monkeypatch.setattr(sys, "argv", ["config_check.py"])
    with pytest.raises(SystemExit) as exc:
        config_check.main()
    assert exc.value.code == 1
    out = capsys.readouterr().out
    assert "✗ dead_key" in out and "（无引用）" in out
    assert "动态拼键会被误判" in out

    _write_json(tmp_path / "config.json", {"live_key": 1})
    _write(tmp_path / "code.py", 'cfg["live_key"]\n')
    monkeypatch.setattr(sys, "argv", ["config_check.py"])
    with pytest.raises(SystemExit) as exc:
        config_check.main()
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "✓ live_key" in out and "疑似死参数 0" in out
    assert "动态拼键" not in out


def test_config_production_has_zero_dead_params():
    rows = config_check.audit()
    assert rows, "生产配置未解析出任何键"
    assert [r["path"] for r in rows if not r["used"]] == [], \
        "生产 config.json 出现死参数（铁律：0 死参）"


# ===========================================================================
# context_pack.py
# ===========================================================================

class _FakeLedger(object):
    """只实现 build_pack 需要的台账读取接口，所有数据由测试显式给出。"""

    def __init__(self, data, base="", hits=None, fail_entities=False):
        self.data = data
        self.base = base
        self.hits = hits or {}
        self.fail_entities = fail_entities

    def visible_rows(self, name, for_generation=False):
        rows = self.data.get(name, [])
        if not for_generation:
            return list(rows)
        return [r for r in rows
                if (r.get("可见性") or "").strip() not in ("hidden", "meta")]

    def load(self, name):
        return list(self.data.get(name, []))

    def foreshadow_due(self, chapter_no):
        return list(self.data.get("due", [])), list(self.data.get("overdue", []))

    def growth_pending(self, chapter_no):
        return list(self.data.get("growth", []))

    def character_debt(self, chapter_no):
        return list(self.data.get("debt", []))

    def ensemble_overdue(self, chapter_no):
        return list(self.data.get("ensemble_gap", []))

    def cp_due(self, chapter_no, window):
        return list(self.data.get("cp_due", [])), list(self.data.get("cp_over", []))

    def entities_in(self, head):
        if self.fail_entities:
            raise AttributeError("台账实体索引不可用")
        return {k: v for k, v in self.hits.items() if v.get("name", "") in head}


def _full_ledger_data():
    return {
        "naming": [{"正名": "李雷", "类别": "人物"},
                   {"正名": "终局真相", "类别": "设定", "可见性": "hidden"}],
        "character": [{"姓名": "李雷", "核心标签": "勇敢", "席位等级": "A"}],
        "ensemble": [{"角色": "李雷", "功能席位": "主角"}],
        "cp": [{"关系编号": "CP1", "允许下一阶段章": 9, "可见性": "hidden"}],
        "state": [{"条目": "已知事实"}],
        "foreshadow": [{"编号": "F1", "表层提示": "表层", "谜底": "谜底A"},
                       {"编号": "F2", "表层提示": "X", "谜底": "绝密",
                        "可见性": "hidden"}],
        "due": [{"编号": "F1", "表层提示": "表层", "谜底": "谜底A"}],
        "overdue": [{"编号": "F2", "表层提示": "X", "谜底": "绝密",
                     "可见性": "hidden"}],
        "growth": [{"角色": "李雷", "当前阶段": "1", "起点状态": "起点"}],
        "debt": [({"姓名": "李雷"}, 3)],
        "ensemble_gap": [({"角色": "李雷", "功能席位": "主角"}, 2),
                         ({"角色": "配角", "功能席位": "路人"}, 5)],
        "cp_due": [{"关系编号": "CP1", "允许下一阶段章": 9}],
    }


def _full_cfg():
    return {"context": {"inject_mode": "full", "inject_budget_chars": 80000},
            "quality_rules": {"ban_words": {"禁用词": ["词"]}, "cp_due_window": 5}}


def _full_paths(tmp_path):
    summaries = tmp_path / "summaries"
    summaries.mkdir()
    _write_json(summaries / "C007.json", {"摘要": "上一章摘要"})
    bg = _write(tmp_path / "00_创作总案.md", "全书纲内容")
    vol = _write(tmp_path / "卷纲.md", "本卷内容")
    return {"bg": str(bg), "vol": str(vol), "summaries": str(summaries),
            "body_dir": str(tmp_path)}


def test_context_build_pack_sections_spoiler_lock_and_determinism(tmp_path):
    data = _full_ledger_data()
    state_dir = tmp_path / "state"
    _write_json(state_dir / "narrative_state.json", {
        "version": "A/1.0", "characters": [
            {"姓名": "李雷", "当前状态": "稳定", "created_at": 1}],
        "past_events": [], "future_requirements": []})
    led = _FakeLedger(data, base=str(state_dir))
    paths = _full_paths(tmp_path)
    hits = [{"chapter": 7, "file": "第0007章.md", "match_kind": ["bm25"],
             "route_scores": {"bm25": 1.0, "graph": 0.5}, "rrf_score": 0.9}]
    meta = {"status": "ok"}

    def build():
        return context_pack.build_pack(_full_cfg(), led, paths, 8,
                                       "本章章纲原文", body="",
                                       retrieval_hits=hits, retrieval_meta=meta)

    pack = build()
    titles = [s["title"] for s in pack["sections"]]
    for title in ("名词表（T11，防漂移，已过滤剧透）", "禁词表（T14 子集）",
                  "状态追踪（T10，已过滤剧透）", "叙事状态（NstAgent 三栏，chapter-safe）",
                  "人物卡（T4/T15，已过滤剧透）", "群像席位（T16）",
                  "CP关系（T17，已过滤剧透）", "全书纲", "本卷卷纲/摘要",
                  "第 7 章摘要", "伏笔到期提醒（T8，表层提示/无谜底）",
                  "人物线提醒（T15/T16/T17）", "相关前文定位（三路检索，章号<本章）",
                  "本章章纲（T6）"):
        assert title in titles, (title, titles)
    # 缓存命中的稳定段必须排在尾部动态段之前（叙事状态按设计标为 dynamic）
    tail = {"人物线提醒（T15/T16/T17）", "本章章纲（T6）",
            "相关前文定位（三路检索，章号<本章）"}
    last_stable = max(i for i, s in enumerate(pack["sections"]) if s["stable"])
    first_tail = min(i for i, s in enumerate(pack["sections"])
                     if s["title"] in tail)
    assert last_stable < first_tail

    by_title = {s["title"]: s["text"] for s in pack["sections"]}
    assert "终局真相" not in by_title["名词表（T11，防漂移，已过滤剧透）"]
    foreshadow = json.loads(by_title["伏笔到期提醒（T8，表层提示/无谜底）"])
    safe_rows = foreshadow["到期"] + foreshadow["超期"]
    assert all(set(row) == {"编号", "表层提示", "计划回收章"} for row in safe_rows)
    assert "谜底" not in json.dumps(safe_rows, ensure_ascii=False)
    assert foreshadow["到期"][0]["表层提示"] == "表层"
    assert foreshadow["超期"][0]["表层提示"] == "(隐藏伏笔，内容已脱敏)"
    assert "绝密" not in by_title["伏笔到期提醒（T8，表层提示/无谜底）"]
    # 活跃伏笔(表层)节沿用可见台账原行；hidden 行不进入该节
    assert all(r["编号"] != "F2" for r in foreshadow["活跃伏笔(表层)"])
    remind = by_title["人物线提醒（T15/T16/T17）"]
    for marker in ("成长线待推进", "记忆点欠账", "群像席位欠账", "CP阶段临近"):
        assert marker in remind
    assert "允许下一阶段章" not in remind  # 不给下一阶段标志
    assert "bm25" in by_title["相关前文定位（三路检索，章号<本章）"]
    assert "第0007章" in by_title["相关前文定位（三路检索，章号<本章）"]
    assert "人物状态：李雷(稳定)" in by_title["叙事状态（NstAgent 三栏，chapter-safe）"]

    text1 = context_pack.pack_to_text(pack)
    text2 = context_pack.pack_to_text(build())
    assert text1 == text2
    assert _sha256_text(text1) == _sha256_text(text2)
    assert text1.startswith("# 上下文包 · 第 8 章（for_generation=True）")
    assert "稳定前缀区" in text1 and "动态区" in text1
    assert text1.index("稳定前缀区") < text1.index("动态区")


def test_context_relevant_cast_filter_and_fallback_scan(tmp_path):
    data = _full_ledger_data()
    data["naming"][0]["类别"] = "人物"
    data["character"].append({"姓名": "韩梅梅", "核心标签": "细致", "席位等级": "B"})
    data["character"].append({"姓名": "路人", "核心标签": "", "席位等级": ""})
    data["ensemble"].append({"角色": "路人", "功能席位": "群众"})
    led = _FakeLedger(data)
    cfg = copy.deepcopy(_full_cfg())
    cfg["context"] = {"inject_mode": "relevant", "dedup_naming_category": True,
                      "fallback_body_scan": False}
    outline = "### 第 8 章\n⑧ 出场人物：李雷、韩梅梅\n"

    pack = context_pack.build_pack(cfg, led, {}, 8, outline)
    assert pack["cast"] == ["李雷", "韩梅梅"]
    by_title = {s["title"]: s["text"] for s in pack["sections"]}
    naming = by_title["名词表（T11，防漂移，已过滤剧透）"]
    assert "李雷" not in naming  # 人物类已被人物卡单一来源取代
    chars = json.loads(by_title["人物卡（T4/T15，已过滤剧透）"])
    assert [r["姓名"] for r in chars[:2]] == ["李雷", "韩梅梅"]
    assert chars[-1] == {"姓名": "路人", "核心标签": "", "席位等级": ""}  # 降维索引行
    ens = json.loads(by_title["群像席位（T16）"])
    assert ens[-1] == {"角色": "路人", "功能席位": "群众"}

    # 章纲无出场人物字段 → 正文兜底扫描；台账实体索引异常时退回人名包含检查
    led2 = _FakeLedger(data, fail_entities=True)
    cfg2 = copy.deepcopy(cfg)
    cfg2["context"]["fallback_body_scan"] = True
    cfg2["context"]["body_scan_chars"] = 0
    body = ("铺垫" * 400) + "李雷在夜色里现身。"
    pack2 = context_pack.build_pack(cfg2, led2, {}, 8, "### 第 8 章\n正文", body=body)
    assert "李雷" in pack2.get("cast", [])
    assert context_pack._scan_cast_from_body(
        body, ["李雷"], limit=500) == set()
    assert context_pack._scan_cast_from_body(
        body, ["李雷"], limit=0) == {"李雷"}
    assert context_pack._parse_cast_from_outline("无字段") == set()
    assert context_pack._parse_cast_from_outline("") == set()


def test_context_shrink_trim_and_summary_read_failure(tmp_path):
    assert context_pack._title_key("第 7 章摘要") == "章摘要"
    assert context_pack._title_key("名词表（T11，防漂移）-裁剪") == \
        "名词表（T11，防漂移）"
    assert context_pack._title_key("未知节") == "未知节"

    rows = [{"序号": i, "文本": "甲" * 40} for i in range(40)]
    cut = context_pack._shrink(json.dumps(rows, ensure_ascii=False, indent=1), 300)
    parsed = json.loads(cut)
    assert isinstance(parsed, list) and len(parsed) < len(rows)
    assert "超出节预算" in parsed[-1]
    plain = context_pack._shrink("乙" * 100, 20)
    assert plain.startswith("乙" * 20) and "超出节预算截断 100/20" in plain
    assert context_pack._shrink("短", 20) == "短"
    assert context_pack._shrink("乙" * 50, 0) == "乙" * 50

    summaries = tmp_path / "summaries"
    summaries.mkdir()
    _write(summaries / "C007.json", "{not json")
    pack = context_pack.build_pack(_full_cfg(), _FakeLedger(_full_ledger_data()),
                                   {"summaries": str(summaries)}, 8, "章纲")
    failed = [s for s in pack["sections"] if "读取失败" in s["title"]]
    assert len(failed) == 1 and "无法读取" in failed[0]["text"]

    tight = copy.deepcopy(_full_cfg())
    tight["quality_rules"]["inject_budget_chars"] = 300
    original = context_pack.build_pack(_full_cfg(), _FakeLedger(_full_ledger_data()),
                                       {}, 8, "章纲" * 400)
    trimmed = context_pack.build_pack(tight, _FakeLedger(_full_ledger_data()),
                                      {}, 8, "章纲" * 400)
    size_before = sum(len(s["text"]) for s in original["sections"])
    size_after = sum(len(s["text"]) for s in trimmed["sections"])
    assert size_after < size_before
    assert any("超出总预算" in s["text"] for s in trimmed["sections"])
    outline = [s for s in trimmed["sections"] if s["title"] == "本章章纲（T6）"][0]
    assert outline["text"].startswith("章纲" * 200)


def test_context_generation_off_and_retrieval_error(tmp_path):
    led = _FakeLedger(_full_ledger_data())
    pack = context_pack.build_pack(_full_cfg(), led, {}, 8, "章纲",
                                   for_generation=False)
    titles = [s["title"] for s in pack["sections"]]
    assert pack["for_generation"] is False
    assert not any("伏笔到期" in t or "人物线提醒" in t for t in titles)
    naming = [s for s in pack["sections"] if s["title"].startswith("名词表")][0]
    assert "终局真相" in naming["text"]  # 检查态取原始台账

    pack2 = context_pack.build_pack(_full_cfg(), led, {}, 8, "章纲",
                                    retrieval_meta={"status": "error",
                                                    "reason": "索引缺失"})
    err = [s for s in pack2["sections"] if s["title"] == "相关前文定位（检索未执行）"]
    assert len(err) == 1 and "索引缺失" in err[0]["text"]


# ===========================================================================
# moe_scheduler.py
# ===========================================================================

def _moe_cfg(tmp_path, **changes):
    cfg = copy.deepcopy(_read_json(os.path.join(HERE, "config.json")))
    for key, value in changes.items():
        cfg[key] = value
    return cfg


def _moe_cfg_file(tmp_path, cfg, name="moe_config.json"):
    return str(_write_json(tmp_path / name, cfg))


def test_moe_project_root_hash_and_build_plan(tmp_path):
    cfg = _moe_cfg(tmp_path, context={"inject_budget_chars": 12345},
                   moe_scheduler={"enabled": True, "context_reserve_ratio": 0.25,
                                  "cost_limit_per_chapter": 999,
                                  "review_warn_limit": 7,
                                  "downgrade_order": ["segment"]})
    cfg_fp = _moe_cfg_file(tmp_path, cfg)
    assert moe_scheduler.load_config(cfg_fp)["context"]["inject_budget_chars"] == 12345
    assert os.path.basename(moe_scheduler.project_root_from_ledger(
        os.path.join(tmp_path, "04_台账"))) == tmp_path.name
    assert moe_scheduler.project_root_from_ledger(
        os.path.join(tmp_path, "ledger")) == str(tmp_path)
    assert moe_scheduler.project_root_from_ledger(str(tmp_path)) == str(tmp_path)

    outline = "三年后出关，与叶孤鸿生死斗"
    body = "闭关三年，今日出关。"
    plan = moe_scheduler.build_plan(8, outline, body, str(tmp_path), cfg, cfg_fp)
    assert plan["experts"]["baseline"] == cfg["baseline_experts"]
    assert "E3" in plan["experts"]["routed"]
    assert "E7" in plan["experts"]["routed"]
    assert "E3" in plan["experts"]["active"]
    assert plan["generation"]["expert"] == "G1"
    assert plan["routing"]["rule_count"] >= 2
    assert plan["inputs"]["outline_chars"] == len(outline)
    raw = json.dumps([8, outline, body, str(tmp_path)],
                     ensure_ascii=False, sort_keys=True)
    assert plan["key"] == hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    assert plan["resources"] == {
        "context_budget_chars": 12345, "context_reserve_ratio": 0.25,
        "cost_limit_per_chapter": 999, "review_warn_limit": 7,
        "downgrade_order": ["segment"]}
    plan_copy = copy.deepcopy(plan)
    plan_copy.pop("scheduler")
    expect_hash = hashlib.sha256(json.dumps(plan_copy, ensure_ascii=False,
                                            sort_keys=True).encode("utf-8")
                                 ).hexdigest()[:16]
    assert plan["scheduler"]["plan_hash"] == expect_hash
    assert plan["scheduler"]["enabled"] is True
    assert "run_manifest.json" in plan["scheduler"]["managed_files"]


def test_moe_start_run_statuses_and_cost_gate(tmp_path):
    base_cfg = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))
    cfg_fp = _moe_cfg_file(tmp_path, base_cfg, "base.json")
    root = str(tmp_path / "proj")
    os.makedirs(root, exist_ok=True)
    out1 = str(tmp_path / "out1")
    led = str(tmp_path / "04_台账")
    os.makedirs(led, exist_ok=True)

    first = moe_scheduler.start_run(8, "三年后出关", "正文", led, out1,
                                    cfg=base_cfg, config_path=cfg_fp,
                                    project_root=root)
    assert first["status"] == "new"
    assert first["manifest"]["chapter_no"] == 8
    assert os.path.isfile(os.path.join(out1, "run_manifest.json"))
    assert os.path.isfile(os.path.join(out1, "cost_ledger.csv"))
    assert first["branch"] == "main"
    second = moe_scheduler.start_run(8, "三年后出关", "正文", led, out1,
                                     cfg=base_cfg, config_path=cfg_fp,
                                     project_root=root)
    assert second["status"] in ("duplicate", "resume")

    disabled = copy.deepcopy(base_cfg)
    disabled["moe_scheduler"]["enabled"] = False
    out2 = str(tmp_path / "out2")
    res = moe_scheduler.start_run(8, "", "正文", led, out2, cfg=disabled,
                                  config_path=_moe_cfg_file(tmp_path, disabled, "d.json"),
                                  project_root=root)
    assert res["status"] == "disabled"
    assert "enabled=false" in res["reason"]
    assert not os.path.exists(os.path.join(out2, "run_manifest.json"))

    tight = copy.deepcopy(base_cfg)
    tight["context"]["inject_budget_chars"] = 10
    out3 = str(tmp_path / "out3")
    res = moe_scheduler.start_run(8, "章纲", "正文" * 20, led, out3, cfg=tight,
                                  config_path=_moe_cfg_file(tmp_path, tight, "t.json"),
                                  project_root=root)
    assert res["status"] == "blocked"
    assert "上下文硬保护段超限" in res["detail"]
    assert res["budget"]["fail_closed"] is True

    import cost_ledger
    cost_fp = os.path.join(tmp_path / "out4", "cost_ledger.csv")
    cost_ledger.append(cost_fp, chapter_no=8, module="fixture", chars_in=500,
                       chars_out=0, model="", elapsed_sec=0.0, status="new", note="")
    costly = copy.deepcopy(base_cfg)
    costly["moe_scheduler"]["cost_limit_per_chapter"] = 1
    out4 = str(tmp_path / "out4")
    res = moe_scheduler.start_run(8, "", "正文", led, out4, cfg=costly,
                                  config_path=_moe_cfg_file(tmp_path, costly, "c.json"),
                                  project_root=root)
    assert res["status"] == "blocked"
    assert "成本代理阈值超限" in res["detail"]

    import model_baseline
    out5 = str(tmp_path / "out5")
    os.makedirs(out5, exist_ok=True)
    other = copy.deepcopy(base_cfg)
    other["model_tiers"] = {"standard": {"model": "changed-model"}}
    model_baseline.snapshot(other, out5, name="fixture")
    res = moe_scheduler.start_run(8, "", "正文", led, out5, cfg=base_cfg,
                                  config_path=cfg_fp, project_root=root)
    assert res["status"] == "blocked"
    assert "模型基线已变更" in res["detail"]


def test_moe_mark_finish_status_and_cli(tmp_path, monkeypatch, capsys):
    base_cfg = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))
    cfg_fp = _moe_cfg_file(tmp_path, base_cfg, "base.json")
    root = str(tmp_path / "proj")
    os.makedirs(root, exist_ok=True)
    out = str(tmp_path / "out")
    led = str(tmp_path / "04_台账")
    os.makedirs(led, exist_ok=True)

    memo = moe_scheduler.mark_memory(8, out, "entity", "N1", "hash1", "pack",
                                     source_ledger="04_台账", note="fixture")
    assert memo
    assert os.path.isfile(os.path.join(out, "memory_sync.csv"))

    base_cfg["moe_scheduler"]["review_warn_limit"] = 1
    findings = [{"expert": "E1", "severity": "warning", "title": "警告"},
                {"expert": "E2", "severity": "critical", "title": "拦截"},
                {"expert": "E3", "severity": "info", "title": "信息"},
                "非字典"]
    fin = moe_scheduler.finish_run(8, out, findings, hold=True, cfg=base_cfg,
                                   outputs={"report": "report_C008.md"},
                                   note="fixture", project_root=root)
    assert fin["issues_added"] == 2
    assert fin["review"]["open"] == 2
    assert fin["review_backlog_alert"] is True
    assert fin["review_warn_limit"] == 1
    assert fin["ab_run_id"]
    assert os.path.isfile(os.path.join(out, "review_queue.csv"))
    assert os.path.isfile(os.path.join(out, "ab_log.csv"))

    status = moe_scheduler.status_run(out, 8, project_root=root)
    assert set(status) == {"manifest", "cost", "memory", "review",
                           "false_positive", "baseline", "ab"}
    assert status["manifest"]["chapter_no"] == 8
    assert status["review"]["open"] == 2

    chapter = _write(tmp_path / "chapter.md", "正文内容")
    outline = _write(tmp_path / "outline.md", "三年后出关")

    def cli(argv):
        monkeypatch.setattr(sys, "argv", ["moe_scheduler.py"] +
                            [str(x) for x in argv])
        capsys.readouterr()
        moe_scheduler.main()
        return json.loads(capsys.readouterr().out)

    plan = cli(["plan", "--chapter", chapter, "--outline", outline,
                "--chapter-no", "8", "--config", cfg_fp])
    assert plan["chapter_no"] == 8 and plan["experts"]["baseline"]
    start = cli(["start", "--chapter", chapter, "--outline", outline,
                 "--chapter-no", "8", "--config", cfg_fp, "--ledger-dir", led,
                 "--out", str(tmp_path / "cli_out"), "--project-root", root])
    assert start["status"] in ("new", "resume", "duplicate")
    findings_fp = _write_json(tmp_path / "findings.json",
                              {"findings": [findings[0]]})
    finished = cli(["finish", "--chapter-no", "8", "--config", cfg_fp,
                    "--findings", findings_fp, "--hold", "--out", out,
                    "--project-root", root])
    assert finished["manifest"]["chapter_no"] == 8
    state = cli(["status", "--chapter-no", "8", "--out", out,
                 "--project-root", root])
    assert state["review"]["open"] == 2


# ===========================================================================
# release_gate.py
# ===========================================================================

def _rg_cfg(**overrides):
    rg = {"enabled": True, "tolerance": 0.35,
          "single_sentence_min_chars": 25,
          "dialogue_narration_min_chars": 10,
          "fail_closed": True}
    rg.update(overrides)
    return {"quality_rules": {"release_gate": rg}}


def _rg_check(body, cfg, ledger_dir=None):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        found = release_gate.check(body, "", 8, cfg, ledger_dir)
    return found, err.getvalue()


def test_release_gate_pct_paragraphs_and_profile_loading(tmp_path):
    assert release_gate._pct([], 0.5) is None
    assert release_gate._pct([1, 2, 3, 4], 0.5) == 2.5
    assert release_gate.paragraphs("# 标题\n\n短段\n\n 第二 段 \n") == ["短段", "第二 段"]
    assert release_gate.load_profile(None) is None
    assert release_gate.load_profile(str(tmp_path)) is None
    _write(tmp_path / "style_profile.json", "{bad json")
    assert release_gate.load_profile(str(tmp_path)) is None
    _write(tmp_path / "style_profile.json", "[]")
    assert release_gate.load_profile(str(tmp_path)) is None
    _write(tmp_path / "style_profile.json", '{"sentence_chars":{"p50":30}}')
    assert release_gate.load_profile(str(tmp_path))["sentence_chars"]["p50"] == 30


def test_release_gate_disabled_and_invalid_config(tmp_path):
    found, _ = _rg_check("任意", {"quality_rules": {"release_gate": {"enabled": False}}})
    assert found == []
    bad = _rg_cfg(tolerance=1.0)
    found, _ = _rg_check("任意正文", bad)
    assert [f["title"][:5] for f in found] == ["[CFG]"]
    assert "配置非法" in found[0]["title"]
    bad["quality_rules"]["release_gate"]["fail_closed"] = False
    found, err = _rg_check("任意正文", bad)
    assert found == [] and "已降级" in err


def test_release_gate_r3_r4_and_no_false_positive(tmp_path):
    long_para = ("叙述" * 30) + "。" + ("叙述" * 30) + "。"
    r3_body = "他知道。\n\n" + long_para
    found, _ = _rg_check(r3_body, _rg_cfg())
    assert [f["title"][:4] for f in found] == ["[R3]"]
    assert "单句独立成段 1 处" in found[0]["title"]
    assert "第8章正文" == found[0]["evidence"]

    r4_body = "“走吧。”\n\n" + long_para
    found, _ = _rg_check(r4_body, _rg_cfg(dialogue_narration_min_chars=10))
    assert [f["title"][:4] for f in found] == ["[R4]"]
    assert "裸对白段 1 处" in found[0]["title"]

    clean = long_para + "\n\n" + long_para
    found, _ = _rg_check(clean, _rg_cfg())
    assert found == []


def test_release_gate_r5_r7_dialogue_exception(tmp_path):
    profile = {"sentence_chars": {"p50": 30}, "paragraph_chars": {"p50": 80}}
    _write_json(tmp_path / "style_profile.json", profile)
    body = ("一二三四五六七八九十。" * 2)
    cfg = _rg_cfg(tolerance=0.35)
    found, _ = _rg_check(body, cfg, str(tmp_path))
    codes = [f["title"][1:3] for f in found]
    assert "R5" in codes and "R7" in codes

    # 对白比例超过阈值后使用更宽的容差，R5 应消失（同正文、同目标）
    dialogue = '“甲”' + ("一二三四五六七八九十。" * 2)
    narrow = _rg_cfg(tolerance=0.1, dialogue_exception_ratio=2.0)
    strict, _ = _rg_check(dialogue, narrow, str(tmp_path))
    wide = _rg_cfg(tolerance=0.1, dialogue_exception_ratio=0.0,
                   dialogue_exception_tolerance=0.9)
    loose, _ = _rg_check(dialogue, wide, str(tmp_path))
    assert [f["title"][1:3] for f in strict].count("R5") == 1
    assert [f["title"][1:3] for f in loose].count("R5") == 0

    # 画像缺 p50 → R5/R7 显式未启用，仅 stderr
    _write_json(tmp_path / "style_profile.json",
                {"sentence_chars": {}, "paragraph_chars": {}})
    found, err = _rg_check(body, cfg, str(tmp_path))
    assert [f["title"][1:3] for f in found] == []
    assert "R5/R7 未启用" in err


def test_release_gate_r13_r14_r15_and_safe_mode(tmp_path):
    # 独立计算预期诊断值：句长 [2,4,6,8,10,12,14]
    lengths = list(range(2, 15, 2))
    body = "\n".join("甲" * n + "。" for n in lengths)
    mean = sum(lengths) / float(len(lengths))
    cv_expected = round((sum((x - mean) ** 2 for x in lengths) /
                         float(len(lengths))) ** 0.5 / mean, 3)
    sorted_v = sorted(lengths)
    k25 = (len(sorted_v) - 1) * 0.25
    p25_expected = round(sorted_v[int(k25)] +
                         (sorted_v[int(k25) + 1] - sorted_v[int(k25)]) * (k25 - int(k25)), 2)
    k75 = (len(sorted_v) - 1) * 0.75
    p75_expected = round(sorted_v[int(k75)] +
                         (sorted_v[int(k75) + 1] - sorted_v[int(k75)]) * (k75 - int(k75)), 2)
    iqr_expected = round(p75_expected - p25_expected, 2)
    assert (cv_expected, p25_expected, iqr_expected) == (0.5, 5.0, 6.0)

    profile = {"sentence_chars": {"p50": 100}, "paragraph_chars": {"p50": 100},
               "sentence_cv": {"p05": 0.1, "p25": 0.6, "p50": 0.7,
                               "p75": 0.8, "p95": 0.9}}
    _write_json(tmp_path / "style_profile.json", profile)
    rhythm = {"enabled": True, "cv_check": "band", "p25_band": [12, 16],
              "iqr_max": 3, "fail_closed": True}
    cfg = _rg_cfg(tolerance=0.99, rhythm_gate=rhythm)
    found, _ = _rg_check(body, cfg, str(tmp_path))
    by_code = {f["title"][1:4]: f for f in found}
    assert set(by_code) == {"R13", "R14", "R15"}
    assert str(cv_expected) in by_code["R13"]["title"]
    assert str(p25_expected) in by_code["R14"]["title"]
    assert str(iqr_expected) in by_code["R15"]["title"]

    # cv_check=safe 使用 cv_safe 安全带；安全带覆盖时不产 R13
    safe_rg = copy.deepcopy(rhythm)
    safe_rg["cv_check"] = "safe"
    safe_rg["p25_band"] = [1, 20]
    safe_rg["iqr_max"] = 0
    cfg2 = _rg_cfg(tolerance=0.99, rhythm_gate=safe_rg)
    found2, _ = _rg_check(body, cfg2, str(tmp_path))
    assert [f["title"][1:4] for f in found2] == []

    # 节奏门禁显式关闭时完全不执行
    off = _rg_cfg(tolerance=0.99, rhythm_gate={"enabled": False})
    found3, _ = _rg_check(body, off, str(tmp_path))
    assert found3 == []


def test_release_gate_describe_contracts():
    assert release_gate.describe(None) == "发布前强制门禁：已关闭"
    assert release_gate.describe({"enabled": False}) == "发布前强制门禁：已关闭"
    text = release_gate.describe(_rg_cfg(
        rhythm_gate={"enabled": True, "cv_check": "safe", "p25_band": [10, 20],
                     "iqr_max": 4, "require_profile": True, "fail_closed": False})[
        "quality_rules"]["release_gate"])
    for token in ("R3<25字", "R4>=10字", "cv_check=safe",
                  "p25=[10, 20]", "iqr_max=4", "require_profile=True",
                  "判据异常仅stderr提示"):
        assert token in text, (token, text)


# ===========================================================================
# report.py
# ===========================================================================

def test_report_normalize_finding_four_sources():
    plain = report.normalize_finding("裸字符串")
    assert plain == {"expert": "GOV", "severity": "info", "title": "裸字符串",
                     "detail": "", "evidence": ""}
    gate = report.normalize_finding({"gate": "RG", "severity": "critical",
                                     "title": "拦截", "detail": "d", "evidence": "e"})
    assert gate["expert"] == "RG" and gate["severity"] == "critical"
    assert report.normalize_finding({"severity": "unknown"})["severity"] == "info"
    assert report.normalize_finding({"expert": "E1", "title": ""}) == {
        "expert": "E1", "severity": "info", "title": "（未命名发现）",
        "detail": "", "evidence": ""}
    assert report.normalize_finding({"severity": "warning"}, "WC")["expert"] == "WC"


def test_report_exit_code_four_semantics():
    assert report.exit_code([]) == 0
    assert report.exit_code(None) == 0
    assert report.exit_code([], error=True) == 1
    assert report.exit_code([{"severity": "critical"}], error=True) == 1
    assert report.exit_code([{"severity": "critical"}]) == 2
    assert report.exit_code([], incomplete=True) == 2
    assert report.exit_code([{"severity": "warning"}], warning_as_error=True) == 1
    assert report.exit_code([{"severity": "warning"}]) == 0
    assert report.exit_code([{"gate": "RG", "severity": "critical"}]) == 2


def test_report_incomplete_active_denominator_and_merge():
    findings = [{"expert": "E1", "severity": "info", "title": "正常"},
                {"expert": "E1", "severity": "warning", "title": "专家执行异常：超时"},
                {"gate": "E2", "severity": "info", "title": "正常"}]
    detail = report.incomplete_detail(findings, ["E1", "E2", "E3", "E3", ""])
    assert detail["incomplete"] is True
    assert detail["errors"] == 1
    assert detail["error_experts"] == ["E1"]
    assert detail["denominator"] == 3
    assert detail["active"] == ["E1", "E2", "E3"]
    assert detail["covered"] == ["E1", "E2", "E3"]
    legacy = report.incomplete_detail(findings)
    assert legacy["denominator"] == 2  # 旧口径只从 findings 反推（E1 + RG）
    assert report.incomplete_from_findings(findings, ["E1", "E2", "E3"]) is True
    assert report.incomplete_detail([])["incomplete"] is False


def test_report_merge_sort_verdict_and_cell_escaping():
    findings = [
        {"expert": "E9", "severity": "warning", "title": "警告", "evidence": "a|b\nc&d"},
        {"expert": "E1", "severity": "critical", "title": "拦截"},
        {"expert": "E8", "severity": "info", "title": "信息"},
    ]
    md, hold = report.merge(findings, 8,
                            [{"when_contains": ["战斗", "对决", "斩杀"],
                              "source": "both"}], "G1", True,
                            active_experts=["E1", "E8", "E9"])
    assert hold is True
    assert "暂缓发布" in md and "dry-run：是" in md
    assert md.index("🔴 拦截") < md.index("🟡 警告") < md.index("🔵 信息")
    assert "战斗/对决[章纲+正文]" in md
    assert "a&#124;b<br>c&amp;d" in md
    assert "发现总数：3 ｜ 拦截项：1" in md

    md, hold = report.merge([], 8, ["旧", "格式"], None, False)
    assert hold is False and "✅ 通过" in md
    assert "| — | — | 无发现 | — |" in md
    assert "旧、格式" == md.split("路由命中：")[1].split(" ｜")[0]
    assert "生成专家：未路由" in md and "dry-run：否" in md
    md_empty, _ = report.merge([], 8, [], None, False)
    assert "（无关键词命中）" == md_empty.split("路由命中：")[1].split(" ｜")[0]
    md, hold = report.merge(
        [{"expert": "E1", "severity": "warning", "title": "专家执行异常：X"}],
        8, [], None, False, active_experts=["E1", "E2"])
    assert hold is True and "检测不完整" in md and "激活分母 2" in md


# ===========================================================================
# wordcount.py
# ===========================================================================

def test_wordcount_counting_contracts():
    assert wordcount.count_chars(None) == 0
    assert wordcount.count_han("") == 0
    assert wordcount.count_chars("你 好，世__界") == 5
    assert wordcount.count_han("你 好，世__界") == 4
    assert wordcount.count_chars("甲　＿＿＿□○×—乙") == 2
    assert wordcount.count_han("123abc，。") == 0
    assert wordcount.count_chars(12345) == 5


def test_wordcount_parse_budget_all_forms():
    assert wordcount.parse_budget(None) is None
    assert wordcount.parse_budget("无章节标题") is None
    card = ("### 第 7 章\n**字数与场景**：3000 字\n"
            "### 第 8 章\n**字数与场景**：2500-2700 字\n"
            "### 第 9 章\n**字数与场景**：3 场景 × 1000\n")
    assert wordcount.parse_budget(card, 7) == {
        "target": 3000, "min": 3000, "max": 3000, "source": "C7:3000 字"}
    assert wordcount.parse_budget(card, 8) == {
        "target": 2600, "min": 2500, "max": 2700, "source": "C8:2500-2700 字"}
    mult = wordcount.parse_budget(card, 9, 100, 9999)
    assert (mult["target"], mult["min"], mult["max"]) == (3000, 100, 9999)
    assert wordcount.parse_budget(card, 10) is None
    bad = "### 第 8 章\n字数：无数字\n"
    assert wordcount.parse_budget(bad, 8) is None
    rng = wordcount.parse_budget("### 第 8 章\n字数：2500~2700 字\n", 8)
    assert (rng["min"], rng["max"], rng["target"]) == (2500, 2700, 2600)


def test_wordcount_check_chapter_budget_and_han_gate():
    cfg = {"quality_rules": {"wordcount": {
        "enabled": True, "min_chars": 0, "max_chars": 0, "tolerance": 0,
        "han_min_ratio": 0, "fail_closed": True}}}
    disabled = copy.deepcopy(cfg)
    disabled["quality_rules"]["wordcount"]["enabled"] = False
    assert wordcount.check_chapter("", None, 8, disabled) == []

    found = wordcount.check_chapter("正文", None, 8, cfg)
    assert len(found) == 1 and found[0]["severity"] == "critical"
    assert found[0]["title"] == "检测不完整：无字数预算"
    loose = copy.deepcopy(cfg)
    loose["quality_rules"]["wordcount"]["fail_closed"] = False
    found = wordcount.check_chapter("正文", None, 8, loose)
    assert found[0]["severity"] == "warning" and "降级为警告" in found[0]["title"]

    invalid = wordcount.check_chapter("正文", None, 8, cfg,
                                      budget={"min": 3000, "max": 2000,
                                              "source": "fixture"})
    assert invalid[0]["title"] == "检测不完整：字数预算区间非法"

    budget = {"min": 10, "max": 12, "target": 11, "source": "fixture"}
    under = wordcount.check_chapter("甲" * 5, None, 8, cfg, budget)
    assert under[0]["severity"] == "critical" and "字数不足" in under[0]["title"]
    assert "预算来源：fixture" == under[0]["evidence"]
    over = wordcount.check_chapter("乙" * 20, None, 8, cfg, budget)
    assert over[0]["severity"] == "warning" and "字数超标" in over[0]["title"]
    tolerant = copy.deepcopy(cfg)
    tolerant["quality_rules"]["wordcount"]["tolerance"] = 10
    assert wordcount.check_chapter("甲" * 5, None, 8, tolerant, budget) == []

    han_cfg = copy.deepcopy(cfg)
    han_cfg["quality_rules"]["wordcount"]["han_min_ratio"] = 0.8
    inflated = wordcount.check_chapter("甲，。！？" * 3, None, 8, han_cfg, budget)
    assert any("字数虚高" in f["title"] and f["severity"] == "critical"
               for f in inflated)
    assert wordcount.describe(disabled) == "字数门禁：已关闭"
    desc = wordcount.describe(cfg)
    for token in ("min=章卡预算", "max=章卡预算", "tolerance=0",
                  "han_ratio>=0", "fail_closed=True"):
        assert token in desc


# ===========================================================================
# run_pipeline.py
# ===========================================================================

def _pipeline_project(tmp_path, name="proj", with_profile=False):
    proj = tmp_path / name
    led = proj / "04_台账"
    led.mkdir(parents=True)
    src = os.path.join(HERE, "demo", "ledger")
    for fn in os.listdir(src):
        if fn.endswith(".csv") or fn == "project.json":
            shutil.copy(os.path.join(src, fn), str(led))
    if with_profile:
        _write_json(led / "style_profile.json", {
            "sentence_chars": {"p50": 30}, "paragraph_chars": {"p50": 45},
            "sentence_cv": {"p05": 0.5, "p25": 0.6, "p50": 0.7,
                            "p75": 0.8, "p95": 0.9}})
    chapter = os.path.join(HERE, "demo", "chapter.md")
    outline = os.path.join(HERE, "demo", "outline.md")
    out = tmp_path / (name + "_out")
    return {"proj": str(proj), "led": str(led), "chapter": chapter,
            "outline": outline, "out": str(out)}


def _cli(monkeypatch, capsys, argv):
    monkeypatch.setattr(sys, "argv", ["run_pipeline.py"] + [str(x) for x in argv])
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_pipeline.main()
    captured = capsys.readouterr()
    return exc.value.code, captured.out + captured.err


def _argv(fx, extra=None):
    return ["--chapter", fx["chapter"], "--outline", fx["outline"],
            "--chapter-no", "8", "--ledger-dir", fx["led"],
            "--out", fx["out"]] + (extra or [])


def _report_text(fx):
    return _read(os.path.join(fx["out"], "report_C008.md"))


def _norm_report(fx, text):
    """报告中的临时绝对路径归一，便于跨夹具比较（不改被测文本）。"""
    return (text.replace(fx["out"], "<OUT>").replace(fx["proj"], "<PROJ>")
            .replace("\\", "/"))


def test_pipeline_helpers_hashes_atomic_writes_and_findings(tmp_path):
    assert run_pipeline.read_text(_write(tmp_path / "bom.md", "中文")) == "中文"
    gb = tmp_path / "gb.md"
    gb.write_bytes("中文正文".encode("gb18030"))
    assert run_pipeline.read_text(str(gb)) == "中文正文"
    tmp_dir = tmp_path / "nest"
    assert run_pipeline._sha256_text("abc") == \
        hashlib.sha256(b"abc").hexdigest()
    assert run_pipeline._sha256_obj({"b": 2, "a": 1}) == \
        run_pipeline._sha256_obj({"a": 1, "b": 2})
    fp = _write(tmp_dir / "f.txt", "内容")
    assert run_pipeline._sha256_file(fp) == hashlib.sha256("内容".encode()).hexdigest()
    target = run_pipeline._atomic_write_text(tmp_dir / "a.txt", "A")
    assert _read(target) == "A"
    target2 = run_pipeline._atomic_write_json(tmp_dir / "a.json", {"k": "值"})
    assert _read_json(target2) == {"k": "值"}
    assert run_pipeline._project_root(os.path.join(tmp_dir, "x")) == ""
    assert run_pipeline._project_of(os.path.join(tmp_dir, "x")) == ""
    assert run_pipeline._rule_titles([
        {"title": "[R3] 短段"}, {"title": "[R4] 对白"}, {"title": "无码"},
        "非字典"]) == ["R3", "R4", "无码"]

    cfg = {"quality_rules": {"release_gate": {"enabled": False, "tolerance": 0.1},
                             "wordcount": {"enabled": False, "tolerance": 9}}}
    eff = run_pipeline._effective_fix_cfg(cfg)
    assert eff["quality_rules"]["release_gate"]["enabled"] is True
    assert eff["quality_rules"]["wordcount"]["enabled"] is True
    assert eff["quality_rules"]["release_gate"]["tolerance"] == 0.1
    assert eff["quality_rules"]["wordcount"]["tolerance"] == 9
    assert run_pipeline._rules_for_fix("正文", "", 8, None, cfg) == []

    snap = run_pipeline._gate_snapshot([{"title": "x"}], fp, 2)
    assert snap["baseline_findings_count"] == 1
    assert snap["baseline_exit_code"] == 2
    assert snap["baseline_report"] == "f.txt"
    assert snap["baseline_report_sha256"] == run_pipeline._sha256_file(fp)
    assert snap["findings_unchanged"] and snap["report_unchanged"] \
        and snap["exit_code_unchanged"]

    segs = run_pipeline._segments_for_budget("甲乙丙丁戊己", 3)
    assert len(segs) == 3 and "".join(segs) == "甲乙丙丁戊己"
    with pytest.raises(run_pipeline.ToolStageError):
        run_pipeline._segments_for_budget("短", 3)


def test_pipeline_execute_active_experts_receipts():
    class Ok(object):
        def run(self, ctx):
            return [{"title": "ok", "routed": ctx["routed"]}]

    class Bad(object):
        def run(self, ctx):
            raise RuntimeError("boom")

    experts = {"E1": Ok(), "E2": Bad()}
    found, executed, failed = run_pipeline._execute_active_experts(
        ["E1", "E2", "MISSING"], experts, {}, ["E1"], ["E2"])
    assert executed == ["E1"] and failed == ["E2"]
    assert len(found) == 2
    assert found[0]["title"] == "ok" and found[0]["routed"] is True
    assert found[1]["severity"] == "critical"
    assert "专家执行异常：boom" == found[1]["title"]


def test_pipeline_main_default_and_preflight_errors(tmp_path, monkeypatch, capsys):
    fx = _pipeline_project(tmp_path, "default")
    rc, out = _cli(monkeypatch, capsys, _argv(fx))
    assert rc == 2
    assert "[结论] [HOLD]" in out
    assert os.path.isfile(os.path.join(fx["out"], "report_C008.md"))
    assert os.path.isfile(os.path.join(fx["out"], "route_exec_closure_C008.json"))
    assert "发现总数：9 ｜ 拦截项：4" in _report_text(fx)
    for marker in ("[长度预算] 未执行：未提供 --length-budget",
                   "[会话精度] 未执行：未提供 --session-precision",
                   "[显式修复] 未执行：未提供 --fix",
                   "[上下文包] 未执行：未提供 --pack-out",
                   "[台账] 未执行：未提供 --sync-ledger",
                   "[场景约束] 未执行：未提供 --scenes"):
        assert marker in out
    for artifact in ("fix_C008.md", "length_budget_C008.json",
                     "session_precision_C008.json"):
        assert not os.path.exists(os.path.join(fx["out"], artifact))

    rc, out = _cli(monkeypatch, capsys, ["--chapter", str(tmp_path / "none.md"),
                                        "--ledger-dir", fx["led"]])
    assert rc == 1 and "正文路径不存在" in out
    rc, out = _cli(monkeypatch, capsys,
                   _argv(fx, ["--length-budget", "0"]))
    assert rc == 1 and "--length-budget 必须是正整数" in out
    blocker = _write(tmp_path / "not_a_dir", "x")
    rc, out = _cli(monkeypatch, capsys,
                   _argv(fx, ["--out", blocker]))
    assert rc == 1 and "输出路径不是目录" in out
    rc, out = _cli(monkeypatch, capsys,
                   ["--chapter", fx["chapter"], "--ledger-dir", ""])
    assert rc == 1 and "未指定台账目录" in out
    rc, out = _cli(monkeypatch, capsys,
                   _argv(fx, ["--outline", str(tmp_path / "missing.md"),
                              "--pack-out", "--sync-ledger",
                              "--scenes", str(tmp_path / "missing.json")]))
    assert rc == 2
    assert "指定章纲不存在，已忽略" in out
    assert "[场景约束] 失败" in out
    assert "未提供 --scenes" not in out
    assert os.path.isfile(os.path.join(fx["out"], "contextpack_C009.md"))
    assert "[台账] 本章存在拦截项，跳过回写" in out


def test_pipeline_explicit_tool_modes_do_not_change_gate(tmp_path, monkeypatch, capsys):
    base = _pipeline_project(tmp_path, "base", with_profile=True)
    rc0, _ = _cli(monkeypatch, capsys, _argv(base))
    baseline_report = _report_text(base)

    fix = _pipeline_project(tmp_path, "fix", with_profile=True)
    rc1, out = _cli(monkeypatch, capsys, _argv(fix, ["--fix"]))
    assert rc1 == rc0 == 2
    assert os.path.isfile(os.path.join(fix["out"], "fix_C008.md"))
    fix_data = _read_json(os.path.join(fix["out"], "fix_report_C008.json"))
    assert fix_data["gate"]["baseline_exit_code"] == 2
    assert fix_data["gate"]["findings_unchanged"] is True
    assert fix_data["gate"]["report_unchanged"] is True
    assert _norm_report(fix, _report_text(fix)) == \
        _norm_report(base, baseline_report)

    length = _pipeline_project(tmp_path, "length", with_profile=True)
    rc2, _ = _cli(monkeypatch, capsys, _argv(length, ["--length-budget", "1500"]))
    assert rc2 == 2
    lb = _read_json(os.path.join(length["out"], "length_budget_C008.json"))
    assert lb["status"] == "observed" and lb["target"] == 1500
    assert lb["model"]["local_model_calls"] == 0
    assert lb["gate"]["baseline_exit_code"] == 2
    assert lb["gate"]["exit_code_unchanged"] is True
    assert lb["ab_contract"]["status"] == "locked_not_evaluated"
    assert not os.path.exists(os.path.join(length["out"], "fix_C008.md"))
    assert _norm_report(length, _report_text(length)) == \
        _norm_report(base, baseline_report)

    # --session-precision 指定不存在的样本时 fail-closed 审计，但门禁不变
    session = _pipeline_project(tmp_path, "session", with_profile=True)
    rc3, out = _cli(monkeypatch, capsys,
                    _argv(session, ["--session-precision",
                                    str(tmp_path / "missing.jsonl")]))
    assert rc3 == 2
    assert "[会话精度]" in out
    assert _norm_report(session, _report_text(session)) == \
        _norm_report(base, baseline_report)


if __name__ == "__main__":
    pytest.main([__file__, "-q"])
