# -*- coding: utf-8 -*-
"""C108-ITER 零依赖微型变异测试探针（标准库 only）。

在 tempfile 沙箱副本上做源码文本级变异，用既有 5 个 qa_*.py 作独立 oracle；
原文件只读、结束清理，前后 SHA256 双重证明未改。判据来自
c108_mutation_probe_criteria.json，运行时重算 criteria_hash，漂移 fail-closed。

运行：python c108_mutation_probe.py
产物：output/mutation/mutation_report.json
"""
from __future__ import unicode_literals

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import token_length_guide  # noqa: E402

CRITERIA_FP = os.path.join(HERE, "c108_mutation_probe_criteria.json")
REPORT_FP = os.path.join(HERE, "output", "mutation", "mutation_report.json")
CHANGE = "C108-ITER"
COPY_DIRS = ("demo", "init_templates", "eval")
ORACLES = (
    "qa_route_exec_closure_failclosed.py",
    "qa_release_gate_failclosed.py",
    "qa_report_incomplete.py",
    "qa_demo_baseline.py",
    "qa_smoke.py",
)
PYTEST_TIMEOUT_SEC = 120


def _m(mid, file, function, line, operator, before, after, note):
    return {"id": mid, "file": file, "function": function, "line": line,
            "operator": operator, "before": before, "after": after, "note": note}


REAL_MUTANTS = (
    _m("M-REC-001", "route_exec_closure.py", "compare", 45, "COMPARE_FLIP",
       "x not in es or x in fs", "x in es or x in fs",
       "翻转 missing 的 not in 判定，漏报未执行专家"),
    _m("M-REC-002", "route_exec_closure.py", "compare", 48, "BOOL_FLIP",
       "if not p:", "if p:",
       "交换空集与非空集分支，空激活集被误判可信"),
    _m("M-REC-003", "route_exec_closure.py", "compare", 52, "BOOL_FLIP",
       "ok = not missing and not unexpected", "ok = not missing or not unexpected",
       "闭环布尔合成 and→or，差集非空仍可 ok"),
    _m("M-REP-001", "report.py", "incomplete_detail", 81, "COMPARE_FLIP",
       'errs = [f for f in norm if "专家执行异常" in f["title"]]',
       'errs = [f for f in norm if "专家执行异常" not in f["title"]]',
       "反转专家异常识别，incomplete 判定失效"),
    _m("M-REP-002", "report.py", "incomplete_detail", 88, "CONST_SWAP",
       "active = _active_experts(active_experts)", "active = []",
       "清空 active 声明清单，零发现专家被移出分母"),
    _m("M-REP-003", "report.py", "merge", 120, "BRANCH_DELETE",
       "hold = True      # 没查完就不能放行，即使没有 critical",
       "hold = False     # C108-BRANCH_DELETE",
       "删除检测不完整强制 hold 的效果"),
    _m("M-REP-004", "report.py", "merge", 111, "COMPARE_FLIP",
       'hold = any(f["severity"] == "critical" for f in findings)',
       'hold = any(f["severity"] != "critical" for f in findings)',
       "翻转 critical 判定，放行/拦截语义倒置"),
    _m("M-REP-005", "report.py", "exit_code", 55, "BOOL_FLIP",
       'if incomplete or any(f["severity"] == "critical" for f in norm):',
       'if incomplete and any(f["severity"] == "critical" for f in norm):',
       "or→and，critical 单独存在时不再返回 2"),
    _m("M-RLG-001", "release_gate.py", "_rhythm_check", 90, "COMPARE_FLIP",
       'if rhythm.get("enabled") is not True:', 'if rhythm.get("enabled") is True:',
       "节奏门禁启用判定翻转，R13 分支被短路"),
    _m("M-RLG-002", "release_gate.py", "_rhythm_check", 92, "COMPARE_FLIP",
       'require_profile = rhythm.get("require_profile", False) is True',
       'require_profile = rhythm.get("require_profile", False) is False',
       "require_profile 判定翻转"),
    _m("M-RLG-003", "release_gate.py", "_rhythm_check", 99, "BOOL_FLIP",
       "if require_profile and rhythm_fail_closed:",
       "if require_profile and not rhythm_fail_closed:",
       "R13 缺失画像分支布尔翻转"),
    _m("M-RLG-004", "release_gate.py", "check", 163, "COMPARE_FLIP",
       'if rg.get("enabled") is False:', 'if rg.get("enabled") is True:',
       "发布门禁启用判定翻转，R3/R4/R5/R7 全跳过"),
    _m("M-RLG-005", "release_gate.py", "_rhythm_check", 116, "BOOL_FLIP",
       "if rhythm_fail_closed:", "if not rhythm_fail_closed:",
       "判据加载异常的 fail-closed 分支翻转"),
    _m("M-RLG-006", "release_gate.py", "describe", 265, "COMPARE_FLIP",
       'if not rg or rg.get("enabled") is False:',
       'if not rg or rg.get("enabled") is True:',
       "describe 的启用状态翻转，异常策略描述失真"),
    _m("M-WC-001", "wordcount.py", "check_chapter", 130, "BOOL_FLIP",
       "if not lo and not hi:", "if lo and hi:",
       "无预算 fail-closed 分支被反转"),
    _m("M-WC-002", "wordcount.py", "check_chapter", 115, "COMPARE_FLIP",
       'fail_closed = wc.get("fail_closed", True) is not False',
       'fail_closed = wc.get("fail_closed", True) is False',
       "fail_closed 配置判定翻转"),
    _m("M-WC-003", "wordcount.py", "parse_budget", 81, "CONST_SWAP",
       '"min": lo, "max": hi', '"min": hi, "max": lo',
       "章卡区间上下限互换"),
    _m("M-WC-004", "wordcount.py", "parse_budget", 58, "COMPARE_FLIP",
       "no == chapter_no", "no != chapter_no",
       "章号匹配翻转，指定章节预算解析失败"),
)

