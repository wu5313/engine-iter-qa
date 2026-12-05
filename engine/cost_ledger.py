# -*- coding: utf-8 -*-
"""cost_ledger.py — 章级成本与资源账本（零第三方依赖）

两类账本共用一张表：
- API 模式：端点返回 usage 时记精确 prompt/completion tokens 与按价计算的金额；
  usage 缺失则金额为 0，不伪造账单。
- WorkBuddy 模式：拿不到真实 token，按 chars/token 估代理 token，再按
  credits_per_1k_tokens 估积分（平台按积分扣费），乘 cny_per_credit 折金额；
  记录明确标记 proxy，不冒充平台账单。

本模块只记账与汇总，不调用模型、不改配置。
"""
import argparse
import csv
import json
import os
import sys
from datetime import datetime

HEADER = ["chapter_no", "module", "chars_in", "chars_out", "model",
          "prompt_tokens", "completion_tokens", "total_tokens", "credits",
          "cost_estimate", "elapsed_sec", "status", "note", "timestamp"]


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _ensure(path):
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerow(HEADER)


def _fieldnames(path):
    """按实际表头追加，旧账表没有 credits 列时不串列。"""
    if not os.path.exists(path):
        return HEADER
    with open(path, encoding="utf-8-sig", newline="") as f:
        try:
            return next(csv.reader(f)) or HEADER
        except StopIteration:
            return HEADER


def append(path, chapter_no=0, module="", chars_in=0, chars_out=0,
           model="", elapsed_sec=0.0, status="ok", note="",
           prompt_tokens=0, completion_tokens=0, credits=0, cost_estimate=0.0):
    _ensure(path)
    pt, ct = int(prompt_tokens or 0), int(completion_tokens or 0)
    row = {
        "chapter_no": int(chapter_no or 0),
        "module": module or "",
        "chars_in": int(chars_in or 0),
        "chars_out": int(chars_out or 0),
        "model": model or "",
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "total_tokens": pt + ct,
        "credits": int(credits or 0),
        "cost_estimate": round(float(cost_estimate or 0.0), 6),
        "elapsed_sec": round(float(elapsed_sec or 0.0), 3),
        "status": status or "ok",
        "note": note or "",
        "timestamp": _now(),
    }
    with open(path, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=_fieldnames(path), extrasaction="ignore")
        w.writerow(row)
    return row


def record_usage(path, chapter_no=0, tier="", model="", usage=None,
                 prompt_price=0.0, completion_price=0.0, status="",
                 module="api.chat"):
    """记录 API 返回的精确 usage；usage 缺失标 usage_not_reported，金额为 0。"""
    usage = usage or {}
    pt = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
    ct = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
    # 调用方未显式给状态时按 usage 是否存在推导；防止「没 usage 却记 ok」。
    status = status or ("ok" if (pt or ct) else "usage_not_reported")
    cost = (pt / 1000.0 * float(prompt_price or 0.0) +
            ct / 1000.0 * float(completion_price or 0.0))
    return append(path, chapter_no=chapter_no, module=module, model=model or tier,
                  prompt_tokens=pt, completion_tokens=ct, cost_estimate=cost,
                  status=status, note="api_usage")


def record_workbuddy(path, chapter_no=0, module="workbuddy.task",
                     prompt_tokens=0, completion_tokens=0,
                     credits=0, cny_per_credit=0.0,
                     prompt_price=0.0, completion_price=0.0,
                     currency="", note=""):
    """记录 WorkBuddy 代理账单；平台按积分扣费时优先用 credits 折金额。"""
    pt, ct = int(prompt_tokens or 0), int(completion_tokens or 0)
    cr = int(credits or 0)
    if cr:
        # 积分原生口径：金额 = 估算积分 × 元/积分（如 10 元 200 积分 = 0.05）。
        cost = cr * float(cny_per_credit or 0.0)
    else:
        # 兼容旧调用：未给积分时退回 token 单价口径。
        cost = (pt / 1000.0 * float(prompt_price or 0.0) +
                ct / 1000.0 * float(completion_price or 0.0))
    tag = "proxy_workbuddy;currency=%s;credits=%d;%s" % (
        currency or "unknown", cr, note or "")
    return append(path, chapter_no=chapter_no, module=module, model="workbuddy",
                  prompt_tokens=pt, completion_tokens=ct, credits=cr,
                  cost_estimate=cost, status="proxy", note=tag)


def has_note(path, module, note_contains):
    """按 module + note 子串判断某条代理账单是否已记，避免回填重复计数。"""
    needle = str(note_contains or "")
    for r in rows(path):
        if r.get("module") == module and needle and needle in str(r.get("note", "")):
            return True
    return False


def rows(path, chapter_no=None):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        all_rows = list(csv.DictReader(f))
    if chapter_no is None:
        return all_rows
    return [r for r in all_rows
            if int(r.get("chapter_no", 0) or 0) == int(chapter_no)]


