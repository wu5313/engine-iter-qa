# -*- coding: utf-8 -*-
"""C069-ITER 专项回归（零依赖 unittest）

运行：python qa_c069.py
证明三件事：
1. --fix / --length-budget 默认关闭，不产生任何工具产物；
2. --length-budget 只回放已有正文，模型调用 0、A/B 判据锁定、门禁与退出码不变；
3. --fix 只写独立草稿与审计，不改原报告/findings/退出码；画像缺失时 fail-closed。
"""
from __future__ import unicode_literals

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

PY = sys.executable
RUN = os.path.join(HERE, "run_pipeline.py")

BODY = """# 第 008 章 雨夜

他在雨夜沿着长街快速前行，鞋底踏过积水发出细碎而连续的声响，远处路灯把影子拉得很长。街角的店铺早已关门，只有一家小面馆还亮着灯，热气从门缝里慢慢涌出来。他想起母亲当年站在灶台前的背影，那时她总说雨夜走路要慢一些，否则容易错过真正重要的东西。这个念头只停留了一瞬，他便把它压回心底，继续朝约定的旧钟楼走去。钟楼的轮廓在雨幕里逐渐清晰，钟面上斑驳的铜锈像一层沉默的旧事，等着被人重新提起。他停下沉重的脚步，抬头望向那扇半开的窗，心里知道今夜不会再有退路。
"""

CARD = """# 第 008 章章卡

⑨ 字数分解：200-400 字
"""


def _write(fp, text):
    parent = os.path.dirname(os.path.abspath(fp))
    os.makedirs(parent, exist_ok=True)
    with io.open(fp, "w", encoding="utf-8") as f:
        f.write(text)


def _make_project(root, with_profile=False, with_body=False):
    led = os.path.join(root, "04_台账")
    os.makedirs(led, exist_ok=True)
    src = os.path.join(HERE, "demo", "ledger")
    for fn in os.listdir(src):
        if fn.endswith(".csv") or fn == "project.json":
            shutil.copy(os.path.join(src, fn), os.path.join(led, fn))
    if with_profile:
        _write(os.path.join(led, "style_profile.json"), json.dumps({
            "sentence_chars": {"p50": 40},
            "paragraph_chars": {"p50": 45},
            "_note": "C069 QA 夹具，不是真实项目画像",
        }, ensure_ascii=False, indent=2))
    if with_body:
        _write(os.path.join(root, "02_大纲", "第008章章卡.md"), CARD)
        _write(os.path.join(root, "03_正文", "第008章.md"), BODY)
        return os.path.join(root, "03_正文", "第008章.md")
    return os.path.join(HERE, "demo", "chapter.md")


def _norm(text, out, proj):
    return (text.replace(out, "<OUT>").replace(proj, "<PROJ>")
            .replace("\\", "/"))


def _run(chapter, proj, out, extra=None):
    cmd = [PY, RUN, "--chapter", chapter, "--chapter-no", "8",
           "--ledger-dir", os.path.join(proj, "04_台账"), "--out", out]
    cmd += extra or []
    p = subprocess.run(cmd, cwd=HERE, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, universal_newlines=True)
    return p.returncode, p.stdout


