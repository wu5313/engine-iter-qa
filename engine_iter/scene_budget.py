# -*- coding: utf-8 -*-
"""scene_budget.py — 场景预算 v3 与钩子信号前置（Plan-and-Write 落地）

解决的问题：v2 场景密度清单能把字数提升 50%，但句长几乎不动；继续堆 prompt
无效。本模块把生成输入拆成可计数的场景预算，并把章卡钩子信号前移到生成输入；
句长不再靠自然语言要求，而交给 style_guard / sentence_merge 闭环。

零第三方依赖。只产出数据与模板，不改章卡正文，除非调用方显式写入。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re

import style_guard
import wordcount

DEFAULT_SIGNALS = {"悬念": "？", "危机": "！", "反转": "竟然/居然",
                   "期待": "……", "收束": "。"}
SCENE_RE = re.compile(r"场景\s*(\d+)\s*[：:]?\s*([^\n]+)", re.U)

# B3 / C067-ITER：结构场景与火花场景分化。只产出差异化指导数据，
# 不改判定、不调用模型、不生成正文。
SCENE_TYPE_MARKERS = {"结构": "structure", "火花": "spark",
                      "structure": "structure", "spark": "spark"}
GUIDE_MODES = {
    "structure": ["显式写明前置/后置/禁止状态，后置条件必须可判定",
                  "场景目标绑定状态转移，完成后立即进入过渡约束检查",
                  "生成侧使用较强结构约束与较低自由度"],
    "spark": ["降低结构约束，只保留人物语气锚点与禁用词表",
              "独立火花评分：情感强度、意象密度、对话张力",
              "不要求本场景完成状态转移，交由相邻结构场景承接"],
    "unknown": ["未标注场景类型：按结构场景兜底，但显式标注未明示",
                "建议作者在场景条目加【结构】或【火花】"],
}


def _load_genre(ledger_dir):
    if not ledger_dir:
        return {}
    fp = os.path.join(ledger_dir, "genre_profile.json")
    if not os.path.exists(fp):
        return {}
    try:
        with io.open(fp, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def hook_signal(hook_type, ledger_dir=""):
    """从题材档案取钩子信号；未标注退回通用默认。"""
    genre = _load_genre(ledger_dir)
    sig = (genre.get("hook_signals") or {}).get(hook_type)
    return sig or DEFAULT_SIGNALS.get(hook_type, "")


def classify_scene(detail):
    """从场景条目文本识别结构/火花；无标记为 unknown，不猜测。"""
    s = str(detail or "")
    for mark, kind in SCENE_TYPE_MARKERS.items():
        if mark in s:
            return kind
    return "unknown"


def classify_scenes(scenes):
    return [{"no": int(s.get("no") or 0), "detail": s.get("detail") or "",
             "type": classify_scene(s.get("detail"))}
            for s in (scenes or []) if isinstance(s, dict)]


def guidance_for(kind):
    return list(GUIDE_MODES.get(kind or "unknown", GUIDE_MODES["unknown"]))


def write_guidance(out_dir, chapter_no, scenes):
    """仅在有显式场景类型时落差异化指导文件；无标注返回空串。

    独立文件而非改写既有 guide_C*_G*.md：冻结的采样指导产物不受影响。
    """
    typed = [s for s in (scenes or []) if s.get("type") != "unknown"]
    if not typed or not out_dir:
        return ""
    lines = ["# 第%d章 场景类型差异化指导（B3）" % int(chapter_no or 0), "",
             "> 只提供生成约束差异，不生成正文、不新增门禁。未标注场景按结构兜底。", ""]
    for s in typed:
        lines.append("## 场景%d（%s）" % (s["no"], s["type"]))
        lines.append("- 条目：%s" % s["detail"])
        for item in guidance_for(s["type"]):
            lines.append("- %s" % item)
        lines.append("")
    os.makedirs(out_dir, exist_ok=True)
    fp = os.path.join(out_dir, "guide_scenetype_C%03d.md" % int(chapter_no or 0))
    with io.open(fp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return fp


def parse_card(card_text, chapter_no, ledger_dir=""):
    """返回本章预算、钩子类型、钩子信号、场景列表、句长目标。"""
    block, status = style_guard.expected_hook, "raw"
    # 复用 outline_slice 的按章切片口径；失败时退回整份文本（单章卡）。
    try:
        from outline_slice import slice_chapter
        text, status = slice_chapter(card_text or "", chapter_no)
    except (ImportError, ValueError):
        text = card_text or ""
    hook_type = ""
    m = re.search(r"章末钩子[^\n]{0,6}[（(]\s*([^）)]{2,8})\s*[）)]", text)
    if m:
        hook_type = m.group(1).strip()
    else:
        m2 = re.search(r"章末钩子[^\n：:]*[：:]\s*([^\n，。]{2,8})", text)
        if m2:
            hook_type = m2.group(1).strip()

    budget = wordcount.parse_budget(card_text, chapter_no) or {}
    scenes = []
    bm = re.search(r"场景预算v3[^\n]*?[：:]([^\n]+)", text.replace("**", ""))
    if bm:
        raw = bm.group(1)
        total_match = re.search(r"(\d{3,6})\s*字符", raw)
        if total_match:
            budget.setdefault("target", int(total_match.group(1)))
        # 一行多场景用分号分隔；不能在第一个场景处贪婪吃到行尾。
        for part in re.split(r"[；;]", raw):
            sm = re.match(r"\s*场景\s*(\d+)\s*[：:]?\s*(.+)$", part.strip())
            if sm:
                scenes.append({"no": int(sm.group(1)), "detail": sm.group(2).strip()})
    if not scenes:
        for sm in SCENE_RE.finditer(text):
            scenes.append({"no": int(sm.group(1)), "detail": sm.group(2).strip()})

    genre = _load_genre(ledger_dir)
    style_target = (genre.get("style_targets") or {}).get("sentence_p50") or 0
    prof = style_guard.load_profile(ledger_dir) or {}
    target_p50 = (prof.get("sentence_chars") or {}).get("p50") or style_target
    return {
        "chapter": chapter_no,
        "slice_status": status,
        "hook_type": hook_type,
        "hook_signal": hook_signal(hook_type, ledger_dir),
        "target_chars": budget.get("target", 0),
        "min_chars": budget.get("min", 0),
        "max_chars": budget.get("max", 0),
        "scenes": scenes,
        "sentence_p50_target": target_p50,
    }


def check_card(card_text, chapter_no, ledger_dir=""):
    """检查章卡是否具备 v3 预算与钩子信号；返回 warning 列表。"""
    info = parse_card(card_text, chapter_no, ledger_dir)
    out = []
    if not info["scenes"]:
        out.append("第%d章缺「场景预算v3」场景条目" % chapter_no)
    if info["hook_type"] and not info["hook_signal"]:
        out.append("第%d章钩子类型「%s」无信号映射" % (
            chapter_no, info["hook_type"]))
    m = re.search(r"章末钩子[^\n]*[：:]\s*([^\n]+)",
                  (card_text or "").split("第 %d 章" % chapter_no)[-1])
    hook_text = m.group(1) if m else ""
    sig = info["hook_signal"]
    if sig and hook_text and not any(x in hook_text for x in sig.split("/")):
        out.append("第%d章章卡钩子文本未含信号「%s」（前置检查）" % (
            chapter_no, sig))
    return out


def render(chapter_no, target_chars, scenes, hook_type="", hook_signal_text="",
           sentence_p50=0):
    """生成可粘贴到章卡的场景预算 v3 文本块。"""
    lines = ["- **场景预算v3**：总目标 %d 字符%s" % (
        target_chars, ("；句长p50目标 %d" % sentence_p50) if sentence_p50 else "")]
    for idx, scene in enumerate(scenes, 1):
        detail = scene.get("detail") if isinstance(scene, dict) else str(scene)
        lines.append("  - 场景%d：%s" % (idx, detail or "待填写"))
    if hook_type:
        lines.append("- **钩子信号**：%s=%s" % (
            hook_type, hook_signal_text or DEFAULT_SIGNALS.get(hook_type, "待填写")))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("parse", help="解析本章场景预算与钩子信号")
    p.add_argument("--card", required=True)
    p.add_argument("--chapter-no", type=int, default=1)
    p.add_argument("--ledger-dir", default="")
    p.add_argument("--out", default="")
    c = sub.add_parser("check", help="检查章卡 v3 预算与钩子信号")
    c.add_argument("--card", required=True)
    c.add_argument("--chapter-no", type=int, default=1)
    c.add_argument("--ledger-dir", default="")
    t = sub.add_parser("template", help="输出场景预算 v3 模板")
    t.add_argument("--chapter-no", type=int, default=1)
    t.add_argument("--chars", type=int, default=2500)
    t.add_argument("--scenes", type=int, default=4)
    t.add_argument("--hook", default="")
    t.add_argument("--hook-signal", default="")
    t.add_argument("--sentence-p50", type=int, default=0)
    args = ap.parse_args()
    if args.cmd == "parse":
        with io.open(args.card, encoding="utf-8-sig") as f:
            card = f.read()
        info = parse_card(card, args.chapter_no, args.ledger_dir)
        text = json.dumps(info, ensure_ascii=False, indent=2)
        if args.out:
            io.open(args.out, "w", encoding="utf-8").write(text)
        print(text)
    elif args.cmd == "check":
        with io.open(args.card, encoding="utf-8-sig") as f:
            card = f.read()
        errs = check_card(card, args.chapter_no, args.ledger_dir)
        print("场景预算v3：" + ("通过" if not errs else "；".join(errs)))
    elif args.cmd == "template":
        scenes = [{"detail": "目标 600 字符｜动作锚点2｜对白2轮｜感官1｜结束状态待填"}
                  for _ in range(max(1, args.scenes))]
        print(render(args.chapter_no, args.chars, scenes, args.hook,
                     args.hook_signal, args.sentence_p50))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
