# -*- coding: utf-8 -*-
"""override_ledger.py — Override 合同（MoE-K8AI A/2.0）

对齐建议书 4.2"Override 合同"：核心设定被合法推翻时，必须写 overrides.csv，
旧规则不再作为有效约束注入，只作历史背景保留。

设计决策（对抗式审查）：
- **不改 ledger.py 的 8 表结构**——8 表承载 39 类失效修复与 227 条回归，
  直接改动风险远大于收益。本模块独立存 overrides.csv，与主台账并列。
- 写入采用追加式（append-only）：override 记录不可删除，只可追加更正记录。
  对齐建议书 10"override 记录不可删除，只可追加更正"。
- 过滤是**注入侧**的：context_pack 装配前调用 active_overrides()，
  把被推翻的规则 ID 从有效约束中剔除，但保留一行历史背景。

字段：编号, 被推翻规则ID, 原值, 新值, 生效章, 审批人, 证据, 状态, 可见性

用法：
  python override_ledger.py add --ledger-dir <台账> --rule CFG-001 \
      --new "新规则" --chapter 120 --approver 主编 --evidence "卷纲第4章"
  python override_ledger.py check --ledger-dir <台账> --chapter 130
  python override_ledger.py apply --ledger-dir <台账> --chapter 130 --rules <rules.json>
"""
import argparse
import csv
import json
import os
import sys
import time
from contextlib import contextmanager

FIELDS = ["编号", "被推翻规则ID", "原值", "新值", "生效章",
          "审批人", "证据", "状态", "可见性"]
FILENAME = "overrides.csv"


def path_of(ledger_dir):
    return os.path.join(ledger_dir or "", FILENAME)


@contextmanager
def _lock(ledger_dir):
    """复用 ledger.file_lock 的跨进程锁口径，不重复实现。"""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from ledger import file_lock
    with file_lock(ledger_dir, "override.lock"):
        yield


def _read(ledger_dir):
    fp = path_of(ledger_dir)
    if not os.path.exists(fp):
        return []
    with open(fp, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _next_id(rows):
    nums = []
    for r in rows:
        m = __import__("re").search(r"(\d+)", r.get("编号") or "")
        if m:
            nums.append(int(m.group(1)))
    return "OV-%03d" % (max(nums) + 1 if nums else 1)


def add(ledger_dir, rule_id, new_value, chapter, approver, evidence="",
        old_value=""):
    """追加一条 override 记录。不可覆盖既有记录。"""
    if not os.path.isdir(ledger_dir):
        raise FileNotFoundError("台账目录不存在：%s" % ledger_dir)
    if not rule_id or not approver:
        raise ValueError("被推翻规则ID 与 审批人 必填")
    with _lock(ledger_dir):
        rows = _read(ledger_dir)
        row = {
            "编号": _next_id(rows),
            "被推翻规则ID": rule_id,
            "原值": old_value,
            "新值": new_value,
            "生效章": int(chapter),
            "审批人": approver,
            "证据": evidence,
            "状态": "生效",
            "可见性": "meta",   # 工程信息，永不注入生成上下文
        }
        fp = path_of(ledger_dir)
        exists = os.path.exists(fp)
        with open(fp, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if not exists:
                w.writeheader()
            w.writerow(row)
    return row


def active_overrides(ledger_dir, chapter=0):
    """返回当前章已生效的 override 映射：{被推翻规则ID: 新值}。

    状态=生效 且 生效章 ≤ chapter（chapter=0 表示不限）。
    """
    out = {}
    for r in _read(ledger_dir):
        if (r.get("状态") or "").strip() != "生效":
            continue
        at = int(str(r.get("生效章") or "0").strip() or 0)
        if chapter and at > chapter:
            continue
        out[r.get("被推翻规则ID")] = r.get("新值")
    return out


def history(ledger_dir, rule_id):
    """返回某规则的全部 override 历史（含未生效/已更正），用于审计。"""
    return [r for r in _read(ledger_dir)
            if r.get("被推翻规则ID") == rule_id]


def apply_to_rules(ledger_dir, chapter, rules):
    """把 override 应用到规则集合：失效的旧规则剔除，附一行历史背景。

    rules 可为 list[str] 或 list[dict]（含 id/value）。返回 (有效规则, 历史背景行)。
    """
    overrides = active_overrides(ledger_dir, chapter)
    valid, dropped = [], []
    for r in rules:
        rid = r if isinstance(r, str) else (r.get("id") or "")
        if rid in overrides:
            dropped.append(rid)
            continue
        valid.append(r)
    history_lines = ["规则 %s 已被 override 推翻（新值：%s）" % (
        rid, overrides[rid]) for rid in dropped]
    return valid, history_lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["add", "check", "apply", "history"])
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--rule")
    ap.add_argument("--new")
    ap.add_argument("--old", default="")
    ap.add_argument("--chapter", type=int, default=0)
    ap.add_argument("--approver")
    ap.add_argument("--evidence", default="")
    ap.add_argument("--rules", help="apply：规则 JSON 文件")
    args = ap.parse_args()

    if args.action == "add":
        row = add(args.ledger_dir, args.rule, args.new, args.chapter,
                  args.approver, args.evidence, args.old)
        print("已追加 Override：%s（%s → %s，第 %d 章生效）" % (
            row["编号"], row["被推翻规则ID"], row["新值"], row["生效章"]))

    elif args.action == "check":
        acts = active_overrides(args.ledger_dir, args.chapter)
        print("第 %d 章生效的 override：%d 条" % (args.chapter, len(acts)))
        for rid, val in acts.items():
            print("  %s → %s" % (rid, val))
        if not acts:
            print("  （无）")

    elif args.action == "apply":
        if not args.rules:
            ap.error("apply 需要 --rules")
        rules = json.load(open(args.rules, encoding="utf-8"))
        valid, history_lines = apply_to_rules(args.ledger_dir, args.chapter, rules)
        print("有效规则 %d 条，失效 %d 条" % (len(valid), len(history_lines)))
        for line in history_lines:
            print("  历史背景：" + line)

    elif args.action == "history":
        if not args.rule:
            ap.error("history 需要 --rule")
        rows = history(args.ledger_dir, args.rule)
        print("规则 %s 的 override 历史：%d 条" % (args.rule, len(rows)))
        for r in rows:
            print("  %s: %s → %s（第 %s 章，%s，%s）" % (
                r["编号"], r["原值"], r["新值"], r["生效章"],
                r["状态"], r["审批人"]))


if __name__ == "__main__":
    main()
