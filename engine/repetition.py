# -*- coding: utf-8 -*-
"""repetition.py — 重复表达检测（零第三方依赖）

解决的问题：教程库 11_010「表达重复、信息密度低」——同一段意思反复讲、
靠重复动作与心理活动拖字数。这是唯一能自动化检测该类问题的手段。

两类检测，误报率不同：
1. 章内完全重复句 → critical（零误报：同章写两遍必是错误）
2. 跨章高频短语 → warning（可能是有意复现，需白名单与频次上限管理）

白名单机制解决「核心意象本应重复」的反例：
- 在 config.repetition.whitelist 登记的台词/短语不受跨章告警
- 但受 max_repeat_chapters 约束——「计划出现3次实际12次」属复现失控，仍告警

用法：
  python repetition.py chapter --file 第0040章.md
  python repetition.py corpus --body-dir <正文目录> [--config config.json]
"""
import argparse
import glob
import json
import os
import re
import sys  # main() 在模块级调用 sys.exit；此前仅在 __main__ 块内 import，
           # 导致 as-library 调用（调用方未预 import sys）抛 NameError
from collections import defaultdict

PUNCT = "[。！？，、；：“”‘’（）《》\\s…—\\-]"


def _read(fp):
    with open(fp, encoding="utf-8-sig") as f:
        return f.read()


def _sentences(text, min_len=12):
    """按句末标点切句，返回 >=min_len 的句子。"""
    out = []
    for s in re.split(r"[。！？\n]", text):
        s = re.sub(PUNCT, "", s).strip()
        if len(s) >= min_len:
            out.append(s)
    return out


def _ngrams(text, n=8):
    """提取 n 字短语（跳过含标点者）。"""
    clean = re.sub(r"\s", "", text)
    out = set()
    for i in range(len(clean) - n + 1):
        g = clean[i:i + n]
        if not re.search(PUNCT, g):
            out.add(g)
    return out


def _load_cfg(config_path):
    try:
        cfg = json.load(open(config_path, encoding="utf-8"))
        return cfg.get("repetition", {})
    except (OSError, ValueError):
        return {}


def check_text(text, config_path="config.json", label="本章", config=None):
    """章内完全重复句检测（直接传文本，供 E1 专家调用）。

    config 优先于 config_path：专家已持有引擎配置，不应再按相对路径读盘，
    否则行为会随进程 cwd 漂移（同目录放了另一份 config.json 就漏检）。
    """
    rc = (config or {}).get("repetition") if config else _load_cfg(config_path)
    min_len = rc.get("min_sentence_chars", 12)
    # whitelist 原只在跨章 check_corpus 生效，章内 E1 完全忽略——配置写了却不生效，
    # 属"写了不调用"型静默失效。诗词/口号的有意复现因此被误判为 critical。
    # 与跨章同口径：白名单按去标点后的句子精确匹配，不做模糊放行。
    whitelist = set(rc.get("whitelist") or [])
    sents = [s for s in _sentences(text or "", min_len) if s not in whitelist]
    seen = defaultdict(int)
    for s in sents:
        seen[s] += 1
    findings = []
    for s, n in sorted(seen.items(), key=lambda x: -x[1]):
        if n < 2:
            continue
        findings.append({
            "severity": "critical",
            "title": "同章完全重复句出现 %d 次" % n,
            "detail": s[:50],
            "evidence": label,
        })
    return findings


def check_chapter(fp, config_path="config.json"):
    """章内完全重复句检测（传文件路径）。"""
    return check_text(_read(fp), config_path, os.path.basename(fp))


def check_corpus(body_dir, config_path="config.json", pattern="第*章_*.md"):
    """跨章高频短语 + 白名单频次上限检测。"""
    rc = _load_cfg(config_path)
    ngram = rc.get("ngram_size", 8)
    warn_chapters = rc.get("warn_chapter_count", 6)
    whitelist = rc.get("whitelist", [])
    max_repeat = rc.get("max_repeat_chapters", 3)
    exclude_chars = rc.get("exclude_phrases", [])

    phrase_chapters = defaultdict(set)
    files = sorted(glob.glob(os.path.join(body_dir, pattern)))
    chapter_of = {}
    for fp in files:
        m = re.search(r"第(\d+)章", os.path.basename(fp))
        if not m:
            continue
        ch = int(m.group(1))
        chapter_of[fp] = ch
        for g in _ngrams(_read(fp), ngram):
            phrase_chapters[g].add(ch)

    findings = []
    # 白名单频次上限：登记过的短语允许复现，但不得超上限
    for w in whitelist:
        chs = set()
        for g, cs in phrase_chapters.items():
            if w in g or g in w:
                chs |= cs
        if len(chs) > max_repeat:
            findings.append({
                "severity": "warning",
                "title": "核心台词「%s」复现 %d 章，超上限 %d" % (w, len(chs), max_repeat),
                "detail": "有意复现需受预算约束；超标会稀释分量",
                "evidence": ",".join(map(str, sorted(chs)[:12])),
            })
    # 跨章高频短语：非白名单、非排除项
    ranked = []
    for g, cs in phrase_chapters.items():
        if len(cs) < warn_chapters:
            continue
        if any(w in g or g in w for w in whitelist):
            continue
        if any(e in g or g in e for e in exclude_chars):
            continue
        ranked.append((len(cs), g))
    ranked.sort(key=lambda x: (-x[0], x[1]))
    # 去除互相重叠的 n-gram：同一批章节覆盖同一句不同切片时只报最长的那条
    reported_chapter_sets = []
    for cnt, g in ranked:
        cs = phrase_chapters[g]
        if any(len(cs & prev) >= max(3, len(cs) * 0.7) for prev in reported_chapter_sets):
            continue
        reported_chapter_sets.append(set(cs))
        findings.append({
            "severity": "warning",
            "title": "短语「%s」跨 %d 章复现" % (g, cnt),
            "detail": "可能是无意识的反应/动作程式化，也可能是有意意象",
            "evidence": ",".join(map(str, sorted(phrase_chapters[g])[:12])),
        })
    return findings


def report(findings, title="重复表达检测报告"):
    sev = {"critical": "🔴 拦截", "warning": "🟡 警告"}
    lines = ["# %s" % title, "",
             "- 发现 %d ｜ 拦截 %d" % (
                 len(findings), sum(1 for x in findings if x["severity"] == "critical")), "",
             "| 级别 | 发现 | 证据 |", "|---|---|---|"]
    for x in findings:
        lines.append("| %s | %s%s | %s |" % (
            sev.get(x["severity"], x["severity"]), x["title"],
            ("；" + x["detail"]) if x.get("detail") else "", x.get("evidence", "")))
    if not findings:
        lines.append("| — | 无发现 | — |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["chapter", "corpus"])
    ap.add_argument("--file", help="chapter：单章文件")
    ap.add_argument("--body-dir", help="corpus：正文目录")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--out", help="报告输出路径")
    args = ap.parse_args()

    if args.action == "chapter":
        if not args.file:
            ap.error("chapter 需要 --file")
        fs = check_chapter(args.file, args.config)
    else:
        if not args.body_dir:
            ap.error("corpus 需要 --body-dir")
        fs = check_corpus(args.body_dir, args.config)
    text = report(fs)
    print(text)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    from report import exit_code
    sys.exit(exit_code(fs))


if __name__ == "__main__":
    main()
