# -*- coding: utf-8 -*-
"""任务 B：200+ 轮 tracemalloc 内存长稳测试（本地离线，非生产 SLO）。

被测的真实调用（全部在进程内执行，tracemalloc 可直接观测）：
  1) run_pipeline.main()  —— 等价于 CLI 全流程（门控/专家/报告/可选上下文包）
  2) context_pack.build_pack() + pack_to_text() —— 上下文装配真实函数
  3) Ledger.load() 对 8 张台账逐表加载 —— 台账总线真实函数

约束：不联网、不安装依赖、不修改 engine 源码；所有中间产物落临时目录，
结束时删除。结果写入 _memory_longrun.json。

判定口径（本地基线，不是生产 SLO）：
  residual = gc.collect() 之后 tracemalloc 的 current，代表"GC 后残留"。
  若 residual 随轮次呈显著单调上升（线性斜率 > 阈值且首/尾窗口均值差 > 阈值），
  判为"存在无界泄漏迹象"；否则判为"未见无界泄漏（仅本地基线）"。
"""
import argparse
import contextlib
import ctypes
import gc
import io
import json
import os
import shutil
import sys
import tempfile
import time
import tracemalloc
from ctypes import wintypes

QA = os.path.dirname(os.path.abspath(__file__))
ENGINE = r"D:\Workbuddy\写作库\engine"
DEMO_LEDGER = os.path.join(ENGINE, "demo", "ledger")
DEMO_CHAPTER = os.path.join(ENGINE, "demo", "chapter.md")
OUT_JSON = os.path.join(QA, "_memory_longrun.json")

TABLES = ["foreshadow", "state", "naming", "timeline",
          "character", "growth", "ensemble", "cp"]

# ---- 判定阈值（明示，便于复跑对照）----
LEAK_SLOPE_BYTES_PER_ROUND = 5 * 1024      # >5KB/轮
LEAK_GROWTH_BYTES = 512 * 1024             # 首/尾窗口差 >512KB
LEAK_R2_MIN = 0.60                         # 线性拟合优度下限


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def rss_bytes():
    """Windows 进程工作集（RSS 近似）；不可用返回 None，绝不臆造数字。"""
    try:
        h = ctypes.windll.kernel32.GetCurrentProcess()
        pmc = _PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(pmc)
        lib = ctypes.WinDLL("psapi")
        fn = lib.GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESS_MEMORY_COUNTERS),
                       wintypes.DWORD]
        fn.restype = wintypes.BOOL
        ok = fn(h, ctypes.byref(pmc), pmc.cb)
        if not ok:
            return None
        return int(pmc.WorkingSetSize)
    except Exception:
        return None


def p95(xs):
    s = sorted(xs)
    return round(s[int(0.95 * (len(s) - 1))], 4) if s else None


def linreg(xs, ys):
    """最小二乘：返回 (slope, intercept, r2)。"""
    n = len(xs)
    if n < 2:
        return 0.0, 0.0, 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return 0.0, my, 0.0
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = my - slope * mx
    sst = sum((y - my) ** 2 for y in ys)
    sse = sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys))
    r2 = 1.0 - sse / sst if sst else 0.0
    return slope, intercept, r2


def median(xs):
    s = sorted(xs)
    n = len(s)
    if not n:
        return None
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def snapshot_top(snapshot, limit=10):
    """返回按 traceback 聚合的 top 分配行（供泄漏归因）。"""
    out = []
    for st in snapshot.statistics("traceback")[:limit]:
        first = st.traceback[0] if st.traceback else None
        out.append({
            "size_bytes": st.size,
            "count": st.count,
            "file": getattr(first, "filename", None),
            "line": getattr(first, "lineno", None),
        })
    return out


def diff_top(later, earlier, limit=10):
    out = []
    for st in later.compare_to(earlier, "traceback")[:limit]:
        first = st.traceback[0] if st.traceback else None
        out.append({
            "size_diff_bytes": st.size_diff,
            "count_diff": st.count_diff,
            "file": getattr(first, "filename", None),
            "line": getattr(first, "lineno", None),
        })
    return out


