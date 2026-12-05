# -*- coding: utf-8 -*-
r"""C042：先清洗再比较节奏指令的配对 A/B（零依赖）。

判据在 cards_manifest.json 中生成前写死，启动时校验常量一致：
- 两稿必须先过 C038→C037 干净稿流水线，R1/R3/R4/R5/R7 全清且字数守恒；
- 字数 count_chars ∈[1400,1600]；
- 主指标 abs(CV-0.66) 缩小 >=0.02 且实验 CV∈[0.55,0.78]；
- 实验 P25∈[12,16]，且清洗后不新增违规；
- 至少 4/6 组通过才判 EFFECTIVE。
IQR 只做诊断，不参与判定。
"""
from __future__ import unicode_literals

import io
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(BASE, "_tools")
ENGINE = r"D:\MoE-AI\engine"
sys.path.insert(0, ENGINE)
sys.path.insert(0, TOOLS)

import wordcount as wc  # noqa: E402
import text_metrics as tm  # noqa: E402
import c042_clean_pipeline as cp  # noqa: E402

AB = os.path.join(BASE, "_data", "compare", "c042_ab")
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


def verdict(pairs):
    good = sum(1 for p in pairs if p["ok"])
    return good, "EFFECTIVE" if good >= NEED_PAIRS else "INEFFECTIVE"


def evaluate(body_c, body_e, card, ledger):
    """清洗两稿后评估；供 D46 直接单测。"""
    try:
        clean_c, rep_c = cp.clean(body_c, card, ledger)
        clean_e, rep_e = cp.clean(body_e, card, ledger)
    except cp.CleanError as ex:
        return {"clean_ok": False, "reasons": ["清洗失败：%s" % ex], "ok": False}

    cm, em = tm.profile(clean_c), tm.profile(clean_e)
    cc, ec = wc.count_chars(clean_c), wc.count_chars(clean_e)
    cr, er = cp.rules(clean_c, card, ledger), cp.rules(clean_e, card, ledger)
    dc, de = abs(cm["cv"] - CV_TARGET), abs(em["cv"] - CV_TARGET)
    gain = round(dc - de, 4)
    chars_ok = LO <= cc <= HI and LO <= ec <= HI
    cv_safe = CV_SAFE[0] <= em["cv"] <= CV_SAFE[1]
    cv_ok = gain >= CV_GAIN_MIN and cv_safe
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
    return {
        "clean_ok": True,
        "clean_control": clean_c,
        "clean_experiment": clean_e,
        "clean_reports": {"control": rep_c, "experiment": rep_e},
        "control": {"cv": cm["cv"], "p25": cm["p25"], "p50": cm["p50"],
                    "iqr": cm["iqr"], "chars": cc, "rules": cr},
        "experiment": {"cv": em["cv"], "p25": em["p25"], "p50": em["p50"],
                       "iqr": em["iqr"], "chars": ec, "rules": er},
        "cv_dist_control": round(dc, 4),
        "cv_dist_experiment": round(de, 4),
        "cv_gain": gain,
        "chars_ok": chars_ok,
        "cv_safe": cv_safe,
        "cv_ok": cv_ok,
        "p25_ok": p25_ok,
        "new_rules": new_rules,
        "reasons": reasons,
        "ok": not reasons,
    }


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
        row = evaluate(cb, eb, card, LEDGER)
        row["pair"] = i
        row["order"] = "对照→实验" if i % 2 else "实验→对照"
        if row["clean_ok"]:
            for name, key in (("对照_clean.md", "clean_control"),
                              ("实验_clean.md", "clean_experiment")):
                with io.open(os.path.join(d, name), "w", encoding="utf-8") as f:
                    f.write(row[key])
            with io.open(os.path.join(d, "clean_report.json"), "w",
                         encoding="utf-8") as f:
                json.dump(row["clean_reports"], f, ensure_ascii=False, indent=2)
        pairs.append(row)
        if not row["clean_ok"]:
            print("pair%d 清洗失败：%s" % (i, row["reasons"][0]))
        else:
            print(
                "pair%d 对照CV=%.3f/P25=%.1f/%d字 实验CV=%.3f/P25=%.1f/%d字 "
                "CV距缩小=%+.3f %s"
                % (i, row["control"]["cv"], row["control"]["p25"],
                   row["control"]["chars"], row["experiment"]["cv"],
                   row["experiment"]["p25"], row["experiment"]["chars"],
                   row["cv_gain"],
                   "OK" if row["ok"] else "FAIL:%s" % "/".join(row["reasons"])))

    good, vd = verdict(pairs)
    out = {"criteria": crit, "pairs": pairs, "good_pairs": good,
           "need_pairs": NEED_PAIRS, "verdict": vd}
    with io.open(os.path.join(AB, "report.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("达标 %d/%d 组 → %s" % (good, PAIRS, vd))


if __name__ == "__main__":
    main()
