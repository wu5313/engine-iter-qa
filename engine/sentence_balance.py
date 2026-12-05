# -*- coding: utf-8 -*-
r"""句级平衡修复器（C038，零依赖）——R5 句长 + R1 字数超标/虚高。

与 C037 paragraph_balance（R4/R7 段落分布）互补，本模块处理句级与字数维度：

R5 句长 p50（critical）：
- 偏低 → 相邻短句合并（句末标点改逗号，只改结构不改汉字）
- 偏高 → 长句在逗号处拆分（逗号改句末标点）
- 受三约束：汉字比 >= han_min_ratio（防"标点凑数"）、不引 R3/R4/R7、幂等

R1 字数（wordcount）：
- 超标（warning）→ 只删可判定的重复句；无可删则报"需人工定夺"，不擅删
- 不足（critical）→ 不修：无确定性来源可补字，强补即注水（E1/repetition 会拦）
  输出精确缺口与定位任务包，交生成侧补写
- 字数虚高（汉字比低）→ 不修：属内容质量问题，报比例交生成侧

第一性原理：检查口径必须与 release_gate / wordcount 完全一致；
改结构不改事实；不能确定性修的必须显式报出，不伪造达标。
"""
from __future__ import unicode_literals

import json
import re

import release_gate as rg
import wordcount as wc

SENT_END = "\u3002\uff01\uff1f"      # 。！？
COMMA = "\uFF0C\u3001"                # ，、
LQ, RQ = "\u201c", "\u201d"           # 左右双引号


class BalanceError(Exception):
    """fail-closed：画像缺失/配置非法/无法收敛。"""
    pass


def _p50(body):
    """句长中位数——必须与 release_gate.check() 的 R5 逐字同口径。

    C042 修正（契约破裂）：旧版先 `if s.strip()` 再去标点，`”` 独占片段
    被计成长度 0 的假句。pair5 实测混入 15 个，把真实 s50=16.0 误读为
    14.0，触发 24 次反向合并，真实 s50 被推到 46.5（上限 35.1）。
    门禁先去标点再 `if s` 过滤；此处完全照抄，避免测量口径漂移。
    """
    sents = [rg.PUNCT.sub("", s) for s in rg.SENT_SPLIT.split(rg._clean(body or ""))]
    return rg._pct([len(s) for s in sents if s], .5)


def _bounds(ledger_dir, cfg, paras=None):
    profile = rg.load_profile(ledger_dir)
    target = ((profile or {}).get("sentence_chars") or {}).get("p50")
    if not target:
        raise BalanceError("风格画像缺 sentence_chars.p50，R5 未启用")
    rg_cfg = ((cfg or {}).get("quality_rules") or {}).get("release_gate") or {}
    tol = rg_cfg.get("tolerance")
    tol = .35 if tol is None else float(tol)
    exc_ratio = rg_cfg.get("dialogue_exception_ratio")
    exc_ratio = 1.0 if exc_ratio is None else float(exc_ratio)
    exc_tol = rg_cfg.get("dialogue_exception_tolerance")
    exc_tol = .42 if exc_tol is None else float(exc_tol)
    if paras is None:
        paras = []
    dlg = (sum(p.count(LQ) for p in paras) * 1.0 / len(paras)) if paras else 0.0
    use = exc_tol if dlg > exc_ratio else tol
    return target, target * (1 - use), target * (1 + use), use


def _split_head(text):
    m = re.match(r"^(#.*?\n)(\s*\n)?(.*)$", text, flags=re.S)
    if m:
        return m.group(1), [p.strip() for p in rg.PARA_SPLIT.split(m.group(3))
                            if p.strip()]
    return "", [p.strip() for p in rg.PARA_SPLIT.split(text) if p.strip()]


def _join(head, paras):
    return head + ("\n" if head else "") + "\n\n".join(paras) + "\n"


def _sent_units(para):
    """把段切成 (句文本, 句末标点) 列表；引号感知，引号内句号不切。"""
    out, buf, in_q = [], [], False
    for ch in para:
        buf.append(ch)
        if ch == LQ:
            in_q = True
        elif ch == RQ:
            in_q = False
        elif ch in SENT_END and not in_q:
            out.append(("".join(buf[:-1]), ch))
            buf = []
    if buf:
        out.append(("".join(buf), ""))
    return out


def _para_r3(para, short_min=25):
    """该段是否会触发 R3（单句且去标点 < short_min）。"""
    parts = [s for s in rg.SENT_SPLIT.split(para) if s.strip()]
    return len(parts) == 1 and len(rg.PUNCT.sub("", parts[0])) < short_min


