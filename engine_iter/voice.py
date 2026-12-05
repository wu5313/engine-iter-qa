# -*- coding: utf-8 -*-
"""voice.py — 对白声音指纹（零第三方依赖）

解决的问题：群像小说的通病是"所有人说话一个腔调"。原有 character 表有
「习惯细节」但没有语言特征，也没有任何检测。

做法（不建静态表，全部从正文动态提取）：
1. 抽取对白：中文引号内的文本
2. 归属说话人：对白前后窗口内匹配「已登记姓名 + 说/道/问/答/笑/喝」
3. 构建词袋，计算两两人物的余弦相似度
4. 相似度过高 → 两人说话腔调趋同；某人物对白过少 → 无法判定

判定阈值（可调）：
- 相似度 ≥ 0.85 且双方各 ≥ 5 句 → warning（腔调趋同）
- 相似度 ≥ 0.92 → critical（几乎同一人）
- 单侧对白 < 5 句 → info（样本不足，不下结论）
样本门槛只设一处：MIN_COMPARE_LINES，避免文档写 5、实现写 3 的口径漂移。

边界：只查字面用词分布，不判语气/节奏；方言、时代用语差异会被视为"不像"。
"""
import glob
import math
import os
import re
from collections import Counter

QUOTE_RE = re.compile(r"[「“\"]([^」”\"]{2,200})[」”\"]")
SPEECH_VERBS = "说道问答笑喝骂吼叫喊嚷叹嘟囔冷笑低声道"
DEFAULT_THRESHOLD = 0.85
MIN_COMPARE_LINES = 5


def _chapters(body_dir):
    out = []
    for fp in sorted(glob.glob(os.path.join(body_dir, "第*章*.md"))):
        m = re.search(r"第(\d+)章", os.path.basename(fp))
        if m:
            out.append((int(m.group(1)), fp))
    return out


def _speaker_in(seg, names):
    """在片段里找「姓名 + 言语动词」，返回命中的姓名集合。"""
    hits = set()
    if not seg:
        return hits
    for n in names:
        if re.search(re.escape(n) + r"[^，。！？\n]{0,4}[%s]" % SPEECH_VERBS, seg):
            hits.add(n)
    return hits


def _attribute(text, quotes, names):
    """把每句对白归属到说话人。返回 {name: [quote, ...]}。

    归属优先级：前向窗口（「X说：……」，最常见）> 后向窗口（「……。」X说，倒装）。
    前向有唯一命中即采用，绝不把前后窗口合并判断——否则下一句的说话人
    会污染本句归属，导致大量对白被判为歧义而丢弃。
    """
    buckets = {}
    for m in quotes:
        q = m.group(1)
        start, end = m.span()
        before = text[max(0, start - 24):start]
        hits = _speaker_in(before, names)
        if len(hits) != 1:
            after = text[end:end + 12]
            hits2 = _speaker_in(after, names)
            hits = hits2 if len(hits2) == 1 else set()
        if len(hits) == 1:
            buckets.setdefault(next(iter(hits)), []).append(q)
    return buckets


def _tokens(s):
    """粗分词：二字滑窗 + 标点/虚词剔除。零依赖下比单字更有区分度。"""
    s = re.sub(r"[\s，。！？、；：…—「」“”\"'（）()]", "", s)
    stop = set("的了是在有和与就不都也又要这那你我他她它什么怎为所如果但而却已经过着得地")
    out = []
    for i in range(len(s) - 1):
        bg = s[i:i + 2]
        if bg[0] in stop or bg[1] in stop:
            continue
        out.append(bg)
    return out


def _cosine(a, b):
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    num = sum(a[k] * b[k] for k in common)
    da = math.sqrt(sum(v * v for v in a.values()))
    db = math.sqrt(sum(v * v for v in b.values()))
    return num / (da * db) if da and db else 0.0


