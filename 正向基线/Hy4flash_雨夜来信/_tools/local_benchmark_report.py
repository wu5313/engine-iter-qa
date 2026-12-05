# -*- coding: utf-8 -*-
r"""C031 本地模型对标汇总（零依赖，fail-closed）。

输入两个模型的生成日志与生成稿，统一跑双口径检查，与 WorkBuddy 基线对照，
输出边际能力与收益裁决。不采信模型自报，只读落盘产物。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
DATA = os.path.join(BASE, "_data")
COMPARE = os.path.join(DATA, "compare")
GEN = os.path.join(DATA, "generated")


def _read(fp):
    with io.open(fp, encoding="utf-8-sig") as f:
        return f.read()


def _tag(model):
    return model.replace(":", "_").replace("/", "_")


def _run(cmd):
    print("[bench] " + " ".join(cmd[-3:]))
    rc = subprocess.call(cmd)
    if rc != 0:
        raise SystemExit("[fail-closed] 子命令失败 rc=%d：%s" % (rc, cmd[-1]))


def collect(model):
    tag = _tag(model)
    variant = "local_%s" % tag
    log_fp = os.path.join(COMPARE, "local_generate_%s.json" % tag)
    if not os.path.isfile(log_fp):
        raise SystemExit("[fail-closed] 缺生成日志：%s" % log_fp)
    gen_log = json.loads(_read(log_fp))
    src = os.path.join(GEN, variant)
    if not os.path.isdir(src):
        raise SystemExit("[fail-closed] 缺生成目录：%s" % src)
    chapters = gen_log["chapters"]

    _run([sys.executable, os.path.join(HERE, "template_checker.py"),
          "--variant", variant, "--out-suffix", "_%s" % variant])
    _run([sys.executable, os.path.join(HERE, "forward_baseline.py"),
          "run", "--variant", variant])

    tpl = json.loads(_read(os.path.join(
        COMPARE, "template_check_%s.json" % variant)))
    if tpl.get("variant") != variant:
        raise SystemExit("[fail-closed] 模板口径对象不符")

    rows = []
    tpl_by = {r["chapter"]: r for r in tpl["rows"]}
    for log_row in gen_log["rows"]:
        no = log_row["chapter"]
        rep = os.path.join(DATA, "runs", variant, "ch%02d" % no,
                           "report_C%03d.md" % no)
        gate = {"ok": False, "verdict": "缺报告", "blocked": None,
                "findings": None}
        if os.path.isfile(rep):
            import re
            m = re.search(r"发现总数[：:]\s*(\d+)\s*[｜|]\s*拦截项[：:]\s*(\d+)"
                          r"\s*[｜|]\s*结论[：:]\s*(\S+)", _read(rep))
            if m:
                gate = {"ok": m.group(3) == "✅" and int(m.group(2)) == 0,
                        "verdict": m.group(3), "findings": int(m.group(1)),
                        "blocked": int(m.group(2))}
        t = tpl_by.get(no, {})
        rows.append({
            "chapter": no,
            "gen_status": log_row.get("status"),
            "chars_out": log_row.get("chars_out", 0),
            "elapsed_sec": log_row.get("elapsed_sec"),
            "completion_tokens": log_row.get("completion_tokens"),
            "template_pass": bool(t) and not t.get("failed"),
            "failed_rules": t.get("failed", []),
            "wordcount": (t.get("rules", {}).get("R1") or {}).get("actual"),
            "sentence_p50": (t.get("rules", {}).get("R5") or {}).get("actual"),
            "engine_gate": gate,
        })

    tpl_pass = sum(1 for r in rows if r["template_pass"])
    gate_pass = sum(1 for r in rows if r["engine_gate"]["ok"])
    wc_hit = sum(1 for r in rows if r["wordcount"] and 1400 <= r["wordcount"] <= 1600)
    ok = (tpl_pass >= 1 and gate_pass >= 1 and wc_hit >= 1)
    tok_per_s = 0
    total_tok = sum(r["completion_tokens"] or 0 for r in rows)
    total_sec = sum(r["elapsed_sec"] or 0 for r in rows)
    if total_sec:
        tok_per_s = round(total_tok / total_sec, 2)
    return {
        "model": model, "variant": variant, "chapters": chapters,
        "template_pass": tpl_pass, "engine_gate_pass": gate_pass,
        "wordcount_hit": wc_hit, "decision": "达标候选" if ok else "未达标",
        "avg_compliance": tpl["avg_compliance"],
        "rule_pass_count": tpl["rule_pass_count"],
        "total_sec": round(total_sec, 1), "total_tokens": total_tok,
        "tokens_per_sec": tok_per_s, "rows": rows,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True, help="逗号分隔，如 qwen3:4b,qwen2.5:7b")
    args = ap.parse_args()
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    results = [collect(m) for m in models]

    fp = os.path.join(COMPARE, "local_benchmark_report.json")
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump({"protocol": "local_model_benchmark_protocol.md",
                   "results": results}, f, ensure_ascii=False, indent=2)

    lines = [
        "# 本地模型边际能力与收益对标（C031）",
        "",
        "- 协议：`_data/compare/local_model_benchmark_protocol.md`（阈值运行前写定）",
        "- 样本：第 1 章（普通）、第 7 章（对白密集）",
        "- 基线：Hy4 flash 约束稿模板 8/8、引擎 8/8；盲测稿模板 0/8、引擎 0/8",
        "- 说明：本地模型仅持白名单输入，WorkBuddy 为会话模型，只比规则执行能力",
        "",
        "| 模型 | 模板全合规 | 引擎零拦截 | 字数命中 | 平均合规 | 裁决 | 耗时 | tok/s |",
        "|---|---:|---:|---:|---:|---|---:|---:|",
    ]
    for r in results:
        lines.append("| %s | %d/2 | %d/2 | %d/2 | %.1f%% | %s | %ss | %s |" % (
            r["model"], r["template_pass"], r["engine_gate_pass"],
            r["wordcount_hit"], r["avg_compliance"] * 100, r["decision"],
            r["total_sec"], r["tokens_per_sec"]))
    lines.extend(["", "## 逐章明细", "",
                  "| 模型 | 章 | 状态 | 字数 | 句长p50 | 模板失败规则 | 引擎结论 | 耗时 |",
                  "|---|---:|---|---:|---:|---|---|---:|"])
    for r in results:
        for x in r["rows"]:
            lines.append("| %s | %d | %s | %s | %s | %s | %s | %ss |" % (
                r["model"], x["chapter"], x["gen_status"], x["wordcount"],
                x["sentence_p50"], "/".join(x["failed_rules"]) or "无",
                x["engine_gate"]["verdict"], x["elapsed_sec"]))
    lines.extend(["", "## 判读", "",
                  "- 达标候选=模板≥1/2 且引擎≥1/2 且字数≥1/2；否则未达标。",
                  "- R5 自动修复按用户裁决暂缓，句长只观察不修。",
                  "- qwen3 思考可能吞掉 token 预算；空响应计失败，不自动重试掩盖。"])
    md = os.path.join(COMPARE, "local_benchmark_report.md")
    with io.open(md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    for r in results:
        print("[bench] %s 模板%d/2 引擎%d/2 字数%d/2 → %s" % (
            r["model"], r["template_pass"], r["engine_gate_pass"],
            r["wordcount_hit"], r["decision"]))
    print("[bench] %s" % md)


if __name__ == "__main__":
    main()
