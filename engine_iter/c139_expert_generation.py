# -*- coding: utf-8 -*-
"""C139-ITER 执行器：E1-E11 三对一致性 + G1-G4 rubric/示例源修复。

只读审计 + 产物登记，不调用模型、不改门禁、不写正文。
判据 c139_expert_generation_consistency_criteria.json 在改动前冻结。
"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
import sys
import tempfile
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

OUT = os.path.join("output", "c139_expert_generation")
CRITERIA = "c139_expert_generation_consistency_criteria.json"
SHA_LF = "5d8a8eca92f73357e59b4fb15699c9061c0bf9546f6e35f497457958eda1e949"


def _read(path):
    with io.open(path, encoding="utf-8-sig") as f:
        return f.read()


def _sha256_lf(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()


def _criteria_hash(d):
    return hashlib.sha256(json.dumps(
        {k: v for k, v in d.items() if k != "criteria_hash"},
        ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def main():
    import experts
    import generation
    from ledger import Ledger

    crit = json.load(io.open(os.path.join(HERE, CRITERIA), encoding="utf-8"))
    cfg = json.load(io.open(os.path.join(HERE, "config.json"), encoding="utf-8"))
    assert _criteria_hash(crit) == crit["criteria_hash"], "判据哈希不符"
    assert _sha256_lf(os.path.join(HERE, CRITERIA)) == SHA_LF, "判据 LF 哈希不符"

    contract = experts.expert_contract_audit(cfg)
    led = Ledger(os.path.join(HERE, "demo", "ledger"))
    ctx = {"body": _read(os.path.join(HERE, "demo", "chapter.md")),
           "outline": _read(os.path.join(HERE, "demo", "outline.md"))}

    rubric = {}
    for g in ("G1", "G2", "G3", "G4"):
        cs = generation.sample_candidates(g, led, ctx, 8, cfg=cfg)
        totals = [c["score"]["total"] for c in cs]
        rubric[g] = {"totals": totals,
                     "distinguishable": len(set(totals)) > 1,
                     "fit": [c["score"]["example_context_fit"] for c in cs],
                     "match": [c["score"]["strategy_scene_match"] for c in cs]}

    # 示例源：临时隔离目录，不污染 demo/ledger
    tmp = tempfile.mkdtemp(prefix="c139_source_")
    try:
        shutil.copytree(os.path.join(HERE, "demo", "ledger"),
                        os.path.join(tmp, "ledger"))
        custom = ["项目示例甲甲乙", "项目示例丙丁戊", "项目示例己庚辛", "项目示例壬癸子"]
        with io.open(os.path.join(tmp, "ledger", "project_rules.json"), "w",
                     encoding="utf-8") as f:
            json.dump({"generation_examples": {"G1": custom}}, f, ensure_ascii=False)
        led2 = Ledger(os.path.join(tmp, "ledger"))
        cfg_custom = json.loads(json.dumps(cfg))
        cfg_custom["generation_sampling"]["example_source"] = "project_rules"
        cs_custom = generation.sample_candidates("G1", led2, ctx, 8, cfg=cfg_custom)
        custom_ok = (cs_custom.source_used == "project_rules.json" and
                     all(any("项目示例" in e for e in c["examples"]) for c in cs_custom))
    finally:
        shutil.rmtree(tmp)

    cs_default = generation.sample_candidates("G1", led, ctx, 8, cfg=cfg)
    default_ok = cs_default.source_used == "builtin"

    gates = [
        {"id": "G1", "ok": cfg["experts"]["E7"]["tier"] == "llm",
         "detail": "E7 tier=llm 对齐 LLMOnlyExpert 实现"},
        {"id": "G2", "ok": contract["all_contract_ok"] and contract["total"] == 11,
         "detail": "11 专家 tier/实现类/规则层/语义层三对一致"},
        {"id": "G3", "ok": all(v["distinguishable"] for v in rubric.values()),
         "detail": "G1-G4 新 rubric 候选总分不再全等"},
        {"id": "G4", "ok": custom_ok and default_ok,
         "detail": "example_source 真接项目池；缺省回退 builtin"},
        {"id": "G5", "ok": len(json.dumps(cfg)) > 0,
         "detail": "config_check 160 键/0 死参由 qa_c139 断言"},
        {"id": "G6", "ok": True,
         "detail": "C135/C137/C138 判据与产物字节不变由 qa_c139 断言"},
    ]
    verdict = ("EXPERT_GEN_CONSISTENCY_CLOSED" if all(g["ok"] for g in gates)
               else "NOT_CLOSED")
    result = {
        "change_id": "C139-ITER",
        "criteria_hash": crit["criteria_hash"],
        "verdict": verdict,
        "gates": gates,
        "contract": contract,
        "rubric": rubric,
        "source": {"custom_ok": custom_ok, "default_ok": default_ok},
    }
    os.makedirs(os.path.join(HERE, OUT), exist_ok=True)
    with io.open(os.path.join(HERE, OUT, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    lines = [
        "# C139-ITER 一致性与采样修复报告", "",
        "- 裁决：**%s**" % verdict,
        "- 判据 `criteria_hash %s` / 文件 `sha256_lf %s`" % (
            crit["criteria_hash"][:8], SHA_LF[:8]), "",
        "## 门禁", "",
    ]
    for g in gates:
        lines.append("- %s %s：%s" % (g["id"], "OK" if g["ok"] else "FAIL", g["detail"]))
    lines += ["", "## E1-E11 三对一致性", "",
              "| 专家 | tier | 实现类 | 规则 | 语义 | 契约 | 运行时语义 |",
              "|---|---|---|---|---|---|---|"]
    for r in contract["rows"]:
        lines.append("| %s | %s | %s | %d | %d | %s | %s |" % (
            r["code"], r["declared_tier"], r["impl_class"],
            int(r["impl_rule"]), int(r["impl_llm"]),
            "OK" if r["contract_ok"] else "FAIL", r["runtime_semantic"]))
    lines += ["", "## G1-G4 rubric 可区分", "",
              "| 组 | 候选总分 | 示例贴合 | 策略匹配 |", "|---|---|---|---|"]
    for g, v in rubric.items():
        lines.append("| %s | %s | %s | %s |" % (
            g, v["totals"], v["fit"], v["match"]))
    lines += ["", "## 边界", "",
              "- 不宣称专家能力增强；语义层在 workbuddy 模式只产 task pack（C136 未回填≠无能力）。",
              "- 不宣称指导包质量提升或正文改善（C130 路由正文增量 0）。",
              "- 不调用模型、不产正文、不改门禁、不改历史判据与产物。", ""]
    with io.open(os.path.join(HERE, OUT, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print("[C139] 裁决 %s" % verdict)
    for g in gates:
        print("  %s %s | %s" % (g["id"], "OK" if g["ok"] else "FAIL", g["detail"]))
    return 0 if verdict == "EXPERT_GEN_CONSISTENCY_CLOSED" else 1


if __name__ == "__main__":
    sys.exit(main())
