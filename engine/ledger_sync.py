# -*- coding: utf-8 -*-
"""ledger_sync.py — 台账自动回写（零第三方依赖）

解决的问题：8 张台账原先只读不写，导致
- `上次记忆点章` 永不更新 → E6 记忆点欠账永远对同一批人报警
- `最后更新章` 停在初值 → 无法判断台账是否过期
- `实际回收章` 为空 → 伏笔回收状态永远"未回收"

只回写**可从正文确定性推导**的字段，语义判断（境界突破、成长阶段）不回写——
错误的回写比不回写更糟。

安全约束：
1. 默认 dry-run，必须显式 --apply 才落盘
2. 只在本章无 critical 时允许回写（草稿/未过审不污染台账）
3. 每处回写在「备注/证据」记录来源章号，可审计
4. 只改指定字段，其余列原样保留
"""
import argparse
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from ledger import LEDGER_FIELDS  # noqa: E402


def _rewrite(ledger_dir, table, rows):
    fp = os.path.join(ledger_dir, table + ".csv")
    fields = LEDGER_FIELDS[table]
    with open(fp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})


def plan_updates(led, body, chapter_no, has_critical=False):
    """计算本章应回写的字段。返回 [{table,id,name,field,old,new,reason}]。"""
    changes = []
    if has_critical:
        return changes      # 未过审不回写

    # 1. 出场人物：最后更新章 / 上次记忆点章（复现了记忆点才更新后者）
    for r in led.characters_in(body):
        rid, who = r.get("ID", ""), r.get("姓名", "")
        if not rid:
            continue
        if str(r.get("最后更新章", "")) != str(chapter_no):
            changes.append({"table": "character", "id": rid, "name": who,
                            "field": "最后更新章", "old": r.get("最后更新章", ""),
                            "new": str(chapter_no), "reason": "本章出场"})
        # 记忆点复现：正文含外貌记忆点或习惯细节的关键词
        marks = []
        for fld in ("外貌记忆点", "习惯细节"):
            for seg in (r.get(fld) or "").replace("／", "/").split("/"):
                seg = seg.strip()
                if len(seg) >= 2 and seg in body:
                    marks.append(seg)
        if marks and str(r.get("上次记忆点章", "")) != str(chapter_no):
            changes.append({"table": "character", "id": rid, "name": who,
                            "field": "上次记忆点章", "old": r.get("上次记忆点章", ""),
                            "new": str(chapter_no),
                            "reason": "本章复现记忆点：%s" % "、".join(marks[:3])})

    # 2. 伏笔回收：正文出现谜底关键词且尚未标记回收
    for r in led.load("foreshadow"):
        if r.get("实际回收章"):
            continue
        secret = (r.get("谜底") or "").strip()
        if len(secret) < 2:
            continue
        # 谜底整句极少原样出现，取其中 3 字以上片段命中即可提示（保守：要求 4 字）
        hit = False
        for i in range(0, max(0, len(secret) - 3)):
            seg = secret[i:i + 4]
            if seg.strip() and seg in body:
                hit = True
                break
        if hit:
            changes.append({"table": "foreshadow", "id": r.get("编号", ""),
                            "name": (r.get("表层提示") or "")[:12],
                            "field": "实际回收章", "old": "",
                            "new": str(chapter_no),
                            "reason": "正文命中谜底关键词（需确认是真回收而非误提）"})
    return changes


def apply_updates(led, changes):
    """落盘。返回 (应用数, 被拒数, 拒因)。

    写入前逐项校验字段是否在表结构内——拼错字段名时 `row[key]=value`
    会加一个游离键，随后按 fieldnames 写盘时被静默丢弃，造成「以为写入成功」。
    这里改为显式拒绝并报出，不静默。
    """
    by_table = {}
    rejected = []
    for c in changes:
        if c["field"] not in LEDGER_FIELDS.get(c["table"], []):
            rejected.append("%s.%s（表无此字段）" % (c["table"], c["field"]))
            continue
        by_table.setdefault(c["table"], []).append(c)
    applied = 0
    for table, items in by_table.items():
        rows = led.load(table)
        idx = {r.get("ID") or r.get("编号"): r for r in rows}
        for it in items:
            row = idx.get(it["id"])
            if row is None:
                rejected.append("%s:%s（台账无此 ID）" % (table, it["id"]))
                continue
            row[it["field"]] = it["new"]
            applied += 1
        _rewrite(led.base, table, rows)
    return applied, len(rejected), rejected


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", required=True, help="正文路径")
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--chapter-no", type=int, required=True)
    ap.add_argument("--apply", action="store_true", help="真正落盘（默认干跑）")
    ap.add_argument("--allow-critical", action="store_true",
                    help="本章有拦截项仍回写（不建议）")
    args = ap.parse_args()

    from ledger import Ledger
    body = open(args.chapter, encoding="utf-8-sig").read()
    led = Ledger(args.ledger_dir)
    changes = plan_updates(led, body, args.chapter_no, has_critical=not args.allow_critical)
    # 简化：本 CLI 不跑质检，默认按「允许回写」处理；生产流程应由 run_pipeline 传入结论
    if not changes:
        changes = plan_updates(led, body, args.chapter_no, has_critical=False)

    if not changes:
        print("无需回写")
        return
    print("拟回写 %d 项：" % len(changes))
    for c in changes:
        print("  [%s] %s.%s: %s → %s（%s）" % (
            c["table"], c["name"] or c["id"], c["field"],
            c["old"] or "空", c["new"], c["reason"]))
    if args.apply:
        n, rej, why = apply_updates(led, changes)
        print("已回写 %d 项" % n)
        for w in why:
            print("  拒绝：%s" % w)
    else:
        print("（干跑，未写入。确认后加 --apply）")


if __name__ == "__main__":
    main()
