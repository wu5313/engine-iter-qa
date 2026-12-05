# -*- coding: utf-8 -*-
"""C111-ITER UAT 脚手架专项（零依赖）。

覆盖：不传画像时 UAT-4 跳过、传画像时真实触发 R13、签字栏留空、
不改正式 UAT 工件、CVE 模板稳定越界。运行：python -m pytest qa_prepare_uat.py -q
"""
from __future__ import unicode_literals

import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import prepare_uat as pu  # noqa: E402
import text_metrics  # noqa: E402

XUANHUAN_LEDGER = "D:/MoE-AI/正向基线/大奉打更人_玄幻/04_台账"


class PrepareUatTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_prepare_uat_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, out, ledger=""):
        args = ["--out", out]
        if ledger:
            args += ["--profile-ledger", ledger]
        return pu.main(args)

    def _artifact(self, out):
        with io.open(os.path.join(out, "uat_prepared.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_01_without_profile_uat4_skipped(self):
        out = os.path.join(self.tmp, "nop")
        self.assertEqual(self._run(out), 0)
        d = self._artifact(out)
        u4 = [s for s in d["scenarios"] if s["id"] == "UAT-4"][0]
        self.assertEqual(u4["status"], "skipped_requires_real_author_profile")
        self.assertEqual(d["counts"]["prepared"], 3)

    def test_02_with_profile_uat4_real_r13(self):
        if not os.path.isfile(os.path.join(XUANHUAN_LEDGER, "style_profile.json")):
            self.fail("认领画像缺失：%s（UAT-4 证据必须存在，不得静默跳过）" %
                      os.path.join(XUANHUAN_LEDGER, "style_profile.json"))
        out = os.path.join(self.tmp, "withp")
        self.assertEqual(self._run(out, XUANHUAN_LEDGER), 0)
        d = self._artifact(out)
        u4 = [s for s in d["scenarios"] if s["id"] == "UAT-4"][0]
        self.assertEqual(u4["status"], "prepared")
        self.assertTrue(u4["checks"]["exit_matches"])
        self.assertTrue(u4["checks"]["report_text_matches"])
        self.assertTrue(any("[R13] 句长 CV 越界" in e for e in u4["evidence"]))
        self.assertTrue(any("目标来自 style_profile.sentence_cv" in e
                            for e in u4["evidence"]))
        self.assertEqual(d["counts"]["prepared"], 4)

    def test_03_uat5_requires_author_injection(self):
        out = os.path.join(self.tmp, "u5")
        self._run(out)
        u5 = [s for s in self._artifact(out)["scenarios"] if s["id"] == "UAT-5"][0]
        self.assertEqual(u5["status"], "requires_author_fault_injection")
        self.assertIn("不可替代", u5["reason"])

    def test_04_signatures_are_blank(self):
        out = os.path.join(self.tmp, "sig")
        self._run(out)
        d = self._artifact(out)
        self.assertEqual(d["signatures"]["author"], "")
        self.assertEqual(d["signatures"]["date"], "")
        self.assertEqual(d["signatures"]["overall_conclusion"], "")
        self.assertEqual(d["status"], "prepared_pending_author_signature")
        md = io.open(os.path.join(out, "待签表.md"), encoding="utf-8").read()
        self.assertIn("____________", md)
        self.assertNotIn("作者已签字", md)

    def test_05_cv_break_template_stably_out_of_band(self):
        d = text_metrics.profile(pu.CV_BREAK_BODY)
        # 玄幻目标带 [0.60, 0.67]；实测远低于下界
        self.assertIsNotNone(d["cv"])
        self.assertLess(d["cv"], 0.60)
        self.assertEqual(d["n_sent"], 11)

    def test_06_does_not_touch_formal_uat_artifact(self):
        formal = os.path.join(HERE, "output", "uat_proxy", "uat_proxy_report.json")
        before = io.open(formal, encoding="utf-8").read() if os.path.isfile(formal) else ""
        out = os.path.join(self.tmp, "iso")
        self._run(out)
        after = io.open(formal, encoding="utf-8").read() if os.path.isfile(formal) else ""
        self.assertEqual(before, after)
        self.assertNotEqual(os.path.abspath(out), os.path.dirname(formal))


if __name__ == "__main__":
    unittest.main(verbosity=2)
