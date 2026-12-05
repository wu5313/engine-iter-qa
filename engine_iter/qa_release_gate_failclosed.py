# -*- coding: utf-8 -*-
"""C101-ITER / P0-3：release_gate 节奏门禁 fail-closed 故障注入（零依赖）。

失败判据（改动前）：style_profile.json 存在但缺 sentence_cv，require_profile=false
时判据加载失败只 stderr 提示，R13/R14/R15 全跳过——名为 fail-closed 实为 fail-open。
通过判据：fail_closed=true 产 R13 critical；fail_closed=false 仅 stderr 无 finding；
「画像文件本身不存在」仍只由 require_profile 决定，保证 demo 基线不漂移。
运行：python -m pytest qa_release_gate_failclosed.py -q
"""
from __future__ import unicode_literals

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import release_gate  # noqa: E402


BODY = (
    "这一句话刻意写得足够长以便绕过单句独立成段的短句判据并且不触发对白栅栏"
    "，随后再补一句同样长度的叙述来稳定句长中位数避免误伤本次故障注入。"
    "\n\n"
    "第二段同样由两个长句组成用来稳定段长中位数并且完全不含任何中文引号"
    "，因此除节奏判据加载失败之外不应出现其他结构性拦截项。"
)


def _cfg(fail_closed=True, require_profile=False):
    return {"quality_rules": {"release_gate": {
        "enabled": True,
        "tolerance": 0.99,          # R5/R7 不参与本专项，隔离 R13
        "rhythm_gate": {
            "enabled": True,
            "require_profile": require_profile,
            "fail_closed": fail_closed,
            "cv_check": "band",
        },
    }}}


def _check(ledger_dir, fail_closed=True, require_profile=False):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        found = release_gate.check(BODY, cfg=_cfg(fail_closed, require_profile),
                                   ledger_dir=ledger_dir)
    return found, err.getvalue()


class ReleaseGateFailClosedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_release_gate_failclosed_")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _profile(self, obj):
        with io.open(os.path.join(self.tmp, "style_profile.json"), "w",
                     encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)

    def test_01_missing_sentence_cv_fail_closed_produces_r13_critical(self):
        # 画像存在，但缺 sentence_cv → cv_criteria.load 抛 CriteriaError
        self._profile({"sentence_chars": {"p50": 30},
                       "paragraph_chars": {"p50": 80}})
        found, _err = _check(self.tmp, fail_closed=True, require_profile=False)
        r13 = [f for f in found if f["title"].startswith("[R13]")]
        self.assertEqual(len(r13), 1, found)
        self.assertEqual(r13[0]["severity"], "critical")
        self.assertIn("检测不完整", r13[0]["title"])
        self.assertIn("判据加载失败", r13[0]["title"])

    def test_02_fail_closed_false_only_stderr(self):
        self._profile({"sentence_chars": {"p50": 30},
                       "paragraph_chars": {"p50": 80}})
        found, err = _check(self.tmp, fail_closed=False, require_profile=False)
        self.assertEqual([f for f in found if "R13" in f["title"]], [])
        self.assertEqual([f for f in found if "检测不完整" in f["title"]], [])
        self.assertIn("判据加载失败", err)
        self.assertIn("fail_closed=false", err)

    def test_03_missing_profile_governed_by_require_profile(self):
        # 画像文件本身不存在：require_profile=false 不拦截（demo 基线口径）；
        # require_profile=true 才产 R13 critical。
        found, _err = _check(self.tmp, fail_closed=True, require_profile=False)
        self.assertEqual([f for f in found if "R13" in f["title"]], [])
        found2, _err2 = _check(self.tmp, fail_closed=True, require_profile=True)
        r13 = [f for f in found2 if f["title"].startswith("[R13]")]
        self.assertEqual(len(r13), 1, found2)
        self.assertIn("风格画像缺失", r13[0]["title"])

    def test_04_describe_reports_actual_exception_policy(self):
        def _rg(fail_closed, require_profile):
            return _cfg(fail_closed, require_profile)["quality_rules"]["release_gate"]

        strict = release_gate.describe(_rg(True, False))
        self.assertIn("fail_closed=True", strict)
        self.assertIn("判据异常产R13 critical", strict)
        self.assertIn("require_profile=False", strict)
        loose = release_gate.describe(_rg(False, True))
        self.assertIn("fail_closed=False", loose)
        self.assertIn("判据异常仅stderr提示", loose)


if __name__ == "__main__":
    unittest.main(verbosity=2)
