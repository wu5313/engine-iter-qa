# -*- coding: utf-8 -*-
r"""C042：生成稿 → C038 句级 → C037 段级 → 发布门禁复核（零依赖）。

目的：在重测节奏指令前，先用确定性修复器清掉基线 R3/R4/R5/R7，
消除 C041 的「已有违规」混杂变量。C037/C038 只改标点与段落结构，
不改汉字、不改事实；字数由 count_chars 复核，不达标 fail-closed。

顺序：C038 sentence_balance → C037 paragraph_balance → 复核，联合迭代至收敛。
C042 修正：两修复器经标点耦合互相破坏（C037 切句会把 C038 修好的 s50 拉回
越界），单趟串联不保证收敛，改为最多 MAX_ROUNDS 轮闭环；不收敛即 fail-closed。
"""
from __future__ import unicode_literals

import io
import json
import os
import sys

ENGINE = r"D:\MoE-AI\engine"
sys.path.insert(0, ENGINE)

import release_gate as rg  # noqa: E402
import wordcount as wc  # noqa: E402
import paragraph_balance as pb  # noqa: E402
import sentence_balance as sb  # noqa: E402

CRITICAL = ("R1", "R3", "R4", "R5", "R7")
# C037 负责的结构规则：C038 不得引入，C037 自身更不得引入。
# R5 例外——它与 R7 通过标点耦合，中间态波动属预期，由下一轮 C038 收回。
STRUCTURAL = ("R3", "R4", "R7")
MAX_ROUNDS = 4
LO, HI = 1400, 1600
CFG = {"quality_rules": {"release_gate": {"enabled": True},
                         "wordcount": {"enabled": True}}}


class CleanError(Exception):
    """fail-closed：无法清干净、字数越界或汉字不守恒。"""
    pass


def rules(body, card_text, ledger_dir, chapter_no=1):
    fs = rg.check(body, card_text, chapter_no, CFG, ledger_dir)
    fs += wc.check_chapter(body, card_text, chapter_no, CFG)
    return [f["title"].split("]")[0].strip("[") for f in fs]


def clean(body, card_text, ledger_dir, cfg=None):
    """返回 (clean_body, report)；无法达标抛 CleanError。

    C042 修正（共因失效）：C038 提 s50 靠合并短句，C037 修 R7 靠切句，
    两者经标点耦合互相破坏。pair5 实测单趟串联把 s50 从 21.0 拉回 16.0，
    R5 复活。改为联合迭代闭环 C038→C037→复核，直到零 critical 或
    MAX_ROUNDS 上限；pair5 实测 2 轮收敛。
    """
    cfg = cfg or CFG
    before_rules = rules(body, card_text, ledger_dir)
    han_before = wc.count_han(body)
    chars_before = wc.count_chars(body)

    cur = body
    trace = []
    s_changes, p_changes = [], []
    rounds = 0
    for rnd in range(1, MAX_ROUNDS + 1):
        rounds = rnd
        try:
            s_body, s_changes = sb.rebalance_sentence(cur, ledger_dir, cfg)
        except sb.BalanceError as ex:
            raise CleanError("第%d轮 C038 句级修复失败：%s" % (rnd, ex))
        try:
            p_body, p_changes = pb.rebalance(s_body, ledger_dir, cfg)
        except pb.BalanceError as ex:
            raise CleanError("第%d轮 C037 段级修复失败：%s" % (rnd, ex))

        s_set = set(rules(s_body, card_text, ledger_dir)) & set(CRITICAL)
        p_set = set(rules(p_body, card_text, ledger_dir)) & set(CRITICAL)
        new_structural = sorted((p_set - s_set) & set(STRUCTURAL))
        if new_structural:
            raise CleanError("第%d轮 C037 新增结构违规：%s" % (rnd, new_structural))

        trace.append({"round": rnd,
                      "sentence_changes": len(s_changes),
                      "paragraph_changes": len(p_changes),
                      "critical": sorted(p_set),
                      "s50": sb._p50(p_body)})
        cur = p_body
        if not p_set:
            break
    else:
        raise CleanError("联合修复 %d 轮未收敛：%s"
                         % (MAX_ROUNDS, trace[-1]["critical"] if trace else []))

    after_rules = rules(cur, card_text, ledger_dir)
    left = sorted(set(after_rules) & set(CRITICAL))
    if left:
        raise CleanError("仍有 critical：%s" % left)

    han_after = wc.count_han(cur)
    chars_after = wc.count_chars(cur)
    if han_after != han_before:
        raise CleanError("汉字不守恒：%d → %d" % (han_before, han_after))
    if not (LO <= chars_after <= HI):
        raise CleanError("字数越界：%d → %d" % (chars_before, chars_after))

    return cur, {
        "before_rules": before_rules,
        "after_rules": after_rules,
        "sentence_changes": s_changes,
        "paragraph_changes": p_changes,
        "rounds": rounds,
        "trace": trace,
        "han_before": han_before,
        "han_after": han_after,
        "chars_before": chars_before,
        "chars_after": chars_after,
        "clean_ok": True,
    }


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--card", required=True)
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--report", help="可选：changes JSON 输出路径")
    args = ap.parse_args()
    with io.open(args.input, encoding="utf-8-sig") as f:
        body = f.read()
    with io.open(args.card, encoding="utf-8-sig") as f:
        card = f.read()
    try:
        out, rep = clean(body, card, args.ledger_dir)
    except CleanError as ex:
        raise SystemExit("[fail-closed] %s" % ex)
    with io.open(args.output, "w", encoding="utf-8") as f:
        f.write(out)
    if args.report:
        with io.open(args.report, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)
    print("[c042_clean] %s -> %s 规则 %s -> %s 字数 %d -> %d"
          % (args.input, args.output, rep["before_rules"] or "无",
             rep["after_rules"] or "无", rep["chars_before"], rep["chars_after"]))


if __name__ == "__main__":
    main()
