# -*- coding: utf-8 -*-
r"""C029 一次成型真盲测汇总（零依赖，fail-closed）。

读 template_check_blind.json 与 _data/runs/hy4_blind/ 引擎门禁报告，
生成逐章逐规则完整数据与按协议阈值裁决。不采信子代理自报。
"""
from __future__ import unicode_literals

import io
import json
import os
import re

BASE = r"D:\MoE-AI\正向基线\Hy4flash_雨夜来信"
DATA = os.path.join(BASE, "_data")
COMPARE = os.path.join(DATA, "compare")
RUNS = os.path.join(DATA, "runs", "hy4_blind")
CHECK = os.path.join(COMPARE, "template_check_blind.json")
RULES = ["R%d" % i for i in range(1, 13)]


def _load(fp):
    if not os.path.isfile(fp):
        raise SystemExit("[fail-closed] 缺文件：%s" % fp)
    with io.open(fp, encoding="utf-8-sig") as f:
        return f.read()


def _gate(no):
    fp = os.path.join(RUNS, "ch%02d" % no, "report_C%03d.md" % no)
    if not os.path.isfile(fp):
        return {"chapter": no, "present": False, "findings": None,
                "blocked": None, "verdict": "缺报告"}
    text = _load(fp)
    m = re.search(r"发现总数[：:]\s*(\d+)\s*[｜|]\s*拦截项[：:]\s*(\d+)"
                  r"\s*[｜|]\s*结论[：:]\s*(\S+)", text)
    if not m:
        return {"chapter": no, "present": True, "findings": None,
                "blocked": None, "verdict": "结论行解析失败"}
    return {"chapter": no, "present": True, "findings": int(m.group(1)),
            "blocked": int(m.group(2)), "verdict": m.group(3)}