def make_workload(chapter, ledger_dir, out_dir):
    """构造一轮真实调用；返回本轮内部耗时明细。"""
    import ledger as ledger_mod
    import context_pack as cp
    import run_pipeline

    t = {}
    # (1) Ledger.load：8 张表逐表真实加载
    t0 = time.perf_counter()
    led = ledger_mod.Ledger(ledger_dir)
    rows_total = 0
    for name in TABLES:
        rows_total += len(led.load(name))
    t["ledger_load_s"] = round(time.perf_counter() - t0, 6)
    t["ledger_rows"] = rows_total

    # (2) context_pack：真实装配 + 文本化
    t0 = time.perf_counter()
    with open(os.path.join(ENGINE, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    pack = cp.build_pack(cfg, led, {"summaries": ledger_dir}, 1,
                         "第八章 出场人物：叶尘。",
                         for_generation=True, body="叶尘出关，与叶孤鸿对峙。")
    text = cp.pack_to_text(pack)
    t["context_pack_s"] = round(time.perf_counter() - t0, 6)
    t["pack_chars"] = len(text)

    # (3) run_pipeline.main()：进程内调用，等价于 CLI 全流程
    t0 = time.perf_counter()
    old_argv = sys.argv
    rc = None
    try:
        sys.argv = ["run_pipeline.py", "--chapter", chapter,
                    "--ledger-dir", ledger_dir, "--out", out_dir,
                    "--chapter-no", "1"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            run_pipeline.main()
        rc = 0
    except SystemExit as ex:
        rc = ex.code
    finally:
        sys.argv = old_argv
    t["pipeline_s"] = round(time.perf_counter() - t0, 6)
    t["pipeline_rc"] = rc
    t["pipeline_stdout_len"] = len(buf.getvalue())
    del pack, text, cfg, led, buf
    return t


def isolation_diagnostic(rounds, chapter, ledger_dir, out_dir):
    """干净复跑：不保留逐轮记录，隔离测试脚手架自身的内存占用。

    主循环逐轮写入 result['rounds'] 会自身产生线性增长（每轮一个 dict），
    若直接用它判定泄漏会把"测试脚手架记账"误算成"产品泄漏"。本函数用同样的
    真实调用再跑一轮但不记账，只取首/中/末三点快照，得到 engine 侧净增长。
    """
    snap = {}
    resid = {}
    gc.disable()
    tracemalloc.start()
    try:
        mid = rounds // 2
        for i in range(1, rounds + 1):
            tracemalloc.reset_peak()
            make_workload(chapter, ledger_dir, out_dir)
            gc.collect()
            if i in (1, mid, rounds):
                snap[i] = tracemalloc.take_snapshot()
                resid[i] = tracemalloc.get_traced_memory()[0]
    finally:
        tracemalloc.stop()
        gc.enable()
    return {
        "label": "engine 侧净增长（已剔除脚手架逐轮记账）",
        "rounds": rounds,
        "residual_at_1_bytes": resid.get(1),
        "residual_at_mid_bytes": resid.get(mid),
        "residual_at_last_bytes": resid.get(rounds),
        "growth_1_to_last_bytes": (resid.get(rounds) - resid.get(1))
        if (1 in resid and rounds in resid) else None,
        "growth_mid_to_last_bytes": (resid.get(rounds) - resid.get(mid))
        if (mid in resid and rounds in resid) else None,
        "last_vs_first_diff_top": diff_top(snap[rounds], snap[1]) if 1 in snap and rounds in snap else [],
        "last_vs_mid_diff_top": diff_top(snap[rounds], snap[mid]) if mid in snap and rounds in snap else [],
    }


def main(rounds=210, run_diagnostic=True):
    sys.path.insert(0, ENGINE)
    root = tempfile.mkdtemp(prefix="qa_memlong_", dir=QA)
    ledger_dir = os.path.join(root, "ledger")
    out_dir = os.path.join(root, "out")
    shutil.copytree(DEMO_LEDGER, ledger_dir)
    os.makedirs(out_dir, exist_ok=True)
    chapter = os.path.join(root, "chapter.md")
    shutil.copy(DEMO_CHAPTER, chapter)

    result = {
        "meta": {
            "task": "B 200+轮 tracemalloc 内存长稳",
            "label": "本地基线，不是生产 SLO；未在生产环境压测",
            "rounds": rounds,
            "python": sys.version.split()[0],
            "engine": ENGINE,
            "calls": ["run_pipeline.main()", "context_pack.build_pack/pack_to_text", "Ledger.load x8"],
            "thresholds": {
                "leak_slope_bytes_per_round": LEAK_SLOPE_BYTES_PER_ROUND,
                "leak_growth_bytes": LEAK_GROWTH_BYTES,
                "leak_r2_min": LEAK_R2_MIN,
            },
        },
        "rounds": [],
        "snapshots": {},
        "summary": {},
    }

    snap_first = snap_mid = snap_last = None
    gc.disable()  # 由脚本在每轮末显式 gc.collect()，避免 GC 时机干扰读数
    tracemalloc.start()
    try:
        mid = rounds // 2
        for i in range(1, rounds + 1):
            tracemalloc.reset_peak()
            rss_before = rss_bytes()
            detail = make_workload(chapter, ledger_dir, out_dir)
            cur, peak = tracemalloc.get_traced_memory()
            rss_after_work = rss_bytes()

            collected = gc.collect()
            cur_after_gc, _ = tracemalloc.get_traced_memory()
            rss_after_gc = rss_bytes()

            rec = {
                "round": i,
                "current_bytes": cur,
                "peak_bytes": peak,
                "current_after_gc_bytes": cur_after_gc,
                "rss_before": rss_before,
                "rss_after_work": rss_after_work,
                "rss_after_gc": rss_after_gc,
                "gc_collected": collected,
                "gc_garbage_len": len(gc.garbage),
                "gc_counts": list(gc.get_count()),
            }
            rec.update(detail)
            result["rounds"].append(rec)

            if i == 1:
                snap_first = tracemalloc.take_snapshot()
            elif i == mid:
                snap_mid = tracemalloc.take_snapshot()
            elif i == rounds:
                snap_last = tracemalloc.take_snapshot()

            if i % 25 == 0 or i == rounds:
                print("[mem] round %d/%d residual=%.1fKB peak=%.1fKB rss=%.1fMB"
                      % (i, rounds, cur_after_gc / 1024.0, peak / 1024.0,
                         (rss_after_gc or 0) / 1048576.0))
    finally:
        tracemalloc.stop()
        gc.enable()

    # ---- 汇总判定 ----
    resid = [r["current_after_gc_bytes"] for r in result["rounds"]]
    peaks = [r["peak_bytes"] for r in result["rounds"]]
    rss = [r["rss_after_gc"] for r in result["rounds"] if r["rss_after_gc"] is not None]
    w = max(1, rounds // 10)
    xs = list(range(1, rounds + 1))
    slope, _intercept, r2 = linreg(xs, resid)
    # 用后半程斜率判定，避免启动期缓存预热（一次性爬升）被误判为泄漏
    half = rounds // 2
    tail_slope, _ic2, tail_r2 = linreg(list(range(half + 1, rounds + 1)), resid[half:])
    head = median(resid[:w])
    tail = median(resid[-w:])
    growth = (tail - head) if (head is not None and tail is not None) else None
    rss_head = median(rss[:w]) if rss else None
    rss_tail = median(rss[-w:]) if rss else None

    leak = (tail_slope > LEAK_SLOPE_BYTES_PER_ROUND and
            growth is not None and growth > LEAK_GROWTH_BYTES and
            tail_r2 >= LEAK_R2_MIN)

    result["summary"] = {
        "verdict": "存在无界泄漏迹象" if leak else "未见无界泄漏（仅本地基线）",
        "residual_first_window_median_bytes": head,
        "residual_last_window_median_bytes": tail,
        "residual_growth_bytes": growth,
        "residual_slope_bytes_per_round": round(slope, 2),
        "residual_r2": round(r2, 4),
        "residual_slope_second_half_bytes_per_round": round(tail_slope, 2),
        "residual_r2_second_half": round(tail_r2, 4),
        "peak_max_bytes": max(peaks) if peaks else None,
        "peak_median_bytes": median(peaks),
        "rss_after_gc_first_window_median_bytes": rss_head,
        "rss_after_gc_last_window_median_bytes": rss_tail,
        "rss_growth_bytes": (rss_tail - rss_head) if (rss_head is not None and rss_tail is not None) else None,
        "rss_note": "Windows 工作集近似值，含分配器碎片，仅作辅助证据，不作阈值判定",
        "gc_total_collected": sum(r["gc_collected"] for r in result["rounds"]),
        "gc_garbage_nonzero_rounds": sum(1 for r in result["rounds"] if r["gc_garbage_len"] > 0),
        "pipeline_error_rounds": [r["round"] for r in result["rounds"]
                                  if r["pipeline_rc"] not in (0, 2)],
    }

    result["snapshots"] = {
        "round1_top": snapshot_top(snap_first) if snap_first else [],
        "round_mid_top": snapshot_top(snap_mid) if snap_mid else [],
        "round_last_top": snapshot_top(snap_last) if snap_last else [],
        "last_vs_first_diff_top": diff_top(snap_last, snap_first) if snap_last and snap_first else [],
        "last_vs_mid_diff_top": diff_top(snap_last, snap_mid) if snap_last and snap_mid else [],
    }

    # ---- 隔离诊断：剔除脚手架记账后的 engine 净增长 ----
    if run_diagnostic:
        result["isolation_diagnostic"] = isolation_diagnostic(
            rounds, chapter, ledger_dir, out_dir)
        dg = result["isolation_diagnostic"]
        g1 = dg.get("growth_1_to_last_bytes")
        gm = dg.get("growth_mid_to_last_bytes")
        # engine 侧后半程仍在明显增长才升级为泄漏怀疑；后半程 <= 前半程视为预热趋稳
        engine_leak = (g1 is not None and gm is not None and
                       gm > LEAK_GROWTH_BYTES and gm > g1 * 0.5)
        if engine_leak:
            result["summary"]["verdict"] = "存在无界泄漏迹象（engine 侧后半程持续增长）"
            result["summary"]["verdict_basis"] = "isolation_diagnostic"
        else:
            result["summary"]["verdict_basis"] = (
                "主序列含脚手架记账；以 isolation_diagnostic 的 engine 净增长为准")
        result["summary"]["engine_net_growth_1_to_last_bytes"] = g1
        result["summary"]["engine_net_growth_mid_to_last_bytes"] = gm

    shutil.rmtree(root, ignore_errors=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    print("saved ->", OUT_JSON)
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=210)
    ap.add_argument("--skip-diagnostic", action="store_true")
    args = ap.parse_args()
    main(args.rounds, run_diagnostic=not args.skip_diagnostic)
