# -*- coding: utf-8 -*-
"""C104-ITER 性能基线测试：3 档负载 × 3 次取中位数 × 2× 相对门禁。

零第三方依赖：time.perf_counter + tracemalloc + statistics.median。
负载：
  1) demo_replay：_qa_demo_replay.replay() 单次回放（不跑 516 章压测）；
  2) small_batch：临时夹具上 12 章 release_gate + wordcount 小规模批量；
  3) wordcount_pure：count_chars/count_han 纯函数循环。
首次运行写 output/perf_baseline/perf_baseline.json；后续运行实测 ≤2× 基线即通过。
归因字段含 engine 绝对路径、解释器、平台、硬件标注（i7-1165G7/16G/核显）。

运行：python -m pytest qa_perf_baseline.py -q
强制重建：QA_PERF_BASELINE_RESET=1 python -m pytest qa_perf_baseline.py -q
"""
from __future__ import unicode_literals

import contextlib
import gc
import io
import json
import os
import platform
import statistics
import sys
import tempfile
import time
import tracemalloc

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import _qa_demo_replay  # noqa: E402
import release_gate  # noqa: E402
import wordcount  # noqa: E402

BASELINE_FP = os.path.join(HERE, "output", "perf_baseline", "perf_baseline.json")
CHANGE = "C104-ITER"
VERSION = "1.0"
HARDWARE_LABEL = "i7-1165G7/16G/核显"
RUNS = 3
RATIO_LIMIT = 2.0
MIN_LIMIT_SEC = {"demo_replay": 0.05, "small_batch": 0.02, "wordcount_pure": 0.005}
MEMORY_LIMIT_MB = {"demo_replay": 8.0, "small_batch": 8.0, "wordcount_pure": 4.0}
CASES = tuple(MEMORY_LIMIT_MB)

BATCH_BODY = (
    "这是一段用于性能基线的稳定叙述文本，句式长度保持一致，不含中文引号，也不制造门禁异常。"
    "第二段同样由两个长度相近的叙述句构成，用来模拟常规章节的软校验负载。"
)
BATCH_CFG = {
    "quality_rules": {
        "release_gate": {
            "enabled": True,
            "tolerance": 0.99,
            "single_sentence_min_chars": 25,
            "dialogue_narration_min_chars": 10,
            "rhythm_gate": {"enabled": False},
        },
        "wordcount": {
            "enabled": True,
            "min_chars": 0,
            "max_chars": 100000,
            "fail_closed": True,
        },
    }
}
WC_TEXT = "汉字测试，句子。" * 40


def _atomic_write_json(fp, obj):
    d = os.path.dirname(os.path.abspath(fp))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".perf_", suffix=".tmp", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")
        os.replace(tmp, fp)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _attribution():
    return {
        "engine_path": HERE,
        "python_version": sys.version,
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "processor": platform.processor() or "未上报",
        "hardware_label": HARDWARE_LABEL,
        "hardware_note": "验收口径固定标注；不自动探测、不随运行机器漂移。",
    }


def _run_batch(ledger_dir):
    with io.open(os.path.join(ledger_dir, "style_profile.json"), "w",
                 encoding="utf-8") as f:
        json.dump({"sentence_chars": {"p50": 30},
                   "paragraph_chars": {"p50": 80}}, f, ensure_ascii=False)
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        for i in range(1, 13):
            release_gate.check(BATCH_BODY, "", i, BATCH_CFG, ledger_dir)
            wordcount.check_chapter(BATCH_BODY, None, i, BATCH_CFG)
    return 12


def _run_wordcount():
    acc = 0
    for _ in range(1000):
        acc += wordcount.count_chars(WC_TEXT) + wordcount.count_han(WC_TEXT)
    return acc


def _one_run(fn):
    gc.collect()
    was_tracing = tracemalloc.is_tracing()
    if not was_tracing:
        tracemalloc.start()
    else:
        tracemalloc.reset_peak()
    try:
        before, _peak = tracemalloc.get_traced_memory()
        t0 = time.perf_counter()
        fn()
        elapsed = time.perf_counter() - t0
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        if not was_tracing:
            tracemalloc.stop()
    return {
        "elapsed_sec": round(elapsed, 6),
        "peak_growth_mb": round(max(0, peak - before) / 1048576.0, 4),
    }


def _measure_case(fn):
    samples = [_one_run(fn) for _ in range(RUNS)]
    return {
        "runs": RUNS,
        "samples": samples,
        "elapsed_sec": round(statistics.median(
            [s["elapsed_sec"] for s in samples]), 6),
        "peak_growth_mb": round(statistics.median(
            [s["peak_growth_mb"] for s in samples]), 4),
    }