def main():
    report = json.loads(_load(CHECK))
    rows = report.get("rows", [])
    if len(rows) != 8:
        raise SystemExit("[fail-closed] checker 行数 %d != 8" % len(rows))
    if report.get("variant") != "hy4_blind":
        raise SystemExit("[fail-closed] 检查对象不是 hy4_blind：%s"
                         % report.get("variant"))

    gates = [_gate(n) for n in range(1, 9)]
    one_shot = [r["chapter"] for r in rows if not r["failed"]]
    gate_pass = [g["chapter"] for g in gates if g["verdict"] == "✅" and g["blocked"] == 0]

    if len(one_shot) == 8:
        verdict = "充分判据成立：规则可脱离会话记忆稳定一次成型"
    elif len(one_shot) >= 6:
        verdict = "部分成立：可判定规则大体可迁移，需标注失败规则与集中模式"
    else:
        verdict = ("不成立：模板不足以一次成型，必须保留机械 checker + 补丁回路，"
                   "并应评估提升为引擎强制门禁")

    detail = []
    for r in rows:
        rules = r["rules"]
        gates_row = gates[r["chapter"] - 1]
        detail.append({
            "chapter": r["chapter"],
            "chars": r["chars"],
            "compliance": r["compliance"],
            "failed_rules": r["failed"],
            "sentence_p50": rules["R5"]["actual"],
            "clause_p50": rules["R6"]["actual"],
            "paragraph_p50": rules["R7"]["actual"],
            "dialogue_per_paragraph": rules["R5"]["dialogue_per_paragraph"],
            "dialogue_exception": rules["R5"]["exception"],
            "banned_hits": rules["R8"]["actual"],
            "ascii_tokens": rules["R9"]["actual"],
            "hook_kind": rules["R10"]["kind"] or "默认（。）",
            "paragraphs": rules["R11"]["actual"],
            "missing_figures": rules["R12"]["missing"],
            "missing_anchors": rules["R2"]["missing"],
            "naked_dialogue_paras": rules["R4"]["actual"],
            "single_sentence_paras": rules["R3"]["actual"],
            "gate_verdict": gates_row["verdict"],
            "gate_findings": gates_row["findings"],
            "gate_blocked": gates_row["blocked"],
        })

    out = {
        "protocol": "_data/compare/blind_protocol.md",
        "checker": "_data/compare/template_check_blind.json",
        "variant": "hy4_blind",
        "one_shot_chapters": one_shot,
        "one_shot_count": len(one_shot),
        "avg_compliance": report["avg_compliance"],
        "rule_pass_count": report["rule_pass_count"],
        "engine_gate_pass_chapters": gate_pass,
        "engine_gate_pass_count": len(gate_pass),
        "verdict": verdict,
        "rows": detail,
    }
    with io.open(os.path.join(COMPARE, "blind_test_report.json"), "w",
                 encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    lines = [
        "# C029 一次成型真盲测报告",
        "",
        "- 协议：`_data/compare/blind_protocol.md`（阈值与输入范围执行前写定）",
        "- 检查对象：`_data/generated/hy4_blind/`（独立子代理，禁读历史稿/检查脚本/C028 结论）",
        "- 一次成型章数：%d/8" % len(one_shot),
        "- 平均合规率：%.1f%%" % (out["avg_compliance"] * 100),
        "- 引擎门禁通过：%d/8" % len(gate_pass),
        "- 裁决：%s" % verdict,
        "",
        "## 1. 逐章逐规则矩阵（OK / FAIL）",
        "",
        "| 章 | " + " | ".join(RULES) + " | 字数 | 合规率 |",
        "|" + "---:|" * (len(RULES) + 3),
    ]
    by_ch = {r["chapter"]: r for r in rows}
    for no in range(1, 9):
        r = by_ch[no]
        passed = set(r["passed"])
        cells = ["OK" if k in passed else "FAIL" for k in RULES]
        lines.append("| %d | %s | %d | %.1f%% |" % (
            no, " | ".join(cells), r["chars"], r["compliance"] * 100))
    lines.extend(["", "## 2. 逐规则通过章数", "", "| 规则 | 通过章数 |",
                  "|---|---:|"])
    for k in RULES:
        lines.append("| %s | %d/8 |" % (k, out["rule_pass_count"][k]))

    lines.extend(["", "## 3. 完整量化数据", "",
                  "| 章 | 字数 | 句长p50 | 小句p50 | 段长p50 | 对白/段 | 段落 | 裸对白段 | 单句短段 | 禁词 | ASCII | 钩子型 | 引擎门禁 | 发现 | 拦截 |",
                  "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|---:|---:|"])
    for d in detail:
        lines.append("| %d | %d | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            d["chapter"], d["chars"], d["sentence_p50"], d["clause_p50"],
            d["paragraph_p50"], d["dialogue_per_paragraph"], d["paragraphs"],
            d["naked_dialogue_paras"], d["single_sentence_paras"],
            len(d["banned_hits"]) if d["banned_hits"] else 0,
            len(d["ascii_tokens"]) if d["ascii_tokens"] else 0,
            d["hook_kind"], d["gate_verdict"],
            d["gate_findings"] if d["gate_findings"] is not None else "—",
            d["gate_blocked"] if d["gate_blocked"] is not None else "—"))

    lines.extend(["", "## 4. 失败规则明细", ""])
    any_fail = False
    for d in detail:
        if d["failed_rules"]:
            any_fail = True
            lines.append("- C%d：%s" % (d["chapter"], "、".join(d["failed_rules"])))
    if not any_fail:
        lines.append("- 无")

    lines.extend(["", "## 5. 边界", "",
                  "- 子代理与主会话共用同一模型权重，本测只隔离上下文，不隔离模型倾向。",
                  "- 输入信息集限定为协议白名单，不外推到持有全生命周期记忆的生成场景。",
                  "- 一次成型判定不含任何补丁、重生成或人工修补。"])
    with io.open(os.path.join(COMPARE, "blind_test_report.md"), "w",
                 encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print("[blind] 一次成型 %d/8 引擎门禁 %d/8 平均合规 %.1f%%" % (
        len(one_shot), len(gate_pass), out["avg_compliance"] * 100))
    for d in detail:
        print("C%d %d字 %s %s" % (
            d["chapter"], d["chars"],
            "OK" if not d["failed_rules"] else "FAIL:" + "/".join(d["failed_rules"]),
            d["gate_verdict"]))
    print("[blind] %s" % os.path.join(COMPARE, "blind_test_report.md"))


if __name__ == "__main__":
    main()
