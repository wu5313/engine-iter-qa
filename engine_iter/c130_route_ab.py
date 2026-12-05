# -*- coding: utf-8 -*-
"""C130-ITER：门控路由 ON/OFF 单变量对照执行器（只读产出 + 真实子进程执行）。

第一性：路由的边际能力只能由「同一章、同一台账、同一配置，仅开关不同」的两臂
真实执行之差来回答。因此本工具做的事只有三件：
1. 真实起两个子进程跑同一条 run_pipeline.py 命令（差别只有 --route-off）；
2. 逐条留证：命令行、PID、起止时间、rc、[路由]/[专家] 原始行、产物路径；
3. 证明自变量确被施加（OFF 臂 active 恰为 baseline 且 would_route 与 ON 臂一致），
   否则判 INVALID —— 这是 C077 的教训，不证明自变量生效就下结论等于没做实验。

工具本身不改 config、不改 routing_rules、不改专家逻辑；`--route-off` 是
run_pipeline.py 的 opt-in 开关，缺省不开时生产行为与 C129 完全一致。

用法：
  python c130_route_ab.py --root . --out-root output/c130_route_ab \
      --chapters 31-60 --ledger demo/ledger
"""
from __future__ import unicode_literals

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__)) or "."
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from expert_marginal_audit import PLACEHOLDER_MARKERS, _severity  # noqa: E402

CH_DIR = os.path.join("output", "c087_xuanhuan_corpus", "chapters")
CHAPTER_FILE = "第%04d章.md"
ROUTE_LINE_RE = re.compile(
    r"^\[路由\] 基线 (\[.*?\]) \+ 路由 (\[.*?\]) → 激活专家 (\[.*?\]) \| 生成专家 (\S+)")
EXPERTS_LINE_RE = re.compile(r"^\[专家\] 激活 (\d+) 个，成功 (\d+) 个，失败 (\d+) 个")
CH_RE = re.compile(r"第\s*(\d+)\s*章")
ROW_RE = re.compile(r"^\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)\|")
FIXTURE_MARK = "foreshadow.csv"


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ledger_snapshot(ledger_dir):
    out = {}
    root = os.path.join(HERE, ledger_dir)
    for name in sorted(os.listdir(root)):
        fp = os.path.join(root, name)
        if os.path.isfile(fp):
            out[name] = sha256_file(fp)
    return out


def parse_report(path):
    """解析报告表格行，返回 [{severity, expert, body, evidence}]。"""
    rows = []
    with io.open(path, encoding="utf-8") as f:
        text = f.read()
    for line in text.splitlines():
        m = ROW_RE.match(line)
        if not m:
            continue
        sev_raw, code, body, evi = m.group(1).strip(), m.group(2).strip(), \
            m.group(3).strip(), m.group(4).strip()
        if not re.match(r"^(E\d+|G\d+|RG)$", code):
            continue
        rows.append({"severity": _severity(sev_raw), "expert": code,
                     "body": body, "evidence": evi})
    return rows, text


def fingerprint(row):
    norm = re.sub(r"\s+", " ", "%s|%s|%s" % (row["severity"], row["expert"], row["body"])).strip()
    # 仅用于「同章两臂行级去重」的稳定指纹，不承担任何安全语义；显式声明
    # usedforsecurity=False，既表明意图也让 bandit B324 不再误判（digest 不变）。
    return hashlib.sha1(norm.encode("utf-8"), usedforsecurity=False).hexdigest()


def classify(row):
    if any(m in row["body"] for m in PLACEHOLDER_MARKERS):
        return "placeholder"
    if "伏笔 F0" in row["body"] and FIXTURE_MARK in row["evidence"]:
        return "fixture_noise"
    return "needs_review"


