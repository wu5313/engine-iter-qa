# -*- coding: utf-8 -*-
r"""C041：生成后字数机械前置门禁（零依赖）。

用法：python c041_wordcount_gate.py <稿件.md>
- 计数口径固定为 engine.wordcount.count_chars（去空白、含标点），与发布门禁一致。
- 在 [1400,1600] 返回 0；越界返回 1。
- 同时输出纯汉字数，仅作诊断，不参与判定（C040 字数口径分裂）。
"""
from __future__ import unicode_literals

import io
import json
import os
import sys

ENGINE = r"D:\MoE-AI\engine"
sys.path.insert(0, ENGINE)

import wordcount as wc  # noqa: E402

LO, HI = 1400, 1600


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: python c041_wordcount_gate.py <稿件.md>")
    fp = sys.argv[1]
    if not os.path.isfile(fp):
        raise SystemExit("[fail-closed] 稿件不存在：%s" % fp)
    with io.open(fp, encoding="utf-8-sig") as f:
        body = f.read()
    chars = wc.count_chars(body)
    han = wc.count_han(body)
    ok = LO <= chars <= HI
    print(json.dumps({"file": fp, "count_chars": chars, "count_han": han,
                      "range": [LO, HI], "ok": ok}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
