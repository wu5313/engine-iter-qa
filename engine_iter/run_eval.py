# -*- coding: utf-8 -*-
"""run_eval.py — 一致性回归测试集执行器（03 文档 B 级：Eval）

模式：
  --mode check  校验模式（零模型）：核对 eval_set 中题目的答案与当前台账是否一致
                （台账更新后题目答案过期 → 提示更新题库。防"测试集自身吃书"）
  --mode task   出题模式（WorkBuddy 执行）：生成任务包 <out>/质检任务/eval_task.md，
                由 WorkBuddy 会话大模型作答，作答结果人工/回填比对。
                判题需要 hidden 答案，故包内保留 hidden，但固定落隔离子目录并加剧透横幅
                （与 llm.workbuddy_task 同一套隔离规矩，见 FROZEN.md 第十四节）。

退出码：0=校验通过；1=题库与台账不一致（需更新）
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ledger import Ledger  # noqa: E402
from llm import TASK_SUBDIR, has_spoiler  # noqa: E402  质检任务包统一隔离常量

DEFAULT_SET = os.path.join(HERE, "eval", "eval_set.json")


def check_mode(cfg, led, cases):
    """校验题目答案与台账一致性（确定性，零模型）"""
    bad = []
    for c in cases:
        led_name = c.get("ledger")
        if not led_name:
            continue
        rows = led.load(led_name)
        key = c.get("match_field")
        val = c.get("match_value")
        row = next((r for r in rows if str(r.get(key)) == str(val)), None) if key else None
        if row is None:
            bad.append((c["id"], "台账中找不到 match %s=%s" % (key, val)))
            continue
        expect = str(row.get(c.get("answer_field"), "")).strip()
        if c["answer"].strip() not in expect and expect not in c["answer"]:
            bad.append((c["id"], "题目答案「%s」≠ 台账「%s」（%s.%s）" % (
                c["answer"], expect[:40], led_name, c.get("answer_field"))))
    return bad


def task_mode(cfg, led, cases, out_dir):
    # 快照含 hidden 原文——判题必须看到答案，故不能过滤；
    # 但必须落隔离目录 + 剧透横幅，不能与作者可读产物混放（P0-1 剧透锁旁路）。
    snapshot = {n: led.load(n) for n in
                ("state", "naming", "timeline", "foreshadow",
                 "character", "growth", "ensemble", "cp")}
    lines = ["# WorkBuddy 一致性回归测试 · 任务包", "",
             "> 执行者：WorkBuddy 会话大模型 ｜ 输出：题号 | 你的答案 | 与参考答案一致(是/否)",
             "> 存放位置：`%s/`（与报告/指导物理隔离，避免写正文时误读剧透）" % TASK_SUBDIR,
             ""]
    if has_spoiler(snapshot):
        lines += [
            "> ⚠ **本包含剧透**（台账中 `可见性=hidden` 的记录，如成长线终点、",
            ">   伏笔谜底、反派真身）——判题必需，仅供质检执行者使用。",
            ">   撰写正文时请勿与本会话共用同一上下文。", "",
        ]
    lines += ["## 台账快照", "",
             "```json",
             json.dumps(snapshot, ensure_ascii=False, indent=1),
             "```", "", "## 题目", ""]
    for i, c in enumerate(cases, 1):
        lines.append("%d. [%s] %s" % (i, c["type"], c["question"]))
        lines.append("   （参考答案：[hidden]，批对时与下方校验值比对）")
    task_dir = os.path.join(out_dir, TASK_SUBDIR)
    os.makedirs(task_dir, exist_ok=True)
    fp = os.path.join(task_dir, "eval_task.md")
    with open(fp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return fp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["check", "task"], default="check")
    ap.add_argument("--set", dest="set_path", default=DEFAULT_SET)
    ap.add_argument("--ledger-dir", default=os.path.join(HERE, "demo", "ledger"))
    ap.add_argument("--out", default=os.path.join(HERE, "output"),
                    help="输出目录；任务包固定写入 <out>/质检任务/eval_task.md")
    args = ap.parse_args()

    with open(os.path.join(HERE, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    with open(args.set_path, encoding="utf-8") as f:
        cases = json.load(f)["cases"]
    led = Ledger(args.ledger_dir)

    if args.mode == "check":
        bad = check_mode(cfg, led, cases)
        print("校验 %d 题：%d 不一致" % (len(cases), len(bad)))
        for cid, msg in bad:
            print("  ✗ %s: %s" % (cid, msg))
        if bad:
            print("→ 请更新 eval_set.json 中对应题目（题库自身也会'吃书'）")
            sys.exit(1)
        print("→ 题库与台账一致")
        sys.exit(0)
    else:
        fp = task_mode(cfg, led, cases, args.out)
        print("任务包：%s" % fp)
        with open(fp, encoding="utf-8") as f:
            txt = f.read()
        if "本包含剧透" in txt:
            print("[剧透提示] 本任务包含 hidden 判题答案；"
                  "撰写正文时请勿与本会话共用同一上下文。")
        # 输出目录在项目内时，提示扫描排除质检任务目录（与 run_pipeline 同口径）
        cur = os.path.abspath(args.out)
        for _ in range(6):
            if os.path.exists(os.path.join(cur, "project.json")) or \
               os.path.exists(os.path.join(cur, "04_台账", "project.json")):
                print("[扫描提示] 输出目录位于项目内；扫描项目时请排除「%s」目录。" % TASK_SUBDIR)
                break
            nxt = os.path.dirname(cur)
            if nxt == cur:
                break
            cur = nxt


if __name__ == "__main__":
    main()
