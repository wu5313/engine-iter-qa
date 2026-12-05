# -*- coding: utf-8 -*-
r"""用 WorkBuddy 会话作 L2 生成器的长度控制驱动（P2，零依赖）。

不调用任何 API：控制器产出每段的预算与提示词，会话（人/模型）按提示写正文，
脚本负责观测、修正、判定。这样把「生成器」与「控制器」彻底解耦，
换本地模型时只需替换 generate 的生产者，控制器与判定不变。

用法：
  python length_decoder_session.py --target 1000 --chapters-dir <目录>
    逐段把提示词写 stdout；会话把每段正文写入 <目录>/seg_NN.md 后重跑 --observe。

简化用法（一次性提供全部段落）：
  python length_decoder_session.py --target 1000 --segments 6 \
      --inputs seg_00.md,seg_01.md,... --out report.md
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os

import length_decoder as ld


def prompt_for(c, index):
    """生成第 index 段的提示词；调用方须先 observe 前序段落。"""
    b = c.budget_for(index)
    return {
        "index": index,
        "budget": b["budget"],
        "target": c._frozen_target,
        "so_far": c.total,
        "remaining": b["remaining"],
        "deviation": b["deviation"],
        "prompt": (
            "写第%d段正文（共%d段），约%d字（字符口径）。"
            "此前已写%d字，距目标还差%d字。"
            "只输出本段正文，不要标题、编号、解释。"
            "这是分段生成，后续段落由其他执行者续写："
            "本段须在场景自然收束处停笔，不要写总结、不要提前结束全文。"
            % (index + 1, c.segments, b["budget"], c.total, b["remaining"])),
    }


def prompts(target, params=None):
    """仅返回第 0 段提示词（不观测正文时无法推进，禁止伪造后续段）。"""
    c = ld.LengthController(target, params)
    return [prompt_for(c, 0)]


def run_with_inputs(target, inputs, params=None, out_fp=None):
    """用已生成的段落文件驱动完整闭环。inputs 为按顺序的文件路径列表。"""
    c = ld.LengthController(target, params)
    records = []
    for i, fp in enumerate(inputs):
        if c.status != "running":
            break
        b = c.budget_for(i)
        with io.open(fp, encoding="utf-8-sig") as f:
            text = f.read()
        # 截断由控制器的 observe 统一处理（仅末段、按句末），
        # 这里不再二次截断，否则会双重损害正文。
        row = c.observe(i, text)
        records.append({"index": i, "budget": b["budget"],
                        "raw_chars": ld.count_chars(text), **row})
    verdict = c.verdict()
    verdict["remaining_monotone"] = c.remaining_monotone
    verdict["budget_stable"] = c.budget_stable
    verdict["records"] = records
    if out_fp:
        with io.open(out_fp, "w", encoding="utf-8") as f:
            f.write(json.dumps(verdict, ensure_ascii=False, indent=2))
    return verdict


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, required=True)
    ap.add_argument("--segments", type=int, default=None)
    ap.add_argument("--inputs", default="", help="逗号分隔的段落文件路径")
    ap.add_argument("--out", default="")
    ap.add_argument("--mode", choices=("prompts", "run"), default="prompts")
    args = ap.parse_args()
    params = {"segments": args.segments} if args.segments else None

    if args.mode == "prompts":
        rows = prompts(args.target, params)
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        if not args.inputs:
            raise SystemExit("--mode run 必须提供 --inputs")
        files = [x.strip() for x in args.inputs.split(",") if x.strip()]
        v = run_with_inputs(args.target, files, params, args.out or None)
        print(json.dumps({"status": v["status"], "hit": v["hit"],
                          "total": v["total"], "lo": v["lo"], "hi": v["hi"],
                          "remaining_monotone": v["remaining_monotone"],
                          "budget_stable": v["budget_stable"]},
                         ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
