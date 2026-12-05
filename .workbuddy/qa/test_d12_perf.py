# -*- coding: utf-8 -*-
"""D12 · 性能基线 + 可靠性（9 条）

被审对象：D:\\Workbuddy\\写作库\\engine（严格只读）
所有产物落临时目录；LLM 处于 workbuddy/dry_run 模式，全程不发网络流量。
本文件只做本地单次/小规模基线测量，不做并发压测；所有数值如实记录，不设虚构阈值。

运行：python -m unittest test_d12_perf -v
"""
import csv
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
import unittest

QA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, QA)
from _common import (DEMO_CHAPTER, DEMO_OUTLINE, DEMO_LEDGER, ENGINE, TABLES,
                     Project, run_cli, run_py, walk_files)

BUDGET = 80000  # config.quality_rules.inject_budget_chars，来源 config.json:378
RESULTS = {}

# 性能回归门禁：基线来自交付目标 engine 的实测，不是虚构绝对阈值。
# 口径：当前实测 <= 2x 基线；基线文件缺失即失败（fail-closed）。
with open(os.path.join(QA, "_d12_baseline.json"), encoding="utf-8") as _bf:
    _BASE = json.load(_bf)
BASELINE = _BASE["metrics"]
REGRESSION_FACTOR = float(_BASE["regression_factor"])


def _rec(key, **kw):
    RESULTS[key] = kw
    print("[MEASURE] %s %s" % (key, json.dumps(kw, ensure_ascii=False)))


def _timed(args, timeout=180):
    """返回 (rc, stdout, stderr, elapsed, err)。超时不抛，记录 err='TIMEOUT'。"""
    t0 = time.perf_counter()
    try:
        rc, so, se = run_cli("run_pipeline.py", args, timeout=timeout)
        return rc, so, se, time.perf_counter() - t0, None
    except subprocess.TimeoutExpired:
        return None, "", "", time.perf_counter() - t0, "TIMEOUT"


def _findings(stdout):
    m = re.search(r"产生发现\s+(\d+)\s+条", stdout or "")
    return int(m.group(1)) if m else None


def _conclusion(stdout):
    m = re.search(r"\[结论\]\s*(.+)", stdout or "")
    return m.group(1).strip() if m else None


def _assert_within_baseline(case, key, actual):
    """相对回归门禁：实测 <= 2x 已落基线。基线缺失/测量失败均 fail-closed。"""
    base = BASELINE.get(key)
    case.assertIsNotNone(base, "【门禁缺陷】_d12_baseline.json 缺键 %s" % key)
    case.assertIsNotNone(actual, "【测量缺陷】%s 未取得实测值，不能判定性能" % key)
    ceiling = round(float(base) * REGRESSION_FACTOR, 4)
    case.assertLessEqual(
        actual, ceiling,
        "【性能退化】%s 实测 %.4fs 超过基线 %.4fs 的 %.1f 倍上限 %.4fs"
        % (key, actual, float(base), REGRESSION_FACTOR, ceiling))


def _gen_body(n):
    """合成 n 字正文：循环使用中性合规段落，避免触发大量发现。"""
    pool = [
        "山间云雾缓缓流动，叶尘静坐于青石之上，呼吸平稳，心境如水般澄澈。",
        "远处松涛阵阵，微风拂过竹林，带来一阵清新的草木之气，令人心神安宁。",
        "他抬眼望向天际，只见白云悠悠，飞鸟成行，一派宁静祥和的景象。",
        "溪水潺潺流过山脚，清澈见底，几尾游鱼在水中悠然自得地穿梭嬉戏。",
        "日光透过树梢洒落，斑驳的光影在地面的落叶上轻轻摇曳，岁月静好。",
        "老人缓缓品了一口清茶，神情安然，仿佛世间万物都与他再无关联。",
        "夜色渐临，星光点点，整个山谷沉浸在一种温柔而静谧的氛围之中。",
        "他收起长剑，缓缓站起身来，目光平和地望向远方连绵起伏的山峦。",
    ]
    s, i = "", 0
    while len(s) < n:
        s += pool[i % len(pool)]
        i += 1
    return s[:n]


