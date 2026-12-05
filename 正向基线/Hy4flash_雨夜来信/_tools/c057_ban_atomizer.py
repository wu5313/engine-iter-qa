# -*- coding: utf-8 -*-
r"""C057：章卡自然语言禁令 → 原子状态（零伪造，可回指原文，可证伪）。

运行前锁定的映射规则（不得事后调整）：
1. 禁令词表（顺序匹配，命中即止）：
   - 含「写信人身份」或「写信人」→ SECRET_WRITER_IDENTITY；解禁章从
     该条禁令原文的「第\s*(\d+)\s*章」提取（不得硬编码）。
   - 含「一年后的报纸」或「未来日期的报纸」→ FUTURE_NEWSPAPER_EXPLAINED；
     原文无解禁章 → release=None（不得编造）。
   - 含「钟楼修复」→ BELL_TOWER_RESTORED；原文无解禁章 → release=None。
   - 未命中 → UNMAPPED_<sha8>，保留原文，不参与状态机检查。
2. 同一原子状态在「不许清单」与「节点保护」重复出现 → 按 ID 去重，
   但保留两处原文作为来源证据。
3. reveal（postconditions）规则：只有当某章「信息增量」含「写信人是」或
   「写信人身份」，且该章章号 == 该状态解禁章时，才声明兑现。
   解禁章之外的任何章，即使信息增量提到写信人，也不声明兑现。
4. overrides.csv 只写从原文提取到解禁章的状态；无解禁章的状态不写。
5. 本脚本只读真实章卡/台账，产物写 _data/atomic_states/，不改 04_台账。

可证伪判据（另见 c058 验证脚本）：
- 正向：8 章真实投影 0 critical；
- 反向：把第 3 章 postconditions 注入 SECRET_WRITER_IDENTITY → 必现 critical；
- 解禁对照：同一第 8 章在空 overrides 下必现 critical、在真实 overrides 下 0 critical。
三者缺一即判结构化失败，不得用「没报错」替代验证。
"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
import re
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(BASE))
CARDS = os.path.join(BASE, "_data", "cards")
REAL_LEDGER = os.path.join(BASE, "04_台账")
OUT = os.path.join(BASE, "_data", "atomic_states")
SCENES_OUT = os.path.join(OUT, "scenes")
RELEASE_RE = re.compile(r"第\s*(\d+)\s*章")
CHAPTER_RE = re.compile(r"第(\d+)章")

# 运行前锁定：禁令词表（顺序敏感）
BAN_RULES = (
    (("写信人身份", "写信人"), "SECRET_WRITER_IDENTITY", True),
    (("一年后的报纸", "未来日期的报纸"), "FUTURE_NEWSPAPER_EXPLAINED", False),
    (("钟楼修复",), "BELL_TOWER_RESTORED", False),
)
# 运行前锁定：reveal 词表
REVEAL_RULES = {
    "SECRET_WRITER_IDENTITY": ("写信人是", "写信人身份"),
}
FIELD_RE = lambda key: re.compile(r"^- \*\*%s\*\*：(.+)$" % re.escape(key), re.M)
SPLIT_RE = re.compile(r"[；;]+")


def clean(s):
    return re.sub(r"\s+", "", s or "").strip(" 。；;")


def field(card, key):
    m = FIELD_RE(key).search(card)
    return m.group(1).strip() if m else ""


def ban_items(card_text):
    """从真实章卡抽取禁令条目：返回 [(原文, 来源字段)]。"""
    out = []
    for key in ("不许清单", "节点保护"):
        for part in SPLIT_RE.split(field(card_text, key)):
            v = clean(part)
            if v:
                out.append((v, key))
    return out


def map_ban(text):
    """确定性映射：返回 (state_id, release_chapter_or_None, matched_keyword)。"""
    for kws, sid, use_release in BAN_RULES:
        for kw in kws:
            if kw in text:
                release = None
                if use_release:
                    m = RELEASE_RE.search(text)
                    if m:
                        release = int(m.group(1))
                return sid, release, kw
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]
    return "UNMAPPED_" + digest, None, ""


def main():
    if not os.path.isdir(CARDS):
        raise SystemExit("[fail-closed] 章卡目录缺失：%s" % CARDS)
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(SCENES_OUT)

    states = {}       # sid -> {id, release, sources:[...], rule, unmapped}
    chapter_bans = {}  # chapter -> [sid,...] 去重保序
    chapter_info = {}
    for n in range(1, 9):
        fp = os.path.join(CARDS, "第%02d章.md" % n)
        if not os.path.isfile(fp):
            continue
        card = io.open(fp, encoding="utf-8").read()
        chapter_info[n] = clean(field(card, "信息增量"))
        ids = []
        for raw, src_field in ban_items(card):
            sid, release, kw = map_ban(raw)
            rec = states.setdefault(sid, {
                "state_id": sid, "release_chapter": release,
                "sources": [], "matched_keyword": kw,
                "unmapped": sid.startswith("UNMAPPED_"),
                "evidence_raw": raw,
            })
            # 解禁章以原文提取为准；同一状态多处原文若给出不同章号 → fail-closed
            if release is not None:
                if rec["release_chapter"] is None:
                    rec["release_chapter"] = release
                elif rec["release_chapter"] != release:
                    raise SystemExit(
                        "[fail-closed] %s 解禁章冲突：%s vs %s" % (
                            sid, rec["release_chapter"], release))
            rec["sources"].append({"chapter": n, "field": src_field,
                                   "raw": raw, "card": os.path.relpath(fp, ROOT)})
            if sid not in ids:
                ids.append(sid)
        chapter_bans[n] = ids

    # reveal：仅当章号 == 解禁章 且信息增量含 reveal 关键词
    reveals = {}
    for sid, rec in states.items():
        kws = REVEAL_RULES.get(sid)
        rel = rec["release_chapter"]
        if not kws or rel is None or rel not in chapter_info:
            continue
        info = chapter_info[rel]
        if any(k in info for k in kws):
            reveals.setdefault(rel, []).append(sid)
            rec["reveal"] = {"chapter": rel, "info_gain": info,
                             "matched_keyword": next(k for k in kws if k in info)}
        else:
            rec["reveal"] = None

    # 产物 1：原子状态台账
    ledger = {
        "note": "C057 章卡禁令原子化；映射规则运行前锁定，见 c057_ban_atomizer.py 文件头",
        "rule_version": "C057/1.0",
        "ban_rules": [{"keywords": list(k), "state_id": s, "release_from_text": b}
                      for k, s, b in BAN_RULES],
        "reveal_rules": {k: list(v) for k, v in REVEAL_RULES.items()},
        "states": [states[k] for k in sorted(states)],
        "reveals_by_chapter": {str(k): v for k, v in sorted(reveals.items())},
        "unmapped_count": sum(1 for r in states.values() if r["unmapped"]),
    }
    with io.open(os.path.join(OUT, "atomic_states.json"), "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=2)

    # 产物 2：overrides.csv（仅原文给出解禁章者）
    lines = ["被推翻规则ID,生效章"]
    for sid in sorted(states):
        rel = states[sid]["release_chapter"]
        if rel is not None:
            lines.append("%s,%d" % (sid, rel))
    with io.open(os.path.join(OUT, "overrides.csv"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    # 产物 3：派生 ledger（复制真实 state/naming；不写回 04_台账）
    for name in ("state.csv", "naming.csv"):
        src = os.path.join(REAL_LEDGER, name)
        if os.path.isfile(src):
            shutil.copyfile(src, os.path.join(OUT, name))

    # 产物 4：原子化场景序列（forbidden=原子ID，postconditions=reveal）
    for n, ids in sorted(chapter_bans.items()):
        doc = {"chapter": n, "scenes": [{
            "scene_id": "C%03d-S1" % n,
            "orientation": "default",
            "preconditions": [],
            "postconditions": list(reveals.get(n, [])),
            "forbidden_states": list(ids),
            "info_gain": chapter_info.get(n, ""),
        }], "_source": {"chapter": n, "rule": "C057/1.0",
                        "card": os.path.relpath(
                            os.path.join(CARDS, "第%02d章.md" % n), ROOT)}}
        with io.open(os.path.join(SCENES_OUT, "第%02d章.scenes.json" % n),
                     "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)

    print("[out]", OUT)
    print("[states]", len(states), "unmapped", ledger["unmapped_count"],
          "reveals", ledger["reveals_by_chapter"])
    print("[overrides]", [l for l in lines[1:]])


if __name__ == "__main__":
    main()
