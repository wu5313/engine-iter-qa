# -*- coding: utf-8 -*-
r"""段落分布修复器（C037，零依赖）——R4/R7 联合修复。

背景（P4/C035、C036 复验）：长度控制器只管总字数，不管段落分布。
P3 正文命中字数门禁后仍被发布门禁 HOLD：R7 段长中位数越界（70 > 56.7）、
偶发 R4 裸对白段（非对白叙述不足 10 字）。

第一性原理：
- R4 要「合并」（对白附着叙述），R7 要「拆分」（降段长中位数），方向相反，
  分别打补丁会互相抵消；统一为「句块重打包」一次收敛。
- 不生成、不删改任何文字，只在句末切口重排段落 → 不破坏事实、不引入幻觉。
- 检查口径必须与 release_gate 完全一致（PUNCT / SENT_SPLIT / QUOTED），
  否则会造出「自认为修好、检查器仍判违规」的段——契约破裂同型。
- 最小干预：只拆超过上限的段，直到中位数入区间；切口须引号闭合、
  单句段须 >= short_min（不触发 R3）。

流程：R4 裸对白合并 → R3 短单句段合并 → R7 重打包 → 全量复检（不新增违规）→ 幂等。C042 补 R3 与超长单句的逗号切口回退。
"""
from __future__ import unicode_literals

import json
import os

import release_gate as rg
import sentence_balance as sb

PROFILE_NAME = "style_profile.json"


class BalanceError(Exception):
    """fail-closed：画像缺失/配置非法/无法收敛时抛出，不伪造修好。"""
    pass


def _len(text):
    """与 release_gate R7 同口径：去标点后字符数。"""
    return len(rg.PUNCT.sub("", text))


def _sentences(text):
    """引号感知切句，保留句末标点；切口不落在引号内部。"""
    out, buf, in_quote = [], [], False
    for ch in text:
        buf.append(ch)
        if ch == "\u201c":        # 左双引号
            in_quote = True
        elif ch == "\u201d":      # 右双引号
            in_quote = False
        elif ch in "\u3002\uff01\uff1f" and not in_quote:  # 。！？
            out.append("".join(buf))
            buf = []
    if buf:
        out.append("".join(buf))
    return out


def _bad_group(g, short_min, narr_min):
    """复刻 release_gate 的 R3/R4 判定 + 引号闭合；True = 该组不可独立成段。"""
    if g.count("\u201c") != g.count("\u201d"):
        return True
    parts = [s for s in rg.SENT_SPLIT.split(g) if s.strip()]
    if len(parts) == 1 and _len(parts[0]) < short_min:
        return True
    if "\u201c" in g:
        quoted = "".join(rg.QUOTED.findall(g))
        if _len(g.replace(quoted, "")) < narr_min:
            return True
    return False


def _split_para(p, hi, short_min, narr_min):
    """把一个超长段按句末切口拆成合法子段；无法安全拆则返回 [p]。"""
    sents = _sentences(p)
    if len(sents) < 2:
        return [p]
    groups, cur = [], []
    for s in sents:
        if cur and _len("".join(cur) + s) > hi and not _bad_group(
                "".join(cur), short_min, narr_min):
            groups.append("".join(cur))
            cur = [s]
        else:
            cur.append(s)
    if cur:
        last = "".join(cur)
        if _bad_group(last, short_min, narr_min) and groups:
            groups[-1] = groups[-1] + last
        else:
            groups.append(last)
    # 二次扫描：残留违规格并入前段（合法性优先于段长）
    fixed = []
    for g in groups:
        if fixed and _bad_group(g, short_min, narr_min):
            fixed[-1] = fixed[-1] + g
        else:
            fixed.append(g)
    return fixed if len(fixed) > 1 else [p]


def _comma_split_para(p, hi, short_min, narr_min):
    """超长单句回退：在引号外逗号处切开，选切后最长子段最短的合法切口。

    sentence_balance._split_one 取最后逗号，可能切在对白前制造 R4；
    这里遍历所有逗号，只接受切后每段都不触发 R3/R4 的位置。
    """
    best = None
    best_score = None
    for pos, ch in enumerate(p):
        if ch not in sb.COMMA:
            continue
        if p[:pos].count("\u201c") != p[:pos].count("\u201d"):
            continue
        trial = p[:pos] + "\u3002" + p[pos + 1:]
        sents = _sentences(trial)
        if len(sents) < 2:
            continue
        if any(_bad_group(s, short_min, narr_min) for s in sents):
            continue
        score = max(_len(s) for s in sents)
        if best_score is None or score < best_score:
            best, best_score = trial, score
    return best


def _naked_idx(paras, narr_min):
    """返回裸对白段索引（R4 口径，与 release_gate 一致）。"""
    idx = []
    for i, p in enumerate(paras):
        if "\u201c" not in p:
            continue
        quoted = "".join(rg.QUOTED.findall(p))
        if _len(p.replace(quoted, "")) < narr_min:
            idx.append(i)
    return idx


