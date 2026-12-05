# -*- coding: utf-8 -*-
"""merge_regression.py — 分支合并后语义回归包（P3-3，零第三方依赖）

branch_merge 只生成人工确认清单；确认后需要一个可被会话大模型执行的回归任务，
把「确认差异」转成下一轮质检输入。本模块只落任务包，不调用模型、不改正文、
不写八表事实。
"""
import argparse
import json
import os
import sys
from datetime import datetime

import branch_merge
import branch_scope
import llm

TASK_PREFIX = "merge_regression_"


def _now():
    return datetime.now().isoformat(timespec="seconds")


def load_confirmation(project_root, branch, out_dir):
    bid = branch_scope.validate(branch)
    branch_dir = branch_scope.scope_dir(os.path.abspath(project_root or "."),
                                        out_dir or ".", bid)
    fp = os.path.join(branch_dir, "merge_confirmation.json")
    if not os.path.exists(fp):
        raise FileNotFoundError("分支尚未人工确认：%s" % fp)
    with open(fp, encoding="utf-8-sig") as f:
        payload = json.load(f)
    return fp, payload


def build(project_root, branch, out_dir, chapter_no=None, ledger_dir=""):
    """生成合并后语义回归任务包，落 <out>/质检任务/。"""
    fp_conf, payload = load_confirmation(project_root, branch, out_dir)
    bid = branch_scope.validate(branch)
    decisions = payload.get("decisions") or {}
    branch_dir = os.path.dirname(fp_conf)
    plan_fp = os.path.join(branch_dir, "merge_plan_%s.md" % bid)
    plan_text = ""
    if os.path.exists(plan_fp):
        with open(plan_fp, encoding="utf-8-sig") as f:
            plan_text = f.read()

    lines = [
        "# 分支合并后语义回归任务包 · %s\n" % bid,
        "> 执行者：WorkBuddy 会话大模型 ｜ 输出：JSON 数组 "
        "[{severity,title,detail,evidence}]，无问题输出 []\n",
        "> 本包仅供检查者；不得据此自动改正文或写回八表事实字段。\n",
        "> 生成时间：%s ｜ 章号：%s ｜ 确认人：%s\n" % (
            _now(), chapter_no or "未指定", payload.get("owner") or "未记录"),
        "",
        "## 一、人工确认结论\n",
        "```json",
        json.dumps(payload, ensure_ascii=False, indent=2),
        "```",
        "",
        "## 二、待回归检查项\n",
        "1. 差异文件是否逐项有人工理由，未确认项不得进入主线。\n",
        "2. 分支新增审校工单是否在下一轮质检中闭环。\n",
        "3. 派生缓存是否通过 memory_sync apply 刷新（禁止手改台账）。\n",
        "4. 境界/伤势/成长阶段/实际回收章等规范事实是否未被自动写回。\n",
        "5. 合并后是否重跑章级流水线，findings 是否无新增 critical。\n",
        "",
        "## 三、合并计划原文（供证据定位）\n",
        "来源：%s\n\n" % (os.path.basename(plan_fp) if os.path.exists(plan_fp)
                       else "未找到合并清单，仅按确认结论检查"),
        plan_text or "（未找到合并清单，仅按确认结论检查）",
    ]
    if llm.has_spoiler(payload):
        lines.insert(3, "> ⚠ **本包含剧透**（确认结论或合并清单含 hidden 数据），"
                        "仅供合并后质检，勿与写正文会话共用上下文。")
    task_dir = os.path.join(out_dir or ".", llm.TASK_SUBDIR)
    os.makedirs(task_dir, exist_ok=True)
    fp = os.path.join(task_dir, "%s%s.md" % (TASK_PREFIX, bid))
    with open(fp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return {"file": fp, "branch": bid, "decisions": len(decisions),
            "writes_ledger": False, "chapter_no": chapter_no,
            "ledger_dir": ledger_dir or ""}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--branch", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--chapter-no", type=int, default=None)
    ap.add_argument("--ledger-dir", default="")
    args = ap.parse_args()
    out = build(args.project, args.branch, args.out, args.chapter_no,
                args.ledger_dir)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
