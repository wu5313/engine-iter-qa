# -*- coding: utf-8 -*-
r"""P3：把已验收的字符级控制器接到本地 qwen2.5:7b（核显）。

规划依据：LENVM_PLAN.md 第 5 节 P3「接本地 qwen2.5:7b（核显），
同章对照，记录 token 口径与耗时」，第 6 节验收口径运行前写死。

设计（第一性原理）：
1. L1 控制器完全复用 length_decoder，阈值不因换模型而调整——换 L2
   不改判定，这是规划第 4 节的核心约束。
2. L2 用 local_adapter.call_ollama，每段生成后由控制器观测、修正。
3. 上下文用第 1 章章卡的场景预算与信息锚点，避免空泛提示；
   每段附前一段末尾作为衔接（只取尾部，控制 prefill 成本）。
4. 目标 1200 字符与 P2 同口径，便于同章对照。
5. 不重试、不人工修正：一次成型才反映真实能力（与 C029 盲测纪律一致）。

用法：
  python length_decoder_p3.py --target 1200 --segments 6 \
      --model qwen2.5:7b --out <report.json>
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re
import time

import length_decoder as ld
import length_decoder_local_adapter as la

HERE = os.path.dirname(os.path.abspath(__file__))
CARD = os.path.join(HERE, "..", "正向基线", "Hy4flash_雨夜来信",
                    "_data", "cards", "第01章.md")


def load_scene_brief():
    """从章卡取场景预算与信息锚点；只读章卡，不读历史生成稿。"""
    if not os.path.isfile(CARD):
        return "场景：雨夜；人物：沈知遥。"
    with io.open(CARD, encoding="utf-8-sig") as f:
        text = f.read()
    keep = []
    for line in text.splitlines():
        if any(k in line for k in ("场景预算", "信息锚点", "出场人物",
                                   "反AI味约束", "不许清单", "情绪曲线")):
            keep.append(line.strip())
    return "\n".join(keep[:6])


def build_prompt(c, index, scene, prev_tail):
    """控制器预算 → 本地模型提示词；含章卡场景与前段衔接。"""
    b = c.budget_for(index)
    parts = [
        "你正在写小说《雨夜来信》第1章的连续正文。",
        "本章设定（必须遵守）：\n" + scene,
    ]
    if prev_tail:
        parts.append("上一段结尾（承接它继续写，不要重复）：\n" + prev_tail)
    parts += [
        "本段要求：约%d字（中文字符），只输出本段正文，"
        "不要标题、编号、解释或元数据；不得出现英文。"
        % b["budget"],
        "此前累计%d字，距离本章目标还差%d字。"
        % (c.total, b["remaining"]),
        "在场景自然收束处停笔，不要总结全文、不要提前结束章节。",
    ]
    return "\n\n".join(parts)


def tail_of(text, n=80):
    s = re.sub(r"\s+", "", text or "")
    return s[-n:] if len(s) > n else s


def predict_budget(model):
    """按模型思考开销给 token 预算；只影响容量，不改判定阈值。

    qwen3 系列把大量 token 消耗在内部思考（实测 200 字正文需 1382 eval
    token），qwen2.5 无此开销。预算不足会导致空响应，属调用容量问题，
    不是能力失败；此处显式区分，不掩盖、也不因模型换而放宽达标线。
    """
    if model.startswith("qwen3"):
        return 2600
    return 700


def run(target, model, segments, out_fp, timeout=300,
        num_ctx=8192, keep_alive=None):
    scene = load_scene_brief()
    c = ld.LengthController(target, {"segments": segments, "alpha": 0.5,
                                     "tolerance": 0.05})
    records, texts = [], []
    t0 = time.time()
    for i in range(c.segments):
        if c.status != "running":
            break
        prompt = build_prompt(c, i, scene, tail_of(texts[-1]) if texts else "")
        text, resp = la.call_ollama(prompt, model, timeout=timeout,
                                    num_predict=predict_budget(model),
                                    num_ctx=num_ctx, keep_alive=keep_alive)
        row = c.observe(i, text)
        row.update({"prompt_chars": len(prompt),
                    "prompt_tokens": resp.get("prompt_eval_count", 0),
                    "completion_tokens": resp.get("eval_count", 0),
                    "elapsed_sec": round(time.time() - t0, 1),
                    "text": text})
        records.append(row)
        texts.append(text)
        print("[P3] seg=%d budget=%d observed=%d cum=%d remaining=%d "
              "tok=%d elapsed=%.1fs" % (
                  i, row["budget"], row["observed"], row["cumulative"],
                  row["remaining"], row["completion_tokens"],
                  row["elapsed_sec"]), flush=True)

    v = c.verdict()
    v.update({"model": model, "backend": "核显 100% GPU",
              "num_ctx": num_ctx, "keep_alive": keep_alive,
              "num_predict": predict_budget(model),
              "scene_brief": scene, "target_chars": target,
              "total_elapsed_sec": round(time.time() - t0, 1),
              "remaining_monotone": c.remaining_monotone,
              "budget_stable": c.budget_stable,
              "records": records})
    with io.open(out_fp, "w", encoding="utf-8") as f:
        json.dump(v, f, ensure_ascii=False, indent=2)
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=1200)
    ap.add_argument("--segments", type=int, default=6)
    ap.add_argument("--model", default="qwen2.5:7b")
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--num-ctx", type=int, default=8192)
    ap.add_argument("--keep-alive", default=None)
    args = ap.parse_args()
    v = run(args.target, args.model, args.segments, args.out, args.timeout,
            args.num_ctx, args.keep_alive)
    print("[P3 verdict] status=%s hit=%s total=%d [%d,%d] "
          "remaining_monotone=%s budget_stable=%s elapsed=%.1fs" % (
              v["status"], v["hit"], v["total"], v["lo"], v["hi"],
              v["remaining_monotone"], v["budget_stable"],
              v["total_elapsed_sec"]), flush=True)


if __name__ == "__main__":
    main()
