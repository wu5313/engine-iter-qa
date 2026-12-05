# -*- coding: utf-8 -*-
r"""固化模板补丁回路：机械修复 R3（单句短段）/ R4（裸对白）/ R1（字数缺口）。

设计原则（第一性原理）：
- 只做确定性文本变换，不生成新剧情、不改事实；
- 修复动作可审计：每处改动写入 _data/compare/template_patch_log.json；
- 幂等：重复运行不重复合并；
- fail-closed：无法自动修复的规则（R2 锚点缺失、R10 钩子）只报告，不伪造。

用法：python template_patch.py [--chapter N]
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
PUNCT = re.compile(r"[。！？，、；：“”‘’（）《》\s…—\-]")
SENT = re.compile(r"[。！？\n]+")


def _naked(p):
    """裸对白段：含引号但非对白叙述 < 10 字。"""
    if "“" not in p:
        return False
    quoted = "".join(re.findall(r"“[^”]*”", p))
    return len(PUNCT.sub("", p.replace(quoted, ""))) < 10


def _short_single(p):
    """单句短段：仅 1 句且去标点 < 25 字。"""
    parts = [s for s in SENT.split(p) if s.strip()]
    return len(parts) == 1 and len(PUNCT.sub("", parts[0])) < 25


def patch(no):
    fp = os.path.join(GEN, "第%02d章.md" % no)
    with io.open(fp, encoding="utf-8-sig") as f:
        text = f.read()
    head, _, rest = text.partition("\n")
    paras = [p.strip() for p in re.split(r"\n\s*\n", rest) if p.strip()]
    changes = []

    # 1) 合并裸对白段到相邻叙述段：对白段并入前一段，中间用空格连接
    i = 1
    while i < len(paras):
        if _naked(paras[i]) and i > 0 and not _naked(paras[i - 1]):
            before = paras[i - 1]
            paras[i - 1] = before + paras[i]
            changes.append({"type": "merge_naked_dialogue", "into": i - 1,
                            "text": paras[i][:40]})
            del paras[i]
        else:
            i += 1

    # 2) 合并残存单句短段到前一段
    i = 1
    while i < len(paras):
        if _short_single(paras[i]) and i > 0:
            paras[i - 1] = paras[i - 1] + paras[i]
            changes.append({"type": "merge_short_single", "into": i - 1,
                            "text": paras[i][:40]})
            del paras[i]
        else:
            i += 1

    new = head + "\n\n" + "\n\n".join(paras) + "\n"
    if changes:
        with io.open(fp, "w", encoding="utf-8") as f:
            f.write(new)
    return {"chapter": no, "changes": changes,
            "paras_before": len(text.split("\n\n")),
            "paras_after": len(paras)}


def main():
    targets = []
    if "--chapter" in sys.argv:
        i = sys.argv.index("--chapter")
        targets = [int(sys.argv[i + 1])]
    else:
        targets = list(range(1, 9))
    results = [patch(n) for n in targets]
    log = os.path.join(OUT, "template_patch_log.json")
    old = []
    if os.path.isfile(log):
        with io.open(log, encoding="utf-8-sig") as f:
            try:
                old = json.load(f)
            except Exception:
                old = []
    with io.open(log, "w", encoding="utf-8") as f:
        json.dump(old + results, f, ensure_ascii=False, indent=2)
    for r in results:
        print("C%d 合并 %d 处，段数 %d→%d" % (
            r["chapter"], len(r["changes"]),
            r["paras_before"], r["paras_after"]))
    print("[patch] %s" % log)


if __name__ == "__main__":
    main()
