# -*- coding: utf-8 -*-
r"""固化生成模板 R1—R12 机械合规检查（零依赖，fail-closed）。

默认对 _data/generated/hy4_template/ 下 8 章逐条检查；支持 --variant 切换输入目录，
--out-suffix 隔离输出，供 C029 真盲测复用同一套检查口径。
规则定义见 _data/compare/frozen_generation_template.md。
"""
from __future__ import unicode_literals

import io
import json
import os
import re
import sys

BASE = r"D:\MoE-AI\正向基线\Hy4flash_雨夜来信"
GEN = os.path.join(BASE, "_data", "generated", "hy4_template")
CARDS = os.path.join(BASE, "_data", "cards")
OUT = os.path.join(BASE, "_data", "compare")
OUT_SUFFIX = ""
ENGINE = r"D:\MoE-AI\engine"
sys.path.insert(0, ENGINE)
from wordcount import count_chars  # noqa: E402

CHAPTERS = list(range(1, 9))
PUNCT = re.compile(r"[。！？，、；：“”‘’（）《》\s…—\-]")
SENT_SPLIT = re.compile(r"[。！？\n]+")
CLAUSE_SPLIT = re.compile(r"[，。！？；：\n]+")
ASCII_TOKEN = re.compile(r"[A-Za-z_]{2,}")
BANNED = ("嘴角勾起", "眸光一闪", "心中一颤", "不由自主", "这一刻",
          "仿佛全世界", "温柔地", "就在这时", "紧接着", "下一刻",
          "终于明白", "说到底", "归根结底", "忽然间", "骤然间",
          "眼眶湿润", "深情地", "随后")
HOOK_SIGNAL = {
    "悬念": ("？", "为什么"), "危机": ("！",), "期待": ("……",),
    "反转": ("竟然", "却"), "收束": ("。",),
}


def _pct(values, p):
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 2)


def _card(no):
    with io.open(os.path.join(CARDS, "第%02d章.md" % no),
                 encoding="utf-8-sig") as f:
        return f.read()


def _card_field(text, label):
    m = re.search(r"\*\*%s\*\*[：:]\s*([^\n]+)" % re.escape(label), text)
    return m.group(1).strip() if m else ""


def check(no):
    fp = os.path.join(GEN, "第%02d章.md" % no)
    if not os.path.isfile(fp):
        raise SystemExit("[fail-closed] 缺生成稿：%s" % fp)
    with io.open(fp, encoding="utf-8-sig") as f:
        text = f.read()
    body = re.sub(r"^#.*$", "", text, flags=re.M)
    card = _card(no)
    rules = {}

    # R1
    chars = count_chars(body)
    rules["R1"] = {"ok": 1400 <= chars <= 1600, "actual": chars,
                   "expect": "1400—1600"}
    # R2
    af = _card_field(card, "反AI味约束")
    anchors = []
    m = re.search(r"信息锚点\s*=\s*([^\n]+)", af)
    if m:
        anchors = [x.strip() for x in re.split(r"[、,，]", m.group(1)) if x.strip()]
    missing = [a for a in anchors if a not in body]
    rules["R2"] = {"ok": bool(anchors) and not missing, "actual": anchors,
                   "missing": missing}
    # R3
    paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    one_sent = []
    for p in paras:
        parts = [s for s in SENT_SPLIT.split(p) if s.strip()]
        if len(parts) == 1 and len(PUNCT.sub("", parts[0])) < 25:
            one_sent.append(parts[0][:24])
    rules["R3"] = {"ok": not one_sent, "actual": len(one_sent),
                   "samples": one_sent[:3]}
    # R4
    naked = []
    for p in paras:
        if "“" in p:
            quoted = "".join(re.findall(r"“[^”]*”", p))
            narration = PUNCT.sub("", p.replace(quoted, ""))
            if len(narration) < 10:
                naked.append(p[:30])
    rules["R4"] = {"ok": not naked, "actual": len(naked), "samples": naked[:3]}
    # R5—R7
    sents = [PUNCT.sub("", s) for s in SENT_SPLIT.split(body)]
    clauses = [PUNCT.sub("", s) for s in CLAUSE_SPLIT.split(body)]
    para_lens = [len(PUNCT.sub("", p)) for p in paras]
    s50 = _pct([len(s) for s in sents if s], .5)
    c50 = _pct([len(s) for s in clauses if s], .5)
    p50 = _pct(para_lens, .5)
    dlg_ratio = sum(p.count("“") for p in paras) * 1.0 / len(paras)
    sent_lo = 15.0 if dlg_ratio > 1.0 else 16.9
    rules["R5"] = {"ok": sent_lo <= s50 <= 35.1, "actual": s50,
                   "expect": "%.1f—35.1" % sent_lo,
                   "dialogue_per_paragraph": round(dlg_ratio, 3),
                   "exception": dlg_ratio > 1.0}
    rules["R6"] = {"ok": 5.85 <= c50 <= 12.15, "actual": c50, "expect": "5.85—12.15"}
    rules["R7"] = {"ok": 27.3 <= p50 <= 56.7, "actual": p50, "expect": "27.3—56.7"}
    # R8
    hits = {w: body.count(w) for w in BANNED if w in body}
    rules["R8"] = {"ok": not hits, "actual": hits}
    # R9
    toks = [m.group(0) for m in ASCII_TOKEN.finditer(body)]
    rules["R9"] = {"ok": not toks, "actual": toks}
    # R10
    hook = _card_field(card, "章末钩子")
    kind = ""
    if "（" in hook:
        kind = hook[hook.index("（") + 1:hook.index("）")]
    tail = "\n".join(paras[-2:])
    signals = HOOK_SIGNAL.get(kind, ("。",))
    ok = any(sig in tail for sig in signals)
    rules["R10"] = {"ok": ok, "actual": tail[-60:], "kind": kind,
                    "signals": list(signals)}
    # R11
    rules["R11"] = {"ok": 28 <= len(paras) <= 42, "actual": len(paras),
                    "expect": "28—42"}
    # R12
    figures = [x.strip() for x in re.split(r"[、,，]",
               _card_field(card, "出场人物")) if x.strip()]
    missfig = [f for f in figures if f not in body]
    rules["R12"] = {"ok": bool(figures) and not missfig,
                    "actual": figures, "missing": missfig}

    passed = [k for k, v in rules.items() if v["ok"]]
    failed = [k for k, v in rules.items() if not v["ok"]]
    return {"chapter": no, "chars": chars, "rules": rules,
            "passed": passed, "failed": failed,
            "compliance": round(len(passed) * 1.0 / len(rules), 4)}