STRONG_CONTROL = _m(
    "C-STRONG-001", "route_exec_closure.py", "compare", 52, "CONST_SWAP",
    "ok = not missing and not unexpected", "ok = True",
    "已知强变异：闭环结果恒真，必须被 oracle 杀死")
WEAK_CONTROL = _m(
    "C-WEAK-001", "report.py", "describe_only", 3, "BRANCH_DELETE",
    '"""report.py — 质检报告合并器',
    '"""report.py — 质检报告合并器（C108弱对照）',
    "已知弱变异：仅改文档字符串，行为不变，应 survived")


def _sha256_file(fp):
    with open(fp, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _target_hashes():
    return {name: _sha256_file(os.path.join(HERE, name))
            for name in ("route_exec_closure.py", "report.py",
                         "release_gate.py", "wordcount.py")}


def _load_criteria():
    data = token_length_guide.load_criteria(CRITERIA_FP)
    if data.get("criteria_id") != "c108_mutation_probe":
        raise RuntimeError("判据 ID 不符：%s" % data.get("criteria_id"))
    if float(data.get("kill_rate_threshold")) != 0.80:
        raise RuntimeError("kill_rate 门槛被改动：%s" % data.get("kill_rate_threshold"))
    if _target_hashes() != data.get("source_sha256"):
        raise RuntimeError("目标源码 SHA256 与冻结判据不符，拒绝运行")
    return data


def _atomic_write_json(fp, obj):
    d = os.path.dirname(os.path.abspath(fp))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".mutation_", suffix=".tmp", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")
        os.replace(tmp, fp)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _copy_sandbox(dst):
    for name in os.listdir(HERE):
        sp = os.path.join(HERE, name)
        if os.path.isfile(sp):
            if name.startswith("."):
                continue
            shutil.copy2(sp, os.path.join(dst, name))
        elif os.path.isdir(sp) and name in COPY_DIRS:
            shutil.copytree(sp, os.path.join(dst, name),
                            ignore=shutil.ignore_patterns("__pycache__"))


def _apply_mutation(sandbox, mutant):
    fp = os.path.join(sandbox, mutant["file"])
    with open(fp, encoding="utf-8") as f:
        text = f.read()
    before, after = mutant["before"], mutant["after"]
    count = text.count(before)
    if count != 1:
        raise RuntimeError("%s 变异片段匹配 %d 次，拒绝猜测：%r"
                           % (mutant["id"], count, before[:60]))
    lines = text[:text.index(before)].count("\n") + 1
    with open(fp, "w", encoding="utf-8", newline="") as f:
        f.write(text.replace(before, after, 1))
    return lines


def _run_oracles(sandbox):
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = sandbox
    results = []
    for oracle in ORACLES:
        cmd = [sys.executable, "-m", "pytest", oracle, "-q",
               "-p", "no:cacheprovider"]
        t0 = time.perf_counter()
        try:
            cp = subprocess.run(cmd, cwd=sandbox, env=env,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT,
                                universal_newlines=True,
                                timeout=PYTEST_TIMEOUT_SEC)
            rc, out = cp.returncode, cp.stdout
        except subprocess.TimeoutExpired as ex:
            rc, out = -9, "TIMEOUT %s" % ex
        results.append({
            "oracle": oracle,
            "returncode": rc,
            "duration_sec": round(time.perf_counter() - t0, 3),
            "output_tail": (out or "")[-600:],
        })
    return results


def _run_in_sandbox(mutant=None, kind="real"):
    sandbox = tempfile.mkdtemp(prefix="c108_mut_")
    try:
        _copy_sandbox(sandbox)
        actual_line = None
        if mutant is not None:
            actual_line = _apply_mutation(sandbox, mutant)
        results = _run_oracles(sandbox)
        killers = [r["oracle"] for r in results if r["returncode"] != 0]
        rec = {
            "id": mutant["id"] if mutant else "BASELINE-000",
            "kind": kind,
            "status": "killed" if killers else "survived",
            "killers": killers,
            "oracle_results": results,
        }
        if mutant is not None:
            rec.update({
                "target": {"file": mutant["file"], "function": mutant["function"],
                           "line": mutant["line"], "line_actual": actual_line},
                "operator": mutant["operator"],
                "before": mutant["before"],
                "after": mutant["after"],
                "note": mutant["note"],
            })
        return rec
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)


