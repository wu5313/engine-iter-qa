# -*- coding: utf-8 -*-
r"""C044：生成项目化判据快照 + 历史 A/B 敏感性分析（只读历史报告）。

本脚本不改 C041/C042 的任何报告或脚本——那两项实验已裁决，判据
「运行前写死」的纪律必须保持。本脚本只做两件事：
1. 从项目画像读取判据，生成可供后续实验使用的 manifest 快照；
2. 按新 gain_min 重算历史每组达标状态，量化影响，如实记录。
"""
from __future__ import unicode_literals

import io
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = r"D:\MoE-AI\engine"
sys.path.insert(0, ENGINE)

import cv_criteria as cc  # noqa: E402

CMP = os.path.join(BASE, "_data", "compare")
LEDGER = os.path.join(BASE, "04_台账")
SNAPSHOT = os.path.join(CMP, "c044_criteria_snapshot.json")
HISTORY = (("c041_ab", 0.02), ("c042_ab", 0.02))


def reevaluate(pair, gain_min):
    """按新阈值重算单组达标；其余条件沿用历史报告已算好的布尔量。"""
    gain = pair.get("cv_gain", 0)
    cv_ok = (gain >= gain_min) and bool(pair.get("cv_safe"))
    ok = (bool(pair.get("chars_ok")) and cv_ok
          and bool(pair.get("p25_ok")) and not pair.get("new_rules"))
    return {"pair": pair["pair"], "old_ok": bool(pair.get("ok")),
            "new_ok": bool(ok), "gain": gain,
            "changed": bool(pair.get("ok")) != bool(ok)}


def main():
    crit = cc.load(LEDGER)
    snapshot = {
        "purpose": "供 C045 及后续节奏 A/B 使用；历史 c041/c042 报告不追溯修改",
        "criteria": cc.snapshot(crit, {
            "pairs": 6, "need_pairs": 4,
            "char_range": [1400, 1600],
            "char_basis": "wordcount.count_chars（去空白、含标点）",
            "primary": "CV 靠近项目画像目标带，不监控 CV 单调上升",
            "new_rules_allowed": 0,
            "diagnostic_only": ["IQR", "P50", "P75"],
        }),
        "sensitivity": {},
    }
    print(cc.describe(crit))

    for tag, old_gain_min in HISTORY:
        fp = os.path.join(CMP, tag, "report.json")
        if not os.path.isfile(fp):
            continue
        with io.open(fp, encoding="utf-8") as f:
            rep = json.load(f)
        rows = [reevaluate(p, crit["cv_gain_min"]) for p in rep["pairs"]]
        old_good = sum(1 for r in rows if r["old_ok"])
        new_good = sum(1 for r in rows if r["new_ok"])
        changed = [r for r in rows if r["changed"]]
        snapshot["sensitivity"][tag] = {
            "old_gain_min": old_gain_min,
            "new_gain_min": crit["cv_gain_min"],
            "old_good": old_good, "new_good": new_good,
            "need_pairs": 4,
            "old_verdict": rep.get("verdict"),
            "new_verdict": "EFFECTIVE" if new_good >= 4 else "INEFFECTIVE",
            "changed_pairs": changed,
            "rows": rows,
        }
        total = len(rows)
        need = 4
        print("%s: %d/%d -> %d/%d（需 >=%d）| verdict %s -> %s | 翻转组 %s"
              % (tag, old_good, total, new_good, total, need,
                 rep.get("verdict"),
                 "EFFECTIVE" if new_good >= need else "INEFFECTIVE",
                 [r["pair"] for r in changed] or "无"))

    with io.open(SNAPSHOT, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, ensure_ascii=False, indent=2)
    print("[out]", SNAPSHOT)


if __name__ == "__main__":
    main()
