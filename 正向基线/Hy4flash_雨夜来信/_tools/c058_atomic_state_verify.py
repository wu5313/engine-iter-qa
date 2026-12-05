# -*- coding: utf-8 -*-
r"""C058：章卡禁令原子状态三项端到端验证（可证伪，缺一即 FAIL）。

运行前锁定的三项判据：
- V1 正向：8 章真实投影全部执行，0 critical（禁令未被提前兑现）。
- V2 反向：把第 3 章 postconditions 注入 SECRET_WRITER_IDENTITY（提前揭示），
  必须产出 critical；若无 critical 说明原子状态根本没被状态机消费。
- V3 解禁对照：同一第 8 章文档，在真实 overrides（生效章=8）下 0 critical；
  把 overrides 置空后同一文档必须产出 critical。若两者相同，说明解禁机制
  未真正生效，第 8 章的 0  finding 是假通过。

只读写 _data/atomic_states，不碰真实台账、config、章卡、基线。
"""
from __future__ import unicode_literals

import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(BASE))
ENGINE = os.path.join(ROOT, "engine")
if ENGINE not in sys.path:
    sys.path.insert(0, ENGINE)

import transition  # noqa: E402

ATOMIC = os.path.join(BASE, "_data", "atomic_states")
SCENES = os.path.join(ATOMIC, "scenes")
OUT = os.path.join(ATOMIC, "verification.json")
OUT_MD = os.path.join(ATOMIC, "verification.md")


def load(fp):
    with io.open(fp, encoding="utf-8") as f:
        return json.load(f)


def crit(findings):
    return [x for x in findings if x.get("severity") == "critical"]


def main():
    # V1 正向
    v1 = {}
    for n in range(1, 9):
        fp = os.path.join(SCENES, "第%02d章.scenes.json" % n)
        if not os.path.isfile(fp):
            raise SystemExit("[fail-closed] 缺原子场景：%s" % fp)
        v1[n] = transition.check(load(fp), ATOMIC, n)
    v1_crit = sum(len(crit(v)) for v in v1.values())

    # V2 反向：第 3 章提前揭示写信人身份
    c3 = load(os.path.join(SCENES, "第03章.scenes.json"))
    c3["scenes"][0]["postconditions"] = ["SECRET_WRITER_IDENTITY"]
    v2 = transition.check(c3, ATOMIC, 3)
    v2_crit = crit(v2)
    v2_titles = [x["title"] for x in v2_crit]

    # V3 解禁对照：同一第 8 章，真实 overrides vs 空 overrides
    c8 = load(os.path.join(SCENES, "第08章.scenes.json"))
    v3_real = transition.check(c8, ATOMIC, 8)
    tmp = tempfile.mkdtemp(prefix="c058_nooverride_")
    try:
        for name in ("state.csv", "naming.csv"):
            src = os.path.join(ATOMIC, name)
            if os.path.isfile(src):
                shutil.copyfile(src, os.path.join(tmp, name))
        with io.open(os.path.join(tmp, "overrides.csv"), "w", encoding="utf-8") as f:
            f.write("被推翻规则ID,生效章\n")
        v3_empty = transition.check(c8, tmp, 8)
    finally:
        shutil.rmtree(tmp, True)
    v3_real_crit = len(crit(v3_real))
    v3_empty_crit = len(crit(v3_empty))

    passed = (v1_crit == 0 and len(v2_crit) >= 1 and
              v3_real_crit == 0 and v3_empty_crit >= 1)
    data = {
        "note": "C058 原子状态三项端到端验证；判据运行前锁定",
        "criteria": {"V1": "8章0 critical", "V2": "C3 提前揭示必现 critical",
                     "V3": "C8 真实override 0 critical 且空override 必现 critical"},
        "V1": {"critical": v1_crit, "per_chapter": {
            str(k): len(crit(v)) for k, v in sorted(v1.items())}},
        "V2": {"critical": len(v2_crit), "titles": v2_titles},
        "V3": {"real_override_critical": v3_real_crit,
               "empty_override_critical": v3_empty_crit,
               "empty_override_titles": [x["title"] for x in crit(v3_empty)]},
        "verdict": "PASS" if passed else "FAIL",
    }
    with io.open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    lines = ["# C058 章卡禁令原子状态端到端验证", "",
             "- V1 正向：8 章真实投影 critical = **%d**（要求 0）" % v1_crit,
             "- V2 反向：第 3 章提前揭示 critical = **%d**" % len(v2_crit),
             "  - %s" % ("；".join(v2_titles[:3]) or "无"),
             "- V3 解禁对照：真实 overrides critical = %d（要求 0）；"
             "空 overrides critical = %d（要求 ≥1）" % (
                 v3_real_crit, v3_empty_crit),
             "  - %s" % ("；".join(data["V3"]["empty_override_titles"][:3]) or "无"),
             "- **裁决：%s**" % data["verdict"]]
    with io.open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("[verdict]", data["verdict"], "V1", v1_crit, "V2", len(v2_crit),
          "V3", v3_real_crit, v3_empty_crit)


if __name__ == "__main__":
    main()
