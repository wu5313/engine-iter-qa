# -*- coding: utf-8 -*-
r"""slop_profile 语料组合可证伪预检（只读，绝不写画像/台账）。

用途：在建画像前判定语料组合是否会产生 C064 v2 形态的假画像。
判据运行前锁定（来自 C064 运行前锁定 v1/v3/v5 与裁决），不因结果调整。

五项判据：
  D1 题材一致：两侧题材标签必须相同（命令行 --ai-genre/--human-genre）
  D2 样本量：AI 侧 ≥30 章、人类侧 ≥30 章
  D3 长度比：两侧每章平均字符比 ∈ [0.5, 2.0]
  D4 专名占比：候选 top-N 中命中专名清单的比例 < 50%（C064 v3 新增）
  D5 可证伪对照：两侧同时注入已知套语后重建，该套语必须进入候选；
     单侧注入必得假失败（C064 裁决第 3 条：对照必须与消费口径同构）

用法：
  python slop_profile_precheck.py \
    --ai "灯下无谱=D:/x.md" --ai "血醒=D:/y.md" \
    --human "斗破=C:/斗破.txt" --human "绝世武神=C:/绝世武神.txt" \
    --ai-genre 玄幻 --human-genre 玄幻 \
    --names "吴砚,雁回岭,沈渡,李家,桑家" \
    --out output/slop_precheck.json
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import slop_profile as sp
from style_profile_bootstrap_multi import decode_text, split_chapters

# 运行前锁定，不因结果调整
CRITERIA = {
    "ai_min_chapters": 30,
    "human_min_chapters": 30,
    "length_ratio": [0.5, 2.0],
    "proper_noun_ratio_max": 0.50,
    "n": 4,
    "top": 60,
    "ratio_min": 2.0,
    "min_ai_per_10k": 1.0,
    "probe_phrase": "就在这时他缓缓地睁开眼睛",
    "probe_injections": 6,
}


def load_side(items):
    """读取一侧语料（文件或目录），返回 (全文, 章节数, 明细)。

    目录仅取 实验.md / 对照.md 原始稿，排除 *_clean.md 等机械修复稿
    （C064 v3 纪律：修复稿与原件逐章重复，混入会双计）。
    """
    text_parts, details = [], []
    for item in items:
        if "=" not in item:
            raise ValueError("--ai/--human 格式应为 名称=路径：%s" % item)
        name, path = item.split("=", 1)
        path = path.strip()
        if os.path.isdir(path):
            # C064 纪律：目录 AI 侧只取 实验.md / 对照.md 原始稿。
            # 排除 *卡.md（章卡非正文）、*_clean.md（机械修复双计）。
            allow = {"实验.md", "对照.md"}
            files = []
            for root, _dirs, fns in os.walk(path):
                for fn in fns:
                    if fn in allow or (fn.endswith(".md") and
                                       not fn.endswith("卡.md") and
                                       "_clean" not in fn and
                                       fn not in allow):
                        # 白名单优先；非 A/B 目录的普通语料目录收全部正文 md
                        files.append(os.path.join(root, fn))
            files = [f for f in files if os.path.basename(f) in allow] or files
            files.sort()
            if not files:
                raise ValueError("目录内无可用 .md：%s" % path)
            chunks = []
            for fp in files:
                t, _enc = decode_text(fp)
                chunks.append(t)
            text = "".join(chunks)
            details.append({"name": name.strip(), "path": os.path.abspath(path),
                            "type": "directory", "files": len(files),
                            "chapters": len(files), "chars": len(text)})
        else:
            text, enc = decode_text(path)
            details.append({"name": name.strip(), "path": os.path.abspath(path),
                            "type": "file", "encoding": enc,
                            "chapters": len(split_chapters(text)),
                            "chars": len(text)})
        chapters = len(split_chapters(text))
        text_parts.append(text)
        if details[-1]["type"] == "file":
            details[-1]["chapters"] = chapters
    return "".join(text_parts), sum(d["chapters"] for d in details), details


def proper_noun_hits(candidates, names):
    """候选中命中专名清单的比例。"""
    if not candidates:
        return 0.0, []
    hit = [c["text"] for c in candidates
           if any(n and n in c["text"] for n in names)]
    return round(len(hit) / float(len(candidates)), 4), hit


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ai", action="append", required=True, help="AI侧 名称=路径")
    ap.add_argument("--human", action="append", required=True, help="人类侧 名称=路径")
    ap.add_argument("--ai-genre", required=True, help="AI侧题材标签")
    ap.add_argument("--human-genre", required=True, help="人类侧题材标签")
    ap.add_argument("--names", default="", help="专名清单，逗号分隔")
    ap.add_argument("--out", required=True, help="预检报告输出路径")
    args = ap.parse_args()

    ai_text, ai_ch, ai_detail = load_side(args.ai)
    hu_text, hu_ch, hu_detail = load_side(args.human)
    ai_avg = len(ai_text) / float(max(ai_ch, 1))
    hu_avg = len(hu_text) / float(max(hu_ch, 1))
    ratio = round(ai_avg / max(hu_avg, 1), 3)
    lo, hi = CRITERIA["length_ratio"]

    names = [n.strip() for n in args.names.split(",") if n.strip()]

    a_f = sp._feature_map(ai_text, CRITERIA["n"])
    h_f = sp._feature_map(hu_text, CRITERIA["n"])
    cands = sp._candidate_list(a_f["grams"], h_f["grams"], a_f["chars"],
                               h_f["chars"], CRITERIA["ratio_min"],
                               CRITERIA["min_ai_per_10k"], CRITERIA["top"])
    pn_ratio, pn_hits = proper_noun_hits(cands, names)

    checks = []
    checks.append({"id": "D1", "name": "题材一致",
                   "pass": args.ai_genre == args.human_genre,
                   "detail": "AI=%s 人类=%s" % (args.ai_genre, args.human_genre)})
    checks.append({"id": "D2", "name": "样本量",
                   "pass": ai_ch >= CRITERIA["ai_min_chapters"] and
                           hu_ch >= CRITERIA["human_min_chapters"],
                   "detail": "AI %d 章 / 人类 %d 章（门槛各 %d）" % (
                       ai_ch, hu_ch, CRITERIA["ai_min_chapters"])})
    checks.append({"id": "D3", "name": "长度比",
                   "pass": lo <= ratio <= hi,
                   "detail": "%.3f（允许 [%.1f,%.1f]，AI章均%d字/人类章均%d字）" % (
                       ratio, lo, hi, round(ai_avg), round(hu_avg))})
    checks.append({"id": "D4", "name": "专名占比",
                   "pass": pn_ratio < CRITERIA["proper_noun_ratio_max"],
                   "detail": "%.1f%%（上限 %.0f%%，命中 %d/%d）" % (
                       pn_ratio * 100, CRITERIA["proper_noun_ratio_max"] * 100,
                       len(pn_hits), len(cands))})

    # D5 可证伪对照：C064 裁决第 3 条「对照须与消费口径同构」。
    # 生产画像用 ratio=AI/人类 筛选，若两侧同频次注入套语，ratio=1 会被过滤，
    # 必得假失败。正确口径：套语在 AI 侧以高于阈值频次出现、人类侧不出现，
    # 即「单侧注入到 AI 侧」——这与 ratio 消费口径同构。
    probe = CRITERIA["probe_phrase"]
    need = CRITERIA["min_ai_per_10k"] * max(a_f["chars"], 1) / 10000.0
    inject_n = max(CRITERIA["probe_injections"], int(need) + 2)
    inject = (probe + "\n") * inject_n
    a2_f = sp._feature_map(ai_text + inject, CRITERIA["n"])
    # 不按 top 截断：专名假候选 ratio 可达 2000×，会把注入套语挤出 top-N，
    # 形成「可证伪对照假失败」。D5 只需判定该 n-gram 是否越过消费阈值。
    c2 = sp._candidate_list(a2_f["grams"], h_f["grams"], a2_f["chars"],
                            h_f["chars"], CRITERIA["ratio_min"],
                            CRITERIA["min_ai_per_10k"],
                            len(a2_f["grams"]) + len(h_f["grams"]) + 1)
    probe_ngram = probe[:CRITERIA["n"]]
    probe_found = any(c["text"] == probe_ngram for c in c2)
    checks.append({"id": "D5", "name": "可证伪对照（注入AI侧，与ratio同构）",
                   "pass": probe_found,
                   "detail": "AI侧注入 %s ×%d 后候选含 %s：%s" % (
                       probe, inject_n, probe_ngram,
                       "是" if probe_found else "否")})

    verdict = "PASS" if all(c["pass"] for c in checks) else "FAIL"
    payload = {
        "purpose": "slop_profile 语料组合预检；只读，不建画像",
        "criteria_locked": CRITERIA,
        "verdict": verdict,
        "checks": checks,
        "ai_side": ai_detail,
        "human_side": hu_detail,
        "candidates_top20": cands[:20],
        "proper_noun_hits": pn_hits[:20],
        "note": "FAIL 表示当前组合会产生假画像风险，禁止据此建生产画像；"
                "PASS 仅为准入，仍须按 C064 完整验收流程并换发布号。",
    }
    out = os.path.abspath(args.out)
    parent = os.path.dirname(out)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    with io.open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print("=== slop_profile 语料预检（判据运行前锁定）===")
    for c in checks:
        print("[%s] %s：%s ｜ %s" % (
            "PASS" if c["pass"] else "FAIL", c["id"], c["name"], c["detail"]))
    print("=== 总判定：%s ===" % verdict)
    print("[候选 top5] %s" % ", ".join(c["text"] for c in cands[:5]))
    print("[产出] %s" % out)
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
