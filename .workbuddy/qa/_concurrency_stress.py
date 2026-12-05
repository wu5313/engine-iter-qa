# -*- coding: utf-8 -*-
"""并发压测：多进程 pipeline + 并发台账追加 + 并发只读。"""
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


def p95(xs):
    s = sorted(xs)
    return round(s[int(0.95 * (len(s) - 1))], 4)


def real_stderr_error(err):
    """流水线正常路径也会往 stderr 打「未启用/画像缺失」等提示，
    不能把任意非空 stderr 都算失败——只认真正的失败信号。"""
    if not err:
        return False
    # 「节奏门禁判据加载失败：画像缺失…显式提示不拦截」是预期的正常提示，
    # 故不用「失败」这种宽泛词；只认栈/显式 ERROR/专家执行异常。
    return any(k in err for k in ("Traceback", "[ERROR]", "Error:", "专家执行异常"))


def run_pipeline(args):
    idx, body, led, root = args
    out = os.path.join(root, "out_%02d" % idx)
    os.makedirs(out, exist_ok=True)
    t0 = time.perf_counter()
    cp = subprocess.run(
        [sys.executable, os.path.join(ENGINE, "run_pipeline.py"),
         "--chapter", body, "--ledger-dir", led, "--out", out],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    return {"idx": idx, "rc": cp.returncode, "elapsed": round(time.perf_counter() - t0, 4),
            "err": cp.stderr[-300:]}


def append_row(args):
    worker, n, led = args
    code = (
        "import sys; sys.path.insert(0, " + repr(ENGINE) + "); "
        "from ledger import Ledger; led=Ledger(" + repr(led) + "); "
        "w=" + str(worker) + "; n=" + str(n) + "\n"
        "for i in range(n):\n"
        "    led.append('state', {'对象':('并发W%dR%d' % (w,i)), "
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


def main():
    root = tempfile.mkdtemp(prefix="qa_concurrency_", dir=QA)
    result = {"root": root}
    try:
        led = os.path.join(root, "04_台账")
        shutil.copytree(DEMO_LEDGER, led)
        body = os.path.join(root, "第0008章.md")
        with open(body, "w", encoding="utf-8") as f:
            f.write("第八章 叶尘出关，与叶孤鸿对峙。\n")

        # A. 多进程 pipeline：20 次，输出目录互异，台账只读共享
        jobs = [(i, body, led, root) for i in range(20)]
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=8) as ex:
            a = list(ex.map(run_pipeline, jobs))
        wall = time.perf_counter() - t0
        result["pipeline"] = {
            "runs": len(a), "wall_s": round(wall, 4),
            "throughput_rps": round(len(a) / wall, 2),
            "median_s": round(sorted(x["elapsed"] for x in a)[len(a) // 2], 4),
            "p95_s": p95([x["elapsed"] for x in a]),
            "max_s": max(x["elapsed"] for x in a),
            "errors": [x for x in a if x["rc"] not in (0, 2) or real_stderr_error(x["err"])],
        }

        # B. 并发追加：8 进程 × 10 行，检验无丢行、无串号、无半截 CSV
        append_led = os.path.join(root, "append_ledger")
        shutil.copytree(DEMO_LEDGER, append_led)
        jobs = [(w, 10, append_led) for w in range(8)]
        with ThreadPoolExecutor(max_workers=8) as ex:
            b = list(ex.map(append_row, jobs))
        with open(os.path.join(append_led, "state.csv"), encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        # demo/state.csv 是旧表（无 ID 列）；ID 注册在 id_map.csv，按实体名核对
        id_map_fp = os.path.join(append_led, "id_map.csv")
        registered, names = [], []
        if os.path.exists(id_map_fp):
            with open(id_map_fp, encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    if str(r.get("标准名", "")).startswith("并发W"):
                        registered.append(r.get("ID", ""))
                        names.append(r.get("标准名", ""))
        result["append"] = {
            "workers": len(b), "expected_rows": 80, "actual_rows": len(rows),
            "registered_ids": len(registered),
            "sample_rows": [r.get("对象") for r in rows[-5:]],
            "sample_names": names[:5],
            "errors": [x for x in b if x["rc"] != 0 or x["err"]],
            "empty_ids": sum(1 for x in registered if not x),
            "duplicate_ids": len(registered) - len(set(registered)),
            "p95_s": p95([x["elapsed"] for x in b]),
        }

        # C. 并发只读：20 进程同时 load 台账
        reads = [(i, led) for i in range(20)]
        with ThreadPoolExecutor(max_workers=8) as ex:
            c = list(ex.map(read_rows, reads))
        result["read"] = {
            "runs": len(c), "p95_s": p95([x["elapsed"] for x in c]),
            "errors": [x for x in c if x["rc"] != 0 or x["err"]],
            "row_counts": sorted(set(x["rows"] for x in c)),
        }
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return result


if __name__ == "__main__":
    out = json.dumps(main(), ensure_ascii=False, indent=2)
    print(out)
    with open(os.path.join(QA, "_concurrency.json"), "w", encoding="utf-8") as f:
        f.write(out)
