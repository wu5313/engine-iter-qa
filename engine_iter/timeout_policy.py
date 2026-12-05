# -*- coding: utf-8 -*-
"""timeout_policy.py — 三态超时回退策略（C107-ITER / M4，零第三方依赖）。

三态沿用 run_manifest.py 的 new / resume / duplicate；本模块只做确定性判定与
可回放的回退计划，不执行任务、不写正文、不并发编排、不改 findings/报告/退出码。

未配置时行为（显式锁定）：
  config.timeout_policy 缺失或 enabled=false → 全量 noop；不产超时工件，不打印，
  不触碰 run_manifest/findings/报告/退出码。
  enabled=true 但某状态未配置 → 使用该状态内置默认阈值与回退动作；
  缺时间戳/时间不可解析 → 不判定超时（noop），避免误触发回退。
"""
from __future__ import unicode_literals

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone

CHANGE = "C107-ITER"
STATES = ("new", "resume", "duplicate")
FORMAL_NAME = "timeout_policy_C{chapter:03d}.json"

UNCONFIGURED_BEHAVIOR = (
    "未配置 timeout_policy 时 enabled=false/noop；不写工件、不改 findings/报告/退出码；"
    "enabled=true 时缺状态字段按内置默认值处理，缺时间戳不判超时。"
)

DEFAULT_REPLAY_STEPS = {
    "new": ["读取 new 记录", "串行重启当前章阶段", "保留原 plan_hash"],
    "resume": ["读取 resume 记录", "沿原 attempt 串行续跑", "不新建并行分支"],
    "duplicate": ["读取 duplicate 记录", "复用已完成 outputs", "串行返回缓存结论"],
}

DEFAULT_POLICY = {
    "enabled": False,
    "states": {
        "new": {
            "timeout_sec": 3600,
            "fallback_action": "restart_new_attempt",
            "replay_steps": list(DEFAULT_REPLAY_STEPS["new"]),
            "description": "new 超时：串行重启当前章阶段",
        },
        "resume": {
            "timeout_sec": 1800,
            "fallback_action": "continue_running_attempt",
            "replay_steps": list(DEFAULT_REPLAY_STEPS["resume"]),
            "description": "resume 超时：沿原 attempt 串行续跑",
        },
        "duplicate": {
            "timeout_sec": 300,
            "fallback_action": "reuse_done_outputs",
            "replay_steps": list(DEFAULT_REPLAY_STEPS["duplicate"]),
            "description": "duplicate 超时：复用 done 记录 outputs",
        },
    },
    "unconfigured_behavior": UNCONFIGURED_BEHAVIOR,
}


def from_config(cfg=None):
    """读取 config.timeout_policy；缺失/非法字段回落到内置默认值。"""
    raw = (cfg or {}).get("timeout_policy") if isinstance(cfg, dict) else {}
    if not isinstance(raw, dict):
        raw = {}
    raw_states = raw.get("states") if isinstance(raw.get("states"), dict) else {}
    states = {}
    for state in STATES:
        item = raw_states.get(state)
        if not isinstance(item, dict):
            item = {}
        default = DEFAULT_POLICY["states"][state]
        replay = item.get("replay_steps")
        if not isinstance(replay, list) or not replay:
            replay = list(default["replay_steps"])
        try:
            timeout_sec = int(item.get("timeout_sec", default["timeout_sec"]))
        except (TypeError, ValueError):
            timeout_sec = default["timeout_sec"]
        if timeout_sec < 0:
            timeout_sec = default["timeout_sec"]
        states[state] = {
            "timeout_sec": timeout_sec,
            "fallback_action": str(item.get("fallback_action")
                                   or default["fallback_action"]),
            "replay_steps": [str(x) for x in replay],
            "description": str(item.get("description") or default["description"]),
        }
    return {
        "enabled": bool(raw.get("enabled", DEFAULT_POLICY["enabled"])),
        "states": states,
        "unconfigured_behavior": UNCONFIGURED_BEHAVIOR,
    }


def _as_datetime(value):
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value or "").strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
                try:
                    dt = datetime.strptime(text, fmt)
                    break
                except ValueError:
                    continue
            else:
                return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _stable_hash(payload):
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def plan(state, record=None, now=None, cfg=None, policy=None):
    """返回三态超时判定与可回放回退计划；永不产 critical/finding。"""
    pol = policy or from_config(cfg)
    rec = record if isinstance(record, dict) else {}
    state = str(state or "")
    result = {
        "change": CHANGE,
        "state": state,
        "enabled": bool(pol.get("enabled")),
        "supported": state in STATES,
        "timed_out": False,
        "action": "noop",
        "fallback_action": "",
        "replay_steps": [],
        "elapsed_sec": -1,
        "timeout_sec": -1,
        "reason": "",
        "serial_only": True,
        "unconfigured_behavior": UNCONFIGURED_BEHAVIOR,
    }
    if state not in STATES:
        result["reason"] = "unsupported_state"
        return result
    rule = pol["states"][state]
    result["fallback_action"] = rule["fallback_action"]
    result["replay_steps"] = list(rule["replay_steps"])
    result["timeout_sec"] = rule["timeout_sec"]
    if not pol.get("enabled"):
        result["reason"] = "disabled_by_default"
        return result
    started = _as_datetime(rec.get("updated_at") or rec.get("created_at"))
    current = _as_datetime(now) if now is not None else datetime.now(timezone.utc)
    if started is None or current is None:
        result["reason"] = "timestamp_unavailable_no_timeout"
        return result
    elapsed = max(0, int((current - started).total_seconds()))
    result["elapsed_sec"] = elapsed
    if elapsed < rule["timeout_sec"]:
        result["reason"] = "within_timeout"
        return result
    result["timed_out"] = True
    result["action"] = rule["fallback_action"]
    result["reason"] = "timeout_reached_serial_fallback"
    result["sha256"] = _stable_hash({
        "change": CHANGE, "state": state, "action": result["action"],
        "replay_steps": result["replay_steps"],
        "timeout_sec": result["timeout_sec"],
    })
    return result


def replay(decision):
    """把 plan() 的回退动作展开为可回放步骤序列（无副作用）。"""
    if not isinstance(decision, dict) or not decision.get("timed_out"):
        return []
    return [{"seq": i + 1, "action": decision.get("action", ""), "step": step}
            for i, step in enumerate(decision.get("replay_steps") or [])]


def _atomic_write_json(fp, obj):
    parent = os.path.dirname(os.path.abspath(fp))
    if parent:
        os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".timeout_", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, fp)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return fp


def apply(out_dir, chapter_no, state, record=None, cfg=None, now=None,
          trace_id=""):
    """超时且开启时落盘回退工件；默认关闭/未超时时不写任何文件。"""
    pol = from_config(cfg)
    decision = plan(state, record=record, now=now, cfg=None, policy=pol)
    if not pol.get("enabled") or not decision.get("timed_out"):
        return {"written": False, "decision": decision, "path": ""}
    artifact = {
        "version": "1.0",
        "change": CHANGE,
        "chapter": int(chapter_no or 0),
        "trace_id": str(trace_id or ""),
        "serial_only": True,
        "decision": decision,
        "replay": replay(decision),
    }
    fp = os.path.join(out_dir or ".", FORMAL_NAME.format(
        chapter=int(chapter_no or 0)))
    _atomic_write_json(fp, artifact)
    return {"written": True, "decision": decision, "path": fp,
            "artifact": artifact}
