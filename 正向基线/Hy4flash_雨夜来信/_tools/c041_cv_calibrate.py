# -*- coding: utf-8 -*-
r"""C041：用人类完本语料重新标定 CV / P25 / IQR 目标带（只读源 TXT）。

C040 发现 CV 3/3 上升，但 CV 是离散度指标，**越高不等于越好**。
本脚本按章逐章计算统一 metrics 口径（engine/text_metrics），输出
人类语料的 CV 分位带，供 C041 运行前写死「靠近目标带」判据。

源语料只读；产物写入正向基线项目的 _data/compare/。
"""
from __future__ import unicode_literals

import io
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = r"D:\MoE-AI\engine"
SRC_TOOLS = r"D:\MoE-AI\原著小说\豪门宠婚_逆向工程\_tools"
sys.path.insert(0, ENGINE)
sys.path.insert(0, SRC_TOOLS)

import text_metrics as tm  # noqa: E402
import reverse_parse as rp  # noqa: E402

OUT = os.path.join(BASE, "_data", "compare", "c041_cv_calibration.json")


def describe(vals):
    vals = sorted(vals)
    if not vals:
        return {}
    return {
        "n": len(vals),
        "min": round(vals[0], 3),
        "p05": tm.pct(vals, .05),
        "p25": tm.pct(vals, .25),
        "p50": tm.pct(vals, .50),
        "p75": tm.pct(vals, .75),
        "p95": tm.pct(vals, .95),
        "max": round(vals[-1], 3),
        "mean": round(sum(vals) / float(len(vals)), 3),
    }


def main():
    chapters, raw_sections, excluded, _text = rp.canonical_sections()
    rows = []
    for ch in chapters:
        vals = tm.sentence_lengths(ch["body"])
        if len(vals) < 20:
            continue
        rows.append({
            "no": ch["no"],
            "n_sent": len(vals),
            "p25": tm.pct(vals, .25),
            "p50": tm.pct(vals, .50),
            "p75": tm.pct(vals, .75),
            "iqr": tm.iqr(vals),
            "cv": tm.cv(vals),
        })

    out = {
        "source": rp.SRC,
        "note": "只读人类语料；逐章走 engine/text_metrics 统一诊断口径",
        "raw_sections": raw_sections,
        "excluded_sections": len(excluded),
        "chapters_used": len(rows),
        "cv": describe([r["cv"] for r in rows]),
        "iqr": describe([r["iqr"] for r in rows]),
        "p25": describe([r["p25"] for r in rows]),
        "p50": describe([r["p50"] for r in rows]),
        "p75": describe([r["p75"] for r in rows]),
        "chapters": rows,
    }
    with io.open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print("人类语料规范章 %d，参与统计 %d" % (len(chapters), len(rows)))
    for key in ("cv", "iqr", "p25", "p50", "p75"):
        d = out[key]
        print("%-4s p05=%s p25=%s p50=%s p75=%s p95=%s mean=%s"
              % (key, d["p05"], d["p25"], d["p50"], d["p75"], d["p95"], d["mean"]))
    print("[out]", OUT)


if __name__ == "__main__":
    main()
