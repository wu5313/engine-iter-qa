# -*- coding: utf-8 -*-
"""tests/integration 公共夹具：临时目录 + 真跑 CLI + 独立解析产物。

刻意不复用被测模块的 exit_code / merge / compare 等判定函数；
断言所需的计数与差集全部由测试代码从原始 JSON / Markdown 重新计算。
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

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
COUNT_RE = re.compile(
    r"发现总数[：:]\s*(\d+)\s*[｜|]\s*拦截项[：:]\s*(\d+)")
ROW_RE = re.compile(r"^\|\s*(🔴 拦截|🟡 警告|🔵 信息)\s*\|", re.M)


def read_text(fp):
    with io.open(fp, encoding="utf-8") as f:
        return f.read()


def load_config():
    return json.loads(read_text(os.path.join(ROOT, "config.json")))


class Sandbox(object):
    """每个测试独占的临时项目：demo 台账副本 + 独立输出目录。"""

    def __init__(self, tmp):
        self.tmp = tmp
        self.ledger_dir = os.path.join(tmp, "proj", "04_台账")
        self.out_dir = os.path.join(tmp, "out")
        os.makedirs(self.ledger_dir)
        os.makedirs(self.out_dir)

    def copy_demo_ledger(self):
        src = os.path.join(ROOT, "demo", "ledger")
        for fn in os.listdir(src):
            if fn.endswith(".csv") or fn == "project.json":
                shutil.copy(os.path.join(src, fn),
                            os.path.join(self.ledger_dir, fn))
        return self.ledger_dir

    def run_cli(self, chapter_no=8, timeout=180):
        cmd = [
            sys.executable, os.path.join(ROOT, "run_pipeline.py"),
            "--chapter", os.path.join(ROOT, "demo", "chapter.md"),
            "--outline", os.path.join(ROOT, "demo", "outline.md"),
            "--chapter-no", str(chapter_no),
            "--ledger-dir", self.ledger_dir,
            "--out", self.out_dir,
        ]
        cp = subprocess.run(
            cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            universal_newlines=True, timeout=timeout)
        return cp.returncode, cp.stdout

    def report_path(self, chapter_no=8):
        return os.path.join(self.out_dir, "report_C%03d.md" % chapter_no)

    def report(self, chapter_no=8):
        text = read_text(self.report_path(chapter_no))
        m = COUNT_RE.search(text)
        assert m, "报告缺『发现总数/拦截项』行：%s" % text[:400]
        rows = ROW_RE.findall(text)
        return {
            "text": text,
            "header_findings": int(m.group(1)),
            "header_blocks": int(m.group(2)),
            "row_total": len(rows),
            "row_blocks": rows.count("🔴 拦截"),
            "rows": rows,
        }

    def artifact(self, name):
        return json.loads(read_text(os.path.join(self.out_dir, name)))


@pytest.fixture
def sandbox():
    tmp = tempfile.mkdtemp(prefix="it_engine_iter_")
    try:
        yield Sandbox(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture
def demo_cli(sandbox):
    """真跑 demo 主链，返回 (rc, stdout, 报告解析结果)。"""
    sandbox.copy_demo_ledger()
    rc, stdout = sandbox.run_cli()
    assert os.path.isfile(sandbox.report_path()), (
        "demo 主链未产出报告；stdout 尾部：%s" % stdout[-2000:])
    return rc, stdout, sandbox.report()
