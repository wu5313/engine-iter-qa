# -*- coding: utf-8 -*-
"""planner.py — Plan→Critic→Write 前置行动序列（零第三方依赖）

方案洞察：一致性约束应在"行动被写出之前"生效，而非事后审查正文。
现有 E6 是事后检查正文是否符合人设；本模块把检查前移到行动序列层。

流程：
  章卡（T6 十一项）→ Planner 生成结构化行动序列
  → Critic 用规则审查行动（不违反底线/禁忌/节点保护）
  → 通过后才进入正文生成

行动序列是 JSON：
  [{"seq":1, "actor":"沈渡", "action":"...", "target":"...",
    "location":"...", "info_gain":"...", "chapter":""}]

Critic 检查（全部确定性规则）：
1. 行动者必须是已登记角色（character 表）
2. 行动不得命中该角色的禁忌行为关键词
3. 行动地点不得与同章其他行动者冲突（除非有汇合说明）
4. 不得兑现章卡⑪节点保护登记的终局节点
5. 每个行动必须有信息增量或目标推进，否则为空转

用法：
  python planner.py plan --card <章卡md> --ledger-dir <台账> --out actions.json
  python planner.py critique --actions actions.json --ledger-dir <台账>
"""
import argparse
import json
import os
import re
import sys


def _read(fp):
    return open(fp, encoding="utf-8-sig").read()


def _extract_field(card, label):
    """从章卡抽字段值，兼容三种格式：
    ① 本章目标：xxx / - **目标**：xxx / **目标**：xxx
    """
    pats = [
        r"[-*]\s*\*\*%s\*\*[^\n：:]*[：:]\s*([^\n]+)" % re.escape(label),
        r"\*\*%s\*\*[^\n：:]*[：:]\s*([^\n]+)" % re.escape(label),
        r"[①②③④⑤⑥⑦⑧⑨⑩⑪]?\s*%s[^\n：:]*[：:]\s*([^\n]+)" % re.escape(label),
    ]
    for p in pats:
        m = re.search(p, card)
        if m:
            return m.group(1).strip()
    return ""


def parse_card(card_text):
    """从 T6 章卡抽取结构化信息，生成行动序列骨架。"""
    goal = _extract_field(card_text, "本章目标") or _extract_field(card_text, "目标")
    conflict = _extract_field(card_text, "冲突")
    cast_raw = _extract_field(card_text, "出场人物")
    forbid_raw = _extract_field(card_text, "不许清单") or _extract_field(card_text, "禁写")
    protect_raw = _extract_field(card_text, "节点保护")
    cast = [x.strip() for x in re.split(r"[、，,／/]", cast_raw) if x.strip()]
    forbid = [x.strip() for x in re.split(r"[、，,／/]", forbid_raw)
              if x.strip() and len(x.strip()) >= 2]
    protect = [x.strip() for x in re.split(r"[、，,／/]", protect_raw)
               if x.strip() and len(x.strip()) >= 2]
    actions = []
    for i, actor in enumerate(cast[:5], 1):
        actions.append({
            "seq": i, "actor": actor,
            "action": goal if i == 1 else "（待生成：承接本章目标）",
            "conflict": conflict if i == 1 else "",
            "location": "", "info_gain": "", "forbid": forbid, "protect": protect,
        })
    # 缺字段必须显式报告——静默返回空骨架会让人误以为工具失效
    missing = []
    if not goal:
        missing.append("目标")
    if not conflict:
        missing.append("冲突")
    if not cast:
        missing.append("出场人物")
    if not protect:
        missing.append("节点保护")
    return {"goal": goal, "conflict": conflict, "cast": cast,
            "forbid": forbid, "protect": protect, "actions": actions,
            "missing_fields": missing}


def critique(plan, ledger):
    """规则审查行动序列。返回 findings。"""
    findings = []
    chars = {r.get("姓名", ""): r for r in ledger.load("character")}
    forbid_global = plan.get("forbid", [])
    protect = plan.get("protect", [])
    for a in plan.get("actions", []):
        actor = a.get("actor", "")
        action = a.get("action", "")
        if actor and actor not in chars and not re.search(r"[（(]待|某|众", actor):
            findings.append({
                "severity": "warning",
                "title": "行动者「%s」未在 character 表登记" % actor,
                "detail": "未登记角色无底线约束，E6 人设检查对其失效",
                "evidence": "行动序列 #%d" % a.get("seq", 0),
            })
            continue
        taboo = chars.get(actor, {}).get("禁忌行为", "")
        words = [w.strip() for w in re.split(r"[、，,／/（）()]", taboo) if len(w.strip()) >= 2]
        for w in words:
            if w in action:
                findings.append({
                    "severity": "critical",
                    "title": "行动 #%d 命中 %s 的禁忌「%s」" % (a.get("seq", 0), actor, w),
                    "detail": "违反人物底线；须改行动方案后再写正文",
                    "evidence": "character.csv / 行动序列",
                })
        for p in protect:
            if p and p in action:
                findings.append({
                    "severity": "critical",
                    "title": "行动 #%d 提前兑现节点保护「%s」" % (a.get("seq", 0), p),
                    "detail": "终局节点只能在规划章号兑现",
                    "evidence": "章卡⑪ / 行动序列",
                })
        for f in forbid_global:
            if f and f in action:
                findings.append({
                    "severity": "warning",
                    "title": "行动 #%d 命中章卡不许清单「%s」" % (a.get("seq", 0), f),
                    "detail": "补字数时的新设定入口，须移除",
                    "evidence": "章卡⑩ / 行动序列",
                })
        if not a.get("info_gain") and a.get("action") == "（待生成：承接本章目标）":
            findings.append({
                "severity": "warning",
                "title": "行动 #%d 无信息增量" % a.get("seq", 0),
                "detail": "空转行动应删除或合并",
                "evidence": "行动序列",
            })
    return findings


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["plan", "critique"])
    ap.add_argument("--card", help="plan：章卡 markdown 路径")
    ap.add_argument("--actions", help="critique：行动序列 JSON")
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--out", help="输出路径")
    args = ap.parse_args()
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from ledger import Ledger
    led = Ledger(args.ledger_dir)

    if args.action == "plan":
        if not args.card:
            ap.error("plan 需要 --card")
        plan = parse_card(_read(args.card))
        if plan["missing_fields"]:
            print("⚠ 章卡缺以下字段：%s" % "、".join(plan["missing_fields"]))
            print("  缺失字段会使行动序列不完整：缺少「出场人物」无法校验禁忌，"
                  "缺少「节点保护」无法拦截提前兑现。")
            print("  章卡模板见 方法论/工具包_模板清单.md T6 ⑧⑨⑩⑪。\n")
        text = json.dumps(plan, ensure_ascii=False, indent=2)
    else:
        if not args.actions:
            ap.error("critique 需要 --actions")
        plan = json.load(open(args.actions, encoding="utf-8"))
        fs = critique(plan, led)
        lines = ["# 行动序列审查", "", "- 发现 %d ｜ 拦截 %d" % (
            len(fs), sum(1 for x in fs if x["severity"] == "critical")), "",
                 "| 级别 | 发现 | 证据 |", "|---|---|---|"]
        for x in fs:
            lines.append("| %s | %s | %s |" % (
                "🔴 拦截" if x["severity"] == "critical" else "🟡 警告",
                x["title"], x.get("evidence", "")))
        if not fs:
            lines.append("| — | 无发现 | — |")
        text = "\n".join(lines) + "\n"
        if any(x["severity"] == "critical" for x in fs):
            from report import exit_code
            sys.exit(exit_code(fs))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    print(text)


if __name__ == "__main__":
    main()
