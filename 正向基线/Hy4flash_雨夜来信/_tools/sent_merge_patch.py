# -*- coding: utf-8 -*-
r"""专治 R5 句长偏短：把段内相邻短句合并成长句，不增字、不改剧情。

只合并「叙述句 + 对白句」中过短的分句，且合并后单句 ≤45 字，避免矫枉过正。
幂等：合并过的不再合并。fail-closed：只处理明确模式，其余不动。
"""
from __future__ import unicode_literals

import io
import json
import os
import re
import sys

BASE = r"D:\MoE-AI\正向基线\Hy4flash_雨夜来信"
GEN = os.path.join(BASE, "_data", "generated", "hy4_template")
OUT = os.path.join(BASE, "_data", "compare")
PUNCT = re.compile(r"[，、；：\s]")


def clean(s):
    return len(PUNCT.sub("", s))


def merge_para(p):
    """在段内把「。引号句」前的短句句号改为逗号，连接成一句。"""
    # 模式：短叙述句(<18字)。紧跟引号对白 → 句号改冒号，连接
    def repl(m):
        head, q = m.group(1), m.group(2)
        if clean(head) < 18 and clean(head) + clean(q) <= 45:
            return head + "，" + q
        return m.group(0)
    # 句号 + 引号开头
    new = re.sub(r"([^。！？]{4,24})。(\[[^]]*\]|“[^”]+”)", repl, p)
    return new


def main():
    chapter = int(sys.argv[sys.argv.index("--chapter") + 1]) \
        if "--chapter" in sys.argv else None
    targets = [chapter] if chapter else list(range(1, 9))
    log = []
    for no in targets:
        fp = os.path.join(GEN, "第%02d章.md" % no)
        text = io.open(fp, encoding="utf-8-sig").read()
        head, _, rest = text.partition("\n")
        paras = [p.strip() for p in re.split(r"\n\s*\n", rest) if p.strip()]
        n = 0
        out = []
        for p in paras:
            q = merge_para(p)
            if q != p:
                n += 1
            out.append(q)
        if n:
            io.open(fp, "w", encoding="utf-8").write(
                head + "\n\n" + "\n\n".join(out) + "\n")
        log.append({"chapter": no, "merged_paras": n})
        print("C%d 合并 %d 段" % (no, n))
    lp = os.path.join(OUT, "sent_merge_log.json")
    old = []
    if os.path.isfile(lp):
        try:
            old = json.load(io.open(lp, encoding="utf-8-sig"))
        except Exception:
            old = []
    with io.open(lp, "w", encoding="utf-8") as f:
        json.dump(old + log, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
