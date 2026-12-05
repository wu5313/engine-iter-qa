# -*- coding: utf-8 -*-
"""card_v3.py — 章卡六要素审计 + 三项控制要素（零依赖）

审计结论：原六要素（目标/冲突/信息增量/情绪曲线/章末钩子/字数与场景）
覆盖"一章写什么、为什么写、写到哪"，但不覆盖：
- 场景如何分配字数与钩子信号（Plan-and-Write / 生成闭环需要）；
- 本章承诺/未结义务（NstAgent / E4 需要）；
- 本章反 AI 味约束（Antislop / StoryScope / 番茄低质治理需要）。

v3 = 六要素 + 三项控制要素；原有 auto 字段（出场人物/不许清单/节点保护/本场节拍）
继续由系统兜底，不增加作者负担。strict=False 只查六要素，保既有 preflight 基线；
strict=True 才查三项控制要素。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re

import scene_budget

CORE_SIX = ("目标", "冲突", "信息增量", "情绪曲线", "章末钩子", "字数与场景")
CONTROL_THREE = ("场景预算v3", "未结义务", "反AI味约束")
AUTO_FIELDS = ("出场人物", "不许清单", "节点保护", "本场节拍")


def _slice(card_text, chapter_no):
    try:
        from outline_slice import slice_chapter
        text, status = slice_chapter(card_text or "", chapter_no)
    except (ImportError, ValueError):
        text, status = (card_text or ""), "raw"
    return text, status


def get_field(card_text, chapter_no, label):
    text, _ = _slice(card_text, chapter_no)
    pats = [
        r"[-*]\s*\*\*%s\*\*[^\n：:]*[：:]\s*([^\n]+)" % re.escape(label),
        r"\*\*%s\*\*[^\n：:]*[：:]\s*([^\n]+)" % re.escape(label),
        r"[①②③④⑤⑥⑦⑧⑨⑩⑪]?\s*%s[^\n：:]*[：:]\s*([^\n]+)" % re.escape(label),
    ]
    for p in pats:
        m = re.search(p, text)
        if m:
            return m.group(1).strip()
    return ""


def parse(card_text, chapter_no):
    out = {"chapter": chapter_no, "core": {}, "control": {}, "auto": {}}
    for label in CORE_SIX:
        out["core"][label] = get_field(card_text, chapter_no, label)
    for label in CONTROL_THREE:
        out["control"][label] = get_field(card_text, chapter_no, label)
    for label in AUTO_FIELDS:
        out["auto"][label] = get_field(card_text, chapter_no, label)
    out["scene"] = scene_budget.parse_card(card_text, chapter_no)
    # B3/C067-ITER：只暴露分类结果，不加入 CORE_SIX/CONTROL_THREE，strict 语义不变。
    out["scene_types"] = scene_budget.classify_scenes(out["scene"].get("scenes"))
    return out


def check(card_text, chapter_no, ledger_dir="", strict=False):
    info = parse(card_text, chapter_no)
    errs = []
    for label in CORE_SIX:
        if not info["core"][label]:
            errs.append("缺核心六要素：%s" % label)
    if strict:
        for label in CONTROL_THREE:
            if not info["control"][label]:
                errs.append("缺控制要素：%s" % label)
    errs += scene_budget.check_card(card_text, chapter_no, ledger_dir)
    duty = info["control"]["未结义务"]
    if duty and "截止" not in duty and "due_at" not in duty:
        errs.append("「未结义务」缺截止章（格式：要求=...；截止=N）")
    anti = info["control"]["反AI味约束"]
    if anti and not any(k in anti for k in ("禁用=", "必含=", "信息锚点=")):
        errs.append("「反AI味约束」须至少含 禁用=/必含=/信息锚点= 之一")
    return {"ok": not errs, "errors": errs, "info": info}


def template(chapter_no, chapter_chars=2500, hook_type="悬念", hook_signal="？",
             sentence_p50=0):
    return """### 第 %d 章 待命名

- **目标**：本章要推进的单一目标。
- **冲突**：谁阻挡、代价是什么。
- **信息增量**：读者读完多知道什么（不可为空话）。
- **情绪曲线**：压→稳→扬（按本书节拍词填写）。
- **章末钩子**（%s）：钩子文本，必须带信号「%s」。
- **字数与场景**：%d 字符；%s。
- **场景预算v3**：总目标 %d 字符%s；场景1：目标600字符｜动作锚点2｜对白2轮｜感官1；场景2：目标700字符｜动作锚点2｜对白1轮｜感官1。
- **未结义务**：要求=具体承诺/待回收物；截止=章号；始于=%d；可见性=known。
- **反AI味约束**：禁用=本章禁用套语；必含=动作/反应/证据；信息锚点=必须出现的具体物件或事实。
- **出场人物**：可由实体链接兜底，留空不阻断。
- **不许清单**：可由总案/人物禁忌自动推导。
- **节点保护**：可从总案/卷纲自动提取。
- **本场节拍**：用本书 beat_vocabulary 的词。
""" % (chapter_no, hook_type, hook_signal, chapter_chars,
       "场景数按实际填写", chapter_chars,
       ("；句长p50目标 %d" % sentence_p50) if sentence_p50 else "", chapter_no)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check", help="检查章卡六要素/控制要素")
    c.add_argument("--card", required=True)
    c.add_argument("--chapter-no", type=int, default=1)
    c.add_argument("--ledger-dir", default="")
    c.add_argument("--strict", action="store_true")
    c.add_argument("--out", default="")
    t = sub.add_parser("template", help="输出章卡 v3 模板")
    t.add_argument("--chapter-no", type=int, default=1)
    t.add_argument("--chars", type=int, default=2500)
    t.add_argument("--hook", default="悬念")
    t.add_argument("--hook-signal", default="？")
    t.add_argument("--sentence-p50", type=int, default=0)
    args = ap.parse_args()
    if args.cmd == "check":
        with io.open(args.card, encoding="utf-8-sig") as f:
            card = f.read()
        result = check(card, args.chapter_no, args.ledger_dir, args.strict)
        text = json.dumps(result, ensure_ascii=False, indent=2)
        if args.out:
            io.open(args.out, "w", encoding="utf-8").write(text)
        print("章卡v3：" + ("通过" if result["ok"] else "；".join(result["errors"])))
    elif args.cmd == "template":
        print(template(args.chapter_no, args.chars, args.hook,
                       args.hook_signal, args.sentence_p50))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
