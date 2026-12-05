# -*- coding: utf-8 -*-
"""任务 F：扩大本地 pipeline 并发基线（本地离线，非生产 SLO）。

复用 _concurrency_stress.py 思路并扩大规模：
  A1) pipeline 30 次 @ 并发 8
  A2) pipeline 30 次 @ 并发 16   —— 合计 60 次，混合 8/16 并发
  B)  并发台账追加 16 worker x 10 行（竞态检查：丢行/串号/空 ID/重复 ID）
  C)  并发只读 32 次 @ 并发 16（读一致性检查）

记录：吞吐、P95、最大耗时、错误率、文件残留（临时目录残留 + engine/output 污染）。
不联网、不安装依赖、不修改 engine；所有产物落临时目录并清理。
结果写入 _concurrency_wide.json。

注意：这是单机本地基线，不是生产 SLO，也不代表生产容量。
"""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

QA = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.environ.get("QA_ENGINE") or r"D:\MoE-AI\engine"
DEMO_LEDGER = os.path.join(ENGINE, "demo", "ledger")
ENGINE_OUTPUT = os.path.join(ENGINE, "output")
OUT_JSON = os.path.join(QA, "_concurrency_wide.json")
PREFIX = "qa_conc_wide_"


def p95(xs):
    s = sorted(xs)
    return round(s[int(0.95 * (len(s) - 1))], 4) if s else None


def median(xs):
    s = sorted(xs)
    n = len(s)
    if not n:
        return None
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def count_files(root):
    if not os.path.isdir(root):
        return 0
    return sum(len(fs) for _b, _d, fs in os.walk(root))


def qa_temp_dirs():
    return sorted(n for n in os.listdir(QA)
                  if n.startswith(PREFIX) and os.path.isdir(os.path.join(QA, n)))


