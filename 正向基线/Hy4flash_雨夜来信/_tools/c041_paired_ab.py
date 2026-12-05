# -*- coding: utf-8 -*-
r"""C041：CV 目标带主判据的同一执行者配对 A/B 复核（零依赖）。

判据在 c041_make_cards.py 的 cards_manifest.json 中于生成前写死：
- 字数：两稿 count_chars ∈ [1400,1600]（含标点，与门禁同口径）
- 主指标：CV 距人类目标 0.66 的绝对距离缩小 >=0.02，且实验 CV ∈ [0.55,0.78]
- 守卫：实验 P25 ∈ [12,16]，且不新增 R3/R4/R5/R7 等 critical
- IQR 只做诊断，不参与判定（C040 证明其不稳定且与 CV 共因）
- 至少 4/6 组通过才判 EFFECTIVE；否则维持现状、不上修复器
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

AB = os.path.join(BASE, "_data", "compare", "c041_ab")
LEDGER = os.path.join(BASE, "04_台账")
CARD = os.path.join(AB, "对照卡.md")
MANIFEST = os.path.join(AB, "cards_manifest.json")
PAIRS = 6
LO, HI = 1400, 1600
CV_TARGET = 0.66
CV_BAND = (0.61, 0.70)
CV_SAFE = (0.55, 0.78)
CV_GAIN_MIN = 0.02
P25_BAND = (12.0, 16.0)
NEED_PAIRS = 4


def rules(body, card):
    cfg = {"quality_rules": {"release_gate": {"enabled": True},
                             "wordcount": {"enabled": True}}}
    fs = rg.check(body, card, 1, cfg, LEDGER)
    fs += wc.check_chapter(body, card, 1, cfg)
    return [f["title"].split("]")[0].strip("[") or f["expert"] for f in fs]


def evaluate(body_c, body_e, card):
    """单组评估；供 D44 直接单测，不依赖磁盘目录。"""
    cm, em = tm.profile(body_c), tm.profile(body_e)
    cc, ec = wc.count_chars(body_c), wc.count_chars(body_e)
    cr, er = rules(body_c, card), rules(body_e, card)

    dc = abs(cm["cv"] - CV_TARGET)
    de = abs(em["cv"] - CV_TARGET)
    cv_gain = round(dc - de, 4)
    chars_ok = LO <= cc <= HI and LO <= ec <= HI
    cv_safe = CV_SAFE[0] <= em["cv"] <= CV_SAFE[1]
    cv_ok = cv_gain >= CV_GAIN_MIN and cv_safe
    p25 = em["p25"]
    p25_ok = p25 is not None and P25_BAND[0] <= p25 <= P25_BAND[1]
    new_rules = sorted(set(er) - set(cr))
    reasons = []
    if not chars_ok:
        reasons.append("字数越界")
    if not cv_ok:
        reasons.append("CV未靠近目标带")
    if not p25_ok:
        reasons.append("P25越界")
    if new_rules:
        reasons.append("新增违规")
    ok = not reasons

    return {
        "control": {"cv": cm["cv"], "p25": cm["p25"], "p50": cm["p50"],
                    "iqr": cm["iqr"], "chars": cc, "rules": cr},
        "experiment": {"cv": em["cv"], "p25": em["p25"], "p50": em["p50"],
                       "iqr": em["iqr"], "chars": ec, "rules": er},
        "cv_dist_control": round(dc, 4),
        "cv_dist_experiment": round(de, 4),
        "cv_gain": cv_gain,
        "chars_ok": chars_ok,
        "cv_safe": cv_safe,
        "cv_ok": cv_ok,
        "p25_ok": p25_ok,
        "new_rules": new_rules,
        "reasons": reasons,
        "ok": ok,
    }


def verdict(pairs):
    good = sum(1 for p in pairs if p["ok"])
    return good, "EFFECTIVE" if good >= NEED_PAIRS else "INEFFECTIVE"


def main():
    with io.open(MANIFEST, encoding="utf-8") as f:
        manifest = json.load(f)
    crit = manifest["criteria"]
    if (crit["need_pairs"] != NEED_PAIRS or crit["cv_target"] != CV_TARGET
            or crit["char_range"] != [LO, HI]
            or crit["cv_gain_min"] != CV_GAIN_MIN
            or crit["p25_band"] != list(P25_BAND)):
        raise SystemExit("[fail-closed] 判据漂移：manifest 与脚本常量不一致")
    with io.open(CARD, encoding="utf-8-sig") as f:
        card = f.read()

    pairs = []
    for i in range(1, PAIRS + 1):
        d = os.path.join(AB, "pair%d" % i)
        cf, ef = os.path.join(d, "对照.md"), os.path.join(d, "实验.md")
        if not (os.path.isfile(cf) and os.path.isfile(ef)):
            raise SystemExit("[fail-closed] pair%d 缺稿" % i)
        with io.open(cf, encoding="utf-8-sig") as f:
            cb = f.read()
        with io.open(ef, encoding="utf-8-sig") as f:
            eb = f.read()
        row = evaluate(cb, eb, card)
        row["pair"] = i
        row["order"] = "对照→实验" if i % 2 else "实验→对照"
        pairs.append(row)
        print(
            "pair%d 对照CV=%.3f/P25=%.1f/%d字 实验CV=%.3f/P25=%.1f/%d字 "
            "CV距缩小=%+.3f %s"
            % (i, row["control"]["cv"], row["control"]["p25"],
               row["control"]["chars"], row["experiment"]["cv"],
               row["experiment"]["p25"], row["experiment"]["chars"],
               row["cv_gain"], "OK" if row["ok"] else "FAIL:%s" % "/".join(row["reasons"])))

    good, vd = verdict(pairs)
    out = {"criteria": crit, "pairs": pairs, "good_pairs": good,
           "need_pairs": NEED_PAIRS, "verdict": vd}
    with io.open(os.path.join(AB, "report.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("达标 %d/%d 组 → %s" % (good, PAIRS, vd))


if __name__ == "__main__":
    main()