def _short_single_idx(paras, short_min):
    """R3 口径：单句且去标点 < short_min 的段落索引。"""
    idx = []
    for i, p in enumerate(paras):
        parts = [s for s in rg.SENT_SPLIT.split(p) if s.strip()]
        if len(parts) == 1 and _len(parts[0]) < short_min:
            idx.append(i)
    return idx


def _merge_short(paras, short_min, narr_min):
    """R3 合并：短单句段并入相邻段；跳过不可合并者，不因首例失败停摆。"""
    paras = list(paras)
    changes = []
    for _ in range(len(paras) + 1):
        bad = _short_single_idx(paras, short_min)
        if not bad:
            break
        picked = None
        for i in bad:
            cand = ([i + 1] if i + 1 < len(paras) else []) + \
                   ([i - 1] if i > 0 else [])
            for j in cand:
                a, b = (paras[i], paras[j]) if j < i else (paras[j], paras[i])
                if _bad_join(a, b) or _bad_group(a + b, short_min, narr_min):
                    continue
                picked = (i, j)
                break
            if picked:
                break
        if not picked:
            break
        i, target = picked
        if target < i:
            paras[target] = paras[target] + paras[i]
            del paras[i]
        else:
            paras[i] = paras[i] + paras[target]
            del paras[target]
        changes.append({"type": "R3_merge", "index": i, "target": target})
    return paras, changes


def _bad_join(a, b):
    """防止合并后连续引号（auto_patch 同口径）。"""
    if a.rstrip().endswith("\u201d") and b.lstrip().startswith("\u201c"):
        return True
    return a.count("\u201c") != a.count("\u201d") or \
        b.count("\u201c") != b.count("\u201d")


def _concat_r4(a, b):
    """R4 合并拼接：引号相邻时插一个空白，避免视觉连排；空白不计入字数。"""
    if a.rstrip().endswith("\u201d") and b.lstrip().startswith("\u201c"):
        return a.rstrip() + " " + b.lstrip()
    return a + b


def _merge_naked(paras, narr_min):
    """R4 合并：裸对白段并入相邻段；跳过不可合并者，不因首例失败停摆。"""
    paras = list(paras)
    for _ in range(len(paras) + 1):
        bad = _naked_idx(paras, narr_min)
        if not bad:
            break
        picked = None
        for i in reversed(bad):
            cand = ([i + 1] if i + 1 < len(paras) else []) + \
                   ([i - 1] if i > 0 else [])
            for j in cand:
                a, b = (paras[i], paras[j]) if j < i else (paras[j], paras[i])
                # 只拒绝真正未闭合引号；引号相邻用空白分隔后仍可合并。
                if a.count("\u201c") != a.count("\u201d") or \
                        b.count("\u201c") != b.count("\u201d"):
                    continue
                picked = (i, j)
                break
            if picked:
                break
        if not picked:
            break
        i, target = picked
        if target < i:
            paras[target] = _concat_r4(paras[target], paras[i])
            del paras[i]
        else:
            paras[i] = _concat_r4(paras[i], paras[target])
            del paras[target]
    return paras


def _join(head, paras):
    return head + ("\n" if head else "") + "\n\n".join(paras) + "\n"


def _split_head(text):
    m = __import__("re").match(r"^(#.*?\n)(\s*\n)?(.*)$", text, flags=__import__("re").S)
    if m:
        return m.group(1), [p.strip() for p in rg.PARA_SPLIT.split(m.group(3))
                            if p.strip()]
    return "", [p.strip() for p in rg.PARA_SPLIT.split(text) if p.strip()]


