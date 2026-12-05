# -*- coding: utf-8 -*-
"""model_baseline.py — 模型/prompt/检索参数基线（零第三方依赖）

解决的问题：模型或 prompt 悄悄变更后，回归指标会漂移，但没人知道是哪次变更导致。
本模块把影响生成行为的关键配置段做指纹快照；升级前必须显式比对。

边界：只指纹化配置，不锁定厂商服务端真实模型行为；不自动回滚、不改配置。
"""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime

BASELINE_FILE = "model_baseline.json"
WATCHED_SECTIONS = (
    "model_tiers", "experts", "quality_rules", "routing_rules",
    "baseline_experts", "context", "hybrid_retrieval", "semantic_vector",
    "temporal_kg", "moe_scheduler",
)


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _hash(obj):
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def fingerprint(cfg):
    """按配置段给指纹，便于定位是哪一段变了。"""
    cfg = cfg or {}
    sections = {name: _hash(cfg.get(name)) for name in WATCHED_SECTIONS}
    return {"version": 1, "sections": sections, "overall": _hash(sections)}


def snapshot(cfg, out_dir, name="manual", note="", config_path=""):
    fp = os.path.join(out_dir or ".", BASELINE_FILE)
    os.makedirs(os.path.dirname(os.path.abspath(fp)), exist_ok=True)
    data = fingerprint(cfg)
    data.update({"name": name or "manual", "note": note or "",
                 "config_path": config_path or "", "created_at": _now()})
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return fp, data


def load(out_dir):
    fp = os.path.join(out_dir or ".", BASELINE_FILE)
    if not os.path.exists(fp):
        return None
    with open(fp, encoding="utf-8-sig") as f:
        return json.load(f)


def check(cfg, out_dir, strict=True):
    """比对当前配置与基线。无基线时显式 absent，不伪造通过。"""
    base = load(out_dir)
    if not base:
        return {"status": "absent", "ok": True, "changed": [],
                "note": "无模型基线；用 snapshot 建立基线后再启用升级门禁"}
    cur = fingerprint(cfg)
    old_sections = base.get("sections") or {}
    changed = [name for name in WATCHED_SECTIONS
               if old_sections.get(name) != cur["sections"].get(name)]
    ok = not changed
    return {"status": "changed" if changed else "match", "ok": ok if strict else True,
            "changed": changed, "baseline": base.get("name", ""),
            "current_overall": cur["overall"],
            "baseline_overall": base.get("overall", "")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["snapshot", "check"])
    ap.add_argument("--config", default=os.path.join(os.path.dirname(__file__),
                                                     "config.json"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", default="manual")
    ap.add_argument("--note", default="")
    ap.add_argument("--no-strict", action="store_true")
    args = ap.parse_args()
    with open(args.config, encoding="utf-8-sig") as f:
        cfg = json.load(f)
    if args.action == "snapshot":
        fp, data = snapshot(cfg, args.out, args.name, args.note, args.config)
        print(json.dumps({"file": fp, **data}, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(check(cfg, args.out, strict=not args.no_strict),
                         ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
