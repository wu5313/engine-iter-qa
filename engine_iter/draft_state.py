# -*- coding: utf-8 -*-
"""draft_state.py — HOLD 草稿态标记与 canon 注入隔离（B7 / C067-ITER，零依赖）

第一性原理：质检未通过的章节不能作为后续章节的事实来源。当前 ledger_sync
已在 HOLD 时跳过回写，但三路检索命中仍可能把 HOLD 章正文定位注入写作上下文。
本模块只做两件事：
1. 给 run_manifest 记录补 draft 标记（由 hold 状态决定）；
2. 在上下文装配前过滤 draft 章的检索命中，并显式返回被丢弃数量。
"""
from __future__ import unicode_literals

import json
import os


def draft_chapters(out_dir):
    fp = os.path.join(out_dir or "", "run_manifest.json")
    if not out_dir or not os.path.isfile(fp):
        return set()
    try:
        with open(fp, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return set()
    out = set()
    for ch, rec in ((data or {}).get("chapters") or {}).items():
        if isinstance(rec, dict) and rec.get("draft") is True:
            try:
                out.add(int(ch))
            except (TypeError, ValueError):
                continue
    return out


def filter_hits(hits, out_dir):
    """returns (kept, dropped). 无清单时原样返回，不伪造过滤。"""
    drafts = draft_chapters(out_dir)
    if not drafts:
        return list(hits or []), []
    kept, dropped = [], []
    for h in (hits or []):
        try:
            ch = int((h or {}).get("chapter") or 0)
        except (TypeError, ValueError):
            ch = 0
        (dropped if ch in drafts else kept).append(h)
    return kept, dropped


def describe(out_dir):
    drafts = draft_chapters(out_dir)
    return "草稿章=%s" % (",".join(str(x) for x in sorted(drafts)) if drafts else "无")