def run_pipeline(args):
    idx, body, led, root = args
    out = os.path.join(root, "out_%03d" % idx)
    os.makedirs(out, exist_ok=True)
    t0 = time.perf_counter()
    cp = subprocess.run(
        [sys.executable, os.path.join(ENGINE, "run_pipeline.py"),
         "--chapter", body, "--ledger-dir", led, "--out", out],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    return {"idx": idx, "rc": cp.returncode,
            "elapsed": round(time.perf_counter() - t0, 4),
            "err": cp.stderr[-300:],
            "out_files": count_files(out)}


def append_row(args):
    worker, n, led = args
    code = (
        "import sys; sys.path.insert(0, " + repr(ENGINE) + "); "
        "from ledger import Ledger; led=Ledger(" + repr(led) + "); "
        "w=" + str(worker) + "; n=" + str(n) + "\n"
        "for i in range(n):\n"
        "    led.append('state', {'对象':('并发宽W%dR%d' % (w,i)), "
        "'境界':'淬骨', '可见性':'known'})\n"
    )
    t0 = time.perf_counter()
    cp = subprocess.run([sys.executable, "-c", code], capture_output=True,
                        text=True, encoding="utf-8", errors="replace", timeout=120)
    return {"worker": worker, "rc": cp.returncode,
            "elapsed": round(time.perf_counter() - t0, 4), "err": cp.stderr[-300:]}


def read_rows(args):
    idx, led = args
    code = ("import sys; sys.path.insert(0, %r); from ledger import Ledger; "
            "print(len(Ledger(%r).load('character')))" % (ENGINE, led))
    t0 = time.perf_counter()
    cp = subprocess.run([sys.executable, "-c", code], capture_output=True,
                        text=True, encoding="utf-8", errors="replace", timeout=120)
    return {"idx": idx, "rc": cp.returncode,
            "elapsed": round(time.perf_counter() - t0, 4),
            "rows": cp.stdout.strip(), "err": cp.stderr[-200:]}


def real_stderr_error(err):
    """流水线正常路径也会往 stderr 打「未启用/画像缺失」等提示，
    不能把任意非空 stderr 都算失败——只认真正的失败信号。"""
    if not err:
        return False
    # 「节奏门禁判据加载失败：画像缺失…显式提示不拦截」是预期的正常提示，
    # 故不用「失败」这种宽泛词；只认栈/显式 ERROR/专家执行异常。
    return any(k in err for k in ("Traceback", "[ERROR]", "Error:", "专家执行异常"))


def summarize(label, items, concurrency):
    el = [x["elapsed"] for x in items]
    errors = [x for x in items if x["rc"] not in (0, 2) or real_stderr_error(x["err"])]
    rc_dist = {}
    for x in items:
        rc_dist[str(x["rc"])] = rc_dist.get(str(x["rc"]), 0) + 1
    wall = sum(el)  # 由调用方覆盖为真实墙钟
    return {
        "label": label,
        "concurrency": concurrency,
        "runs": len(items),
        "rc_distribution": rc_dist,
        "errors": errors[:10],
        "error_count": len(errors),
        "error_rate": round(len(errors) / len(items), 4) if items else None,
        "median_s": median(el),
        "p95_s": p95(el),
        "max_s": max(el) if el else None,
    }


def main():
    residue_before = qa_temp_dirs()
    engine_out_before = count_files(ENGINE_OUTPUT)
    root = tempfile.mkdtemp(prefix=PREFIX, dir=QA)
    result = {
        "meta": {
            "task": "F 扩大本地 pipeline 并发基线",
            "label": "本地基线，不是生产 SLO；未在生产环境压测，不代表生产容量",
            "engine": ENGINE,
            "python": sys.version.split()[0],
            "mix": "A1:30次@8并发 + A2:30次@16并发 = 60次；B:16x10追加；C:32次@16只读",
        },
        "root": root,
    }
    try:
        led = os.path.join(root, "04_台账")
        shutil.copytree(DEMO_LEDGER, led)
        body = os.path.join(root, "第0008章.md")
        with open(body, "w", encoding="utf-8") as f:
            f.write("第八章 叶尘出关，与叶孤鸿对峙。\n")

        # ---- A1 30 次 @ 并发 8 ----
        jobs1 = [(i, body, led, root) for i in range(30)]
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=8) as ex:
            a1 = list(ex.map(run_pipeline, jobs1))
        wall1 = time.perf_counter() - t0
        r1 = summarize("pipeline @8", a1, 8)
        r1["wall_s"] = round(wall1, 4)
        r1["throughput_rps"] = round(len(a1) / wall1, 2)
        result["pipeline_8"] = r1
        print("[F] A1 30@8 wall=%.2fs rps=%.2f p95=%.4f err=%d"
              % (wall1, r1["throughput_rps"], r1["p95_s"], r1["error_count"]))

        # ---- A2 30 次 @ 并发 16 ----
        jobs2 = [(30 + i, body, led, root) for i in range(30)]
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=16) as ex:
            a2 = list(ex.map(run_pipeline, jobs2))
        wall2 = time.perf_counter() - t0
        r2 = summarize("pipeline @16", a2, 16)
        r2["wall_s"] = round(wall2, 4)
        r2["throughput_rps"] = round(len(a2) / wall2, 2)
        result["pipeline_16"] = r2
        print("[F] A2 30@16 wall=%.2fs rps=%.2f p95=%.4f err=%d"
              % (wall2, r2["throughput_rps"], r2["p95_s"], r2["error_count"]))

        # ---- 混合汇总（60 次）----
        allp = a1 + a2
        wall_all = wall1 + wall2
        rp = summarize("pipeline mixed 8/16 (60 runs)", allp, "8+16")
        rp["wall_s"] = round(wall_all, 4)
        rp["throughput_rps"] = round(len(allp) / wall_all, 2)
        rp["out_files_total"] = sum(x["out_files"] for x in allp)
        rp["out_dirs_distinct"] = len(set(x["idx"] for x in allp))
        result["pipeline_mixed"] = rp

        # ---- B 并发追加 16 worker x 10 行 ----
        ap_led = os.path.join(root, "append_ledger")
        shutil.copytree(DEMO_LEDGER, ap_led)
        state_fp = os.path.join(ap_led, "state.csv")
        with open(state_fp, encoding="utf-8-sig", newline="") as f:
            base_rows = len(list(csv.DictReader(f)))
        jobsb = [(w, 10, ap_led) for w in range(16)]
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=16) as ex:
            b = list(ex.map(append_row, jobsb))
        wall_b = time.perf_counter() - t0
        with open(state_fp, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        id_map_fp = os.path.join(ap_led, "id_map.csv")
        registered, names = [], []
        if os.path.exists(id_map_fp):
            with open(id_map_fp, encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    if str(r.get("标准名", "")).startswith("并发宽W"):
                        registered.append(r.get("ID", ""))
                        names.append(r.get("标准名", ""))
        rb = summarize("ledger append @16", b, 16)
        rb["wall_s"] = round(wall_b, 4)
        rb["base_rows"] = base_rows
        rb["expected_added"] = 160
        rb["expected_rows"] = base_rows + 160
        rb["actual_rows"] = len(rows)
        rb["lost_rows"] = (base_rows + 160) - len(rows)
        rb["registered_ids"] = len(registered)
        rb["empty_ids"] = sum(1 for x in registered if not x)
        rb["duplicate_ids"] = len(registered) - len(set(registered))
        rb["distinct_names"] = len(set(names))
        result["append"] = rb
        print("[F] B append rows=%d/%d lost=%d ids=%d dup=%d err=%d"
              % (len(rows), rb["expected_rows"], rb["lost_rows"],
                 len(registered), rb["duplicate_ids"], rb["error_count"]))

        # ---- C 并发只读 32 次 @16 ----
        read_jobs = [(i, led) for i in range(32)]
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=16) as ex:
            c = list(ex.map(read_rows, read_jobs))
        wall_c = time.perf_counter() - t0
        rc_ = summarize("ledger read @16", c, 16)
        rc_["wall_s"] = round(wall_c, 4)
        rc_["throughput_rps"] = round(len(c) / wall_c, 2)
        rc_["row_counts"] = sorted(set(x["rows"] for x in c))
        result["read"] = rc_
        print("[F] C read rps=%.2f p95=%.4f row_counts=%s err=%d"
              % (rc_["throughput_rps"], rc_["p95_s"], rc_["row_counts"], rc_["error_count"]))

        # ---- 文件残留 / 污染检查 ----
        engine_out_after = count_files(ENGINE_OUTPUT)
        result["file_residue"] = {
            "out_files_total": rp["out_files_total"],
            "tmp_root": root,
            "tmp_files_before_cleanup": count_files(root),
        }
    finally:
        shutil.rmtree(root, ignore_errors=True)

    result["file_residue"]["qa_temp_dirs_before"] = residue_before
    result["file_residue"]["qa_temp_dirs_after_cleanup"] = qa_temp_dirs()
    result["file_residue"]["residue_dirs"] = [
        d for d in qa_temp_dirs() if d not in residue_before]
    result["file_residue"]["engine_output_files_before"] = engine_out_before
    result["file_residue"]["engine_output_files_after"] = count_files(ENGINE_OUTPUT)
    result["file_residue"]["engine_output_polluted"] = (
        count_files(ENGINE_OUTPUT) != engine_out_before)

    # ---- 竞态 / 结论 ----
    rb = result["append"]
    race = (rb["lost_rows"] != 0 or rb["duplicate_ids"] != 0 or
            rb["empty_ids"] != 0 or rb["distinct_names"] != 160)
    result["conclusion"] = {
        "label": "本地基线，不是生产 SLO",
        "pipeline_errors": rp["error_count"],
        "pipeline_error_rate": rp["error_rate"],
        "pipeline_throughput_rps": rp["throughput_rps"],
        "pipeline_p95_s": rp["p95_s"],
        "pipeline_max_s": rp["max_s"],
        "append_race_detected": race,
        "append_race_detail": {
            "lost_rows": rb["lost_rows"],
            "duplicate_ids": rb["duplicate_ids"],
            "empty_ids": rb["empty_ids"],
            "distinct_names": rb["distinct_names"],
        },
        "file_residue_dirs": result["file_residue"]["residue_dirs"],
        "engine_output_polluted": result["file_residue"]["engine_output_polluted"],
    }

    out = json.dumps(result, ensure_ascii=False, indent=2)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        f.write(out)
    print(json.dumps(result["conclusion"], ensure_ascii=False, indent=2))
    print("saved ->", OUT_JSON)
    return result


if __name__ == "__main__":
    main()