def main():
    global GEN, OUT_SUFFIX
    if "--variant" in sys.argv:
        idx = sys.argv.index("--variant")
        if idx + 1 >= len(sys.argv):
            raise SystemExit("[fail-closed] --variant 缺值")
        GEN = os.path.join(BASE, "_data", "generated", sys.argv[idx + 1])
    if "--out-suffix" in sys.argv:
        idx = sys.argv.index("--out-suffix")
        if idx + 1 >= len(sys.argv):
            raise SystemExit("[fail-closed] --out-suffix 缺值")
        OUT_SUFFIX = sys.argv[idx + 1]
    only = None
    if "--only" in sys.argv:
        idx = sys.argv.index("--only")
        if idx + 1 >= len(sys.argv):
            raise SystemExit("[fail-closed] --only 缺章号")
        only = [int(sys.argv[idx + 1])]
    targets = only or CHAPTERS
    rows = [check(n) for n in targets]
    full = [r for r in rows if not r["failed"]]
    report = {
        "template": "_data/compare/frozen_generation_template.md",
        "variant": os.path.basename(GEN),
        "model": "Hy4 flash 300K（按用户所述，运行时未独立校验）",
        "chapters": len(rows),
        "full_compliance_chapters": len(full),
        "avg_compliance": round(sum(r["compliance"] for r in rows) / len(rows), 4),
        "rule_pass_count": {k: sum(1 for r in rows if k in r["passed"])
                            for k in ("R1", "R2", "R3", "R4", "R5", "R6", "R7",
                                      "R8", "R9", "R10", "R11", "R12")},
        "rows": rows,
    }
    with io.open(os.path.join(OUT, "template_check%s.json" % OUT_SUFFIX), "w",
                 encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    lines = [
        "# 固化生成模板合规检查（%s）" % os.path.basename(GEN),
        "",
        "- 模板：`_data/compare/frozen_generation_template.md`",
        "- 模型：%s" % report["model"],
        "- 全规则通过章数：%d/%d" % (report["full_compliance_chapters"], len(rows)),
        "- 平均合规率：%.1f%%" % (report["avg_compliance"] * 100),
        "",
        "| 规则 | 通过章数 |",
        "|---|---:|",
    ]
    for k, v in report["rule_pass_count"].items():
        lines.append("| %s | %d/8 |" % (k, v))
    lines.extend(["", "| 章 | 字数 | 合规率 | 未通过规则 |", "|---:|---:|---:|---|"])
    for r in rows:
        lines.append("| %d | %d | %.1f%% | %s |" % (
            r["chapter"], r["chars"], r["compliance"] * 100,
            "、".join(r["failed"]) if r["failed"] else "无"))
    lines.extend(["", "## 未通过规则明细", ""])
    any_fail = False
    for r in rows:
        for k in r["failed"]:
            any_fail = True
            v = r["rules"][k]
            lines.append("- C%d %s：实际=%s 期望=%s" % (
                r["chapter"], k,
                json.dumps(v.get("actual"), ensure_ascii=False),
                v.get("expect", "见模板")))
    if not any_fail:
        lines.append("- 无")
    with io.open(os.path.join(OUT, "template_check%s.md" % OUT_SUFFIX), "w",
                 encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("[checker] %s 全合规 %d/%d，平均 %.1f%%" % (
        os.path.basename(GEN), report["full_compliance_chapters"], len(rows),
        report["avg_compliance"] * 100))
    for r in rows:
        print("C%d %d字 %s %s" % (r["chapter"], r["chars"],
              "OK" if not r["failed"] else "FAIL",
              "、".join(r["failed"])))
    print("[checker] %s" % os.path.join(OUT, "template_check%s.md" % OUT_SUFFIX))


if __name__ == "__main__":
    main()
