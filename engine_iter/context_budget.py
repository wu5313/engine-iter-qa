# -*- coding: utf-8 -*-
"""context_budget.py — 上下文预算报告与降级阶梯（零第三方依赖）

第一性：上下文不是"越多越好"，而是有限资源。预算必须在写前可见，
超限必须显式降级；静默截断会让调用方误以为所有记忆/规则都已注入。

本模块不提供精确 token 计数（当前零依赖、无 tokenizer），只做字符口径估算；
估算系数与 reserve_ratio 由调用方配置，换模型必须重测，不得把估算说成精确值。
"""
import argparse
import json
import os
import sys

DEFAULT_LIMIT = 80000
DEFAULT_RESERVE = 0.15
DEFAULT_DEGRADE_ORDER = ["retrieval", "soft_guard", "route_expert", "segment"]
PROTECTED = {"章卡", "正文", "基线专家", "节点保护", "字数门禁", "hard_rule"}
ACTIONS = {
    "retrieval": "drop_retrieval",
    "soft_guard": "defer_to_review",
    "route_expert": "baseline_only",
    "segment": "split_section",
}
NAME_ALIASES = {
    "检索召回": "retrieval",
    "相关前文定位": "retrieval",
    "软校验": "soft_guard",
    "路由专家": "route_expert",
    "分段": "segment",
}


def _normalize(sections):
    out = []
    for item in sections or []:
        if isinstance(item, dict):
            name = str(item.get("name", ""))
            chars = int(item.get("chars", 0) or 0)
            protected = bool(item.get("protected", name in PROTECTED))
            note = item.get("note", "")
        else:
            name = str(item[0])
            chars = int(item[1] or 0)
            protected = bool(item[2]) if len(item) > 2 else (name in PROTECTED)
            note = item[3] if len(item) > 3 else ""
        out.append({"name": name, "chars": max(0, chars),
                    "protected": protected, "note": note})
    return out


def report(sections, limit_chars=DEFAULT_LIMIT, reserve_ratio=DEFAULT_RESERVE,
           degrade_order=None):
    """生成预算报告。超限不修改正文，只给出可审计的降级动作。"""
    items = _normalize(sections)
    limit = max(1, int(limit_chars or DEFAULT_LIMIT))
    ratio = float(reserve_ratio)
    if ratio < 0:
        ratio = 0.0
    if ratio >= 1:
        ratio = 0.99
    available = max(1, int(limit * (1 - ratio)))
    order = list(degrade_order or DEFAULT_DEGRADE_ORDER)
    total = sum(i["chars"] for i in items)
    cumulative = 0
    actions = []
    fail_closed = []
    rows = []
    for item in items:
        cumulative += item["chars"]
        over = cumulative > available
        action = ""
        if over:
            key = NAME_ALIASES.get(item["name"], item["name"])
            if key not in ACTIONS:
                key = next((o for o in order if o in key), "")
            if item["protected"]:
                fail_closed.append(item["name"])
                action = "block_hard_section"
            else:
                action = ACTIONS.get(key, "drop")
        row = dict(item)
        row["cumulative_chars"] = cumulative
        row["over_budget"] = over
        row["action"] = action
        rows.append(row)
        if action and action not in [a["action"] for a in actions]:
            actions.append({"action": action, "section": item["name"],
                            "reason": "累计字符 %d > 可用预算 %d" % (cumulative, available)})
    return {
        "limit_chars": limit,
        "reserve_ratio": ratio,
        "available_chars": available,
        "total_chars": total,
        "usage": round(float(total) / available, 3),
        "over": total > available,
        "fail_closed": bool(fail_closed),
        "fail_closed_sections": fail_closed,
        "actions": actions,
        "sections": rows,
    }


def from_config(cfg, sections):
    """用 config 的 context.inject_budget_chars 与 moe_scheduler 降级顺序。"""
    context_cfg = (cfg or {}).get("context") or {}
    moe_cfg = (cfg or {}).get("moe_scheduler") or {}
    return report(sections,
                  limit_chars=context_cfg.get("inject_budget_chars", DEFAULT_LIMIT),
                  reserve_ratio=moe_cfg.get("context_reserve_ratio", DEFAULT_RESERVE),
                  degrade_order=moe_cfg.get("downgrade_order") or DEFAULT_DEGRADE_ORDER)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sections", required=True,
                    help="JSON 数组：[[\"章卡\",1200],[\"正文\",2800]]")
    ap.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    ap.add_argument("--reserve", type=float, default=DEFAULT_RESERVE)
    ap.add_argument("--config", help="可选：从 engine/config.json 读取预算")
    args = ap.parse_args()
    sections = json.loads(args.sections)
    if args.config:
        with open(args.config, encoding="utf-8-sig") as f:
            out = from_config(json.load(f), sections)
    else:
        out = report(sections, args.limit, args.reserve)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