def _rebuild_para(units):
    return "".join(u + (e or "") for u, e in units)


def _merge_one(paras, protect_last=True, short_min=25):
    """合并一处最短相邻句：前句句末标点改逗号。返回是否改动。

    protect_last：不改全文最后一段的最后一句（章末钩子保护）。
    候选须预检：合并后该段不得变成 R3 单句短段（C038 回归发现的副作用）。
    """
    cands = []
    for pi, para in enumerate(paras):
        if protect_last and pi == len(paras) - 1:
            continue
        units = _sent_units(para)
        for si in range(len(units) - 1):
            text, end = units[si]
            if end not in SENT_END:
                continue
            # 引号未闭合的句末标点不动（对白内边界）
            if text.count(LQ) != text.count(RQ):
                continue
            nxt, nend = units[si + 1]
            # 合并后保留下句句末标点作为整句结尾，不得丢弃（否则字数流失）
            trial_units = units[:si] + [(text + "\uff0c" + nxt, nend)] + units[si + 2:]
            if _para_r3(_rebuild_para(trial_units), short_min):
                continue
            cands.append((len(rg.PUNCT.sub("", text)), pi, si, trial_units))
    if cands:
        _, pi, si, trial_units = min(cands, key=lambda x: x[0])
        paras[pi] = _rebuild_para(trial_units)
        return True

    # 跨段回退：段内只有短句、合并仍触 R3 时，把本段并入下一段。
    # 与 C037 R4 合并同型——两句都短时唯一合法路径是扩大段落容器。
    for pi in range(len(paras) - 1):
        if protect_last and pi == len(paras) - 2:
            continue
        merged = paras[pi] + paras[pi + 1]
        if _para_r3(merged, short_min):
            continue
        # 连续引号防护
        if paras[pi].rstrip().endswith(RQ) and paras[pi + 1].lstrip().startswith(LQ):
            continue
        paras[pi:pi + 2] = [merged]
        return True
    return False


def _split_one(paras, short_min=25):
    """拆分一处最长句：逗号改句末标点。返回是否改动；预检 R3。"""
    cands = []
    for pi, para in enumerate(paras):
        for pos, ch in enumerate(para):
            if ch not in COMMA:
                continue
            # 只拆引号外的逗号，避免切开对白
            if para[:pos].count(LQ) != para[:pos].count(RQ):
                continue
            trial = para[:pos] + "\u3002" + para[pos + 1:]
            if _para_r3(trial, short_min):
                continue
            cands.append((len(rg.PUNCT.sub("", para)), pi, pos))
    if not cands:
        return False
    _, pi, pos = max(cands)
    para = paras[pi]
    paras[pi] = para[:pos] + "\u3002" + para[pos + 1:]
    return True


def rebalance_sentence(body, ledger_dir, cfg=None, max_rounds=200):
    """R5 修复：返回 (修复后正文, changes)。不收敛抛 BalanceError。"""
    head, paras = _split_head(body or "")
    paras = list(paras)
    _, lo, hi, _ = _bounds(ledger_dir, cfg, paras)
    qr = ((cfg or {}).get("quality_rules") or {})
    ratio_min = float((qr.get("wordcount") or {}).get("han_min_ratio", 0) or 0)
    rg_cfg = qr.get("release_gate") or {}
    short_min = rg_cfg.get("single_sentence_min_chars")
    short_min = 25 if short_min is None else int(short_min)
    changes = []
    for _ in range(max_rounds):
        cur = _p50(_join(head, paras))
        if lo <= cur <= hi:
            return _join(head, paras), changes
        if cur < lo:
            trial = [p[:] for p in paras]
            if not _merge_one(trial, short_min=short_min):
                raise BalanceError("s50=%.1f 低于下限 %.1f，但无可合并短句" % (cur, lo))
        else:
            trial = [p[:] for p in paras]
            if not _split_one(trial, short_min=short_min):
                raise BalanceError("s50=%.1f 高于上限 %.1f，但无可拆分长句" % (cur, hi))
        new_body = _join(head, trial)
        # 汉字比约束：加标点不得把 ratio 压到下限以下
        if ratio_min:
            n_chars, n_han = wc.count_chars(new_body), wc.count_han(new_body)
            if n_chars and n_han / float(n_chars) < ratio_min:
                raise BalanceError("s50=%.1f 未达标但继续合并会使汉字比 %.3f < %.2f"
                                   % (cur, n_han / float(n_chars), ratio_min))
        paras = trial
        changes.append({"type": "merge" if cur < lo else "split",
                        "s50_before": cur, "s50_after": _p50(new_body)})
    raise BalanceError("句长重排 %d 轮未收敛" % max_rounds)


