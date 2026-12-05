# -*- coding: utf-8 -*-
"""E1-B：moe_scheduler 路由声明 + route_exec_closure 执行闭环联动。"""
from __future__ import unicode_literals

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import moe_scheduler  # noqa: E402
import route_exec_closure as rec  # noqa: E402
import run_pipeline as rp  # noqa: E402

from .conftest import load_config, read_text  # noqa: E402


class _OkExpert(object):
    def __init__(self, code):
        self.code = code

    def run(self, ctx):
        return [{"expert": self.code, "severity": "info",
                 "title": "正常回执", "detail": "", "evidence": ""}]


class _BoomExpert(object):
    def run(self, ctx):
        raise RuntimeError("E-boom 集成故障注入")


def _demo_plan(sandbox):
    return moe_scheduler.build_plan(
        8,
        read_text(os.path.join(ROOT, "demo", "outline.md")),
        read_text(os.path.join(ROOT, "demo", "chapter.md")),
        ledger_dir=sandbox.ledger_dir)


def test_cli_closure_artifact_matches_declared_route(demo_cli, sandbox):
    _rc, _stdout, rep = demo_cli
    assert (rep["header_findings"], rep["header_blocks"]) == (9, 4)

    declared = _demo_plan(sandbox)["experts"]["active"]
    baseline = load_config()["baseline_experts"]
    assert set(baseline).issubset(set(declared))
    assert len(declared) > len(baseline), "demo 应命中路由专家，声明激活不得只剩基线"

    art = sandbox.artifact("route_exec_closure_C008.json")
    assert art["chapter"] == 8
    assert art["planned"] == declared           # 两条独立执行路径的声明清单必须一致
    assert sorted(art["executed"]) == sorted(declared)
    assert art["missing"] == [] and art["unexpected"] == []
    assert art["ok"] is True


def test_failed_receipt_and_missing_registry_are_not_closed(demo_cli, sandbox):
    _rc, _stdout, _rep = demo_cli
    active = _demo_plan(sandbox)["experts"]["active"]
    boom = active[1]
    experts = {
        active[0]: _OkExpert(active[0]),
        boom: _BoomExpert(),
        active[3]: _OkExpert(active[3]),
    }
    found, executed, failed = rp._execute_active_experts(
        active, experts, {}, [], [])
    expected_executed = [c for c in active if c in experts and c != boom]
    assert executed == expected_executed
    assert failed == [boom]

    critical = [f for f in found if f["severity"] == "critical"]
    assert len(critical) == 1 and "专家执行异常" in critical[0]["title"]

    closure = rec.compare(active, executed, failed=failed)
    # 差集由测试按声明顺序独立复算，不拿 compare 自己的字段互相证明。
    expected_missing = [c for c in active if c not in executed or c in failed]
    assert closure["missing"] == expected_missing
    assert closure["unexpected"] == []
    assert closure["ok"] is False
    assert boom in closure["failed"]