def run_one(chapter_no, out_dir, route_off):
    chapter_path = os.path.join(CH_DIR, CHAPTER_FILE % chapter_no)
    cmd = [sys.executable, os.path.join(HERE, "run_pipeline.py"),
           "--chapter", chapter_path,
           "--chapter-no", str(chapter_no),
           "--ledger-dir", "demo/ledger",
           "--out", out_dir]
    if route_off:
        cmd.append("--route-off")
    t0 = time.time()
    proc = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8",
                            errors="replace")
    out, err = proc.communicate()
    t1 = time.time()
    rec = {"chapter": chapter_no, "arm": "off" if route_off else "on",
           "cmd": " ".join(cmd), "pid": proc.pid, "rc": proc.returncode,
           "started_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t0)),
           "elapsed_sec": round(t1 - t0, 2),
           "stdout_route": [], "stdout_experts": [], "stderr_tail": err.strip()[-300:]}
    for line in out.splitlines():
        if ROUTE_LINE_RE.match(line):
            m = ROUTE_LINE_RE.match(line)
            rec["stdout_route"].append({"baseline": m.group(1), "routed": m.group(2),
                                        "active": m.group(3), "gen": m.group(4)})
        elif EXPERTS_LINE_RE.match(line):
            m = EXPERTS_LINE_RE.match(line)
            rec["stdout_experts"].append({"active": int(m.group(1)),
                                          "executed": int(m.group(2)),
                                          "failed": int(m.group(3))})
    rep = os.path.join(out_dir, "report_C%03d.md" % chapter_no)
    if os.path.isfile(rep):
        rows, text = parse_report(rep)
        try:
            rel = os.path.relpath(rep, HERE).replace("\\", "/")
        except ValueError:
            rel = rep.replace("\\", "/")
        rec.update({"report": rel,
                    "report_chars": len(text), "rows": len(rows),
                    "line_fingerprints": sorted(fingerprint(r) for r in rows),
                    "by_severity": {s: sum(1 for r in rows if r["severity"] == s)
                                    for s in ("critical", "warning", "info")},
                    "row_detail": rows,
                    "dry_run_marked": "dry-run：是" in text})
    else:
        rec.update({"report": None, "report_chars": 0, "rows": 0,
                    "line_fingerprints": [], "by_severity": {},
                    "row_detail": [], "dry_run_marked": False})
    off_art = os.path.join(out_dir, "route_off_C%03d.json" % chapter_no)
    if route_off:
        if os.path.isfile(off_art):
            with io.open(off_art, encoding="utf-8") as f:
                rec["route_off_artifact"] = json.load(f)
        else:
            rec["route_off_artifact"] = None
    man = os.path.join(out_dir, "run_manifest.json")
    if os.path.isfile(man):
        with io.open(man, encoding="utf-8") as f:
            m = json.load(f).get("chapters", {}).get(str(chapter_no)) or {}
        rec["manifest"] = {"status": m.get("status"), "findings": m.get("findings")}
    else:
        rec["manifest"] = {}
    return rec


def _parse_chapters(spec):
    if "-" in spec:
        a, b = spec.split("-", 1)
        return list(range(int(a), int(b) + 1))
    return [int(x) for x in spec.split(",") if x.strip()]


