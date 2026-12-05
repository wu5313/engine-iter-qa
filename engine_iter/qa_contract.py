# -*- coding: utf-8 -*-
"""C104-ITER 契约测试：消费者驱动契约冻结 + 逐字段对拍（零第三方依赖）。

契约文件：contracts/engine_contract.json
防篡改：同目录 engine_contract.sha256 与本文件两个常量双重固化；
        任何契约改动必须同步更新 change_log / sidecar / 测试常量，否则测试失败。
覆盖：
  1) run_pipeline → release_gate：findings 字段契约；
  2) gate.Gate.plan → moe_scheduler.build_plan：基础调度计划字段契约；
  3) moe_scheduler.build_plan → run_pipeline：带 resources/scheduler 的完整计划契约；
  4) model_baseline.WATCHED_SECTIONS 未覆盖 model_router 的契约缺口留痕。

运行：python -m pytest qa_contract.py -q
"""
from __future__ import unicode_literals

import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import gate  # noqa: E402
import model_baseline  # noqa: E402
import moe_scheduler  # noqa: E402
import release_gate  # noqa: E402

CONTRACT_FP = os.path.join(HERE, "contracts", "engine_contract.json")
SIDECAR_FP = os.path.join(HERE, "contracts", "engine_contract.sha256")
CONFIG_FP = os.path.join(HERE, "config.json")
GAP_REPORT_FP = os.path.join(HERE, "output", "contract_gap_report.json")

# C104-ITER：契约首次冻结值。显式更新契约时必须同步改这三处（含 change_log）。
EXPECTED_CONTRACT_SHA256 = "7e4125ce9144f92fbb8d381a0b52f4ed73087b111839426a543086368c6b3e1c"
EXPECTED_SCHEMA_SHA256 = "6002d73d5f5ed0c6a4dc1489d14ef80cf65c84709be788a3bcdf23b2d676cf03"
EXPECTED_CHANGE = "C104-ITER"


def _sha256_bytes(raw):
    return hashlib.sha256(raw).hexdigest()


def _load_contract():
    with io.open(CONTRACT_FP, "rb") as f:
        raw = f.read()
    data = json.loads(raw.decode("utf-8"))
    return data, raw


def _schema_hash(contract):
    raw = json.dumps(contract.get("consumers") or {}, ensure_ascii=False,
                     sort_keys=True, separators=(",", ":"))
    return _sha256_bytes(raw.encode("utf-8"))


def _atomic_write_json(fp, obj):
    d = os.path.dirname(os.path.abspath(fp))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".contract_", suffix=".tmp", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")
        os.replace(tmp, fp)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _type_ok(value, typ):
    if typ == "object":
        return isinstance(value, dict)
    if typ == "array":
        return isinstance(value, list)
    if typ == "string":
        return isinstance(value, str)
    if typ == "boolean":
        return type(value) is bool
    if typ == "integer":
        return type(value) is int
    if typ == "number":
        return type(value) in (int, float) and not isinstance(value, bool)
    if typ == "null":
        return value is None
    raise AssertionError("契约使用了未知类型：%r" % typ)


def _validate(value, schema, path):
    """校验契约的最小 JSON-Schema 子集（type/fields/items/enum/required）。"""
    typ = schema.get("type")
    assert _type_ok(value, typ), "%s 类型不符：期望 %s，实际 %s" % (
        path, typ, type(value).__name__)
    if "enum" in schema:
        assert value in schema["enum"], "%s 取值 %r 不在契约枚举 %r" % (
            path, value, schema["enum"])
    if typ == "object":
        fields = schema.get("fields") or {}
        for key, sub in fields.items():
            if key not in value:
                assert sub.get("required", True) is False, "%s 缺必填字段 %s" % (path, key)
                continue
            _validate(value[key], sub, "%s.%s" % (path, key))
        if schema.get("additional_allowed", True) is False:
            extra = sorted(set(value) - set(fields))
            assert not extra, "%s 出现契约未声明字段 %r" % (path, extra)
    elif typ == "array":
        items = schema.get("items")
        if items:
            for i, item in enumerate(value):
                _validate(item, items, "%s[%d]" % (path, i))
    return True


def _schema_of(contract, name):
    entry = (contract.get("consumers") or {}).get(name)
    assert entry, "契约缺消费者条目：%s" % name
    assert entry.get("change") == EXPECTED_CHANGE, \
        "契约条目 %s 的变更号不是 %s" % (name, EXPECTED_CHANGE)
    return entry["schema"]