def analyze(body_dir, names, threshold=DEFAULT_THRESHOLD):
    """返回 (指纹表, 发现列表)。"""
    chapters = _chapters(body_dir)
    agg = {}
    for _ch, fp in chapters:
        try:
            text = open(fp, encoding="utf-8-sig").read()
        except OSError:
            continue
        for who, quotes in _attribute(text, QUOTE_RE.finditer(text), names).items():
            agg.setdefault(who, []).extend(quotes)

    profiles = {}
    for who, quotes in agg.items():
        cnt = Counter()
        for q in quotes:
            cnt.update(_tokens(q))
        total = sum(cnt.values())
        profiles[who] = {
            "lines": len(quotes),
            "avg_len": round(sum(len(q) for q in quotes) / len(quotes), 1) if quotes else 0,
            "bag": cnt,
            "top": [w for w, _ in cnt.most_common(5)],
            "share": round(total / max(1, len(quotes)), 1),
        }

    findings = []
    who_list = [w for w in profiles if profiles[w]["lines"] >= MIN_COMPARE_LINES]
    for i in range(len(who_list)):
        for j in range(i + 1, len(who_list)):
            a, b = who_list[i], who_list[j]
            pa, pb = profiles[a], profiles[b]
            sim = _cosine(pa["bag"], pb["bag"])
            if sim < threshold:
                continue
            sev = "critical" if sim >= 0.92 else "warning"
            findings.append({
                "expert": "VOICE", "severity": sev,
                "title": "对白腔调趋同：%s 与 %s 相似度 %.2f" % (a, b, sim),
                "detail": "两人对白用词高度重合，读者难以凭说话方式区分；"
                          "建议为其中一人加入口头禅、句长习惯或专业词汇",
                "evidence": "对白词袋：%s / %s（各 %d / %d 句）" % (
                    "/".join(pa["top"][:3]), "/".join(pb["top"][:3]),
                    pa["lines"], pb["lines"]),
            })
    for who, p in profiles.items():
        if p["lines"] < MIN_COMPARE_LINES:
            findings.append({
                "expert": "VOICE", "severity": "info",
                "title": "%s 对白仅 %d 句，不足以判定声音指纹" % (who, p["lines"]),
                "detail": "样本不足时不做相似度结论，避免误判",
                "evidence": "voice 统计",
            })
    return profiles, findings


def extract_speakers(body_dir, min_count=3):
    """从正文的「X说/道/问」模式提取说话人，无需台账。

    比全局人名提取更精准：只收真正发过言的人，且要求首字为常见姓氏
    （排除「立刻回」「手知」这类短语），并过滤势力/器物后缀。
    """
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from experts import SURNAMES
    from naming_tool import is_plausible_name
    BAD_SUFFIX = ("家", "宗", "门", "派", "会", "盟", "剑", "刀", "牌", "印", "簿")
    BAD_CHARS = set("没不未别莫勿很太都也就还又才只被把让给对从向到在是有和与")
    pat = re.compile(r"([\u4e00-\u9fa5]{2,3})(?:说|道|问|答|笑道|冷笑|喝道|低声道)")
    cnt = Counter()
    for _ch, fp in _chapters(body_dir):
        try:
            text = open(fp, encoding="utf-8-sig").read()
        except OSError:
            continue
        for m in pat.finditer(text):
            n = m.group(1)
            if n.endswith(BAD_SUFFIX) or any(c in BAD_CHARS for c in n):
                continue
            if n[0] not in SURNAMES:
                continue          # 非姓氏开头 → 短语而非人名
            if not is_plausible_name(n):
                continue
            cnt[n] += 1
    return [n for n, c in cnt.most_common() if c >= min_count]


def main():
    import argparse
    import json
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from ledger import Ledger
    ap = argparse.ArgumentParser()
    ap.add_argument("--body-dir", required=True)
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    args = ap.parse_args()
    names = [r.get("姓名", "") for r in Ledger(args.ledger_dir).load("character")
             if r.get("姓名")]
    profiles, findings = analyze(args.body_dir, names, args.threshold)
    print("对白归属：%d 人 ｜ 发现 %d 条" % (len(profiles), len(findings)))
    for who, p in sorted(profiles.items(), key=lambda x: -x[1]["lines"]):
        print("  %-6s %3d 句  均长 %.1f  高频：%s" % (
            who, p["lines"], p["avg_len"], "/".join(p["top"][:3])))
    for x in findings:
        if x["severity"] != "info":
            print("  [%s] %s" % (x["severity"], x["title"]))


if __name__ == "__main__":
    main()