def analyze(root_out, crit):
    """按运行前冻结的 validity_gates 与 decision_tree 出具裁决。

    纪律：先判 VALIDITY，再判 RESULT。任一 V 不过即 INVALID，禁止改判 PASS/FAIL，
    也禁止回头放宽门槛重跑（C077 教训：结论不能建在无效测量上）。
    """
    log_path = os.path.join(root_out, "run_log.json")
    with io.open(log_path, encoding="utf-8") as f:
        log = json.load(f)
    with io.open(os.path.join(HERE, "config.json"), encoding="utf-8") as f:
        baseline_experts = json.load(f).get("baseline_experts", [])

    recs = log["records"]
    ch_on_only, ch_off_only = [], []
    on_rows_by_fp, off_rows_by_fp = {}, {}
    tot = {"on_rows": 0, "off_rows": 0, "on_critical": 0, "off_critical": 0,
           "on_warning": 0, "off_warning": 0, "on_sec": 0.0, "off_sec": 0.0,
           "on_chars": 0, "off_chars": 0}
    per_chapter = []
    routed_chapters = []
    for r in recs:
        no = r["chapter"]
        on, off = r["on"], r["off"]
        on_fps = set(on.get("line_fingerprints") or [])
        off_fps = set(off.get("line_fingerprints") or [])
        for row in on.get("row_detail") or []:
            on_rows_by_fp.setdefault(fingerprint(row), row)
        for row in off.get("row_detail") or []:
            off_rows_by_fp.setdefault(fingerprint(row), row)
        only_on = sorted(on_fps - off_fps)
        only_off = sorted(off_fps - on_fps)
        ch_on_only += [(no, fp) for fp in only_on]
        ch_off_only += [(no, fp) for fp in only_off]
        routed = []
        if on.get("stdout_route"):
            routed = json.loads(json.dumps(
                __import__("ast").literal_eval(on["stdout_route"][0]["routed"])))
        if routed:
            routed_chapters.append(no)
        tot["on_rows"] += on.get("rows", 0)
        tot["off_rows"] += off.get("rows", 0)
        tot["on_critical"] += (on.get("by_severity") or {}).get("critical", 0)
        tot["off_critical"] += (off.get("by_severity") or {}).get("critical", 0)
        tot["on_warning"] += (on.get("by_severity") or {}).get("warning", 0)
        tot["off_warning"] += (off.get("by_severity") or {}).get("warning", 0)
        tot["on_sec"] += on.get("elapsed_sec", 0.0)
        tot["off_sec"] += off.get("elapsed_sec", 0.0)
        tot["on_chars"] += on.get("report_chars", 0)
        tot["off_chars"] += off.get("report_chars", 0)
        per_chapter.append({
            "chapter": no, "routed": routed,
            "on_rows": on.get("rows", 0), "off_rows": off.get("rows", 0),
            "delta_rows": on.get("rows", 0) - off.get("rows", 0),
            "on_critical": (on.get("by_severity") or {}).get("critical", 0),
            "off_critical": (off.get("by_severity") or {}).get("critical", 0),
            "on_only": len(only_on), "off_only": len(only_off),
            "on_sec": on.get("elapsed_sec", 0.0), "off_sec": off.get("elapsed_sec", 0.0),
        })

    classified = {"placeholder": [], "fixture_noise": [], "needs_review": []}
    for no, fp in ch_on_only:
        row = on_rows_by_fp.get(fp)
        if row is None:
            classified["needs_review"].append({"chapter": no, "unresolved_fp": fp})
            continue
        classified[classify(row)].append(
            {"chapter": no, "expert": row["expert"], "severity": row["severity"],
             "body": row["body"][:120], "evidence": row["evidence"][:60]})

    gates = []
    v1 = all((r["on"].get("report") and r["off"].get("report")) for r in recs) and len(recs) == len(log["chapters"])
    gates.append({"id": "V1", "ok": bool(v1), "detail": "两臂 30 章均有报告：%d 条记录" % len(recs)})
    v2_bad = [r["chapter"] for r in recs
              if not (r["off"].get("stdout_route") and
                      r["off"]["stdout_route"][0]["routed"] in ("[]", "") and
                      sorted(json.loads(json.dumps(
                          __import__("ast").literal_eval(r["off"]["stdout_route"][0]["active"]))))
                      == sorted(baseline_experts))]
    gates.append({"id": "V2", "ok": not v2_bad,
                  "detail": "OFF 臂 active==baseline 且 routed 为空；违例章 %s" % v2_bad[:5]})
    v3_bad = []
    for r in recs:
        art = r["off"].get("route_off_artifact")
        on_routed = []
        if r["on"].get("stdout_route"):
            on_routed = __import__("ast").literal_eval(r["on"]["stdout_route"][0]["routed"])
        if not art or list(art.get("would_route") or []) != list(on_routed):
            v3_bad.append(r["chapter"])
    gates.append({"id": "V3", "ok": not v3_bad,
                  "detail": "OFF 臂 route_off 工件存在且 would_route 与 ON 臂 routed 一致；违例章 %s" % v3_bad[:5]})
    gates.append({"id": "V4", "ok": bool(routed_chapters),
                  "detail": "ON 臂 routed 非空的章数 %d/%d：%s" % (
                      len(routed_chapters), len(recs), routed_chapters)})
    gates.append({"id": "V5", "ok": not ch_off_only,
                  "detail": "OFF 独有行数 %d（应为 0，否则测量无效）" % len(ch_off_only)})
    gates.append({"id": "V6", "ok": log.get("ledger_before") == log.get("ledger_after"),
                  "detail": "demo/ledger 九文件哈希两臂前后一致"})
    v7 = all(r["on"].get("dry_run_marked") and r["off"].get("dry_run_marked") for r in recs)
    gates.append({"id": "V7", "ok": bool(v7), "detail": "两臂报告头均为 dry-run：是（无模型调用）"})

    valid = all(g["ok"] for g in gates)
    n_review = len(classified["needs_review"])
    n_noise = len(classified["fixture_noise"])
    n_ph = len(classified["placeholder"])
    on_only_crit = [x for x in classified["needs_review"] + classified["fixture_noise"]
                    if x.get("severity") == "critical"]
    crit_noise_share = (len([x for x in on_only_crit if x in classified["fixture_noise"]]) /
                        len(on_only_crit)) if on_only_crit else 0.0

    if not valid:
        verdict = "INVALID"
        reading = "有效前提未全部满足，测量无效；不得据此下任何能力结论"
    elif n_review == 0 and n_noise == 0 and n_ph == 0:
        verdict = "ROUTING_MARGINAL_ZERO_OBSERVABLE"
        reading = "路由在本样本上没有可测的检出增量"
    elif n_review == 0 and n_noise > 0:
        verdict = "ROUTING_MARGINAL_NEGATIVE"
        reading = "路由在本样本上只增加夹具噪音与成本，无可核验新检出"
    else:
        verdict = "ROUTING_MARGINAL_RULE_LAYER_ONLY"
        reading = "路由带来 %d 条待核验新发现（其中夹具噪音 %d、占位 %d），须逐条核验，不得宣称质量提升" % (
            n_review, n_noise, n_ph)

    summary = {
        "change_id": "C130-ITER",
        "criteria_hash": crit["criteria_hash"],
        "validity_gates": gates,
        "valid": valid,
        "verdict": verdict,
        "verdict_reading": reading,
        "totals": tot,
        "cost": {
            "elapsed_delta_sec": round(tot["on_sec"] - tot["off_sec"], 1),
            "report_chars_delta": tot["on_chars"] - tot["off_chars"],
            "findings_delta": tot["on_rows"] - tot["off_rows"],
        },
        "on_only_rows": len(ch_on_only),
        "off_only_rows": len(ch_off_only),
        "classified": {k: {"count": len(v), "items": v} for k, v in classified.items()},
        "on_only_critical": len(on_only_crit),
        "on_only_critical_noise_share": round(crit_noise_share, 3),
        "per_chapter": per_chapter,
        "routed_chapters": routed_chapters,
        "cannot_conclude": crit.get("cannot_conclude", []),
        "note": "本裁决只针对「路由机制」在 30 章玄幻样本 + demo 台账上的可测边际；不外推专家能力或作品质量",
    }
    out = os.path.join(root_out, "ab_summary.json")
    with io.open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    return summary, out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapters", default="31-60")
    ap.add_argument("--out-root", default=os.path.join("output", "c130_route_ab"))
    ap.add_argument("--criteria", default="c130_route_onoff_ab_criteria.json")
    ap.add_argument("--analyze-only", action="store_true", dest="analyze_only",
                    help="不跑子进程，只按已有 run_log.json 出具裁决")
    args = ap.parse_args(argv)

    if args.analyze_only:
        with io.open(os.path.join(HERE, args.criteria), encoding="utf-8") as f:
            crit = json.load(f)
        summary, out = analyze(os.path.join(HERE, args.out_root), crit)
        print("[C130] 裁决 %s -> %s" % (summary["verdict"], os.path.relpath(out, HERE)))
        return

    chapters = _parse_chapters(args.chapters)
    root_out = os.path.join(HERE, args.out_root)
    on_dir = os.path.join(root_out, "on")
    off_dir = os.path.join(root_out, "off")
    for d in (on_dir, off_dir):
        if not os.path.isdir(d):
            os.makedirs(d)

    with io.open(os.path.join(HERE, args.criteria), encoding="utf-8") as f:
        crit = json.load(f)

    ledger_before = ledger_snapshot("demo/ledger")
    log = {"change_id": "C130-ITER", "criteria_hash": crit["criteria_hash"],
           "chapters": chapters, "run_order": "each chapter: on then off, ascending",
           "ledger_before": ledger_before, "records": []}
    log_path = os.path.join(root_out, "run_log.json")

    def flush():
        with io.open(log_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(log, f, ensure_ascii=False, indent=2)

    for no in chapters:
        on = run_one(no, on_dir, False)
        off = run_one(no, off_dir, True)
        log["records"].append({"chapter": no, "on": on, "off": off})
        flush()
        print("[C130] 第%d章 ON 发现 %d / OFF 发现 %d (%.1fs+%.1fs)" % (
            no, on["rows"], off["rows"], on["elapsed_sec"], off["elapsed_sec"]))
        sys.stdout.flush()

    log["ledger_after"] = ledger_snapshot("demo/ledger")
    flush()
    print("[C130] run_log 已落 %s" % os.path.relpath(log_path, HERE))
    summary, out = analyze(root_out, crit)
    print("[C130] 裁决 %s -> %s" % (summary["verdict"], os.path.relpath(out, HERE)))


if __name__ == "__main__":
    main()
