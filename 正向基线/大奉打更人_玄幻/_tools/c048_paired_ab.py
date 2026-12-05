# -*- coding: utf-8 -*-
r"""C048：玄幻项目节奏指令配对 A/B（先清洗，再评估，零依赖）。

判据不写死在脚本里：运行前从本项目 style_profile.sentence_cv 读当前值，
与 cards_manifest.json 的快照逐字段校验，漂移 fail-closed。
清洗沿用 C042 联合闭环（C038→C037→复核），不改冻结门禁判定。
"""
from __future__ import unicode_literals

import io
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AB = os.path.join(BASE, "_data", "compare", "ab_rhythm")
LEDGER = os.path.join(BASE, "04_台账")
MANIFEST = os.path.join(AB, "cards_manifest.json")
CARD = os.path.join(AB, "pair1", "对照卡.md")
ENGINE = r"D:\MoE-AI\engine"
OLD_TOOLS = os.path.join(os.path.dirname(BASE), "Hy4flash_雨夜来信", "_tools")
sys.path.insert(0, ENGINE)
sys.path.insert(0, OLD_TOOLS)

import cv_criteria as cc  # noqa: E402
import wordcount as wc  # noqa: E402
import text_metrics as tm  # noqa: E402
import c042_clean_pipeline as cp  # noqa: E402


def evaluate(body_c, body_e, card, ledger, crit):
    """清洗两稿后按锁定判据评估；返回逐对记录。"""
    try:
        clean_c, rep_c = cp.clean(body_c, card, ledger)
        clean_e, rep_e = cp.clean(body_e, card, ledger)
    except cp.CleanError as ex:
        return {"clean_ok": False, "ok": False, "reasons": ["清洗失败：%s" % ex]}

    cm, em = tm.profile(clean_c), tm.profile(clean_e)
    cc_hars, ec_hars = wc.count_chars(clean_c), wc.count_chars(clean_e)
    cr, er = cp.rules(clean_c, card, ledger), cp.rules(clean_e, card, ledger)
    target = crit["cv_target"]
    dc, de = abs(cm["cv"] - target), abs(em["cv"] - target)
    gain = round(dc - de, 4)
    lo, hi = crit["char_range"]
    safe_lo, safe_hi = crit["cv_safe"]
    p_lo, p_hi = crit["p25_band"]

    chars_ok = lo <= cc_hars <= hi and lo <= ec_hars <= hi
    cv_safe = safe_lo <= em["cv"] <= safe_hi
    cv_ok = gain >= crit["cv_gain_min"] and cv_safe
    p25 = em["p25"]
    p25_ok = p25 is not None and p_lo <= p25 <= p_hi
    new_rules = sorted(set(er) - set(cr))

    reasons = []
    if not chars_ok:
        reasons.append("字数越界")
    if gain < crit["cv_gain_min"]:
        reasons.append("CV增益不足")
    if not cv_safe:
        reasons.append("实验CV越安全带")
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
                    "iqr": cm["iqr"], "chars": cc_hars, "rules": cr},
        "experiment": {"cv": em["cv"], "p25": em["p25"], "p50": em["p50"],
                       "iqr": em["iqr"], "chars": ec_hars, "rules": er},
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
    crit_snap = manifest["criteria"]
    current = cc.load(LEDGER)
    cc.verify(crit_snap, current)
    crit = dict(crit_snap)
    print("[c048] " + cc.describe(current))

    with io.open(CARD, encoding="utf-8-sig") as f:
        card = f.read()

    pairs = []
    for i in range(1, 7):
        d = os.path.join(AB, "pair%d" % i)
        cf, ef = os.path.join(d, "对照.md"), os.path.join(d, "实验.md")
        if not (os.path.isfile(cf) and os.path.isfile(ef)):
            raise SystemExit("[fail-closed] pair%d 缺稿" % i)
        with io.open(cf, encoding="utf-8-sig") as f:
            cb = f.read()
        with io.open(ef, encoding="utf-8-sig") as f:
            eb = f.read()
        row = evaluate(cb, eb, card, LEDGER, crit)
        row["pair"] = i
        row["order"] = manifest["pairs"][i - 1]["order"]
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
            print("pair%d 对照CV=%.3f/P25=%.1f/%d字 实验CV=%.3f/P25=%.1f/%d字 "
                  "CV距缩小=%+.4f %s"
                  % (i, row["control"]["cv"], row["control"]["p25"],
                     row["control"]["chars"], row["experiment"]["cv"],
                     row["experiment"]["p25"], row["experiment"]["chars"],
                     row["cv_gain"], "OK" if row["ok"]
                     else "FAIL:%s" % "/".join(row["reasons"])))

    good = sum(1 for p in pairs if p["ok"])
    need = crit["need_pairs"]
    verdict = "EFFECTIVE" if good >= need else "INEFFECTIVE"
    out = {"criteria": crit, "pairs": pairs, "good_pairs": good,
           "need_pairs": need, "verdict": verdict}
    with io.open(os.path.join(AB, "report.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("达标 %d/%d 组 → %s" % (good, need, verdict))


if __name__ == "__main__":
    main()
