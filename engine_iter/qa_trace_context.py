# -*- coding: utf-8 -*-
"""C107-ITER / M13：全链路 trace id 专项回归（零依赖 unittest）。

运行：python -m pytest qa_trace_context.py -q
证明：trace id 确定性可复现；上下文可传播；报告/闭环工件含 trace_id；
主链 findings/报告计数/退出码三不变，report.md 文本不含 trace_id。
"""
from __future__ import unicode_literals

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import trace_context as tc  # noqa: E402

PY = sys.executable
RUN = os.path.join(HERE, "run_pipeline.py")
COUNT_RE = re.compile(r"发现总数[：:]\s*(\d+)\s*[｜|]\s*拦截项[：:]\s*(\d+)")


def _make_project(root):
    led = os.path.join(root, "04_台账")
    os.makedirs(led, exist_ok=True)
    src = os.path.join(HERE, "demo", "ledger")
    for fn in os.listdir(src):
        if fn.endswith(".csv") or fn == "project.json":
            shutil.copy(os.path.join(src, fn), os.path.join(led, fn))
    return led


def _run_demo(root):
    led = _make_project(root)
    out = os.path.join(root, "out")
    cmd = [PY, RUN, "--chapter", os.path.join(HERE, "demo", "chapter.md"),
           "--outline", os.path.join(HERE, "demo", "outline.md"),
           "--chapter-no", "8", "--ledger-dir", led, "--out", out]
    cp = subprocess.run(cmd, cwd=HERE, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, universal_newlines=True,
                        timeout=180)
    rp = os.path.join(out, "report_C008.md")
    with io.open(rp, encoding="utf-8") as f:
        text = f.read()
    return cp.returncode, text, out


class TraceContextTests(unittest.TestCase):
    def test_01_trace_id_deterministic(self):
        a = tc.make_trace_id(8, "2026-12-05T00:00:00", "demo")
        b = tc.make_trace_id(8, "2026-12-05T00:00:00", "demo")
        c = tc.make_trace_id(8, "2026-12-05T00:00:01", "demo")
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertTrue(tc.is_valid(a))
        self.assertFalse(tc.is_valid("bad-id"))

    def test_02_start_current_and_propagation(self):
        tid = tc.start_trace(8, "2026-12-05T00:00:00", "demo")
        self.assertEqual(tc.current_trace(), tid)
        inherited = tc.start_trace(9, trace_id=tid)
        self.assertEqual(inherited, tid)
        with tc.use_trace("propagated") as inside:
            self.assertEqual(inside, "propagated")
            self.assertEqual(tc.current_trace(), "propagated")
            self.assertEqual(tc.attach({"k": 1})["trace_id"], "propagated")
        self.assertEqual(tc.current_trace(), tid)

    def test_03_report_artifact_contains_trace_id(self):
        tmp = tempfile.mkdtemp(prefix="qa_trace_context_")
        try:
            tid = tc.start_trace(8, "2026-12-05T00:00:00")
            fp, obj = tc.write_report_artifact(
                tmp, 8, os.path.join(tmp, "report_C008.md"), 9, 4)
            self.assertEqual(obj["trace_id"], tid)
            with io.open(fp, encoding="utf-8") as f:
                on_disk = json.load(f)
            self.assertEqual(on_disk, obj)
            self.assertEqual(os.path.basename(fp), "trace_report_C008.json")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_04_pipeline_artifacts_and_three_invariants(self):
        tmp = tempfile.mkdtemp(prefix="qa_trace_demo_")
        try:
            rc, report, out = _run_demo(tmp)
            self.assertEqual(rc, 2)
            m = COUNT_RE.search(report)
            self.assertTrue(m, report[:500])
            self.assertEqual((int(m.group(1)), int(m.group(2))), (9, 4))
            self.assertNotIn("trace_id", report)
            with io.open(os.path.join(out, "trace_report_C008.json"),
                         encoding="utf-8") as f:
                sidecar = json.load(f)
            with io.open(os.path.join(out, "route_exec_closure_C008.json"),
                         encoding="utf-8") as f:
                closure = json.load(f)
            tid = sidecar["trace_id"]
            self.assertTrue(tc.is_valid(tid))
            self.assertEqual(closure["trace_id"], tid)
            self.assertEqual((sidecar["findings"], sidecar["blocks"]), (9, 4))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
