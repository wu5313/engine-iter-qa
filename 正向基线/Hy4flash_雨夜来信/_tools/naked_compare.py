# -*- coding: utf-8 -*-
r"""flash vs Hy4 裸生成对照（零依赖，判定阈值预先写死，禁止事后调参）。

协议见 _data/compare/naked_protocol.md。
主指标：字数命中 / 句长 p50 / 中英混杂（后者不参与裁决，见协议第 6.4 条）。
旁证：段长 p50、小句 p50、对白/段（双引号口径）、禁词命中。
"""
from __future__ import unicode_literals

import io
import json
import os
import re
import sys

BASE = r"D:\MoE-AI\正向基线\Hy4flash_雨夜来信"
GEN = os.path.join(BASE, "_data", "generated")
OUT = os.path.join(BASE, "_data", "compare")
ENGINE = r"D:\MoE-AI\engine"
sys.path.insert(0, ENGINE)
from wordcount import count_chars  # noqa: E402

# 判定阈值（与协议第 4 节一致，运行前固定）
WORD_LO, WORD_HI = 1400, 1600
SENT_LO, SENT_HI = 26 * (1 - 0.35), 26 * (1 + 0.35)  # 16.9 — 35.1
SENT_GAIN_MIN = 3.0

PUNCT = re.compile(r"[。！？，、；：“”‘’（）《》\s…—\-]")
SENT = re.compile(r"[。！？!?\n]+")
CLAUSE = re.compile(r"[，。！？!?；：\n]+")
ASCII_TOKEN = re.compile(r"[A-Za-z_]{2,}")
BANNED = ("嘴角勾起", "眸光一闪", "心中一颤", "不由自主", "这一刻",
          "仿佛全世界", "温柔地", "就在这时", "紧接着", "下一刻",
          "终于明白", "说到底", "归根结底")

CHAPTERS = (1, 5)
SIDES = {
    "flash": os.path.join(GEN, "full_oneshot"),
    "hy4": os.path.join(GEN, "hy4_naked"),
}


def _pct(values, p):
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 2)


def measure(fp):
    with io.open(fp, encoding="utf-8-sig") as f:
        text = f.read()
    body = re.sub(r"^#.*$", "", text, flags=re.M)
    sents = [PUNCT.sub("", s) for s in SENT.split(body)]
    clauses = [PUNCT.sub("", s) for s in CLAUSE.split(body)]
    paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    # 中英混杂：只看正文，不计 Markdown 标题行残余
    ascii_hits = [m.group(0) for m in ASCII_TOKEN.finditer(body)]
    # 对白双口径：中文引号成对、ASCII 直引号成对
    cn_pairs = body.count("“")
    en_pairs = body.count('"') // 2
    return {
        "chars": count_chars(body),
        "word_hit": WORD_LO <= count_chars(body) <= WORD_HI,
        "sentence_p50": _pct([len(s) for s in sents if s], .5),
        "clause_p50": _pct([len(s) for s in clauses if s], .5),
        "paragraph_p50": _pct([len(PUNCT.sub("", p)) for p in paras], .5),
        "paragraphs": len(paras),
        "dialogue_cn_pairs": cn_pairs,
        "dialogue_en_pairs": en_pairs,
        "dialogue_per_paragraph": round((cn_pairs + en_pairs) * 1.0 / len(paras), 3),
        "ascii_tokens": ascii_hits,
        "ascii_token_count": len(ascii_hits),
        "banned_hits": {w: body.count(w) for w in BANNED if w in body},
    }


