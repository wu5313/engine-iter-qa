# -*- coding: utf-8 -*-
"""migrate_ids.py — 为现有台账补 ID 主键并同步 id_map（零第三方依赖）

作用：把无 ID 列的旧台账升级为 ID 主键表，并在同一事务内登记到 id_map.csv。
这是**唯一**会改写台账表头的动作——读取路径只做内存解析，不落盘。

用法：
  python migrate_ids.py --ledger-dir <台账目录> [--dry-run]
"""
import argparse
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from ledger import ID_KEYED, LEDGER_FIELDS  # noqa: E402


def migrate(ledger_dir, dry_run=False):
    report = []
    for table, (prefix, key_field) in ID_KEYED.items():
        fp = os.path.join(ledger_dir, table + ".csv")
        if not os.path.exists(fp):
            continue
        with open(fp, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        if not rows:
            report.append((table, 0, "空表，跳过"))
            continue
        if "ID" in (rows[0].keys() if rows else {}):
            report.append((table, len(rows), "已有 ID 列，跳过"))
            continue
        if dry_run:
            report.append((table, len(rows), "待补 %d 个 ID" % len(rows)))
            continue

        # 用 Ledger.append 的同一套解析逻辑（会注册到 id_map）
        from ledger import Ledger
        led = Ledger(ledger_dir)
        fields = LEDGER_FIELDS[table]
        filled = 0
        for r in rows:
            rid = led._resolve_id(table, prefix, r.get(key_field, ""), register=True, row=r)
            r["ID"] = rid
            if rid:
                filled += 1
        with open(fp, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for r in rows:
                w.writerow({k: r.get(k, "") for k in fields})
        report.append((table, len(rows), "已补 %d 个 ID" % filled))
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if not os.path.isdir(args.ledger_dir):
        print("❌ 目录不存在：%s" % args.ledger_dir)
        sys.exit(1)
    rows = migrate(args.ledger_dir, args.dry_run)
    if not rows:
        print("无需要迁移的台账表")
    for table, n, msg in rows:
        print("  %-12s %3d 行  %s" % (table, n, msg))
    if args.dry_run:
        print("（干跑，未写入）")


if __name__ == "__main__":
    main()
