# -*- coding: utf-8 -*-
r"""C054：E11-2 词表修复前后对照（只读，不改基线/判据）。

口径运行前锁定：
- 前 = C053 冻结词表 SENSORY_C053（含高频单字），后 = C054 新词表
  experts.E11SceneMap.SENSORY（双字感官动词）。
- 阈值不变：switches>=2 且 sensory==0 判 E11-2；switches 词表不变。
- 同一批 4998 章真实语料 + 8 章真实项目正文，逐章复算，不做抽样。
- 通过判据（运行前登记）：旧命中率≈0% 且新命中率落 (5%, 40%) 且
  跨作品不全相同 → 证明从空转为有区分度；若新命中率 >40% 视为
  「章章报警」另一极端空转，同样判修复失败，不挑数据。
- 本脚本只写 _data/compare 产物，不写语料/台账/config。
"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(BASE))
ENGINE = os.path.join(ROOT, "engine")
if ENGINE not in sys.path:
    sys.path.insert(0, ENGINE)
sys.path.insert(0, HERE)

import experts  # noqa: E402
import c053_e11_evidence as c  # noqa: E402

OUT = os.path.join(BASE, "_data", "compare", "c054_e11_wordlist_ab.json")
OUT_MD = os.path.join(BASE, "_data", "compare", "c054_e11_wordlist_ab.md")
OLD = c.SENSORY_C053
NEW = tuple(experts.E11SceneMap.SENSORY)
SW = c.TRANSITION_C053
PASS_LO, PASS_HI = 5.0, 40.0  # C054 运行前锁定，不得事后调整


def rate(body, sensory):
    switches = sum(body.count(m) for m in SW)
    anchors = sum(body.count(m) for m in sensory)
    return {"switches": switches, "sensory": anchors,
            "hit": switches >= 2 and anchors == 0}


def audit_corpus():
    rows = []
    for label, fp, genre in c.SOURCES:
        chs = c.chapters(c.load_text(fp))
        old_hit = new_hit = old_zero = new_zero = 0
        for ch in chs:
            b = ch["body"]
            o = rate(b, OLD)
            n = rate(b, NEW)
            old_hit += 1 if o["hit"] else 0
            new_hit += 1 if n["hit"] else 0
            old_zero += 1 if o["sensory"] == 0 else 0
            new_zero += 1 if n["sensory"] == 0 else 0
        rows.append({
            "label": label, "genre": genre, "chapters": len(chs),
            "old": {"sensory_zero": old_zero, "e11_2_hits": old_hit,
                    "hit_rate_pct": round(old_hit * 100.0 / len(chs), 2)},
            "new": {"sensory_zero": new_zero, "e11_2_hits": new_hit,
                    "hit_rate_pct": round(new_hit * 100.0 / len(chs), 2)},
        })
    return rows


def audit_project():
    known = c.naming_places(os.path.join(c.LEDGER, "naming.csv"))
    rows = []
    for n in range(1, 9):
        card_fp = os.path.join(c.CARDS, "第%02d章.md" % n)
        body_fp = os.path.join(c.BODIES, "第%02d章.md" % n)
        if not (os.path.isfile(card_fp) and os.path.isfile(body_fp)):
            continue
        body = c.load_text(body_fp).split("\n\n## ")[-1]
        rows.append({"chapter": n, "promised": c.card_promises(c.load_text(card_fp)),
                     "old": rate(body, OLD), "new": rate(body, NEW),
                     "digest": c.digest(body)})
    return rows


def main():
    corpus = audit_corpus()
    project = audit_project()
    total_ch = sum(x["chapters"] for x in corpus)
    old_hits = sum(x["old"]["e11_2_hits"] for x in corpus)
    new_hits = sum(x["new"]["e11_2_hits"] for x in corpus)
    new_rate = round(new_hits * 100.0 / total_ch, 2)
    per_work = [x["new"]["hit_rate_pct"] for x in corpus]
    passed = (old_hits == 0 and PASS_LO < new_rate < PASS_HI and
              len(set(per_work)) > 1)
    data = {
        "note": "C054 前后对照；阈值与切章口径同 C053，只有词表变化",
        "old_wordlist": list(OLD), "new_wordlist": list(NEW),
        "threshold": {"switches_min": 2, "sensory_max": 0},
        "pass_criteria": {"old_hits_must_be": 0,
                          "new_rate_open_interval": [PASS_LO, PASS_HI],
                          "must_vary_across_works": True},
        "corpus": corpus, "project": project,
        "totals": {"chapters": total_ch, "old_hits": old_hits,
                   "new_hits": new_hits, "new_rate_pct": new_rate,
                   "per_work_new_rate": per_work},
        "verdict": "PASS" if passed else "FAIL",
    }
    with io.open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    lines = ["# C054 E11-2 词表修复前后对照", "",
             "- 旧词表（C053 冻结）：%s" % "、".join(OLD),
             "- 新词表（C054）：%s" % "、".join(NEW),
             "- 阈值不变：切换标记≥2 且感官锚点=0；判定区间 (%g%%, %g%%)" % (
                 PASS_LO, PASS_HI), "",
             "## 真实语料逐作品", "",
             "| 作品 | 章数 | 旧命中 | 旧率 | 新命中 | 新率 |",
             "|---|---:|---:|---:|---:|---:|"]
    for x in corpus:
        lines.append("| %s | %d | %d | %.2f%% | %d | %.2f%% |" % (
            x["label"], x["chapters"], x["old"]["e11_2_hits"],
            x["old"]["hit_rate_pct"], x["new"]["e11_2_hits"],
            x["new"]["hit_rate_pct"]))
    lines += ["", "## 真实项目 8 章", "",
              "| 章 | 旧感官数 | 旧命中 | 新感官数 | 新命中 |",
              "|---:|---:|---|---:|---|"]
    for x in project:
        lines.append("| %d | %d | %s | %d | %s |" % (
            x["chapter"], x["old"]["sensory"], "是" if x["old"]["hit"] else "否",
            x["new"]["sensory"], "是" if x["new"]["hit"] else "否"))
    lines += ["", "## 判定", "",
              "- 合计 %d 章：旧命中 %d，新命中 %d（%.2f%%）" % (
                  total_ch, old_hits, new_hits, new_rate),
              "- 跨作品新率：%s" % per_work,
              "- 运行前判据：旧=0 且新率∈(%g,%g) 且跨作品有差异" % (PASS_LO, PASS_HI),
              "- **裁决：%s**" % data["verdict"]]
    with io.open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("[out]", OUT)
    print("[verdict]", data["verdict"], "old_hits", old_hits,
          "new_hits", new_hits, "new_rate", new_rate)


if __name__ == "__main__":
    main()
