# -*- coding: utf-8 -*-
"""E1-D：config单一真相源 → moe_scheduler / wordcount / release_gate 加载一致性。"""
from __future__ import unicode_literals

import contextlib
import io
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import moe_scheduler  # noqa: E402
import release_gate  # noqa: E402
import wordcount  # noqa: E402

from .conftest import load_config, read_text  # noqa: E402

CARD = "### 第 8 章\n**字数与场景**：100 字\n"
BODY_100 = "汉字" * 50


def test_config_check_cli_reports_zero_dead_params():
    cp = subprocess.run(
        [sys.executable, os.path.join(ROOT, "config_check.py"), "--quiet"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        universal_newlines=True, timeout=60)
    m = re.search(r"疑似死参数\s*(\d+)", cp.stdout)
    assert m, cp.stdout
    assert cp.returncode == 0, cp.stdout
    assert int(m.group(1)) == 0, cp.stdout


def test_thresholds_flow_into_production_modules_without_drift(sandbox):
    config_fp = os.path.join(ROOT, "config.json")
    before = read_text(config_fp)
    cfg = load_config()
    sandbox.copy_demo_ledger()

    # moe_scheduler.build_plan 必须逐字段沿用 config，不得自带硬编码影子阈值。
    plan = moe_scheduler.build_plan(
        8,
        read_text(os.path.join(ROOT, "demo", "outline.md")),
        read_text(os.path.join(ROOT, "demo", "chapter.md")),
        ledger_dir=sandbox.ledger_dir, cfg=cfg)
    res = plan["resources"]
    assert res["cost_limit_per_chapter"] == cfg["moe_scheduler"]["cost_limit_per_chapter"]
    assert res["context_reserve_ratio"] == cfg["moe_scheduler"]["context_reserve_ratio"]
    assert res["review_warn_limit"] == cfg["moe_scheduler"]["review_warn_limit"]
    assert res["downgrade_order"] == cfg["moe_scheduler"]["downgrade_order"]
    assert res["cost_limit_per_chapter"] > 20121   # 实测峰值语义下限，防阈值静默收缩

    # wordcount 读取 config.quality_rules.wordcount.min_chars；改配置必须改判定。
    wc_cfg = json.loads(json.dumps(cfg))
    wc_cfg["quality_rules"]["wordcount"]["min_chars"] = 120
    wc_cfg["quality_rules"]["wordcount"]["max_chars"] = 200
    found = wordcount.check_chapter(BODY_100, CARD, 8, wc_cfg)
    assert len(found) == 1 and "下限 120" in found[0]["title"]

    # release_gate 读取 config.quality_rules.release_gate.single_sentence_min_chars。
    short = "这一句话很短不足下限。"
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        strict = release_gate.check(short, CARD, 8, cfg=cfg,
                                    ledger_dir=sandbox.ledger_dir)
    assert any(f["title"].startswith("[R3]") for f in strict)
    rg_cfg = json.loads(json.dumps(cfg))
    rg_cfg["quality_rules"]["release_gate"]["single_sentence_min_chars"] = 5
    with contextlib.redirect_stderr(io.StringIO()):
        loose = release_gate.check(short, CARD, 8, cfg=rg_cfg,
                                   ledger_dir=sandbox.ledger_dir)
    assert not [f for f in loose if f["title"].startswith("[R3]")]

    assert read_text(config_fp) == before
