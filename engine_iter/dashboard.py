# -*- coding: utf-8 -*-
"""dashboard.py — 文本化质量看板（零第三方依赖）

从八表台账 + P0/P1 运行产物生成 Markdown 看板。
剧透边界：过滤 hidden/meta 行，并删除 GENERATION_DROP 字段；作者可读区不泄露谜底。
看板只读台账，不写事实；所有数据来自既有文件，不手工维护副本。
"""
import argparse
import json
import os
import sys

import ab_log
import branch_scope
import cost_ledger
import memory_sync
import model_baseline
import review_queue
from ledger import Ledger, LEDGER_FIELDS, GENERATION_DROP


def _visible(row, table):
    vis = str(row.get("可见性", "known") or "known")
    if vis in ("hidden", "meta"):
        return None
    out = dict(row)
    for field in GENERATION_DROP.get(table, []):
        out.pop(field, None)
    return out


def _rows(led, name):
    out = []
    for r in led.load(name):
        v = _visible(r, name)
        if v is not None:
            out.append(v)
    return out


def _md_table(headers, rows, limit=8):
    if not rows:
        return "（无可见数据）\n"
    lines = ["| " + " | ".join(headers) + " |",
             "| " + " | ".join(["---"] * len(headers)) + " |"]
    for r in rows[:limit]:
        cells = []
        for h in headers:
            val = r.get(h, "")
            if isinstance(val, (dict, list)):
                val = json.dumps(val, ensure_ascii=False, sort_keys=True)
            cells.append(str(val).replace("|", "\\|").replace("\n", " "))
        lines.append("| " + " | ".join(cells) + " |")
    if len(rows) > limit:
        lines.append("| … | " * (len(headers) - 1) + "… |")
    return "\n".join(lines) + "\n"


def _project_root(ledger_dir):
    p = os.path.abspath(ledger_dir or ".")
    if os.path.basename(p) in ("04_台账", "ledger"):
        return os.path.dirname(p)
    return p


def _chapter_num(value):
    s = str(value or "").strip()
    digits = "".join(ch if ch.isdigit() else " " for ch in s).split()
    return int(digits[0]) if digits else 0


def build(ledger_dir, out_dir="", chapter_no=None, branch_id=None):
    led = Ledger(ledger_dir)
    root = _project_root(ledger_dir)
    bid = branch_id or branch_scope.current(root)
    scoped_out = branch_scope.scope_dir(root, out_dir or ".", bid)
    os.makedirs(scoped_out, exist_ok=True)

    data = {name: _rows(led, name) for name in LEDGER_FIELDS}
    counts = {name: len(rows) for name, rows in data.items()}
    unresolved = [r for r in data["foreshadow"]
                  if str(r.get("状态", "") or "") not in ("已回收", "作废")]
    if chapter_no:
        overdue = [r for r in unresolved
                   if _chapter_num(r.get("计划回收章")) and
                   _chapter_num(r.get("计划回收章")) < int(chapter_no)]
    else:
        overdue = []
    timeline = sorted(data["timeline"],
                      key=lambda r: _chapter_num(r.get("章号")))[-8:]
    state = data["state"][:8]

    review_path = os.path.join(scoped_out, "review_queue.csv")
    memory_path = os.path.join(scoped_out, "memory_sync.csv")
    cost_path = os.path.join(scoped_out, "cost_ledger.csv")
    rev = review_queue.summary(review_path, chapter_no)
    fp = review_queue.false_positive_summary(review_path, chapter_no)
    mem = memory_sync.summarize(memory_path, chapter_no)
    cost = cost_ledger.summary(cost_path, chapter_no)
    base = model_baseline.check(model_baseline_load_config(), scoped_out,
                                strict=False)
    ab = ab_log.summary(scoped_out, chapter_no)
    scopes = branch_scope.load(root)

    parts = []
    parts.append("# 文本化质量看板\n")
    parts.append("> 数据源：八表台账 + 运行产物；已过滤 hidden/meta 行与字段级剧透。\n")
    parts.append("## 一、台账总览\n")
    parts.append(_md_table(["表", "可见行数"],
                           [{"表": k, "可见行数": v} for k, v in counts.items()]))
    parts.append("## 二、伏笔与回收\n")
    parts.append("待回收 %d 条；超期 %d 条。\n" % (len(unresolved), len(overdue)))
    parts.append(_md_table(["编号", "表层提示", "埋设章", "计划回收章", "状态"],
                           unresolved))
    parts.append("## 三、时间线近况\n")
    parts.append(_md_table(["ID", "触发事件", "章号", "叙事年份"], timeline))
    parts.append("## 四、状态快照\n")
    parts.append(_md_table(["对象", "境界", "伤势", "所在地", "最后更新章"], state))
    parts.append("## 五、审校与误报\n")
    parts.append("工单：%s；误报样本：%s。\n" % (
        json.dumps(rev, ensure_ascii=False), json.dumps(fp, ensure_ascii=False)))
    parts.append("## 六、派生缓存与成本\n")
    parts.append("缓存：%s；成本：%s。\n" % (
        json.dumps(mem, ensure_ascii=False), json.dumps(cost, ensure_ascii=False)))
    parts.append("## 七、分支与基线\n")
    parts.append("当前分支：%s；基线：%s；A/B：%s。\n" % (
        bid, json.dumps(base, ensure_ascii=False), json.dumps(ab, ensure_ascii=False)))
    parts.append("分支清单：%s。\n" % json.dumps(
        list(scopes.get("branches", {}).keys()), ensure_ascii=False))
    # C098 ⑤：显式标注 API 热备是否在用，避免 workbuddy 模式下把 backups
    # 死配置误当成有容灾能力。
    _cfg = model_baseline_load_config()
    _mode = str((_cfg.get("meta") or {}).get("mode", "workbuddy"))
    _mr = _cfg.get("model_router") or {}
    _tiers = _cfg.get("model_tiers") or {}
    _ready = [k for k, v in _tiers.items()
              if isinstance(v, dict) and v.get("base_url") and v.get("api_key")]
    parts.append("## 八、API 热备状态\n")
    if _mode != "api":
        parts.append("> API 热备**未启用**：当前运行模式 `%s`（非 api），"
                     "`model_router.backups` 仅为档位顺序声明、不自动探测端点、"
                     "不调用任何外部模型；语义检查以任务包交 WorkBuddy 会话执行。"
                     "已配置 API 通道的档位：%s。不要据此认为存在 API 容灾能力。\n" % (
                         _mode, json.dumps(_ready, ensure_ascii=False) or "无"))
    else:
        parts.append("> 运行模式 `api`；已配置 API 通道档位：%s；"
                     "热备顺序：%s。\n" % (
                         json.dumps(_ready, ensure_ascii=False),
                         json.dumps(_mr.get("backups") or {}, ensure_ascii=False)))

    name = "dashboard_C%03d.md" % int(chapter_no) if chapter_no else "dashboard.md"
    fp_out = os.path.join(scoped_out, name)
    with open(fp_out, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    return {"file": fp_out, "branch": bid, "counts": counts,
            "unresolved": len(unresolved), "overdue": len(overdue)}


def model_baseline_load_config():
    """看板只做基线状态展示；配置缺失时显式返回空，不阻断。"""
    fp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    if not os.path.exists(fp):
        return {}
    with open(fp, encoding="utf-8-sig") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--chapter-no", type=int, default=None)
    ap.add_argument("--branch", default="")
    args = ap.parse_args()
    print(json.dumps(build(args.ledger_dir, args.out, args.chapter_no,
                           args.branch or None), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
