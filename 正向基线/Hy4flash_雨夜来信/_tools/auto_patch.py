# -*- coding: utf-8 -*-
r"""R3/R4 失败自动修复闭环（C031，零依赖）。

只做确定性段落合并，不生成新文字、不改事实、不触碰 R5/R1/R7。

设计原则（第一性原理）：
- 输入原稿只读，修复稿落到独立目录，可回滚、可审计；
- 合并目标按文体选择，避开两类陷阱：
  ① 章末钩子句合并到前一段，钩子仍留在段末；
  ② 对白段若前段以右引号结尾，改并入后段，防止 “”“ 连续引号；
- 修复后复检：R3/R4 必须清零，且不得新增任何其他规则失败；
- 幂等：已无 R3/R4 时输出与输入一致，不重复合并。

用法：
  python auto_patch.py --variant <生成稿目录名> [--dry-run]
输出：
  _data/generated/<variant>_autopatched/第01—08章.md
  _data/compare/auto_patch_<variant>.json / .md
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
DATA = os.path.join(BASE, "_data")
COMPARE = os.path.join(DATA, "compare")
GEN = os.path.join(DATA, "generated")
LEDGER = os.path.join(BASE, "04_台账")
ENGINE = r"D:\MoE-AI\engine"
sys.path.insert(0, ENGINE)
import release_gate as rg  # noqa: E402

CHAPTERS = list(range(1, 9))


def _split(text):
    """保留标题行，正文按空行分段。"""
    m = re.match(r"^(#.*?\n)(\s*\n)?(.*)$", text, flags=re.S)
    if m:
        return m.group(1), [p.strip() for p in rg.PARA_SPLIT.split(m.group(3))
                            if p.strip()]
    return "", [p.strip() for p in rg.PARA_SPLIT.split(text) if p.strip()]


def _join(head, paras):
    return head + ("\n" if head else "") + "\n\n".join(paras) + "\n"


def _kind(p):
    """返回该段违规类型：R3 / R4 / None。"""
    parts = [s for s in rg.SENT_SPLIT.split(p) if s.strip()]
    if len(parts) == 1 and len(rg.PUNCT.sub("", parts[0])) < 25:
        return "R3"
    if "“" in p:
        quoted = "".join(rg.QUOTED.findall(p))
        if len(rg.PUNCT.sub("", p.replace(quoted, ""))) < 10:
            return "R4"
    return None


def _bad_join(a, b):
    """防止合并后出现连续引号或引号被切开。"""
    if a.rstrip().endswith("”") and b.lstrip().startswith("“"):
        return True
    if a.count("“") != a.count("”") or b.count("“") != b.count("”"):
        return True
    return False


def patch_body(text):
    """返回 (修复后文本, changes)。仅修 R3/R4。"""
    head, paras = _split(text)
    changes = []
    # 从后往前处理，避免索引漂移；每轮重扫保证幂等收敛
    for _ in range(len(paras) + 1):
        bad = [(i, _kind(p)) for i, p in enumerate(paras) if _kind(p)]
        if not bad:
            break
        i, kind = bad[-1]
        cur = paras[i]
        candidates = []
        if kind == "R3":
            # 钩子句优先并入前段；无前段才并入后段
            candidates = ([i - 1] if i > 0 else []) + ([i + 1] if i + 1 < len(paras) else [])
        else:
            # R4：前段若以右引号结尾则跳过，优先并入后段叙述
            prev_ok = i > 0 and not paras[i - 1].rstrip().endswith("”")
            candidates = ([i + 1] if i + 1 < len(paras) else []) + \
                         ([i - 1] if prev_ok else [])
        target = None
        for j in candidates:
            a, b = (paras[j], cur) if j < i else (cur, paras[j])
            if not _bad_join(a, b):
                target = j
                break
        if target is None:
            # 无法安全合并：保留原样，交由复检报告为未修复
            changes.append({"type": "unfixable", "rule": kind,
                            "text": cur[:60]})
            # 从待修列表移除，避免死循环
            paras[i] = cur + "\u200b"  # 零宽标记，防止同轮重复命中
            continue
        # 合并结果必须写在保留侧（较小的索引），再删除被并入侧；
        # 写错位置会让「合并」变成「丢弃」，C7 实测出现三次无效合并。
        if target < i:
            paras[target] = paras[target] + cur
            pos, removed = target, i
        else:
            paras[i] = cur + paras[target]
            pos, removed = i, target
        changes.append({"type": "merge_%s" % kind, "into": pos,
                        "removed": removed, "text": cur[:60]})
        del paras[removed]
    # 清除幂等标记（仅用于 unfixable 防重复）
    paras = [p.replace("\u200b", "") for p in paras]
    return _join(head, paras), changes


def _fail_set(text):
    fs = rg.check(text, "", 1, None, LEDGER)  # 用默认配置，画像来自项目
    return {f["title"].split("]")[0].strip("[") for f in fs}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    src = os.path.join(GEN, args.variant)
    if not os.path.isdir(src):
        raise SystemExit("[fail-closed] 生成目录不存在：%s" % src)
    dst = os.path.join(GEN, args.variant + "_autopatched")
    if not args.dry_run:
        os.makedirs(dst, exist_ok=True)

    rows, all_changes = [], []
    for no in CHAPTERS:
        fp = os.path.join(src, "第%02d章.md" % no)
        if not os.path.isfile(fp):
            raise SystemExit("[fail-closed] 缺章：%s" % fp)
        before = io.open(fp, encoding="utf-8-sig").read()
        after, changes = patch_body(before)
        before_fail, after_fail = _fail_set(before), _fail_set(after)
        introduced = sorted(after_fail - before_fail)
        r34_before = sorted(x for x in before_fail if x in ("R3", "R4"))
        r34_after = sorted(x for x in after_fail if x in ("R3", "R4"))
        row = {
            "chapter": no, "changes": changes,
            "r3r4_before": r34_before, "r3r4_after": r34_after,
            "introduced": introduced,
            "verdict": ("OK" if not r34_after and not introduced
                        else ("PARTIAL" if not introduced else "ROLLBACK")),
        }
        # 引入新违规则回滚，不输出劣化稿
        if introduced and not args.dry_run:
            after = before
            row["verdict"] = "ROLLBACK"
            row["changes"] = []
        rows.append(row)
        all_changes += [dict(c, chapter=no) for c in row["changes"]]
        if not args.dry_run:
            with io.open(os.path.join(dst, "第%02d章.md" % no), "w",
                         encoding="utf-8") as f:
                f.write(after)

    ok = sum(1 for r in rows if r["verdict"] == "OK")
    partial = sum(1 for r in rows if r["verdict"] == "PARTIAL")
    rollback = sum(1 for r in rows if r["verdict"] == "ROLLBACK")
    out = {"variant": args.variant, "dry_run": args.dry_run,
           "output": None if args.dry_run else dst,
           "ok": ok, "partial": partial, "rollback": rollback, "rows": rows}
    if not args.dry_run:
        with io.open(os.path.join(COMPARE, "auto_patch_%s.json" % args.variant),
                     "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)

    print("[auto_patch] %s OK=%d PARTIAL=%d ROLLBACK=%d" % (
        args.variant, ok, partial, rollback))
    for r in rows:
        print("C%d %s 合并%d处 R3/R4 %s→%s 新增=%s" % (
            r["chapter"], r["verdict"], len(r["changes"]),
            "/".join(r["r3r4_before"]) or "无",
            "/".join(r["r3r4_after"]) or "无",
            "/".join(r["introduced"]) or "无"))
    if not args.dry_run:
        print("[auto_patch] %s" % dst)


if __name__ == "__main__":
    main()
