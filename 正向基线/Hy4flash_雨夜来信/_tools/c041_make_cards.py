# -*- coding: utf-8 -*-
r"""C041：生成 6 组配对章卡（零依赖）。

两根章卡只允许有一处差异：实验卡多一条「句长节奏（12—16 字短句）」。
字数口径在两根卡中同时显式写为「含标点，按引擎 count_chars 口径」，
消除 C040 发现的字数口径分裂。判据由 c041_paired_ab.py 运行前写死。
"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(BASE, "_data", "cards", "第01章.md")
AB = os.path.join(BASE, "_data", "compare", "c041_ab")
PAIRS = 6

OLD_WC = "1400—1600 字；目标 1500"
NEW_WC = "1400—1600 字（含标点，按引擎 count_chars 口径）；目标 1500"

RHYTHM = (
    "- **句长节奏**：不要把所有句子写成同一长度。每 3—5 句安排 1 个短句"
    "（12—16 字，例如一个动作、一个判断、一个声响），再安排 1 个长句"
    "（35 字以上，把一个动作连同感官、心理或环境一口气连起来写）。"
    "短句不要短于 12 字；长句与短句交替出现，不要连续多句都是 15—25 字的中等长度。"
    "对白也要长短交错。"
)

CRITERIA = {
    "pairs": PAIRS,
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
    "note": "CV 是离散度，过高与过低都不是人类节奏；判据以距 0.66 的绝对距离缩小为准。",
}


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main():
    with io.open(SRC, encoding="utf-8-sig") as f:
        raw = f.read()
    if NEW_WC in raw:
        control = raw
    elif OLD_WC in raw:
        control = raw.replace(OLD_WC, NEW_WC, 1)
    else:
        raise SystemExit("[fail-closed] 章卡字数口径行不匹配：%s" % SRC)
    if "句长节奏" in raw:
        raise SystemExit("[fail-closed] 基准章卡已含节奏指令，无法保证单变量")
    experiment = control.rstrip("\r\n") + "\n" + RHYTHM + "\n"

    suffix = "\n" + RHYTHM + "\n"
    if not experiment.endswith(suffix) or experiment[:-len(suffix)] != control:
        raise SystemExit("[fail-closed] 实验卡不是对照卡加一行")

    os.makedirs(AB, exist_ok=True)
    manifest = {
        "source_card": SRC,
        "wordcount_note": NEW_WC,
        "rhythm_line": RHYTHM,
        "criteria": CRITERIA,
        "pairs": [],
    }
    with io.open(os.path.join(AB, "对照卡.md"), "w", encoding="utf-8") as f:
        f.write(control)
    with io.open(os.path.join(AB, "实验卡.md"), "w", encoding="utf-8") as f:
        f.write(experiment)
    manifest["hashes"] = {"control": sha(control), "experiment": sha(experiment)}

    for i in range(1, PAIRS + 1):
        d = os.path.join(AB, "pair%d" % i)
        os.makedirs(d, exist_ok=True)
        for name, text in (("对照卡.md", control), ("实验卡.md", experiment)):
            with io.open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write(text)
        manifest["pairs"].append({
            "pair": i,
            "order": "对照→实验" if i % 2 else "实验→对照",
            "control": os.path.join(d, "对照卡.md"),
            "experiment": os.path.join(d, "实验卡.md"),
        })

    with io.open(os.path.join(AB, "cards_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("[out] 6 组章卡已写入 %s" % AB)
    print("两根卡唯一差异：实验卡多 1 行节奏指令；字数口径已统一为含标点")


if __name__ == "__main__":
    main()
