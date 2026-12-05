# -*- coding: utf-8 -*-
r"""audit_baseline_experts.py — baseline 专家静态激活审计（C098 ③，零只读）

用户选「只审计不动配置」：本脚本只读产出审计报告，不改 config/不砍专家。

口径（诚实标注）：
  * 这是**静态激活审计**——统计每个专家在 baseline/routing_rules 里的激活条件与
    命中词数量，据此给出「是否可能零贡献」的信号；
  * 不是逐章 finding 贡献统计——历史逐章 findings 未在产物中保留，无法实测每个
    专家实际产生了多少 finding；不得把静态信号冒充实测贡献度。
  * 是否砍 baseline 专家由用户依据报告决定，脚本绝不自动改配置。
"""
from __future__ import unicode_literals

import io
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")
REPORT = os.path.join(HERE, "output", "c098_expert_audit", "expert_activation_audit.json")


def load_config():
    with io.open(CONFIG, encoding="utf-8-sig") as f:
        return json.load(f)


def audit(cfg=None):
    """返回审计报告 dict；纯只读，不改任何文件。"""
    cfg = cfg or load_config()
    baseline = list(cfg.get("baseline_experts") or [])
    rules = list(cfg.get("routing_rules") or [])
    # 每个专家：是否 baseline、被哪些规则 activate、命中词总数、是否生成专家
    stat = {}
    for code in baseline:
        stat[code] = {"code": code, "is_baseline": True,
                      "routed_by_rules": 0, "when_contains_total": 0,
                      "is_gen_expert": False, "signal": ""}
    for rule in rules:
        words = rule.get("when_contains") or []
        for code in (rule.get("activate") or []):
            if code not in stat:
                stat[code] = {"code": code, "is_baseline": False,
                              "routed_by_rules": 0, "when_contains_total": 0,
                              "is_gen_expert": False, "signal": ""}
            stat[code]["routed_by_rules"] += 1
            stat[code]["when_contains_total"] += len(words)
        gen = rule.get("gen_expert")
        if gen:
            if gen not in stat:
                stat[gen] = {"code": gen, "is_baseline": False,
                             "routed_by_rules": 0, "when_contains_total": 0,
                             "is_gen_expert": False, "signal": ""}
            stat[gen]["is_gen_expert"] = True
    # 信号：baseline 专家若从不出现在任何规则的 activate，则恒常执行但无路由增益信号
    for code, s in stat.items():
        if s["is_baseline"] and s["routed_by_rules"] == 0:
            s["signal"] = "baseline恒执行但无路由命中词；是否冗余须人工看逐章finding"
        elif s["is_baseline"]:
            s["signal"] = "baseline且有路由增益；保留"
        elif s["is_gen_expert"]:
            s["signal"] = "按需生成专家"
        else:
            s["signal"] = "纯路由专家（按需激活）"
    all_codes = sorted(stat)
    return {
        "schema_version": "1.0",
        "change": "C098-ITER",
        "mode": "static_activation_audit_read_only",
        "disclaimer": "静态激活审计，非逐章 finding 贡献实测；历史 findings 未保留，不臆断零贡献",
        "baseline_experts": baseline,
        "routing_rule_count": len(rules),
        "distinct_experts": len(all_codes),
        "experts": [stat[c] for c in all_codes],
        "baseline_count": len(baseline),
        "active_demo_chapter": 7,
        "sparsity_demo": {"active": 7, "distinct": len(all_codes),
                          "ratio": round(7.0 / len(all_codes), 3) if all_codes else None},
        "recommendation": "baseline 是否缩减须用户依据逐章 finding 数据决定；本脚本不改配置",
    }


def write_report(report=None):
    report = report or audit()
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    with io.open(REPORT, "w", encoding="utf-8") as f:
        f.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return REPORT


def main():
    rep = audit()
    print(json.dumps({"report": write_report(rep),
                      "baseline_count": rep["baseline_count"],
                      "distinct": rep["distinct_experts"],
                      "sparsity_demo": rep["sparsity_demo"]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
