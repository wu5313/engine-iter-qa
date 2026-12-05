# -*- coding: utf-8 -*-
"""E1-C：wordcount + release_gate 字数/节奏门禁联动（下限拦截、合规放行）。"""
from __future__ import unicode_literals

import contextlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import release_gate  # noqa: E402
import wordcount  # noqa: E402

from .conftest import load_config, read_text  # noqa: E402

CARD = "### 第 8 章\n**字数与场景**：100 字\n"
SHORT = "这一句话很短不足下限。"
COMPLIANT = "汉字" * 50          # 100 字，纯汉字，单行长句不触发 R3


def _gate(body, cfg, ledger_dir):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        return release_gate.check(body, CARD, 8, cfg=cfg,
                                  ledger_dir=ledger_dir), err.getvalue()


def test_wordcount_and_release_gate_agree_on_short_and_compliant_body(sandbox):
    cfg = load_config()
    sandbox.copy_demo_ledger()

    wc_short = wordcount.check_chapter(SHORT, CARD, 8, cfg)
    assert len(wc_short) == 1
    assert wc_short[0]["severity"] == "critical"
    assert "字数不足" in wc_short[0]["title"] and "下限 100" in wc_short[0]["title"]

    rg_short, _err = _gate(SHORT, cfg, sandbox.ledger_dir)
    r3 = [f for f in rg_short if f["title"].startswith("[R3]")]
    assert len(r3) == 1 and r3[0]["severity"] == "critical"

    # 两条门禁同时拦：独立数 critical，不用被测模块的 exit_code 自证。
    critical = [f for f in wc_short + rg_short if f["severity"] == "critical"]
    assert len(critical) == 2
    expected_rc = 2 if critical else 0
    assert expected_rc == 2

    assert wordcount.check_chapter(COMPLIANT, CARD, 8, cfg) == []
    rg_ok, _err2 = _gate(COMPLIANT, cfg, sandbox.ledger_dir)
    assert rg_ok == [], rg_ok


def test_threshold_changes_are_observed_not_silently_ignored(sandbox):
    config_fp = os.path.join(ROOT, "config.json")
    before = read_text(config_fp)
    cfg = load_config()
    sandbox.copy_demo_ledger()

    loose_wc = json.loads(json.dumps(cfg))
    loose_wc["quality_rules"]["wordcount"]["min_chars"] = 5
    assert wordcount.check_chapter(SHORT, CARD, 8, loose_wc) == []

    loose_rg = json.loads(json.dumps(cfg))
    loose_rg["quality_rules"]["release_gate"]["single_sentence_min_chars"] = 5
    rg, _err = _gate(SHORT, loose_rg, sandbox.ledger_dir)
    assert [f for f in rg if f["title"].startswith("[R3]")] == []

    # 测试结束 config.json 原文不得有任何写入漂移。
    assert read_text(config_fp) == before
