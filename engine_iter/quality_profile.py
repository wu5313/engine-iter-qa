# -*- coding: utf-8 -*-
"""quality_profile.py — 统一质量画像聚合器（B1 / C067-ITER / C106-ITER，零依赖）

把**已有**检测器的输出聚合成一份 `quality-profile.json`，不新增模型调用、
不改任何门禁判定。第一性原理：已算出的指标若不汇总，人工无法横向比较；
重复实现指标会造成口径漂移，因此本模块只读现有指标与 findings。

字段与边界：
- bench_percentile：来自 webnovel_panel 参考分布；无参考文件时为 null 并标注原因，
  不得用"代理分数"冒充人类网文百分位；
- tension：100-Endings 真张力仍未实现，status 保持 not_measured（门禁/下游口径零漂移）；
  C106-ITER 在此挂 tension_proxy 的确定性观测代理（proxy_available + proxy），
  明确标注"代理非真值、零模型调用、不进门禁"，禁止把章末标点钩子当作张力真值；
- rhythm：来自 text_metrics 的确定性诊断口径；
- verdict：只汇总 critical/warning 计数与 hold 状态，不新增判定。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import tempfile

import text_metrics
import tension_proxy  # C106-ITER: M7 轻量观测代理，零模型调用
from wordcount import count_chars

NAME = "quality-profile.json"


def _load_json(path):
    if not path or not os.path.isfile(path):
        return None
    try:
        with io.open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def reference_path(ledger_dir="", out_dir=""):
    """参考分布只从显式位置读取：项目台账优先，运行目录次之。"""
    for cand in (os.path.join(ledger_dir or "", "webnovel_reference.json"),
                 os.path.join(out_dir or "", "webnovel_reference.json")):
        if cand and os.path.isfile(cand):
            return cand
    return ""


def collect(body, card_text="", chapter_no=0, ledger_dir="", out_dir="",
            findings=None, hold=None, cfg=None):
    """聚合已有指标；任何子项不可用都显式标注，不静默省略。"""
    body = body or ""
    findings = [f for f in (findings or []) if isinstance(f, dict)]
    critical = sum(1 for f in findings if f.get("severity") == "critical")
    warning = sum(1 for f in findings if f.get("severity") == "warning")

    ref = reference_path(ledger_dir, out_dir)
    bench = {"status": "not_measured", "percentile": None,
             "note": "无 webnovel_reference.json；未建参考分布，不得声称百分位"}
    if ref:
        try:
            import webnovel_panel as wp
            scored = wp.score(body, wp.load_reference(ref), card_text, chapter_no)
            bench = {"status": "proxy", "percentile": scored.get("composite"),
                     "reference": os.path.basename(ref),
                     "dimensions": [d.get("dimension") for d in scored.get("dimensions", [])],
                     "note": "确定性代理面板；语义维度须由 AF 任务包回填"}
        except (ImportError, OSError, ValueError, TypeError) as ex:
            bench = {"status": "error", "percentile": None, "note": str(ex)}

    style = _load_json(os.path.join(ledger_dir or "", "style_profile.json")) or {}
    rhythm = {"metrics": text_metrics.profile(body),
              "source": "text_metrics（诊断口径，非门禁）",
              "profile_present": bool(style),
              "note": "发布判据仍由 release_gate R13/R14/R15 承担"}

    # C106-ITER: 只观测、不判定；真 100-Endings 未实现，故 status 维持 not_measured。
    proxy = tension_proxy.analyze(body, chapter_no)
    tension = {
        "status": "not_measured",
        "curve": None,
        "proxy_available": True,
        "proxy_status": proxy["status"],
        "proxy": proxy,
        "boundary": dict(proxy["boundary"]),
        # C106-ITER: 顶层边界键属于 proxy，不表示真张力已测量。
        "not_100_endings": proxy["not_100_endings"],
        "model_calls": proxy["model_calls"],
        "verdict": proxy["verdict"],
        "note": ("100-Endings 真张力未测；proxy 为确定性观测代理（非真值、"
                 "零模型调用、不进门禁、不产 critical）"),
    }

    return {
        "version": "1.0",
        "chapter": int(chapter_no or 0),
        "chars": count_chars(body),
        "bench_percentile": bench,
        "tension": tension,
        "rhythm": rhythm,
        "verdict": {"hold": bool(hold), "critical": critical, "warning": warning,
                    "label": "HOLD" if hold else ("BLOCK" if critical else "OK")},
        "integration": "只读聚合，不新增判定、不调用模型",
    }


def write(out_dir, data):
    """原子落盘，避免读者看到半份画像。"""
    if not out_dir:
        return ""
    os.makedirs(out_dir, exist_ok=True)
    fp = os.path.join(out_dir, NAME)
    fd, tmp = tempfile.mkstemp(prefix=".quality_", suffix=".tmp", dir=out_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, fp)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return fp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["build"])
    ap.add_argument("--chapter", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ledger-dir", default="")
    ap.add_argument("--chapter-no", type=int, default=1)
    ap.add_argument("--card", default="")
    args = ap.parse_args()
    with io.open(args.chapter, encoding="utf-8-sig") as f:
        body = f.read()
    card = ""
    if args.card and os.path.isfile(args.card):
        with io.open(args.card, encoding="utf-8-sig") as f:
            card = f.read()
    data = collect(body, card, args.chapter_no, args.ledger_dir, args.out)
    fp = write(args.out, data)
    print("统一质量画像：%s（bench=%s，tension=%s）" % (
        fp, data["bench_percentile"]["status"], data["tension"]["status"]))


if __name__ == "__main__":
    main()