def _duplicate_sentences(body):
    """返回重复句列表（确定性可删：完全相同且去标点后 >=8 字）。"""
    seen, dups = set(), []
    for s in rg.SENT_SPLIT.split(rg._clean(body)):
        key = rg.PUNCT.sub("", s)
        if len(key) >= 8 and key in seen:
            dups.append(s.strip())
        seen.add(key)
    return dups


def rebalance_wordcount(body, card_text, chapter_no, cfg=None):
    """R1 分层处理：超标删重复句；不足/虚高不修，返回诊断。"""
    qr = ((cfg or {}).get("quality_rules") or {})
    budget = wc.parse_budget(card_text, chapter_no)
    fs = wc.check_chapter(body, card_text, chapter_no, cfg, budget=budget)
    titles = [f["title"] for f in fs]
    n = wc.count_chars(body)
    lo = (budget or {}).get("min", 0)
    hi = (budget or {}).get("max", 0)
    out = {"chars": n, "min": lo, "max": hi,
           "shortfall": max(0, lo - n) if lo else 0,
           "excess": max(0, n - hi) if hi else 0,
           "findings": titles, "changes": [], "action": "none"}

    if any("虚高" in t for t in titles):
        out["action"] = "report_only"
        out["reason"] = "字数虚高（汉字比低）属内容质量，不自动删改"
        return body, out

    if out["shortfall"]:
        out["action"] = "report_only"
        out["reason"] = "字数不足无确定性来源可补；强补即注水，须生成侧按场景补写"
        return body, out

    if out["excess"]:
        dups = _duplicate_sentences(body)
        if dups:
            head, paras = _split_head(body or "")
            new_paras = []
            removed = 0
            for p in paras:
                for d in dups:
                    if d and d in p and wc.count_chars(p) > wc.count_chars(d):
                        p = p.replace(d, "", 1)
                        removed += 1
                if p.strip():
                    new_paras.append(p.strip())
            new_body = _join(head, new_paras)
            if removed and wc.count_chars(new_body) < n:
                out["action"] = "dedup"
                out["changes"] = [{"type": "remove_duplicate", "count": removed}]
                out["chars_after"] = wc.count_chars(new_body)
                return new_body, out
        out["action"] = "report_only"
        out["reason"] = "字数超标但无可判定重复句，删哪句属语义判断，不擅删"
    return body, out


def verify(before, after, card_text, chapter_no, cfg, ledger_dir):
    """复检：不新增任何 critical 违规。"""
    def crit(text):
        fs = rg.check(text, card_text, chapter_no, cfg, ledger_dir)
        fs += wc.check_chapter(text, card_text, chapter_no, cfg)
        return {f["title"].split("]")[0].strip("[") or f["expert"]
                for f in fs if f["severity"] == "critical"}
    b, a = crit(before), crit(after)
    return not (a - b), sorted(b), sorted(a)


def main():
    import argparse
    import io
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--card", required=True)
    ap.add_argument("--chapter-no", type=int, default=1)
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--report", help="changes JSON 输出路径")
    args = ap.parse_args()
    with io.open(args.input, encoding="utf-8-sig") as f:
        before = f.read()
    with io.open(args.card, encoding="utf-8-sig") as f:
        card = f.read()
    cfg = {"quality_rules": {"release_gate": {"enabled": True},
                             "wordcount": {"enabled": True, "han_min_ratio": 0.8}}}
    try:
        after, sent_changes = rebalance_sentence(before, args.ledger_dir, cfg)
        after, wc_info = rebalance_wordcount(after, card, args.chapter_no, cfg)
    except BalanceError as ex:
        raise SystemExit("[fail-closed] %s" % ex)
    ok, b, a = verify(before, after, card, args.chapter_no, cfg, args.ledger_dir)
    if not ok:
        raise SystemExit("[fail-closed] 引入新 critical %s，拒绝输出"
                         % sorted(set(a) - set(b)))
    with io.open(args.output, "w", encoding="utf-8") as f:
        f.write(after)
    if args.report:
        with io.open(args.report, "w", encoding="utf-8") as f:
            json.dump({"sentence_changes": sent_changes, "wordcount": wc_info,
                       "verify": {"ok": ok, "before": b, "after": a}},
                      f, ensure_ascii=False, indent=2)
    print("[sentence_balance] s50 %s->%s 句改动=%d 字数动作=%s 新增critical=%s" % (
        _p50(before), _p50(after), len(sent_changes), wc_info["action"],
        sorted(set(a) - set(b)) or "无"))


if __name__ == "__main__":
    main()
