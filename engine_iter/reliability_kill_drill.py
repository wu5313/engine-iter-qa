"""C114-ITER 真实进程 kill 可靠性演练（零依赖）。

在 tempfile 临时目录复制 demo 台账，启动真实 run_pipeline.py 子进程并在存活时 kill；
验证没有半截报告、台账未被污染、无锁/临时残留，随后同命令重跑恢复 demo 基线。
运行：python reliability_kill_drill.py --dry-run
      python reliability_kill_drill.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent
DEFAULT_CRITERIA = ROOT / "c114_four_dimension_confirmation_criteria.json"
EXPECTED_CRITERIA_SHA256 = "43ccc2adae16e06bad22d6a81789ccca7fb61cb9eaa8c132fac703e70f421ed8"
DEFAULT_OUT = ROOT / "output" / "reliability_kill" / "kill_drill_report.json"
COUNT_RE = re.compile(r"发现总数[：:]\s*(\d+)\s*[｜|]\s*拦截项[：:]\s*(\d+)")


def sha256_file(path):
    h = hashlib.sha256()
    with pathlib.Path(path).open("rb") as fp:
        for chunk in iter(lambda: fp.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _tree_hashes(path):
    root = pathlib.Path(path)
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(root))] = sha256_file(p)
    return out


def _add(checks, name, ok, detail):
    checks.append({"name": name, "ok": bool(ok), "detail": str(detail)})


def _build_workspace(tmp):
    proj = pathlib.Path(tmp) / "proj"
    led = proj / "04_台账"
    led.mkdir(parents=True, exist_ok=True)
    src = ROOT / "demo" / "ledger"
    for p in src.iterdir():
        if p.suffix == ".csv" or p.name == "project.json":
            shutil.copy(str(p), str(led / p.name))
    out = pathlib.Path(tmp) / "out"
    out.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, str(ROOT / "run_pipeline.py"),
        "--chapter", str(ROOT / "demo" / "chapter.md"),
        "--outline", str(ROOT / "demo" / "outline.md"),
        "--chapter-no", "8",
        "--ledger-dir", str(led),
        "--out", str(out),
    ]
    return led, out, cmd


def _parsed_counts(path):
    p = pathlib.Path(path)
    if not p.is_file():
        return None
    text = p.read_text(encoding="utf-8", errors="replace")
    m = COUNT_RE.search(text)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), text


def check_all(criteria_path=DEFAULT_CRITERIA, perform_kill=True):
    checks = []
    criteria_path = pathlib.Path(criteria_path)
    digest = sha256_file(criteria_path)
    _add(checks, "criteria_hash", digest == EXPECTED_CRITERIA_SHA256,
         "expected=%s actual=%s" % (EXPECTED_CRITERIA_SHA256, digest))
    criteria = json.loads(criteria_path.read_text(encoding="utf-8"))
    _add(checks, "criteria_status_locked",
         criteria.get("status") == "locked_before_running",
         criteria.get("status", ""))
    _add(checks, "user_decision_kill",
         criteria.get("user_decisions", {}).get("reliability") == "现在补做 kill 演练",
         criteria.get("user_decisions", {}).get("reliability", ""))

    evidence_path = ROOT / criteria["performance"]["evidence_path"]
    _add(checks, "perf_evidence_hash",
         sha256_file(evidence_path) == criteria["performance"]["evidence_sha256"],
         sha256_file(evidence_path))
    if not perform_kill:
        ok = all(c["ok"] for c in checks)
        return _finish(criteria, checks, digest, killed=False)

    tmp = tempfile.mkdtemp(prefix="c114_kill_drill_")
    try:
        led, out, cmd = _build_workspace(tmp)
        before = _tree_hashes(led)
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        proc = subprocess.Popen(
            cmd, cwd=str(ROOT), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            universal_newlines=True,
        )
        time.sleep(0.05)
        alive = proc.poll() is None
        _add(checks, "child_alive_before_kill", alive,
             "poll=%s" % proc.poll())
        if alive:
            proc.kill()
        killed_stdout, _ = proc.communicate(timeout=30)
        killed_rc = proc.returncode
        _add(checks, "child_exit_nonzero", killed_rc not in (0, None),
             "returncode=%s" % killed_rc)

        report_path = out / ("report_C%03d.md" % 8)
        killed_counts = _parsed_counts(report_path)
        _add(checks, "no_final_report_after_kill", killed_counts is None,
             "counts=%s stdout_tail=%s" % (killed_counts, killed_stdout[-240:]))

        after = _tree_hashes(led)
        _add(checks, "ledger_unchanged_after_kill", before == after,
             "before=%d after=%d equal=%s" % (len(before), len(after), before == after))

        leftovers = [str(p.relative_to(tmp)) for p in pathlib.Path(tmp).rglob("*")
                     if p.is_file() and p.suffix in (".lock", ".tmp")]
        _add(checks, "no_lock_or_tmp_residue", not leftovers,
             "leftovers=%s" % leftovers[:10])

        rerun = subprocess.run(
            cmd, cwd=str(ROOT), env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, universal_newlines=True, timeout=180,
        )
        counts = _parsed_counts(report_path)
        exp = criteria["reliability_kill_drill"]["expected_demo"]
        _add(checks, "rerun_demo_baseline",
             counts is not None and rerun.returncode == exp["exit"]
             and counts[0] == exp["findings"] and counts[1] == exp["blocks"],
             "rc=%s counts=%s expected=%s" %
             (rerun.returncode, counts[:2] if counts else None, exp))
        _add(checks, "rerun_report_conclusion",
             counts is not None and "暂缓发布" in counts[2],
             "text_tail=%s" % (counts[2][-200:] if counts else ""))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return _finish(criteria, checks, digest, killed=perform_kill)


def _finish(criteria, checks, digest, killed):
    ok = all(c["ok"] for c in checks)
    verdict = criteria.get("decision", {}).get(
        "pass_verdict" if ok else "fail_verdict", "")
    return {
        "change_id": criteria.get("change_id", ""),
        "verdict": verdict,
        "ok": ok,
        "criteria_sha256": digest,
        "kill_performed": killed,
        "counts": {
            "total": len(checks),
            "passed": sum(1 for c in checks if c["ok"]),
            "failed": sum(1 for c in checks if not c["ok"]),
        },
        "checks": checks,
        "boundary": {
            "temporary_workspace_only": True,
            "does_not_change_gate": True,
            "local_model_calls": 0,
            "network_calls": 0,
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--criteria", default=str(DEFAULT_CRITERIA))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    report = check_all(args.criteria, perform_kill=not args.dry_run)
    if not args.dry_run:
        out = pathlib.Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
        print("report=%s" % out)
    print("verdict=%s passed=%s/%s" %
          (report["verdict"], report["counts"]["passed"], report["counts"]["total"]))
    for c in report["checks"]:
        if not c["ok"]:
            print("FAIL %s :: %s" % (c["name"], c["detail"]))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