def test_01_contract_file_hash_and_change_log_frozen():
    """契约与 sidecar/测试常量对拍；改动必须显式留痕。"""
    contract, raw = _load_contract()
    digest = _sha256_bytes(raw)
    assert digest == EXPECTED_CONTRACT_SHA256, \
        "契约文件被改动但未更新测试常量：%s != %s" % (digest, EXPECTED_CONTRACT_SHA256)

    with io.open(SIDECAR_FP, encoding="utf-8") as f:
        parts = f.read().strip().split()
    assert parts == [EXPECTED_CONTRACT_SHA256, "engine_contract.json", EXPECTED_CHANGE], \
        "契约 sidecar 不匹配或未标注变更号：%r" % parts
    assert _schema_hash(contract) == EXPECTED_SCHEMA_SHA256, \
        "契约 consumers 被改动但未更新 schema 常量"
    assert contract.get("change") == EXPECTED_CHANGE
    assert any(log.get("change") == EXPECTED_CHANGE
               for log in contract.get("change_log") or []), \
        "契约变更日志缺少 %s 留痕" % EXPECTED_CHANGE


def test_02_release_gate_findings_match_contract():
    """release_gate.check 的真实输出逐字段对拍 run_pipeline 消费契约。"""
    contract, _raw = _load_contract()
    schema = _schema_of(contract, "release_gate.findings")
    cfg = {"quality_rules": {"release_gate": {
        "enabled": True,
        "tolerance": 0.99,
        "single_sentence_min_chars": 25,
        "rhythm_gate": {"enabled": False},
    }}}
    tmp = tempfile.mkdtemp(prefix="qa_contract_rg_")
    try:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            found = release_gate.check("短句。", cfg=cfg, ledger_dir=tmp)
        assert found, "夹具未产出 finding，契约对拍失去意义"
        assert _validate(found, schema, "release_gate.findings")
        assert all(f.get("severity") in ("critical", "warning") for f in found)
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def test_03_gate_plan_and_build_plan_match_contract():
    """gate.plan 与 moe_scheduler.build_plan 真实输出逐字段对拍。"""
    contract, _raw = _load_contract()
    gate_schema = _schema_of(contract, "gate.plan")
    build_schema = _schema_of(contract, "moe_scheduler.build_plan")
    cfg = moe_scheduler.load_config(CONFIG_FP)
    tmp = tempfile.mkdtemp(prefix="qa_contract_plan_")
    try:
        gp = gate.Gate(CONFIG_FP, tmp).plan(
            "### 第 8 章\n战斗与突破", "本章正文描述战斗与突破。",
            chapter_no=8, ledger_dir=tmp)
        assert _validate(gp, gate_schema, "gate.plan")

        bp = moe_scheduler.build_plan(
            8, "### 第 8 章\n战斗与突破", "本章正文描述战斗与突破。",
            ledger_dir=tmp, cfg=cfg, config_path=CONFIG_FP)
        assert _validate(bp, build_schema, "moe_scheduler.build_plan")
        # 消费者视角：run_pipeline.py 直接读取的字段缺一即视为破坏性变更。
        assert {"baseline", "routed", "hit_baseline"} <= set(bp["experts"])
        assert "expert" in bp["generation"] and "hit_log" in bp["routing"]
        assert bp["key"] and bp["scheduler"]["plan_hash"]
        assert bp["resources"]["cost_limit_per_chapter"] >= 0
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def test_04_model_router_coverage_gap_recorded_and_reported():
    """model_router 未纳入 WATCHED_SECTIONS：缺口必须与契约留痕一致并出报告。"""
    contract, _raw = _load_contract()
    cfg = moe_scheduler.load_config(CONFIG_FP)
    watched = tuple(model_baseline.WATCHED_SECTIONS)
    observed = "model_router" in cfg and "model_router" not in watched
    expected_status = "open" if observed else "resolved"

    gaps = [g for g in contract.get("gaps") or []
            if g.get("id") == "GAP-C104-001"]
    assert len(gaps) == 1, "契约必须恰好登记一条 GAP-C104-001"
    gap = gaps[0]
    assert gap.get("section") == "model_router"
    assert gap.get("change") == EXPECTED_CHANGE
    assert gap.get("status") == expected_status, (
        "实际覆盖情况与契约留痕不一致：observed=%s，契约 status=%s；"
        "请显式更新契约变更日志、sidecar 与测试常量" % (observed, gap.get("status")))

    report = {
        "change": EXPECTED_CHANGE,
        "gap_id": gap["id"],
        "section": gap["section"],
        "status": gap["status"],
        "observed_gap": observed,
        "config_has_model_router": "model_router" in cfg,
        "watched_sections": list(watched),
        "evidence": gap.get("evidence") or [],
        "resolution": gap.get("resolution") or "",
        "note": "契约缺口报告；C104-ITER 不修改 model_baseline.py 冻结文件。",
    }
    _atomic_write_json(GAP_REPORT_FP, report)
    with io.open(GAP_REPORT_FP, encoding="utf-8") as f:
        reread = json.load(f)
    assert reread["gap_id"] == gap["id"] and reread["status"] == expected_status
