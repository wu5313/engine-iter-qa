# -*- coding: utf-8 -*-
"""逐段推进：观测已写段落 → 输出下一段预算提示。零依赖。

用法：python length_decoder_step.py --target 1200 --dir <段落目录>
目录内需有 seg_00.md ... seg_NN.md（连续）。脚本按已有段落推进控制器，
输出下一段提示；若已收敛/超长/段数用尽，输出终态判定。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os

import length_decoder as ld
import length_decoder_session as lds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, required=True)
    ap.add_argument("--dir", required=True)
    ap.add_argument("--segments", type=int, default=6)
    ap.add_argument("--tolerance", type=float, default=0.05)
    ap.add_argument("--alpha", type=float, default=0.5)
    args = ap.parse_args()

    params = {"segments": args.segments, "tolerance": args.tolerance,
              "alpha": args.alpha}
    c = ld.LengthController(args.target, params)

    # 逐段观测已存在的段落
    idx = 0
    while idx < args.segments and c.status == "running":
        fp = os.path.join(args.dir, "seg_%02d.md" % idx)
        if not os.path.isfile(fp):
            break
        b = c.budget_for(idx)
        with io.open(fp, encoding="utf-8-sig") as f:
            text = f.read()
        row = c.observe(idx, text)
        print("[observe] seg=%d budget=%d observed=%d cum=%d remaining=%d" % (
            idx, b["budget"], row["observed"], row["cumulative"],
            row["remaining"]))
        idx += 1

    if c.status != "running":
        v = c.verdict()
        print("[verdict] %s" % json.dumps({
            "status": v["status"], "hit": v["hit"], "total": v["total"],
            "lo": v["lo"], "hi": v["hi"],
            "remaining_monotone": c.remaining_monotone,
            "budget_stable": c.budget_stable},
            ensure_ascii=False))
    elif idx >= args.segments:
        print("[verdict] segments exhausted but status=running (unexpected)")
    else:
        nxt = lds.prompt_for(c, idx)
        print("[next] %s" % json.dumps(nxt, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