def _measure_all():
    with tempfile.TemporaryDirectory(prefix="qa_perf_batch_") as tmp:
        workloads = {
            "demo_replay": lambda: _qa_demo_replay.replay(),
            "small_batch": lambda: _run_batch(tmp),
            "wordcount_pure": _run_wordcount,
        }
        return {name: _measure_case(workloads[name]) for name in CASES}


def _method():
    return {
        "timer": "time.perf_counter",
        "memory": "tracemalloc.get_traced_memory（当前进程峰值增量，不含子进程）",
        "aggregation": "3 次取中位数",
        "relative_gate": "实测 ≤ 2× 基线；另有绝对下限防止亚毫秒抖动",
        "memory_gate_mb": MEMORY_LIMIT_MB,
        "absolute_floor_sec": MIN_LIMIT_SEC,
        "command": "python -m pytest qa_perf_baseline.py -q",
        "reset_command": "QA_PERF_BASELINE_RESET=1 python -m pytest qa_perf_baseline.py -q",
        "scope_note": "不跑 516 章大规模压测；demo 仅单次回放。",
    }


def _new_baseline(cases):
    return {
        "version": VERSION,
        "change": CHANGE,
        "attribution": _attribution(),
        "method": _method(),
        "gates": {"ratio_limit": RATIO_LIMIT, "memory_limit_mb": MEMORY_LIMIT_MB},
        "cases": cases,
    }


def _load_baseline():
    if os.path.isfile(BASELINE_FP):
        with io.open(BASELINE_FP, encoding="utf-8") as f:
            data = json.load(f)
        assert data.get("version") == VERSION and data.get("change") == CHANGE
        assert set(data.get("cases") or {}) == set(CASES), \
            "性能基线缺档位；用 QA_PERF_BASELINE_RESET=1 显式重建"
        for name in CASES:
            c = data["cases"][name]
            assert c.get("elapsed_sec", 0) > 0 and len(c.get("samples") or []) == RUNS
        return data
    fresh = _new_baseline(_measure_all())
    _atomic_write_json(BASELINE_FP, fresh)
    return fresh


@pytest.fixture(scope="module")
def baseline():
    """首次运行生成基线；显式重置后重建，其他情况只读比对。"""
    if os.environ.get("QA_PERF_BASELINE_RESET") == "1":
        fresh = _new_baseline(_measure_all())
        _atomic_write_json(BASELINE_FP, fresh)
    return _load_baseline()


def test_01_baseline_file_has_full_attribution(baseline):
    """归因字段完整：绝对路径 + 解释器 + 平台 + 固定硬件标注。"""
    attr = baseline["attribution"]
    for key in ("engine_path", "python_version", "python_executable", "platform",
                "processor", "hardware_label", "hardware_note"):
        assert attr.get(key), "性能基线缺归因字段 %s" % key
    assert os.path.isabs(attr["engine_path"])
    # Windows 盘符/路径大小写不敏感：跨 bash/PowerShell 启动只比 normcase。
    assert os.path.normcase(attr["engine_path"]) == os.path.normcase(HERE)
    assert attr["hardware_label"] == HARDWARE_LABEL
    assert baseline.get("change") == CHANGE
    assert "qa_perf_baseline.py" in baseline["method"].get("command", "")


def test_02_three_cases_within_2x_and_memory_gates(baseline):
    """三档实测与基线对拍：耗时 ≤2×，tracemalloc 峰值增长不超阈值。"""
    measured = _measure_all()
    for name in CASES:
        got = measured[name]
        ref = baseline["cases"][name]
        limit = max(RATIO_LIMIT * ref["elapsed_sec"], MIN_LIMIT_SEC[name])
        assert got["elapsed_sec"] <= limit, (
            "%s 耗时回退：实测 %.6fs > 2×基线/下限 %.6fs（基线 %.6fs）"
            % (name, got["elapsed_sec"], limit, ref["elapsed_sec"]))
        assert got["peak_growth_mb"] <= MEMORY_LIMIT_MB[name], (
            "%s 内存增长异常：%.4fMB > %.1fMB"
            % (name, got["peak_growth_mb"], MEMORY_LIMIT_MB[name]))
        assert len(got["samples"]) == RUNS


def test_03_baseline_replayable_method_recorded(baseline):
    """基线可复跑：方法、门禁、命令与档位全部落盘。"""
    method = baseline["method"]
    assert method["timer"] == "time.perf_counter"
    assert "tracemalloc" in method["memory"]
    assert method["aggregation"] == "3 次取中位数"
    assert method["relative_gate"].startswith("实测 ≤ 2×")
    assert set(method["memory_gate_mb"]) == set(CASES)
    assert os.path.isfile(BASELINE_FP), "基线文件应持久化以便复跑"
