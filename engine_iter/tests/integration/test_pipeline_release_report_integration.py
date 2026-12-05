# -*- coding: utf-8 -*-
"""E1-A：run_pipeline 主链 + release_gate + report 联动（真跑 CLI，临时目录）。"""
from __future__ import unicode_literals

import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import release_gate  # noqa: E402

from .conftest import load_config, read_text  # noqa: E402


def test_cli_report_and_release_gate_share_one_baseline(demo_cli, sandbox):
    rc, stdout, rep = demo_cli

    # 1) CLI 退出码与报告基线逐项对齐；计数从 Markdown 表格行独立复算。
    assert rc == 2, "demo 预期 HOLD(rc=2)，实际 %s；stdout 尾部：%s" % (
        rc, stdout[-1200:])
    assert (rep["header_findings"], rep["header_blocks"]) == (9, 4)
    assert (rep["row_total"], rep["row_blocks"]) == (9, 4)
    assert "暂缓发布" in rep["text"]

    # 2) release_gate 用同一 config / 同一台账副本独立复算 R3，
    #    必须与报告里 RG 专家的 finding 同源，而不是只检查"文件里有 R3 字样"。
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        gate_findings = release_gate.check(
            read_text(os.path.join(ROOT, "demo", "chapter.md")),
            cfg=load_config(), ledger_dir=sandbox.ledger_dir)
    r3 = [f for f in gate_findings if f["title"].startswith("[R3]")]
    assert len(r3) == 1, gate_findings
    rg_rows = [line for line in rep["text"].splitlines()
               if line.startswith("| 🔴 拦截 | RG |")]
    assert len(rg_rows) == 1, rg_rows
    assert r3[0]["title"] in rg_rows[0], (r3[0]["title"], rg_rows[0])

    # 3) 四个 critical 中除 RG 外仍有三个业务专家发现，防止"只靠门禁撑数"的假基线。
    assert sum("🔴 拦截" in line and not line.startswith("| 🔴 拦截 | RG |")
               for line in rep["text"].splitlines()) == 3