def summary(path, chapter_no=None):
    rs = rows(path, chapter_no)
    out = {"records": len(rs), "chars_in": 0, "chars_out": 0,
           "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
           "credits": 0, "cost_estimate": 0.0, "elapsed_sec": 0.0, "failed": 0,
           "statuses": {}, "modules": {}}
    for r in rs:
        out["chars_in"] += int(r.get("chars_in", 0) or 0)
        out["chars_out"] += int(r.get("chars_out", 0) or 0)
        out["prompt_tokens"] += int(r.get("prompt_tokens", 0) or 0)
        out["completion_tokens"] += int(r.get("completion_tokens", 0) or 0)
        out["total_tokens"] += int(r.get("total_tokens", 0) or 0)
        out["credits"] += int(r.get("credits", 0) or 0)
        out["cost_estimate"] += float(r.get("cost_estimate", 0) or 0)
        out["elapsed_sec"] += float(r.get("elapsed_sec", 0) or 0)
        st = r.get("status", "") or "(empty)"
        out["statuses"][st] = out["statuses"].get(st, 0) + 1
        if r.get("status") in ("failed", "error", "blocked"):
            out["failed"] += 1
        mod = r.get("module", "") or "(empty)"
        m = out["modules"].setdefault(mod, {
            "records": 0, "chars_in": 0, "chars_out": 0, "prompt_tokens": 0,
            "completion_tokens": 0, "total_tokens": 0, "credits": 0,
            "cost_estimate": 0.0, "statuses": {}})
        m["records"] += 1
        m["chars_in"] += int(r.get("chars_in", 0) or 0)
        m["chars_out"] += int(r.get("chars_out", 0) or 0)
        m["prompt_tokens"] += int(r.get("prompt_tokens", 0) or 0)
        m["completion_tokens"] += int(r.get("completion_tokens", 0) or 0)
        m["total_tokens"] += int(r.get("total_tokens", 0) or 0)
        m["credits"] += int(r.get("credits", 0) or 0)
        m["cost_estimate"] += float(r.get("cost_estimate", 0) or 0)
        st = r.get("status", "") or "(empty)"
        m["statuses"][st] = m["statuses"].get(st, 0) + 1
    out["elapsed_sec"] = round(out["elapsed_sec"], 3)
    out["cost_estimate"] = round(out["cost_estimate"], 6)
    for m in out["modules"].values():
        m["cost_estimate"] = round(m["cost_estimate"], 6)
    return out


def check(path, chapter_no, limit_chars=0):
    """按字符消耗做成本代理阈值。limit<=0 表示未配置，不伪造告警。"""
    s = summary(path, chapter_no)
    limit = int(limit_chars or 0)
    if limit <= 0:
        return True, {"enabled": False, "reason": "成本限额未配置", **s}
    char_used = s["chars_in"] + s["chars_out"]
    token_used = s["total_tokens"]
    used = token_used if token_used > 0 else char_used
    unit = "tokens" if token_used > 0 else "chars"
    ok = used <= limit
    return ok, {"enabled": True, "limit": limit, "unit": unit,
                "used": used, "used_chars": char_used, "limit_chars": limit,
                "over": not ok, **s}


def report(out_dir, chapter_no=None):
    """生成 Markdown 账单报告，明确区分 WorkBuddy proxy 与 API 精确 usage。"""
    fp = os.path.join(out_dir or ".", "cost_ledger.csv")
    s = summary(fp, chapter_no)
    scope = "第 %d 章" % chapter_no if chapter_no else "全部章节"
    wb_records = sum(m["records"] for mod, m in s["modules"].items()
                     if mod.startswith("workbuddy."))
    api_records = sum(m["records"] for mod, m in s["modules"].items()
                      if mod.startswith("api."))
    lines = ["# 使用成本报告 · %s\n" % scope,
             "> `proxy` = WorkBuddy 代理估算：chars→代理 token→估算积分→"
             "元/积分（如 10 元 200 积分 = 0.05 元/积分），不是厂商账单；"
             "`api_usage` = 端点返回 usage 的精确统计；"
             "`usage_not_reported` 金额为 0，不伪造账单。\n",
             "> 金额币种取决于各自价格配置；proxy 与 API 若币种不同不应直接相加。\n",
             "## 汇总\n",
             "- 记录数：%d（WorkBuddy proxy %d ｜ API %d ｜ 其他资源代理 %d）" % (
                 s["records"], wb_records, api_records,
                 s["records"] - wb_records - api_records),
             "- 输入 token（含 proxy）：%d" % s["prompt_tokens"],
             "- 输出 token（含 proxy）：%d" % s["completion_tokens"],
             "- 合计 token：%d" % s["total_tokens"],
             "- WorkBuddy 估算积分：%d" % s["credits"],
             "- 估算金额：%s" % s["cost_estimate"],
             "- 状态分布：%s" % json.dumps(s["statuses"], ensure_ascii=False),
             "",
             "## 按模块\n",
             "| 模块 | 记录 | 输入token | 输出token | 积分 | 金额 | 状态 |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for mod, m in sorted(s["modules"].items()):
        lines.append("| %s | %d | %d | %d | %d | %s | %s |" % (
            mod, m["records"], m["prompt_tokens"], m["completion_tokens"],
            m["credits"], m["cost_estimate"],
            json.dumps(m["statuses"], ensure_ascii=False)))
    out_fp = os.path.join(out_dir or ".", "cost_report.md")
    with open(out_fp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return out_fp, s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["summary", "report"])
    ap.add_argument("--out", required=True, help="运行产物目录")
    ap.add_argument("--chapter-no", type=int, default=None)
    args = ap.parse_args()
    if args.action == "summary":
        fp = os.path.join(args.out, "cost_ledger.csv")
        print(json.dumps(summary(fp, args.chapter_no), ensure_ascii=False, indent=2))
    else:
        fp, s = report(args.out, args.chapter_no)
        print(json.dumps({"file": fp, "summary": s}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
