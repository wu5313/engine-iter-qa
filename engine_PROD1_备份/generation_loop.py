# -*- coding: utf-8 -*-
"""generation_loop.py — ConWriter 式 finding→补丁任务→复测闭环（零依赖）

解决的问题：生成侧偏差不是"整章都错"，而是句长、段长、钩子、AI味等局部不达标。
整章重写会漂移；机械追加收束句会污染文体。本模块把 finding 翻译成**限定修改范围**
的补丁任务，最多 3 轮复测，超时判失败。

WorkBuddy 模式不自动调用模型：CLI 负责分析并落补丁任务；会话模型改稿后再次运行
analyze 或程序化调用 run_rounds(patcher=...) 完成闭环。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import sys

import ai_flavor_guard
import repetition
import scene_budget
import sentence_merge
import style_guard
import wordcount

MAX_ROUNDS = 3


def collect_findings(body, card_text, chapter_no, cfg, ledger_dir):
    """只汇总章级可复测 finding，不调用全流水线，避免重复路由。"""
    fs = []
    fs += style_guard.check(body, card_text, chapter_no, cfg, ledger_dir)
    if (card_text or "").strip():
        fs += wordcount.check_chapter(body, card_text, chapter_no, cfg)
    fs += ai_flavor_guard.check(body, cfg, ledger_dir, chapter_no, card_text)
    try:
        fs += repetition.check_text(body, config=cfg) or []
    except (TypeError, ValueError) as ex:
        print("[生成闭环] 重复检测跳过：%s" % ex, file=sys.stderr)
    return fs


def _short_spans(body, ledger_dir, cfg, limit=12):
    prof = style_guard.load_profile(ledger_dir) or {}
    target = (prof.get("sentence_chars") or {}).get("p50") or 0
    lim = int(target * 0.55) if target else limit
    out = []
    for s in sentence_merge._sentences(body):
        if s["text"].lstrip().startswith("#"):
            continue
        if 0 < s["chars"] <= lim:
            out.append({"index": len(out) + 1, "chars": s["chars"],
                        "text": s["text"] + s["punct"]})
    return out[:20]


def build_patch_task(findings, body, card_text, chapter_no, cfg,
                     ledger_dir, round_no):
    """返回 (markdown, status, patch_items)。status: pass/fail/await_patch。"""
    critical = [f for f in findings if f.get("severity") == "critical"]
    actionable = [f for f in findings if f.get("severity") in ("critical", "warning")]
    info = scene_budget.parse_card(card_text, chapter_no, ledger_dir)
    items = []

    if critical:
        items.append("存在 critical：不自动补丁，转人工/上游输入修复。")
    for f in actionable:
        title = f.get("title") or ""
        detail = f.get("detail") or ""
        if "字数不足" in title:
            items.append("补足字数到本章预算（当前目标 %s 字符）：按场景编号补信息增量，"
                         "禁止重复动作/固定收束句。" % info.get("target_chars"))
        elif "句长" in title or "小句" in title:
            spans = _short_spans(body, ledger_dir, cfg)
            if spans:
                sample = "；".join("句%d(%d字)%s" % (
                    x["index"], x["chars"], x["text"][:24]) for x in spans[:8])
                items.append("只改短句链：%s。优先因果/递进合并，不改事实。" % sample)
            else:
                items.append("句长偏差：逐句复核节奏，不整章重写。")
        elif "钩子信号" in title:
            sig = info.get("hook_signal") or "？/！/……"
            items.append("只改章末 120 字，使钩子信号「%s」落在末尾；"
                         "禁止追加固定收束句。" % sig)
        elif "套语" in title or "AI味" in title or "主题直说" in title:
            items.append("按 finding 指向替换风险表达：%s；"
                         "用具体动作/证据/心理替代，不统一换成同批词。" % detail[:180])
        elif "流水账" in title or "梗概" in title:
            items.append("把流水账/提纲式段落改成有因果的场景：%s。" % detail[:180])
        elif "重复" in title:
            items.append("删除或改写重复表达：%s。" % detail[:180])
        else:
            items.append("%s：%s" % (title, detail[:180]))

    status = "fail" if critical else ("pass" if not actionable else "await_patch")
    lines = [
        "# 第%d章 第%d轮补丁任务" % (chapter_no, round_no),
        "",
        "- 状态：%s" % status,
        "- 题材钩子：%s（信号 %s）" % (info.get("hook_type") or "未声明",
                                   info.get("hook_signal") or "无"),
        "- 场景预算：目标 %s 字符 ｜ 场景 %d 个 ｜ 句长 p50 %s" % (
            info.get("target_chars") or "未声明", len(info.get("scenes") or []),
            info.get("sentence_p50_target") or "未声明"),
        "",
        "## 修改范围白名单",
    ]
    if items:
        for i, item in enumerate(dict.fromkeys(items), 1):
            lines.append("%d. %s" % (i, item))
    else:
        lines.append("无未达标项，不需要补丁。")
    lines += [
        "",
        "## 禁止事项",
        "- 不得整章重写；只改 finding 指向的句/段/场景。",
        "- 不得逐段机械追加固定收束句（如「很短」「炉火很亮」）。",
        "- 不得新增设定、改变事实、提前兑现终局节点。",
        "- 不得把 hidden 台账/任务包内容写进正文。",
        "",
        "## 完成判据",
        "- `wordcount` / `style_guard` / `ai_flavor_guard` 无新增 warning/critical。",
        "- 句长 p50 向项目指纹靠近，钩子信号落在章末。",
        "- 3 轮仍未达标判生成失败，不进入人工润色。",
        "",
        "## finding 原文",
        "```json",
        json.dumps(findings, ensure_ascii=False, indent=2),
        "```",
    ]
    return "\n".join(lines), status, items


def _write(out_dir, rel, text):
    fp = os.path.join(out_dir, rel)
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    with io.open(fp, "w", encoding="utf-8") as f:
        f.write(text)
    return fp


def run_rounds(initial_body, card_text, chapter_no, cfg, ledger_dir, out_dir,
               patcher=None, max_rounds=MAX_ROUNDS):
    """程序化闭环。patcher(body, task_md, findings) -> 新正文；返回 state。"""
    body = initial_body
    history = []
    final_status = "await_patch"
    for rnd in range(1, max_rounds + 1):
        findings = collect_findings(body, card_text, chapter_no, cfg, ledger_dir)
        task_md, status, items = build_patch_task(
            findings, body, card_text, chapter_no, cfg, ledger_dir, rnd)
        rel = "generation_loop/round_%03d" % rnd
        _write(out_dir, rel + ".md", task_md)
        _write(out_dir, rel + ".json", json.dumps(findings, ensure_ascii=False, indent=2))
        history.append({"round": rnd, "status": status,
                        "findings": len(findings), "patch_items": len(items)})
        if status in ("pass", "fail") or patcher is None:
            final_status = status
            break
        new_body = patcher(body, task_md, findings)
        if not isinstance(new_body, str) or not new_body.strip() or new_body == body:
            final_status = "fail_no_change"
            history[-1]["status"] = final_status
            break
        body = new_body
    else:
        final_status = "fail_rounds_exceeded"
    _write(out_dir, "generation_loop/final_draft.md", body)
    state = {"chapter": chapter_no, "status": final_status, "rounds": history,
             "max_rounds": max_rounds}
    _write(out_dir, "generation_loop/state.json",
           json.dumps(state, ensure_ascii=False, indent=2))
    return state


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("analyze", help="分析草稿并落本轮补丁任务")
    p.add_argument("--draft", required=True)
    p.add_argument("--card", default="")
    p.add_argument("--chapter-no", type=int, default=1)
    p.add_argument("--ledger-dir", default="")
    p.add_argument("--out", required=True)
    p.add_argument("--round", type=int, default=1)
    args = ap.parse_args()
    if args.cmd != "analyze":
        ap.print_help()
        return
    with io.open(args.draft, encoding="utf-8-sig") as f:
        body = f.read()
    card = ""
    if args.card and os.path.exists(args.card):
        with io.open(args.card, encoding="utf-8-sig") as f:
            card = f.read()
    cfg_fp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    with io.open(cfg_fp, encoding="utf-8") as f:
        cfg = json.load(f)
    findings = collect_findings(body, card, args.chapter_no, cfg, args.ledger_dir)
    task_md, status, items = build_patch_task(
        findings, body, card, args.chapter_no, cfg, args.ledger_dir, args.round)
    rel = "generation_loop/round_%03d" % args.round
    _write(args.out, rel + ".md", task_md)
    _write(args.out, rel + ".json", json.dumps(findings, ensure_ascii=False, indent=2))
    print("生成闭环：status=%s findings=%d patch_items=%d" % (
        status, len(findings), len(items)))


if __name__ == "__main__":
    main()
