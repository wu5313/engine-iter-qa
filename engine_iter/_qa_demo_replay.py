# -*- coding: utf-8 -*-
"""C102-ITER：demo 回放公共夹具（非测试模块，pytest 不收集）。

在临时目录复制 demo 台账并跑 run_pipeline.py，返回 (rc, findings, blocks, report)。
qa_smoke.py 与 qa_demo_baseline.py 共用同一实现，保证两条链路口径一致。
"""
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
_COUNT_RE = re.compile(r"发现总数[：:]\s*(\d+)\s*[｜|]\s*拦截项[：:]\s*(\d+)")


def replay(timeout=180):
    tmp = tempfile.mkdtemp(prefix="qa_demo_replay_")
    try:
        proj = os.path.join(tmp, "proj")
        led = os.path.join(proj, "04_台账")
        os.makedirs(led, exist_ok=True)
        src = os.path.join(HERE, "demo", "ledger")
        for fn in os.listdir(src):
            if fn.endswith(".csv") or fn == "project.json":
                shutil.copy(os.path.join(src, fn), os.path.join(led, fn))
        out = os.path.join(tmp, "out")
        cmd = [sys.executable, os.path.join(HERE, "run_pipeline.py"),
               "--chapter", os.path.join(HERE, "demo", "chapter.md"),
               "--outline", os.path.join(HERE, "demo", "outline.md"),
               "--chapter-no", "8", "--ledger-dir", led, "--out", out]
        cp = subprocess.run(cmd, cwd=HERE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, universal_newlines=True,
                            timeout=timeout)
        rp = os.path.join(out, "report_C008.md")
        if not os.path.isfile(rp):
            raise AssertionError("demo 回放未产出 report_C008.md；stdout 尾部：%s"
                                 % cp.stdout[-2000:])
        with io.open(rp, encoding="utf-8") as f:
            text = f.read()
        m = _COUNT_RE.search(text)
        if not m:
            raise AssertionError("report_C008.md 缺『发现总数/拦截项』行：%s"
                                 % text[:600])
        return cp.returncode, int(m.group(1)), int(m.group(2)), text
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