def rebalance(body, ledger_dir, cfg=None, max_rounds=30):
    """返回 (修复后正文, changes)；失败抛 BalanceError（fail-closed）。

    ledger_dir 下有 style_profile.json 才启用 R7；缺失则只做 R4 合并。
    """
    rg_cfg = ((cfg or {}).get("quality_rules") or {}).get("release_gate") or {}
    tol = rg_cfg.get("tolerance")
    tol = 0.35 if tol is None else float(tol)
    short_min = rg_cfg.get("single_sentence_min_chars")
    short_min = 25 if short_min is None else int(short_min)
    narr_min = rg_cfg.get("dialogue_narration_min_chars")
    narr_min = 10 if narr_min is None else int(narr_min)
    if not (0 < tol < 1) or short_min < 0 or narr_min < 0:
        raise BalanceError("release_gate 配置非法：tol=%s short=%s narr=%s"
                           % (tol, short_min, narr_min))

    head, paras = _split_head(body or "")
    changes = []

    # C037 原序：先清 R4，再清 R3，最后处理 R7。
    # C042 补 R3：R4 合并只扩大段落容器，不会制造短单句段；
    # 反过来先做 R3 会吃掉本应记为 R4 的裸对白段，破坏既有语义。
    before_naked = len(_naked_idx(paras, narr_min))
    paras = _merge_naked(paras, narr_min)
    after_naked = len(_naked_idx(paras, narr_min))
    if before_naked != after_naked:
        changes.append({"type": "R4_merge", "before": before_naked,
                        "after": after_naked})

    paras, r3_changes = _merge_short(paras, short_min, narr_min)
    changes += r3_changes

    profile = rg.load_profile(ledger_dir)
    target = ((profile or {}).get("paragraph_chars") or {}).get("p50")
    if not target:
        return _join(head, paras), changes

    lo, hi = target * (1 - tol), target * (1 + tol)
    for _ in range(max_rounds):
        lens = [_len(p) for p in paras]
        p50 = rg._pct(lens, .5)
        if lo <= p50 <= hi:
            break
        if p50 < lo:
            # 中位数偏低（如 C038 修 R5 后短句合并使段变短）：
            # 合并相邻最短段提升中位数；不得拆（拆只会更低）。C038 串联回归发现。
            under = sorted(range(len(lens) - 1),
                           key=lambda i: lens[i] + lens[i + 1])
            done = False
            for i in under:
                merged = paras[i] + paras[i + 1]
                if _bad_group(merged, short_min, narr_min):
                    continue
                if paras[i].rstrip().endswith("\u201d") and \
                        paras[i + 1].lstrip().startswith("\u201c"):
                    continue
                changes.append({"type": "R7_merge", "index": i,
                                "from": [lens[i], lens[i + 1]],
                                "to": _len(merged)})
                paras[i:i + 2] = [merged]
                done = True
                break
            if not done:
                raise BalanceError("中位数 %.1f 低于下限 %.1f，但无相邻短段可合并" % (p50, lo))
            continue

        # 按长度降序尝试：最长段可能是单句、按句末切口拆不开，
        # 此时应改试次长段，而非对不可拆段 fail-closed（C037 回归发现）。
        over = sorted((i for i, n in enumerate(lens) if n > hi),
                      key=lambda i: lens[i], reverse=True)
        if not over:
            raise BalanceError("中位数 %.1f 越界但无超长段可拆，无法收敛" % p50)
        done = False
        for idx in over:
            rep = _split_para(paras[idx], hi, short_min, narr_min)
            if len(rep) <= 1:
                continue
            changes.append({"type": "R7_split", "index": idx,
                            "from": lens[idx], "to": [_len(x) for x in rep]})
            paras[idx:idx + 1] = rep
            done = True
            break
        if not done:
            # C042：超长段若是单个长句，没有可用句末切口。
            # 逐个合法逗号切开（只改标点不改汉字），再重打包。
            for idx in over:
                work = paras[idx]
                original_len = lens[idx]
                for _ in range(20):
                    rep = _split_para(work, hi, short_min, narr_min)
                    if len(rep) > 1:
                        break
                    nxt = _comma_split_para(work, hi, short_min, narr_min)
                    if nxt is None:
                        rep = [work]
                        break
                    work = nxt
                if len(rep) <= 1:
                    continue
                changes.append({"type": "R7_comma_split", "index": idx,
                                "from": original_len,
                                "to": [_len(x) for x in rep]})
                trial = [p[:] for p in paras]
                trial[idx:idx + 1] = rep
                paras = trial
                done = True
                break
        if not done:
            raise BalanceError("所有超长段按句末切口均无法安全拆分（%s）" %
                               [lens[i] for i in over])
    else:
        raise BalanceError("重打包 %d 轮未收敛" % max_rounds)

    return _join(head, paras), changes


def verify(before, after, cfg=None, ledger_dir=None):
    """复检：修复后不得新增 R3/R4/R5/R7；返回 (ok, before_rules, after_rules)。"""
    def rules(text):
        fs = rg.check(text, "", 1, cfg, ledger_dir)
        return {f["title"].split("]")[0].strip("[") for f in fs}
    b, a = rules(before), rules(after)
    return not (a - b), sorted(b), sorted(a)


def main():
    import argparse
    import io
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--report", help="可选：changes JSON 输出路径")
    args = ap.parse_args()
    with io.open(args.input, encoding="utf-8-sig") as f:
        before = f.read()
    cfg = {"quality_rules": {"release_gate": {"enabled": True}}}
    try:
        after, changes = rebalance(before, args.ledger_dir, cfg)
    except BalanceError as ex:
        raise SystemExit("[fail-closed] %s" % ex)
    ok, b, a = verify(before, after, cfg, args.ledger_dir)
    if not ok:
        raise SystemExit("[fail-closed] 引入新违规 %s，拒绝输出" % sorted(set(a) - set(b)))
    with io.open(args.output, "w", encoding="utf-8") as f:
        f.write(after)
    if args.report:
        with io.open(args.report, "w", encoding="utf-8") as f:
            json.dump({"input": args.input, "changes": changes,
                       "before_rules": b, "after_rules": a, "ok": ok},
                      f, ensure_ascii=False, indent=2)
    print("[paragraph_balance] %s -> %s changes=%d rules %s->%s" % (
        args.input, args.output, len(changes), b or "无", a or "无"))


if __name__ == "__main__":
    main()
