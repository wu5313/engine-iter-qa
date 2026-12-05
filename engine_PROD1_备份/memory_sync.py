# -*- coding: utf-8 -*-
"""memory_sync.py — 派生缓存同步状态（零第三方依赖）

解决的问题：台账改了，摘要/索引/向量/状态缓存可能仍是旧的；若把它们当事实，
就会连锁幻觉。本模块只记录派生层 fresh/stale，不写回规范事实。

硬边界：境界、伤势、成长阶段等事实字段是「应该怎样」，与正文冲突必须报警，
不得由同步脚本覆盖；本模块对这类字段名 fail-closed。
"""
import argparse
import csv
import json
import os
import sys
from datetime import datetime

HEADER = ["chapter_no", "kind", "item_id", "source_hash", "derived_target",
          "status", "source_ledger", "note", "updated_at"]
FORBIDDEN_FIELDS = {"境界", "伤势", "成长阶段", "所在地", "实际回收章"}
VALID_STATUS = {"stale", "fresh", "blocked"}


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _ensure(path):
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerow(HEADER)


def validate_targets(targets):
    """拒绝把规范事实字段当派生缓存刷新。"""
    bad = []
    for t in targets or []:
        name = str(t)
        if name in FORBIDDEN_FIELDS or any(x in name for x in FORBIDDEN_FIELDS):
            bad.append(name)
    return bad


def _read(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _write(path, rows):
    _ensure(path)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HEADER)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in HEADER})


def mark(path, chapter_no, kind, item_id, source_hash, derived_target,
         source_ledger="", status="stale", note=""):
    """新增或更新一条派生缓存状态。规范事实字段会抛 ValueError。"""
    bad = validate_targets([derived_target])
    if bad:
        raise ValueError("禁止同步规范事实字段：%s" % "、".join(bad))
    if status not in VALID_STATUS:
        raise ValueError("不支持的同步状态：%s" % status)
    _ensure(path)
    rows = _read(path)
    ch, kd, iid, tgt = (str(chapter_no or 0), str(kind or ""),
                        str(item_id or ""), str(derived_target or ""))
    found = None
    for r in rows:
        if (r.get("chapter_no"), r.get("kind"), r.get("item_id"),
                r.get("derived_target")) == (ch, kd, iid, tgt):
            found = r
            break
    row = found or {"chapter_no": ch, "kind": kd, "item_id": iid,
                    "derived_target": tgt}
    row.update({"source_hash": str(source_hash or ""), "status": status,
                "source_ledger": source_ledger or "", "note": note or "",
                "updated_at": _now()})
    if not found:
        rows.append(row)
    _write(path, rows)
    return row


def mark_synced(path, chapter_no, kind, item_id, derived_target, note=""):
    return mark(path, chapter_no, kind, item_id, "", derived_target,
                status="fresh", note=note)


def stale(path, chapter_no=None):
    rs = _read(path)
    if chapter_no is not None:
        rs = [r for r in rs
              if int(r.get("chapter_no", 0) or 0) == int(chapter_no)]
    return [r for r in rs if r.get("status") == "stale"]


def summarize(path, chapter_no=None):
    rs = _read(path)
    if chapter_no is not None:
        rs = [r for r in rs
              if int(r.get("chapter_no", 0) or 0) == int(chapter_no)]
    out = {"total": len(rs), "stale": 0, "fresh": 0, "blocked": 0}
    for r in rs:
        s = r.get("status", "")
        if s in out:
            out[s] += 1
    return out


# 派生目标 → (刷新动作, 产物文件名)。只登记明确、可证伪的派生缓存。
REFRESH_ACTIONS = {
    "bm25_index": ("rebuild_bm25", "bm25.json"),
    "vector_index": ("rebuild_vector", "vector.json"),
    "temporal_kg": ("rebuild_kg", "temporal_kg.json"),
    "summary_cache": ("manual", ""),
    "context_summary": ("manual", ""),
}


