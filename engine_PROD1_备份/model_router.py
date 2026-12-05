# -*- coding: utf-8 -*-
"""model_router.py — API 模式多通道热备（零第三方依赖）

解决的问题：主模型超时/限流时不能整条流水线停摆；但"备用模型"不能只是口号。
本模块按 config.model_router.backups 给出确定性候选顺序，并记录健康状态。

硬边界：不自动探测外部端点、不伪造实测可用性；mode=workbuddy 时明确返回
workbuddy_mode，不调用任何外部模型。真实调用只经 LLMClient.chat()，
usage 由 llm.py 写入 cost_ledger。
"""
import argparse
import csv
import json
import os
import sys
from datetime import datetime

HEADER = ["timestamp", "tier", "status", "reason", "chapter_no"]


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _valid_tier(tier):
    """档位白名单：防止配置写出 backups 后无人消费的死键。"""
    tiers = {"light": "light", "standard": "standard", "reasoning": "reasoning"}
    if tier == "light":
        return tiers.get("light")
    if tier == "standard":
        return tiers.get("standard")
    if tier == "reasoning":
        return tiers.get("reasoning")
    return ""


def _ready(cfg, tier):
    tiers = cfg.get("model_tiers") or {}
    t = tiers.get(tier) or {}
    return bool(t.get("base_url") and t.get("api_key")), t.get("model", "")


def plan(cfg, tier, failed=None):
    """返回候选通道计划；只按配置与显式失败列表判断，不联网探测。"""
    mr = cfg.get("model_router") or {}
    mode = (cfg.get("meta") or {}).get("mode", "workbuddy")
    tier = _valid_tier(tier) or tier
    failed = set(_valid_tier(x) or x for x in (failed or []))
    candidates = [tier] + list((mr.get("backups") or {}).get(tier, []))
    candidates = [_valid_tier(x) or x for x in candidates]
    seen, out = set(), []
    for cand in candidates:
        if cand in seen:
            continue
        seen.add(cand)
        ready, model = _ready(cfg, cand)
        if mode != "api":
            status = "workbuddy_mode"
        elif cand in failed:
            status = "failed_excluded"
        elif not ready:
            status = "not_configured"
        else:
            status = "ready"
        out.append({"tier": cand, "model": model, "ready": ready,
                    "status": status,
                    "order": len(out) + 1})
    usable = [x for x in out if x["status"] == "ready"]
    return {"mode": mode, "enabled": bool(mr.get("enabled", True)),
            "max_retries": int(mr.get("max_retries", 3) or 3),
            "candidates": out, "usable": usable,
            "note": "" if usable else "无可用 API 通道；workbuddy 模式应走任务包"}

def health(cfg, tier, failed=None):
    return plan(cfg, tier, failed)


def record_health(out_dir, tier, status, reason="", chapter_no=0):
    fp = os.path.join(out_dir or ".", "model_health.csv")
    os.makedirs(os.path.dirname(os.path.abspath(fp)), exist_ok=True)
    need_header = not os.path.exists(fp)
    row = {"timestamp": _now(), "tier": tier, "status": status,
           "reason": reason or "", "chapter_no": int(chapter_no or 0)}
    with open(fp, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HEADER)
        if need_header:
            w.writeheader()
        w.writerow(row)
    return row


def chat_with_failover(cfg, tier, system, user, out_dir="", chapter_no=0,
                       failed=None, **kwargs):
    """按候选顺序实际调用；返回首个成功结果。不自动判定端点健康。"""
    from llm import LLMClient
    pr = plan(cfg, tier, failed)
    if not pr["enabled"]:
        record_health(out_dir, tier, "disabled", "config.model_router.enabled=false",
                      chapter_no)
        return None
    client = LLMClient(cfg, out_dir=out_dir)
    failed_now = set(failed or [])
    for cand in pr["candidates"]:
        if cand["status"] != "ready":
            record_health(out_dir, cand["tier"], cand["status"],
                          "配置未就绪或显式排除", chapter_no)
            continue
        content = client.chat(cand["tier"], system, user,
                              chapter_no=chapter_no, **kwargs)
        if content:
            record_health(out_dir, cand["tier"], "ok", "", chapter_no)
            return {"tier": cand["tier"], "model": cand["model"],
                    "content": content}
        failed_now.add(cand["tier"])
        record_health(out_dir, cand["tier"], "failed",
                      "LLMClient.chat 未返回内容", chapter_no)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["plan", "health"])
    ap.add_argument("--config", default=os.path.join(os.path.dirname(__file__),
                                                     "config.json"))
    ap.add_argument("--tier", choices=["light", "standard", "reasoning"],
                    default="standard")
    ap.add_argument("--failed", default="", help="逗号分隔的失败档位")
    args = ap.parse_args()
    with open(args.config, encoding="utf-8-sig") as f:
        cfg = json.load(f)
    failed = [x for x in args.failed.split(",") if x]
    out = plan(cfg, args.tier, failed)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
