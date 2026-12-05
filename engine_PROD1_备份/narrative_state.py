# -*- coding: utf-8 -*-
"""narrative_state.py — NstAgent 式叙事状态三栏（零第三方依赖）

跟踪 characters / past_events / future_requirements 三类结构化状态，供长篇
一致性、伏笔/义务回收、群像与 CP 阶段使用。所有查询 chapter-safe：
只返回 `created_at`/`valid_at` <= 当前章且未 hidden 的条目，未来要求还要满足
`due_at` >= 当前章，避免把未来信息当写作素材造成剧透。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re

STATE_NAME = "narrative_state.json"
KINDS = ("characters", "past_events", "future_requirements")


def state_path(ledger_dir):
    return os.path.join(ledger_dir, STATE_NAME)


def blank(genre="", book=""):
    return {"version": "A/1.0", "genre": genre, "book": book,
            "characters": [], "past_events": [], "future_requirements": []}


def load(ledger_dir):
    if not ledger_dir:
        return blank()
    fp = state_path(ledger_dir)
    if not os.path.exists(fp):
        return blank()
    try:
        with io.open(fp, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return blank()
    if not isinstance(data, dict):
        return blank()
    for kind in KINDS:
        data.setdefault(kind, [])
    return data


def init(ledger_dir, genre="", book="", force=False):
    fp = state_path(ledger_dir)
    if os.path.exists(fp) and not force:
        return fp, False
    os.makedirs(ledger_dir, exist_ok=True)
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(blank(genre, book), f, ensure_ascii=False, indent=2)
    return fp, True


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _visible(item, chapter_no, kind):
    if (item.get("可见性") or item.get("visibility") or "").strip() == "hidden":
        return False
    if kind == "past_events":
        return _int(item.get("valid_at"), 0) <= chapter_no
    start = _int(item.get("created_at"), 0)
    if start > chapter_no:
        return False
    if kind == "future_requirements":
        due = _int(item.get("due_at"), 999999)
        return due >= chapter_no and (item.get("状态") or "open") != "done"
    return True


def query(ledger_dir, chapter_no, kinds=None):
    """返回 chapter-safe 状态子集。"""
    state = load(ledger_dir)
    kinds = kinds or KINDS
    out = {"chapter": chapter_no}
    for kind in KINDS:
        if kind not in kinds:
            continue
        out[kind] = [item for item in (state.get(kind) or [])
                     if isinstance(item, dict) and _visible(item, chapter_no, kind)]
    return out


def add(ledger_dir, kind, item):
    """追加一条状态；kind 必须是三栏之一。"""
    state = load(ledger_dir)
    if kind not in KINDS:
        raise ValueError("未知状态栏：%s" % kind)
    if not isinstance(item, dict):
        raise ValueError("状态条目必须是 dict")
    state[kind].append(item)
    with io.open(state_path(ledger_dir), "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    return len(state[kind])


def _kv(raw):
    out = {}
    for part in re.split(r"[；;]", raw or ""):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def import_card(card_text, chapter_no, ledger_dir):
    """从章卡「未结义务」导入 future_requirements；幂等按 要求/始于/截止 去重。"""
    try:
        import card_v3
        duty = card_v3.get_field(card_text, chapter_no, "未结义务")
    except ImportError:
        duty = ""
    if not duty:
        return 0
    kv = _kv(duty)
    req = kv.get("要求") or kv.get("requirement")
    if not req:
        return 0
    due = _int(kv.get("截止") or kv.get("due_at"), 0)
    created = _int(kv.get("始于") or kv.get("created_at"), chapter_no)
    state = load(ledger_dir)
    rows = state["future_requirements"]
    key = (req, created, due)
    for row in rows:
        if (row.get("要求"), _int(row.get("created_at")), _int(row.get("due_at"))) == key:
            return 0
    rows.append({"要求": req, "created_at": created, "due_at": due,
                 "可见性": kv.get("可见性", "known"), "状态": "open",
                 "来源": "第%d章章卡" % chapter_no})
    with io.open(state_path(ledger_dir), "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    return 1


def build_context_section(ledger_dir, chapter_no):
    """供 context_pack 注入的短文本；无状态文件返回空串。"""
    if not ledger_dir or not os.path.exists(state_path(ledger_dir)):
        return ""
    q = query(ledger_dir, chapter_no)
    lines = []
    chars = q.get("characters") or []
    past = q.get("past_events") or []
    future = q.get("future_requirements") or []
    if chars:
        lines.append("人物状态：" + "；".join(
            "%s(%s)" % (c.get("姓名") or c.get("name") or "未名",
                        c.get("当前状态") or c.get("state") or "")
            for c in chars[:12]))
    if past:
        lines.append("已发生事件：" + "；".join(
            "%s@%s" % (e.get("事件") or e.get("event") or "未命名",
                       e.get("valid_at", "?"))
            for e in past[:12]))
    if future:
        lines.append("未结义务：" + "；".join(
            "%s(截止%s)" % (r.get("要求") or r.get("requirement") or "未命名",
                          r.get("due_at", "?"))
            for r in future[:12]))
    if not lines:
        return ""
    return "叙事状态（NstAgent 三栏，chapter-safe）：\n" + "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    p_i = sub.add_parser("init", help="初始化叙事状态")
    p_i.add_argument("--ledger-dir", required=True)
    p_i.add_argument("--genre", default="")
    p_i.add_argument("--book", default="")
    p_i.add_argument("--force", action="store_true")
    p_a = sub.add_parser("add", help="追加一条状态")
    p_a.add_argument("--ledger-dir", required=True)
    p_a.add_argument("--kind", required=True, choices=KINDS)
    p_a.add_argument("--json", required=True, help="状态条目 JSON")
    p_i_c = sub.add_parser("import-card", help="从章卡「未结义务」导入未来要求")
    p_i_c.add_argument("--card", required=True)
    p_i_c.add_argument("--chapter", type=int, required=True)
    p_i_c.add_argument("--ledger-dir", required=True)
    p_q = sub.add_parser("query", help="查询 chapter-safe 状态")
    p_q.add_argument("--ledger-dir", required=True)
    p_q.add_argument("--chapter", type=int, required=True)
    p_c = sub.add_parser("context", help="输出可注入上下文包的短文本")
    p_c.add_argument("--ledger-dir", required=True)
    p_c.add_argument("--chapter", type=int, required=True)
    args = ap.parse_args()
    if args.cmd == "init":
        fp, created = init(args.ledger_dir, args.genre, args.book, args.force)
        print(("已创建" if created else "已存在未覆盖") + "：" + fp)
    elif args.cmd == "add":
        n = add(args.ledger_dir, args.kind, json.loads(args.json))
        print("已追加到 %s，共 %d 条" % (args.kind, n))
    elif args.cmd == "import-card":
        with io.open(args.card, encoding="utf-8-sig") as f:
            card = f.read()
        n = import_card(card, args.chapter, args.ledger_dir)
        print("章卡未结义务：导入 %d 条" % n)
    elif args.cmd == "query":
        print(json.dumps(query(args.ledger_dir, args.chapter),
                         ensure_ascii=False, indent=2))
    elif args.cmd == "context":
        print(build_context_section(args.ledger_dir, args.chapter))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