def probe_single(mutant, kind="real"):
    """QA 复跑单个变异体：判据校验后返回 kill/survive 明细，不写产物。"""
    _load_criteria()
    return _run_in_sandbox(mutant, kind)


def run_probe():
    criteria = _load_criteria()
    hashes_before = _target_hashes()
    executed_at = datetime.now().isoformat(timespec="seconds")

    baseline = _run_in_sandbox(None, "baseline")
    baseline_ok = not baseline["killers"]

    strong = _run_in_sandbox(STRONG_CONTROL, "control")
    weak = _run_in_sandbox(WEAK_CONTROL, "control")
    controls = {
        "baseline": {
            "expected": "all_oracle_pass",
            "actual": "all_oracle_pass" if baseline_ok else "failed",
            "pass": baseline_ok,
            "detail": baseline,
        },
        "strong": {
            "expected": "killed",
            "actual": strong["status"],
            "pass": strong["status"] == "killed",
            "detail": strong,
        },
        "weak": {
            "expected": "survived",
            "actual": weak["status"],
            "pass": weak["status"] == "survived",
            "detail": weak,
        },
    }

    mutants = [_run_in_sandbox(m, "real") for m in REAL_MUTANTS]
    killed = sum(1 for m in mutants if m["status"] == "killed")
    survived = len(mutants) - killed
    denom = killed + survived
    kill_rate = round(killed / float(denom), 4) if denom else 0.0
    threshold = float(criteria["kill_rate_threshold"])
    controls_pass = all(c["pass"] for c in controls.values())
    hashes_after = _target_hashes()
    unchanged = hashes_before == hashes_after == criteria["source_sha256"]

    report = {
        "version": "1.0",
        "change": CHANGE,
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "attribution": {
            "engine_path": HERE,
            "python_version": sys.version,
            "python_executable": sys.executable,
            "platform": platform.platform(),
            "executed_at": executed_at,
            "criteria_hash": criteria["criteria_hash"],
            "command": "python c108_mutation_probe.py",
            "hardware_note": "验收口径：Windows11 / Python3.13 / 零第三方运行时依赖",
        },
        "kill_rate": kill_rate,
        "kill_rate_threshold": threshold,
        "killed": killed,
        "survived": survived,
        "total": denom,
        "pass": kill_rate >= threshold and controls_pass and unchanged,
        "controls_pass": controls_pass,
        "original_source_sha256_unchanged": unchanged,
        "source_sha256_before": hashes_before,
        "source_sha256_after": hashes_after,
        "baseline": baseline,
        "controls": controls,
        "mutants": mutants,
        "method": {
            "sandbox": "tempfile.mkdtemp；仅复制顶层源码/配置与 demo/init_templates",
            "kill_rule": criteria["kill_rate_rule"],
            "kill_definition": criteria["kill_definition"],
            "oracles": list(ORACLES),
            "pytest_timeout_sec": PYTEST_TIMEOUT_SEC,
        },
    }
    _atomic_write_json(REPORT_FP, report)
    if not report["pass"]:
        raise RuntimeError(
            "C108 探针未通过：kill_rate=%.4f threshold=%.2f controls_pass=%s unchanged=%s"
            % (kill_rate, threshold, controls_pass, unchanged))
    return report


if __name__ == "__main__":
    r = run_probe()
    print("[C108] kill_rate=%.4f killed=%d survived=%d report=%s"
          % (r["kill_rate"], r["killed"], r["survived"], REPORT_FP))