def plan_refresh(path, chapter_no=None):
    """把 stale 条目变成可执行刷新清单；未知目标只能人工处理，不伪造执行。"""
    tasks = []
    for r in stale(path, chapter_no):
        target = r.get("derived_target", "")
        action, out_name = REFRESH_ACTIONS.get(target, ("manual", ""))
        tasks.append({
            "chapter_no": int(r.get("chapter_no", 0) or 0),
            "kind": r.get("kind", ""),
            "item_id": r.get("item_id", ""),
            "derived_target": target,
            "source_hash": r.get("source_hash", ""),
            "action": action,
            "output": out_name,
            "source_ledger": r.get("source_ledger", ""),
        })
    order = {"rebuild_kg": 0, "rebuild_bm25": 1, "rebuild_vector": 2, "manual": 9}
    tasks.sort(key=lambda t: (order.get(t["action"], 8), t["chapter_no"],
                              t["derived_target"], t["item_id"]))
    return tasks


def apply_refresh(path, body_dir="", ledger_dir="", derived_dir="",
                  chapter_no=None, targets=None):
    """执行刷新清单；只写派生产物并标 fresh，绝不写回八表规范事实。"""
    os.makedirs(derived_dir or ".", exist_ok=True)
    results = []
    seen = set()
    for task in plan_refresh(path, chapter_no):
        target = task["derived_target"]
        if targets is not None and target not in targets:
            continue
        key = (target, task["item_id"])
        if key in seen:
            continue
        seen.add(key)
        action = task["action"]
        status, detail = "skipped", ""
        if action == "manual":
            status, detail = "manual", "无确定性刷新器，需人工处理"
        elif not task["output"]:
            status, detail = "blocked", "未登记产物文件名"
        elif action in ("rebuild_bm25", "rebuild_vector") and not body_dir:
            status, detail = "blocked", "缺 body_dir，禁止重建空索引"
        elif action == "rebuild_kg" and not ledger_dir:
            status, detail = "blocked", "缺 ledger_dir，禁止重建空图谱"
        else:
            try:
                if action == "rebuild_bm25":
                    import hybrid_retrieval
                    data = hybrid_retrieval.build_bm25(body_dir)
                elif action == "rebuild_vector":
                    import semantic_vector
                    data = semantic_vector.build_index(body_dir)
                elif action == "rebuild_kg":
                    import temporal_kg
                    graph = temporal_kg.empty_graph()
                    temporal_kg.import_ledger(graph, ledger_dir)
                    data = graph
                else:
                    raise ValueError("未知刷新动作：%s" % action)
                out_fp = os.path.join(derived_dir, task["output"])
                with open(out_fp, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False)
                status = "ok"
                detail = out_fp
                mark_synced(path, task["chapter_no"], task["kind"],
                            task["item_id"], target, "已重建派生缓存")
            except Exception as ex:
                status, detail = "error", str(ex)
        results.append({"target": target, "action": action, "status": status,
                        "detail": detail, "chapter_no": task["chapter_no"]})
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["stale", "summary", "plan", "apply"])
    ap.add_argument("--out", required=True, help="运行产物目录")
    ap.add_argument("--chapter-no", type=int, default=None)
    ap.add_argument("--body-dir", default="")
    ap.add_argument("--ledger-dir", default="")
    ap.add_argument("--derived-dir", default="")
    args = ap.parse_args()
    fp = os.path.join(args.out, "memory_sync.csv")
    if args.action == "stale":
        print(json.dumps(stale(fp, args.chapter_no), ensure_ascii=False, indent=2))
    elif args.action == "summary":
        print(json.dumps(summarize(fp, args.chapter_no), ensure_ascii=False, indent=2))
    elif args.action == "plan":
        print(json.dumps(plan_refresh(fp, args.chapter_no), ensure_ascii=False, indent=2))
    else:
        derived = args.derived_dir or os.path.join(args.out, "_derived")
        print(json.dumps(apply_refresh(fp, args.body_dir, args.ledger_dir,
                                       derived, args.chapter_no),
                         ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
