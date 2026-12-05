# -*- coding: utf-8 -*-
"""C107-ITER / M4：三态超时回退策略专项回归（零依赖 unittest）。

运行：python -m pytest qa_timeout_policy.py -q
证明：三态字段齐全；默认关闭对 demo 9/4/rc=2 零影响；开启且超时时回退动作可回放。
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

import timeout_policy as tp  # noqa: E402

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
    m = COUNT_RE.search(text)
    if not m:
        raise AssertionError("报告缺发现总数/拦截项行：%s" % text[:500])
    return cp.returncode, int(m.group(1)), int(m.group(2)), out


class TimeoutPolicyTests(unittest.TestCase):
    def test_01_default_policy_fields_complete_and_disabled(self):
        pol = tp.from_config({})
        self.assertFalse(pol["enabled"])
        self.assertIn("未配置", pol["unconfigured_behavior"])
        for state in tp.STATES:
            rule = pol["states"][state]
            for key in ("timeout_sec", "fallback_action", "replay_steps",
                        "description"):
                self.assertIn(key, rule)
            self.assertTrue(rule["replay_steps"])
        self.assertEqual(tuple(pol["states"]), tp.STATES)

    def test_02_disabled_plan_is_noop_even_with_old_timestamp(self):
        dec = tp.plan("new", {"updated_at": "2000-01-01T00:00:00"}, cfg={})
        self.assertFalse(dec["timed_out"])
        self.assertEqual(dec["action"], "noop")
        self.assertEqual(dec["reason"], "disabled_by_default")
        self.assertTrue(dec["serial_only"])

    def test_03_three_states_timeout_and_replayable_fallback(self):
        cfg = {"timeout_policy": {"enabled": True, "states": {
            s: {"timeout_sec": 5} for s in tp.STATES}}}
        now = "2026-12-05T00:10:00"
        record = {"updated_at": "2026-12-05T00:09:00"}
        expected = {
            "new": "restart_new_attempt",
            "resume": "continue_running_attempt",
            "duplicate": "reuse_done_outputs",
        }
        hashes = []
        for state in tp.STATES:
            dec = tp.plan(state, record, now=now, cfg=cfg)
            self.assertTrue(dec["timed_out"], state)
            self.assertEqual(dec["action"], expected[state], state)
            self.assertEqual(dec["fallback_action"], expected[state], state)
            self.assertTrue(dec["serial_only"])
            steps = tp.replay(dec)
            self.assertEqual(len(steps), len(dec["replay_steps"]))
            self.assertEqual([x["seq"] for x in steps], [1, 2, 3])
            hashes.append(dec["sha256"])
            again = tp.plan(state, record, now=now, cfg=cfg)
            self.assertEqual(again, dec, state)
        self.assertEqual(len(set(hashes)), len(tp.STATES))

    def test_04_apply_writes_artifact_only_when_enabled_and_timed_out(self):
        tmp = tempfile.mkdtemp(prefix="qa_timeout_policy_")
        try:
            cfg = {"timeout_policy": {"enabled": True, "states": {
                "resume": {"timeout_sec": 3}}}}
            record = {"updated_at": "2026-12-05T00:00:00"}
            noop = tp.apply(tmp, 8, "resume", record, cfg=cfg,
                            now="2026-12-05T00:00:02")
            self.assertFalse(noop["written"])
            self.assertFalse(os.listdir(tmp))
            res = tp.apply(tmp, 8, "resume", record, cfg=cfg,
                           now="2026-12-05T00:00:10", trace_id="tr-c107")
            self.assertTrue(res["written"])
            with io.open(res["path"], encoding="utf-8") as f:
                art = json.load(f)
            self.assertEqual(art["trace_id"], "tr-c107")
            self.assertEqual(art["decision"]["action"], "continue_running_attempt")
            self.assertTrue(art["serial_only"])
            self.assertEqual([x["step"] for x in art["replay"]],
                             art["decision"]["replay_steps"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_05_real_config_default_disabled_and_demo_zero_effect(self):
        with io.open(os.path.join(HERE, "config.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        self.assertFalse(tp.from_config(cfg)["enabled"])
        tmp = tempfile.mkdtemp(prefix="qa_timeout_demo_")
        try:
            rc, findings, blocks, out = _run_demo(tmp)
            self.assertEqual((rc, findings, blocks), (2, 9, 4))
            self.assertFalse(os.path.exists(
                os.path.join(out, "timeout_policy_C008.json")))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
