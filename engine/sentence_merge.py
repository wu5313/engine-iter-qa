# -*- coding: utf-8 -*-
"""sentence_merge.py — 句级合并候选（P1，零第三方依赖）

解决的问题：A/B 实测场景密度能把字数提升 50%，但句长 p50 仅 11→12.5
（原著 29），一次性 prompt 改不了。本模块不自动改写全文，只输出低风险
合并候选，供 ConWriter 式补丁回路确认后应用。

安全边界：
- 只合并同段相邻短句；
- 含对白/引号、强转折起句、感叹号/问号结尾的句子只进 review，不自动应用；
- 合并后长度不得超过上限；
- 不改变事实，不新增设定。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re

import style_guard

STRONG_TURN = ("然而", "但是", "可是", "不过", "反而", "却", "没想到", "谁知")
DIALOGUE = ("“", "”", '"', '"')


def _sentences(body):
    """返回含原文位置的句子：text 不含句末标点，span 含句末标点。"""
    out = []
    pos = 0
    # 把紧跟句末标点的右引号并入标点，避免“……”被切成 text=左半句+punct=。、
    # 下一句 text=右引号，从而生成「……，」”。这类伪合并候选。
    for m in re.finditer(r"([^。！？!?\n]+)([。！？!?][”\"』」]?)", body or ""):
        raw = m.group(1)
        text = raw.strip()
        if not text:
            pos = m.end()
            continue
        start = m.start(1) + (raw.find(text) if raw.find(text) >= 0 else 0)
        end = m.end(2) if m.group(2) else m.end(1)
        out.append({
            "text": text,
            "punct": m.group(2) or "",
            "start": start,
            "end": end,
            "chars": len(style_guard.PUNCT.sub("", text)),
            "para": body.count("\n", 0, start),
        })
        pos = m.end()
    return out


def _profile_target(ledger_dir, cfg=None):
    prof = style_guard.load_profile(ledger_dir) or {}
    target = (prof.get("sentence_chars") or {}).get("p50")
    if target:
        return float(target)
    qr = (cfg or {}).get("quality_rules", {}) or {}
    st = qr.get("style_guard", {}) or {}
    return float(st.get("target_sentence_p50") or 0) or 0


_QUOTE_CLOSE = "”\"』」"


def _replacement(a, b):
    """合并两个相邻短句，保留对白右引号，避免生成「……，」。"""
    a_tail = a["punct"] if any(q in a["punct"] for q in _QUOTE_CLOSE) else ""
    b_tail = b["punct"] if any(q in b["punct"] for q in _QUOTE_CLOSE) else (b["punct"] or "。")
    return a["text"] + a_tail + "，" + b["text"] + b_tail


def candidates(body, ledger_dir=None, cfg=None, max_chars=60, short_ratio=0.55):
    """返回 {"target":int,"current":float,"safe":[...],"review":[...]}。"""
    sents = _sentences(body)
    target = _profile_target(ledger_dir, cfg)
    lengths = [s["chars"] for s in sents if s["chars"]]
    current = sorted(lengths)[len(lengths) // 2] if lengths else 0
    short_limit = (target * short_ratio) if target else 12
    safe, review = [], []
    for i in range(len(sents) - 1):
        a, b = sents[i], sents[i + 1]
        if a["para"] != b["para"]:
            continue
        if a["chars"] > short_limit or b["chars"] > short_limit:
            continue
        merged_len = a["chars"] + b["chars"]
        if target and merged_len > max_chars:
            continue
        reason = ""
        if b["text"].startswith(STRONG_TURN):
            reason = "后句含强转折"
        elif (a["text"].rstrip().endswith("”")
              or b["text"].lstrip().startswith("“")
              or "”" in a["text"] or "“" in b["text"]):
            # 同一段引号内部的相邻短句可安全合并；跨说话人边界不可合并。
            reason = "跨对白边界"
        elif a["punct"] in ("！", "？", "!", "?"):
            reason = "前句强语气终止"
        item = {
            "index": i,
            "start": a["start"],
            "end": b["end"],
            "before": a["text"] + a["punct"],
            "after": b["text"] + b["punct"],
            "replacement": _replacement(a, b),
            "merged_chars": merged_len,
            "reason": reason,
        }
        (review if reason else safe).append(item)
    return {"target": target, "current": current, "safe": safe, "review": review}


def apply(body, cand_result, select=None):
    """按候选索引应用合并；select=None 时应用全部 safe 候选。"""
    if select is None:
        selected = list(cand_result.get("safe") or [])
    else:
        by_idx = {c["index"]: c for c in (cand_result.get("safe") or [])}
        selected = [by_idx[int(i)] for i in select if int(i) in by_idx]
    # 丢弃相互重叠的候选（相邻短句会共享句子）
    chosen = []
    last_end = -1
    for c in sorted(selected, key=lambda x: x["start"]):
        if c["start"] <= last_end:
            continue
        chosen.append(c)
        last_end = c["end"]
    for c in reversed(chosen):
        body = body[:c["start"]] + c["replacement"] + body[c["end"]:]
    return body, len(chosen)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--draft", required=True)
    ap.add_argument("--ledger-dir", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--select", default="", help="应用 safe 候选索引，逗号分隔")
    ap.add_argument("--output", default="", help="--apply 时写回路径")
    args = ap.parse_args()
    with io.open(args.draft, encoding="utf-8-sig") as f:
        body = f.read()
    result = candidates(body, args.ledger_dir)
    if args.out:
        with io.open(args.out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    if args.apply:
        sel = [x for x in args.select.split(",") if x.strip()] if args.select else None
        new_body, n = apply(body, result, sel)
        out_fp = args.output or (args.draft + ".merged.md")
        with io.open(out_fp, "w", encoding="utf-8") as f:
            f.write(new_body)
        print("句合并：应用 %d 处 → %s" % (n, out_fp))
    else:
        print("句合并候选：safe %d ｜ review %d ｜ 当前 p50 %s → 目标 %s" % (
            len(result["safe"]), len(result["review"]),
            result["current"], result["target"] or "未加载"))
        if args.out:
            print("候选清单：" + args.out)


if __name__ == "__main__":
    main()