class C069ToolModeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c069_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _report(self, out):
        with io.open(os.path.join(out, "report_C008.md"), encoding="utf-8") as f:
            return f.read()

    def _json(self, fp):
        with io.open(fp, encoding="utf-8") as f:
            return json.load(f)

    # ---------- 默认关闭 ----------
    def test_01_default_tool_modes_are_off(self):
        proj = os.path.join(self.tmp, "p1")
        chapter = _make_project(proj)
        out = os.path.join(self.tmp, "out1")
        rc, text = _run(chapter, proj, out)
        self.assertEqual(rc, 2)
        self.assertIn("[显式修复] 未执行：未提供 --fix", text)
        self.assertIn("[长度预算] 未执行：未提供 --length-budget", text)
        for name in ("fix_C008.md", "fix_report_C008.json",
                     "length_budget_C008.json"):
            self.assertFalse(os.path.exists(os.path.join(out, name)), name)

    # ---------- 长度预算 ----------
    def test_02_length_budget_is_readonly_and_locked(self):
        rc0, text0 = _run(
            _make_project(os.path.join(self.tmp, "p2a")),
            os.path.join(self.tmp, "p2a"),
            os.path.join(self.tmp, "out2a"))
        proj = os.path.join(self.tmp, "p2b")
        chapter = _make_project(proj)
        out = os.path.join(self.tmp, "out2b")
        rc1, text1 = _run(chapter, proj, out, ["--length-budget", "1500"])
        self.assertEqual(rc1, rc0)
        self.assertEqual(_norm(self._report(out), out, proj),
                         _norm(self._report(os.path.join(self.tmp, "out2a")),
                               os.path.join(self.tmp, "out2a"),
                               os.path.join(self.tmp, "p2a")))

        fp = os.path.join(out, "length_budget_C008.json")
        data = self._json(fp)
        self.assertEqual(data["status"], "observed")
        self.assertEqual(data["target"], 1500)
        self.assertEqual(data["params"]["count_mode"], "char")
        self.assertEqual(data["model"]["local_model_calls"], 0)
        self.assertEqual(data["ab_contract"]["status"], "locked_not_evaluated")
        self.assertEqual(data["gate"]["baseline_exit_code"], 2)
        self.assertTrue(data["gate"]["exit_code_unchanged"])
        self.assertTrue(data["gate"]["report_unchanged"])
        self.assertLessEqual(data["segmentation"]["segments_executed"],
                             data["segmentation"]["segments_declared"])
        self.assertEqual(len(data["budgets"]),
                         data["segmentation"]["segments_declared"])
        self.assertEqual(len(data["observations"]),
                         data["segmentation"]["segments_declared"])
        self.assertFalse(os.path.exists(os.path.join(out, "fix_C008.md")))

    # ---------- 显式修复 ----------
    def test_03_explicit_fix_creates_draft_without_gate_change(self):
        rc0, _ = _run(
            _make_project(os.path.join(self.tmp, "p3a"), True, True),
            os.path.join(self.tmp, "p3a"),
            os.path.join(self.tmp, "out3a"))
        proj = os.path.join(self.tmp, "p3b")
        chapter = _make_project(proj, True, True)
        out = os.path.join(self.tmp, "out3b")
        rc1, _ = _run(chapter, proj, out, ["--fix"])
        self.assertEqual(rc1, rc0)

        draft = os.path.join(out, "fix_C008.md")
        rep_fp = os.path.join(out, "fix_report_C008.json")
        self.assertTrue(os.path.isfile(draft))
        data = self._json(rep_fp)
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["order"][0], "sentence_balance.rebalance_sentence")
        self.assertEqual(data["order"][1], "paragraph_balance.rebalance")
        self.assertEqual(data["han_before"], data["han_after"])
        self.assertEqual(data["gate"]["baseline_exit_code"], rc1)
        self.assertTrue(data["gate"]["findings_unchanged"])
        self.assertTrue(data["gate"]["report_unchanged"])
        self.assertTrue(data["gate"]["exit_code_unchanged"])
        self.assertEqual(data["after_critical"], [])
        self.assertEqual(_norm(self._report(out), out, proj),
                         _norm(self._report(os.path.join(self.tmp, "out3a")),
                               os.path.join(self.tmp, "out3a"),
                               os.path.join(self.tmp, "p3a")))
        with io.open(chapter, encoding="utf-8") as f:
            self.assertEqual(f.read(), BODY)

    def test_04_fix_fails_closed_without_style_profile(self):
        proj = os.path.join(self.tmp, "p4")
        chapter = _make_project(proj, False, True)
        out = os.path.join(self.tmp, "out4")
        rc, _ = _run(chapter, proj, out, ["--fix"])
        self.assertEqual(rc, 2)
        rep_fp = os.path.join(out, "fix_report_C008.json")
        self.assertTrue(os.path.isfile(rep_fp))
        data = self._json(rep_fp)
        self.assertEqual(data["status"], "failed")
        self.assertFalse(data["output"])
        self.assertIn("BalanceError", data["reason"])
        self.assertFalse(os.path.exists(os.path.join(out, "fix_C008.md")))
        self.assertTrue(data["gate"]["exit_code_unchanged"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
