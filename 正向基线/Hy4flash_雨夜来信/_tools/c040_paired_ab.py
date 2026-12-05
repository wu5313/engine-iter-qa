# -*- coding: utf-8 -*-
"""C040：同一执行者配对 A/B 三组复核（零依赖）。

设计（运行前写死，不事后调）：
- 3 个子代理各写一对，同一执行者内两稿只差「句长节奏」指令；
- ABBA 顺序：pair1 对照→实验，pair2 实验→对照，pair3 对照→实验；
- 判据：每组 IQR 相对提升 >=30% 且字数在 [1400,1600] 且不新增违规，
  至少 2/3 组满足才判 EFFECTIVE（上 ④ 修复器）；否则维持现状。
"""
from __future__ import unicode_literals

import io
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = r"D:\MoE-AI\engine"
sys.path.insert(0, ENGINE)

import release_gate as rg  # noqa: E402
import wordcount as wc  # noqa: E402
import text_metrics as tm  # noqa: E402

AB = os.path.join(BASE, "_data", "compare", "c040_ab")
LEDGER = os.path.join(BASE, "04_台账")
CARD = os.path.join(BASE, "_data", "cards", "第01章.md")
GAIN_MIN = 0.30
NEED_PAIRS = 2


def rules(body, card):
    cfg = {"quality_rules": {"release_gate": {"enabled": True},
                             "wordcount": {"enabled": True}}}
    fs = rg.check(body, card, 1, cfg, LEDGER)
    fs += wc.check_chapter(body, card, 1, cfg)
    return [f["title"].split("]")[0].strip("[") or f["expert"] for f in fs]


def main():
    card = io.open(CARD, encoding="utf-8-sig").read()
    out = {"criteria": {"gain_min": GAIN_MIN, "need_pairs": NEED_PAIRS,
                        "char_range": [1400, 1600]}, "pairs": []}
    for i in (1, 2, 3):
        d = os.path.join(AB, "pair%d" % i)
        cf = os.path.join(d, "对照.md")
        ef = os.path.join(d, "实验.md")
        if not (os.path.isfile(cf) and os.path.isfile(ef)):
            raise SystemExit("[fail-closed] pair%d 缺稿" % i)
        cb = io.open(cf, encoding="utf-8-sig").read()
        eb = io.open(ef, encoding="utf-8-sig").read()
        cm, em = tm.profile(cb), tm.profile(eb)
        cc, ec = wc.count_chars(cb), wc.count_chars(eb)
        cr, er = rules(cb, card), rules(eb, card)
        gain = (em["iqr"] - cm["iqr"]) / cm["iqr"] if cm["iqr"] else 0
        chars_ok = 1400 <= cc <= 1600 and 1400 <= ec <= 1600
        new_rules = sorted(set(er) - set(cr))
        ok = gain >= GAIN_MIN and chars_ok and not new_rules
        out["pairs"].append({
            "pair": i, "control": {"iqr": cm["iqr"], "cv": cm["cv"],
                                   "chars": cc, "rules": cr},
            "rhythm": {"iqr": em["iqr"], "cv": em["cv"],
                       "chars": ec, "rules": er},
            "gain": round(gain, 4), "chars_ok": chars_ok,
            "new_rules": new_rules, "ok": ok})
        print("pair%d 对照IQR=%.1f(%d字) 实验IQR=%.1f(%d字) 提升=%.1f%% %s"
              % (i, cm["iqr"], cc, em["iqr"], ec, gain * 100,
                 "OK" if ok else "FAIL"))
    good = sum(1 for p in out["pairs"] if p["ok"])
    out["good_pairs"] = good
    out["verdict"] = "EFFECTIVE" if good >= NEED_PAIRS else "INEFFECTIVE"
    with io.open(os.path.join(AB, "report.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("达标 %d/%d 组 → %s" % (good, len(out["pairs"]), out["verdict"]))


if __name__ == "__main__":
    main()
