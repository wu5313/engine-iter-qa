# -*- coding: utf-8 -*-
"""eol_hash.py — 换行无关的内容哈希与双口径容忍比对（C128-ITER，零依赖）。

为什么需要它（第一性）：
历史判据把 SHA256 建在「工作区字节表示」上。同一个文本文件在作者本机可能是
CRLF、在异地检出（含 GitHub Actions）一律 LF，于是「同一内容」得到两个哈希，
冻结常数只能匹配其中之一。这不是参数问题，是判据设计缺陷。

本模块提供非破坏能力，不改动任何历史常数：
  * sha256_raw(path)  —— 原始字节哈希（历史口径，用于解释既有冻结值）；
  * sha256_lf(path)   —— 先把 CRLF 归一为 LF 再求哈希（新工件的推荐口径）；
  * frozen_match()    —— 对给定冻结值做双口径比对，并**显式报告**走的是哪条口径，
                         绝不静默通过。

硬边界：
  1. 只读，不写任何文件、不改任何判据；
  2. 不提供「批量改写冻结常数」的能力——那会破坏历史报告的可追溯性，
     须另起变更号并重新跑实验，本工具不代劳；
  3. 双口径比对只用于解释与诊断，不作为门禁放行依据；门禁仍以冻结判据为准。

用法：
  python eol_hash.py <file> --expect <hash>     # 双口径比对，输出 JSON
  python eol_hash.py <file>                     # 只输出两种口径的哈希
"""
from __future__ import unicode_literals

import argparse
import hashlib
import io
import json
import os
import sys


def _read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def sha256_raw(path):
    """原始字节哈希（历史冻结口径）。"""
    return hashlib.sha256(_read_bytes(path)).hexdigest()


def sha256_lf(path, chunk_note=""):
    """把 CRLF / CR 归一为 LF 后再求哈希（与检出方式无关的内容哈希）。"""
    data = _read_bytes(path)
    data = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return hashlib.sha256(data).hexdigest()


def frozen_match(path, expected):
    """对冻结常数做双口径比对，显式返回匹配口径。

    kind 取值：
      * "raw_bytes"     —— 与历史（原始字节）口径一致；
      * "lf_normalized" —— 仅在与 LF 归一化口径一致时命中；
      * "none"          —— 两口径都不符，属真实不一致或冻结值源自其他字节形态。
    """
    expected = (expected or "").strip().lower()
    raw = sha256_raw(path)
    lf = sha256_lf(path)
    if raw == expected:
        kind = "raw_bytes"
    elif lf == expected:
        kind = "lf_normalized"
    else:
        kind = "none"
    return {
        "path": path,
        "expected": expected,
        "raw_bytes": raw,
        "lf_normalized": lf,
        "match": kind != "none",
        "kind": kind,
        "note": ("原始字节与 LF 归一化同值" if raw == lf
                 else "该文件在磁盘上含 CRLF/CR，两种口径不同"),
    }


def audit(files):
    """对一批文件报告其字节形态（CRLF 数量 / 两口径是否同值）。"""
    out = []
    for p in files:
        if not os.path.isfile(p):
            out.append({"path": p, "exists": False})
            continue
        data = _read_bytes(p)
        out.append({
            "path": p,
            "exists": True,
            "bytes": len(data),
            "crlf_count": data.count(b"\r\n"),
            "raw_bytes": hashlib.sha256(data).hexdigest(),
            "lf_normalized": hashlib.sha256(
                data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")).hexdigest(),
            "two_forms_differ": None,
        })
        out[-1]["two_forms_differ"] = out[-1]["raw_bytes"] != out[-1]["lf_normalized"]
    return {"file_count": len(files),
            "differing": sum(1 for x in out if x.get("two_forms_differ")),
            "files": out}


def main(argv=None):
    ap = argparse.ArgumentParser(description="换行无关的内容哈希与双口径比对")
    ap.add_argument("file", nargs="+")
    ap.add_argument("--expect", default="", help="冻结值；给出时做双口径比对")
    args = ap.parse_args(argv)
    if args.expect:
        res = [frozen_match(p, args.expect) for p in args.file]
        io.open(1, "w", encoding="utf-8", closefd=False).write(
            json.dumps(res, ensure_ascii=False, indent=1) + "\n")
        return 0 if all(r["match"] for r in res) else 1
    io.open(1, "w", encoding="utf-8", closefd=False).write(
        json.dumps(audit(args.file), ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