def _inflate_tables(proj, rows=1000, unique=True):
    """把临时项目 8 张台账各扩到 rows 行（csv 写回）。返回每张表实际行数。"""
    counts = {}
    for t in TABLES:
        fp = os.path.join(proj.ledger, t + ".csv")
        with open(fp, encoding="utf-8-sig", newline="") as f:
            rr = list(csv.reader(f))
        header = rr[0]
        template = rr[1] if len(rr) > 1 else [""] * len(header)
        with open(fp, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            for i in range(rows):
                row = list(template)
                if unique and row:
                    row[0] = "%s%04d" % (t[:3].upper(), i)
                w.writerow(row)
        counts[t] = rows
    return counts


class D12PerfReliability(unittest.TestCase):

    @classmethod
    def tearDownClass(cls):
        fp = os.path.join(QA, "_d12_results.json")
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(RESULTS, f, ensure_ascii=False, indent=2)
        print("[MEASURE] results_file=%s" % fp)

    # ---- 1. demo 章完整 run_pipeline 单次耗时（3 次取中位数）----
    def test_01_demo_pipeline_baseline(self):
        p = Project("D12基线")
        try:
            out = p.out("d12_01")
            args = ["--chapter", DEMO_CHAPTER, "--outline", DEMO_OUTLINE,
                    "--chapter-no", "8", "--ledger-dir", DEMO_LEDGER, "--out", out]
            times, rcs, fcs = [], [], []
            for _ in range(3):
                rc, so, se, el, err = _timed(args)
                times.append(round(el, 4))
                rcs.append(rc)
                fcs.append(_findings(so))
            with open(DEMO_CHAPTER, "rb") as fh:
                raw = fh.read()
            median_s = round(statistics.median(times), 4)
            _rec("D12-1_demo_pipeline",
                 bytes=len(raw), chars=len(raw.decode("utf-8")),
                 runs_s=times, median_s=median_s,
                 rc=rcs, findings=fcs, conclusion=_conclusion(so))
            _assert_within_baseline(self, "demo_pipeline_median_s", median_s)
        finally:
            p.cleanup()

    # ---- 2. 合成 10000 字正文单次耗时 ----
    def test_02_body_10k(self):
        p = Project("D12基线")
        try:
            text = _gen_body(10000)
            body = p.chapter(text, "b10k.md")
            out = p.out("d12_02")
            rc, so, se, el, err = _timed([
                "--chapter", body, "--chapter-no", "8",
                "--ledger-dir", DEMO_LEDGER, "--out", out])
            _rec("D12-2_body_10k", chars=len(text), elapsed_s=round(el, 4),
                 rc=rc, findings=_findings(so), err=err)
            _assert_within_baseline(self, "body_10k_s", round(el, 4))
        finally:
            p.cleanup()

    # ---- 3. 合成 100000 字正文单次耗时，记录是否超 180s ----
    def test_03_body_100k(self):
        p = Project("D12基线")
        try:
            text = _gen_body(100000)
            body = p.chapter(text, "b100k.md")
            out = p.out("d12_03")
            rc, so, se, el, err = _timed([
                "--chapter", body, "--chapter-no", "8",
                "--ledger-dir", DEMO_LEDGER, "--out", out], timeout=180)
            _rec("D12-3_body_100k", chars=len(text),
                 elapsed_s=round(el, 4) if err is None else None,
                 exceeded_180s=(err == "TIMEOUT"),
                 rc=rc, findings=_findings(so), err=err)
            _assert_within_baseline(
                self, "body_100k_s", round(el, 4) if err is None else None)
        finally:
            p.cleanup()

    # ---- 4. 8 张台账各扩到 1000 行后 run_pipeline 耗时 ----
    def test_04_big_ledger_pipeline(self):
        p = Project("D12大台账")
        try:
            counts = _inflate_tables(p, rows=1000)
            body = p.chapter("叶尘静坐修炼，山间云雾流转，心境澄澈。\n" * 30)
            out = p.out("d12_04")
            rc, so, se, el, err = _timed([
                "--chapter", body, "--chapter-no", "8",
                "--ledger-dir", p.ledger, "--out", out])
            _rec("D12-4_big_ledger_pipeline", tables=counts,
                 elapsed_s=round(el, 4) if err is None else None,
                 rc=rc, findings=_findings(so), err=err)
            _assert_within_baseline(
                self, "big_ledger_pipeline_s", round(el, 4) if err is None else None)
        finally:
            p.cleanup()

    # ---- 5. context_pack.build_pack 对大台账装配耗时 + 产出字符数（是否触预算）----
    def test_05_build_pack_big_ledger(self):
        p = Project("D12大台账")
        try:
            _inflate_tables(p, rows=1000)
            with open(os.path.join(ENGINE, "config.json"), encoding="utf-8") as fh:
                cfg = json.load(fh)
            code = r'''
import sys, json, time
sys.path.insert(0, r"%s")
from ledger import Ledger
import context_pack
with open(r"%s", encoding="utf-8") as fh:
    cfg = json.load(fh)
led = Ledger(r"%s")
t0 = time.perf_counter()
pack = context_pack.build_pack(cfg, led, {"summaries": r"%s"}, 9, "",
                               for_generation=True, body="叶尘")
dt = time.perf_counter() - t0
text = context_pack.pack_to_text(pack)
sec = sum(len(s["text"]) for s in pack["sections"])
print("__D12PACK__" + json.dumps({"elapsed_s": round(dt, 4),
      "sections": len(pack["sections"]), "pack_text_chars": len(text),
      "sections_sum_chars": sec, "budget": cfg["quality_rules"]["inject_budget_chars"]}))
''' % (ENGINE, os.path.join(ENGINE, "config.json"), p.ledger, p.ledger)
            rc, so, se = run_py(code, timeout=180)
            hit = [l for l in (so or "").splitlines() if l.startswith("__D12PACK__")]
            data = json.loads(hit[0].replace("__D12PACK__", "")) if hit else {"err": (se or "")[:200]}
            data["hits_budget"] = data.get("sections_sum_chars", 0) >= BUDGET
            # 附：build_pack 随台账规模的增长（100/500/1000 三点）
            scaling = []
            for n in (100, 500, 1000):
                _inflate_tables(p, rows=n)
                code2 = code.replace('build_pack(cfg, led', 'build_pack(cfg, led')
                rc2, so2, se2 = run_py(code2, timeout=180)
                h2 = [l for l in (so2 or "").splitlines() if l.startswith("__D12PACK__")]
                if h2:
                    d2 = json.loads(h2[0].replace("__D12PACK__", ""))
                    scaling.append({"rows": n, "elapsed_s": d2["elapsed_s"],
                                    "pack_text_chars": d2["pack_text_chars"]})
            data["scaling_100_500_1000"] = scaling
            _rec("D12-5_build_pack", **data)
            _assert_within_baseline(self, "build_pack_s", data.get("elapsed_s"))
        finally:
            p.cleanup()

    # ---- 6. 同一输入连跑 5 次，结论是否稳定 ----
    def test_06_repeat_stability(self):
        p = Project("D12稳定性")
        try:
            out = p.out("d12_06")
            args = ["--chapter", DEMO_CHAPTER, "--outline", DEMO_OUTLINE,
                    "--chapter-no", "8", "--ledger-dir", DEMO_LEDGER, "--out", out]
            obs = []
            for _ in range(5):
                rc, so, se, el, err = _timed(args)
                obs.append({"rc": rc, "findings": _findings(so),
                            "conclusion": _conclusion(so)})
            sigs = set((o["rc"], o["findings"], o["conclusion"]) for o in obs)
            _rec("D12-6_repeat_stability", runs=obs, distinct_signatures=len(sigs),
                 stable=(len(sigs) == 1))
            self.assertEqual(len(sigs), 1,
                             "【可靠性缺陷】同一输入连跑 5 次结论不稳定：%s" % obs)
        finally:
            p.cleanup()

    # ---- 7. 连续 20 次 import+调用后进程内存增长（tracemalloc）----
    def test_07_memory_tracemalloc(self):
        p = Project("D12内存")
        try:
            code = r'''
import sys, json, importlib, tracemalloc
sys.path.insert(0, r"%s")
import ledger, context_pack, gate, experts, report, rules_loader, entity_linker
cfg = json.load(open(r"%s", encoding="utf-8"))
d = r"%s"
tracemalloc.start()
samples = []
for i in range(20):
    importlib.reload(ledger)
    importlib.reload(context_pack)
    led = ledger.Ledger(d)
    pack = context_pack.build_pack(cfg, led, {"summaries": d}, 9, "",
                                   for_generation=True, body="叶尘")
    cur, peak = tracemalloc.get_traced_memory()
    samples.append(cur)
    del pack, led
print("__D12MEM__" + json.dumps({"samples": samples,
      "first": samples[0], "last": samples[-1],
      "growth_bytes": samples[-1] - samples[0], "peak_bytes": peak}))
''' % (ENGINE, os.path.join(ENGINE, "config.json"), p.ledger)
            rc, so, se = run_py(code, timeout=180)
            hit = [l for l in (so or "").splitlines() if l.startswith("__D12MEM__")]
            data = json.loads(hit[0].replace("__D12MEM__", "")) if hit else {"err": (se or "")[:200]}
            _rec("D12-7_memory", **data)
        finally:
            p.cleanup()

    # ---- 8. 超时/中断后临时产物残留（是否产生半截报告）----
    def test_08_interruption_residue(self):
        p = Project("D12中断")
        try:
            body = p.chapter(_gen_body(20000), "b20k.md")
            out = p.out("d12_08")
            env = dict(os.environ)
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUTF8"] = "1"
            cmd = [sys.executable, os.path.join(ENGINE, "run_pipeline.py"),
                   "--chapter", body, "--chapter-no", "8",
                   "--ledger-dir", DEMO_LEDGER, "--out", out]
            # 多个终止点扫描：覆盖报告写入前后的窗口，检查半截报告/残留
            sweep = []
            for delay in (0.05, 0.15, 0.25, 0.35, 0.45):
                sub = os.path.join(out, "t%s" % str(delay).replace(".", ""))
                os.makedirs(sub, exist_ok=True)
                c = [sys.executable, os.path.join(ENGINE, "run_pipeline.py"),
                     "--chapter", body, "--chapter-no", "8",
                     "--ledger-dir", DEMO_LEDGER, "--out", sub]
                proc = subprocess.Popen(c, cwd=ENGINE, env=env,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                time.sleep(delay)
                if proc.poll() is None:
                    proc.terminate()
                try:
                    proc.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
                files = [os.path.relpath(f, sub) for f in walk_files(sub)]
                reports = [f for f in files if os.path.basename(f).startswith("report_")]
                half = []
                for f in reports:
                    with open(os.path.join(sub, f), encoding="utf-8", errors="replace") as fh:
                        txt = fh.read()
                    if "结论" not in txt:
                        half.append(f)
                sweep.append({"kill_after_s": delay, "out_files": files,
                              "report_files": reports, "half_reports": half})
            any_half = [s for s in sweep if s["half_reports"]]
            _rec("D12-8_interruption_residue", sweep=sweep,
                 any_half_reports=bool(any_half),
                 note="多终止点扫描；检查超时/中断后输出目录是否残留半截报告")
        finally:
            p.cleanup()

    # ---- 9. 大台账下 ledger.load 耗时增长是否线性（100/500/1000 三点）----
    def test_09_ledger_load_scaling(self):
        p = Project("D12台账线性")
        try:
            with open(os.path.join(DEMO_LEDGER, "character.csv"),
                      encoding="utf-8-sig", newline="") as f:
                rr = list(csv.reader(f))
            header, template = rr[0], rr[1]
            pts = []
            for n in (100, 500, 1000):
                rows = []
                for i in range(n):
                    row = list(template)
                    row[0] = "人物%05d" % i
                    rows.append(row)
                p.overwrite_table("character", header, rows)
                code = r'''
import sys, json, time
sys.path.insert(0, r"%s")
from ledger import Ledger
led = Ledger(r"%s")
ts = []
for _ in range(3):
    t0 = time.perf_counter()
    rows = led.load("character")
    ts.append(time.perf_counter() - t0)
print("__D12LOAD__" + json.dumps({"median_s": round(sorted(ts)[1], 5),
      "runs_s": [round(x, 5) for x in ts], "loaded": len(rows)}))
''' % (ENGINE, p.ledger)
                rc, so, se = run_py(code, timeout=180)
                hit = [l for l in (so or "").splitlines() if l.startswith("__D12LOAD__")]
                d = json.loads(hit[0].replace("__D12LOAD__", "")) if hit else {"err": (se or "")[:200]}
                d["rows"] = n
                pts.append(d)
            _rec("D12-9_ledger_load_scaling", points=pts)
        finally:
            p.cleanup()


if __name__ == "__main__":
    unittest.main(verbosity=2)
