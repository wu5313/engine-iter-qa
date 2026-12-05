# -*- coding: utf-8 -*-
"""C039：句长节奏指令 A/B 机械复核（零依赖）。

控制变量：同一章、同一模型底座、两个独立执行者只读各自章卡；
唯一差异是实验卡多一条「句长节奏」指令。判据运行前写死，不事后调。

判据（写死）：
- 主指标 IQR = P75-P25，人类实测目标 23（归一化到本书 p50=26 为 26.0）
- 实验组 IQR 相对对照组提升 >= 50% 判「有效」
- 提升 20%—50% 判「部分有效」，< 20% 判「无效」
- 守卫：字数须在 [1400,1600]，不得新增 R3/R4/R5/R7 critical
"""
from __future__ import unicode_literals

import io
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = r"D:\MoE-AI\engine"
sys.path.insert(0, ENGINE)

import release_gate as rg  # noqa: E402
import wordcount as wc  # noqa: E402
import text_metrics as tm  # noqa: E402

AB = os.path.join(BASE, "_data", "compare", "c039_ab")
LEDGER = os.path.join(BASE, "04_台账")
CARD = os.path.join(BASE, "_data", "cards", "第01章.md")
PUNCT = re.compile(r"[。！？，、；：“”‘’（）《》\s…—\-]")

GAIN_STRONG = 0.50
GAIN_PARTIAL = 0.20


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 2)


def metrics(body):
    """统一走 engine/text_metrics（C040）——消除 A/B 与诊断口径漂移。"""
    m = tm.profile(body)
    m["chars"] = wc.count_chars(body)
    return m


def rules(body, card):
    cfg = {"quality_rules": {"release_gate": {"enabled": True},
                             "wordcount": {"enabled": True}}}
    fs = rg.check(body, card, 1, cfg, LEDGER)
    fs += wc.check_chapter(body, card, 1, cfg)
    return [f["title"].split("]")[0].strip("[") or f["expert"] for f in fs]


def main():
    card = io.open(CARD, encoding="utf-8-sig").read()
    out = {"criteria": {"strong": GAIN_STRONG, "partial": GAIN_PARTIAL,
                        "human_iqr_target": 23.0}, "arms": {}}
    for arm, fn in (("control", "对照稿_第01章.md"),
                    ("rhythm", "实验稿_第01章.md")):
        fp = os.path.join(AB, fn)
        if not os.path.isfile(fp):
            raise SystemExit("[fail-closed] 缺稿：%s" % fp)
        body = io.open(fp, encoding="utf-8-sig").read()
        out["arms"][arm] = {"metrics": metrics(body), "rules": rules(body, card)}

    c, e = out["arms"]["control"], out["arms"]["rhythm"]
    base_iqr = c["metrics"]["iqr"]
    gain = (e["metrics"]["iqr"] - base_iqr) / base_iqr if base_iqr else 0
    out["gain"] = round(gain, 4)
    new_rules = sorted(set(e["rules"]) - set(c["rules"]))
    out["new_rules"] = new_rules

    chars_ok = all(1400 <= a["metrics"]["chars"] <= 1600
                   for a in (c, e))
    if new_rules:
        verdict = "INVALID_新增违规"
    elif not chars_ok:
        verdict = "INVALID_字数越界"
    elif gain >= GAIN_STRONG:
        verdict = "EFFECTIVE"
    elif gain >= GAIN_PARTIAL:
        verdict = "PARTIAL"
    else:
        verdict = "INEFFECTIVE"
    out["verdict"] = verdict

    with io.open(os.path.join(AB, "report.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    for arm in ("control", "rhythm"):
        m = out["arms"][arm]["metrics"]
        print("%-8s 字数=%d 句数=%d P25=%.1f P50=%.1f P75=%.1f IQR=%.1f CV=%.3f 违规=%s"
              % (arm, m["chars"], m["n_sent"], m["p25"], m["p50"], m["p75"],
                 m["iqr"], m["cv"], out["arms"][arm]["rules"] or "无"))
    print("IQR 提升=%.1f%% 判定=%s" % (gain * 100, verdict))


if __name__ == "__main__":
    main()
