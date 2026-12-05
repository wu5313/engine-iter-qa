# -*- coding: utf-8 -*-
r"""C042：复用 C041 单变量章卡，建立 6 组干净稿 A/B 目录并写死判据。"""
from __future__ import unicode_literals

import io
import json
import os
import shutil

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_AB = os.path.join(BASE, "_data", "compare", "c041_ab")
AB = os.path.join(BASE, "_data", "compare", "c042_ab")
PAIRS = 6

CRITERIA = {
    "pairs": PAIRS,
    "clean_precondition": "两稿经 C038→C037 流水线后 R1/R3/R4/R5/R7 全清且字数守恒",
    "char_range": [1400, 1600],
    "char_basis": "wordcount.count_chars（去空白、含标点）",
    "primary": "CV 靠近人类目标带，不监控 CV 单调上升",
    "cv_target": 0.66,
    "cv_band": [0.61, 0.70],
    "cv_safe": [0.55, 0.78],
    "cv_gain_min": 0.02,
    "p25_band": [12.0, 16.0],
    "new_rules_allowed": 0,
    "need_pairs": 4,
    "diagnostic_only": ["IQR", "P50", "P75"],
    "note": "在干净稿上重测 C041 同一节奏指令，移除已有违规混杂变量。",
}


def main():
    os.makedirs(AB, exist_ok=True)
    manifest = {"source": SRC_AB, "criteria": CRITERIA, "pairs": []}
    for name in ("对照卡.md", "实验卡.md"):
        src = os.path.join(SRC_AB, name)
        if not os.path.isfile(src):
            raise SystemExit("[fail-closed] 缺源章卡：%s" % src)
        shutil.copyfile(src, os.path.join(AB, name))
    for i in range(1, PAIRS + 1):
        d = os.path.join(AB, "pair%d" % i)
        os.makedirs(d, exist_ok=True)
        for name in ("对照卡.md", "实验卡.md"):
            shutil.copyfile(os.path.join(SRC_AB, name), os.path.join(d, name))
        manifest["pairs"].append({
            "pair": i,
            "order": "对照→实验" if i % 2 else "实验→对照",
        })
    with io.open(os.path.join(AB, "cards_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("[out] 6 组 C042 章卡与判据写入 %s" % AB)


if __name__ == "__main__":
    main()