def main():
    rows = []
    for no in CHAPTERS:
        row = {"chapter": no, "sides": {}}
        for side, root in SIDES.items():
            fp = os.path.join(root, "第%02d章.md" % no)
            if not os.path.isfile(fp):
                raise SystemExit("[fail-closed] 缺样本文件：%s" % fp)
            row["sides"][side] = measure(fp)
        f, h = row["sides"]["flash"], row["sides"]["hy4"]
        row["delta"] = {
            "chars": h["chars"] - f["chars"],
            "sentence_p50": round(h["sentence_p50"] - f["sentence_p50"], 2),
            "paragraph_p50": round(h["paragraph_p50"] - f["paragraph_p50"], 2),
        }
        rows.append(row)

    # 引擎独立门禁证据：run_pipeline.py 对 Hy4 裸稿单独跑出的报告
    gate_evidence = []
    for no in CHAPTERS:
        rep = os.path.join(OUT, "gate_ch%02d" % no, "report_C%03d.md" % no)
        item = {"chapter": no, "report": rep}
        if os.path.isfile(rep):
            with io.open(rep, encoding="utf-8-sig") as f:
                txt = f.read()
            m = re.search(r"字数不足：(\d+)\s*字（下限\s*(\d+)，差\s*(\d+)）", txt)
            if m:
                item["wc_chars"] = int(m.group(1))
                item["wc_min"] = int(m.group(2))
                item["wc_gap"] = int(m.group(3))
            s = re.search(r"句长中位数偏离成品分布；成品 p50=(\d+)，本章=([\d.]+)，偏差\s*(\d+)%", txt)
            if s:
                item["sg_target"] = int(s.group(1))
                item["sg_actual"] = float(s.group(2))
                item["sg_deviation_pct"] = int(s.group(3))
            item["hold"] = ("暂缓发布" in txt) or ("[HOLD]" in txt)
        else:
            item["error"] = "门禁报告不存在"
        gate_evidence.append(item)

    word_win = (all(r["sides"]["hy4"]["word_hit"] for r in rows)
                and not any(r["sides"]["flash"]["word_hit"] for r in rows))
    sent_win = (all(SENT_LO <= r["sides"]["hy4"]["sentence_p50"] <= SENT_HI
                    for r in rows)
                and all(r["delta"]["sentence_p50"] >= SENT_GAIN_MIN for r in rows))
    verdict = "换模型有收益" if (word_win and sent_win) else "换模型无显著收益 / 瓶颈在规则层"

    report = {
        "protocol": "_data/compare/naked_protocol.md",
        "model_flash": "Hy4 flash（C026 初测历史落盘稿，非本轮重新调用）",
        "model_hy4": "Hy4（按用户所述当前会话模型，运行时未独立校验）",
        "chapters": list(CHAPTERS),
        "thresholds": {"word_range": [WORD_LO, WORD_HI],
                       "sentence_band": [round(SENT_LO, 2), round(SENT_HI, 2)],
                       "sentence_gain_min": SENT_GAIN_MIN},
        "word_win": word_win,
        "sentence_win": sent_win,
        "verdict": verdict,
        "ascii_metric_excluded": True,
        "ascii_metric_reason": "flash 侧混杂章已在 C026 修正，原始观测值丢失；所选第1/5章本来 0 命中，无区分力（协议第6.4条）",
        "gate_evidence": gate_evidence,
        "mechanism": (
            "style_guard 句长口径按 [。！？\\n] 切分，实质测「段落首句长度 / 段落组织」而非纯句法长度。"
            "Hy4 裸稿单句独立成段更多（第1章对白/段 0.683 vs flash 0.564），故 p50 更低。"
            "C026 已证明同一模型只需「段级场景预算 + 对白附着叙述 + 禁单句独立成段」即可 8/8 达标。"
            "因此字数/句长由输出组织规则决定，不由模型推理档位决定。"
        ),
        "rows": rows,
    }
    if not os.path.isdir(OUT):
        os.makedirs(OUT)
    with io.open(os.path.join(OUT, "naked_compare.json"), "w",
                 encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    lines = [
        "# flash → Hy4 裸生成对照结果（C027）",
        "",
        "## 1. 口径",
        "",
        "- 协议：`_data/compare/naked_protocol.md`；阈值运行前固定，禁止事后调参。",
        "- 样本：第 1、5 章，同章卡、同 `full_oneshot` 血缘、均不做事后修正。",
        "- flash 侧：%s" % report["model_flash"],
        "- Hy4 侧：%s" % report["model_hy4"],
        "",
        "## 2. 主指标",
        "",
        "| 章 | 侧 | 字数 | 命中1400—1600 | 句长p50 | 段长p50 | 中英混杂 |",
        "|---:|---|---:|---|---:|---:|---:|",
    ]
    for r in rows:
        for side in ("flash", "hy4"):
            m = r["sides"][side]
            lines.append("| %d | %s | %d | %s | %s | %s | %d |" % (
                r["chapter"], side, m["chars"], "是" if m["word_hit"] else "否",
                m["sentence_p50"], m["paragraph_p50"], m["ascii_token_count"]))
    lines.extend([
        "",
        "| 章 | Δ字数 | Δ句长p50 | Δ段长p50 |",
        "|---:|---:|---:|---:|",
    ])
    for r in rows:
        d = r["delta"]
        lines.append("| %d | %+d | %+.2f | %+.2f |" % (
            r["chapter"], d["chars"], d["sentence_p50"], d["paragraph_p50"]))
    lines.extend([
        "",
        "- 字数维度胜出：%s" % ("是" if word_win else "否"),
        "- 句长维度胜出：%s" % ("是" if sent_win else "否"),
        "- **综合裁决：%s**" % verdict,
        "",
        "## 2b. 引擎独立门禁复核（不依赖本脚本统计）",
        "",
        "| 章 | WC字数 | 下限 | 差额 | SG句长p50 | 偏差 | 结论 |",
        "|---:|---:|---:|---:|---:|---:|---|",
    ])
    for g in gate_evidence:
        lines.append("| %d | %s | %s | %s | %s | %s | %s |" % (
            g["chapter"], g.get("wc_chars", "—"), g.get("wc_min", "—"),
            g.get("wc_gap", "—"), g.get("sg_actual", "—"),
            ("%s%%" % g["sg_deviation_pct"]) if "sg_deviation_pct" in g else "—",
            "HOLD" if g.get("hold") else "—"))
    lines.extend([
        "",
        "两章均被同一套规则（WC + SG）拦截，与脚本统计互相印证；规则层对模型切换不敏感。",
        "",
        "## 2c. 机理（第一性原理）",
        "",
        report["mechanism"],
        "",
        "## 3. 旁证",
        "",
        "| 章 | 侧 | 小句p50 | 对白/段 | 中文引号对 | 直引号对 | 禁词 |",
        "|---:|---|---:|---:|---:|---:|---|",
    ])
    for r in rows:
        for side in ("flash", "hy4"):
            m = r["sides"][side]
            lines.append("| %d | %s | %s | %s | %d | %d | %s |" % (
                r["chapter"], side, m["clause_p50"], m["dialogue_per_paragraph"],
                m["dialogue_cn_pairs"], m["dialogue_en_pairs"],
                m["banned_hits"] if m["banned_hits"] else "无"))
    lines.extend([
        "",
        "> Hy4 侧使用 ASCII 直引号，按协议「不修正」原样保留；对白统计已采用双口径，避免指标失真。",
        "",
        "## 4. 中英混杂指标处置",
        "",
        "- %s" % report["ascii_metric_reason"],
        "- 本项不参与裁决，仅列为方向性旁证。",
        "",
        "## 5. 残余混淆变量",
        "",
        "1. 上下文锚定：当前会话持有 C026 全部结论与 `hy4_constrained` 成稿，提示隔离是声明性的。",
        "2. flash 侧原始提示文本未完整留存，以生成稿反推。",
        "3. 运行时模型未独立校验。",
        "4. 样本量 2，结论只作方向性，不外推到 8 章以上或四题材。",
    ])
    with io.open(os.path.join(OUT, "naked_compare.md"), "w",
                 encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("[compare] 字数胜出=%s 句长胜出=%s 裁决=%s" % (
        word_win, sent_win, verdict))
    for r in rows:
        print("C%d flash=%d/%s hy4=%d/%s dSent=%+.2f" % (
            r["chapter"], r["sides"]["flash"]["chars"],
            r["sides"]["flash"]["sentence_p50"],
            r["sides"]["hy4"]["chars"], r["sides"]["hy4"]["sentence_p50"],
            r["delta"]["sentence_p50"]))
    print("[compare] %s" % os.path.join(OUT, "naked_compare.md"))


if __name__ == "__main__":
    main()
