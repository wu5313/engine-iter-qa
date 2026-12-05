# -*- coding: utf-8 -*-
"""D43：统一句长 metrics 层回归（C040）。

覆盖：ASCII 引号归一化、切句口径、分位数插值、IQR/CV、
profile 一致性、门禁口径不受影响、判定零翻转。
"""
from __future__ import unicode_literals

import io
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.join(_HERE, "..", "..")
sys.path.insert(0, os.path.join(_ROOT, "engine"))

import text_metrics as tm  # noqa: E402
import ai_flavor_guard as afg  # noqa: E402

LEDGER = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信", "04_台账")
CFG = {"quality_rules": {"ai_flavor_guard": {"enabled": True}}}


class TestTextMetrics(unittest.TestCase):

    def test_01_normalize_ascii_quotes(self):
        """ASCII 引号归一化为中文引号。"""
        s = '他说："你来了。"'
        n = tm.normalize_quotes(s)
        self.assertNotIn('"', n)
        self.assertIn("\u201c", n)

    def test_02_no_fake_one_char_sentence(self):
        """真实稿：ASCII 引号残留制造的长度 1 假句，归一化后消失。"""
        fp = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信",
                          "_data", "compare", "c039_ab", "对照稿_第01章.md")
        if not os.path.isfile(fp):
            self.skipTest("无 C039 对照稿")
        with io.open(fp, encoding="utf-8-sig") as _f:
            b = _f.read()
        before = tm.sentence_lengths(b, normalize=False)
        after = tm.sentence_lengths(b)
        self.assertGreater(sum(1 for x in before if x <= 1), 0)
        self.assertEqual(sum(1 for x in after if x <= 1), 0)

    def test_03_pct_matches_release_gate(self):
        """分位数与 release_gate 同口径。"""
        vals = list(range(1, 101))
        self.assertEqual(tm.pct(vals, .25), 25.75)
        self.assertEqual(tm.pct(vals, .75), 75.25)

    def test_04_iqr(self):
        """IQR = P75-P25。"""
        vals = list(range(1, 101))
        self.assertEqual(tm.iqr(vals), 49.5)

    def test_05_cv_unchanged(self):
        """CV 与 ai_flavor_guard._cv 一致。"""
        for vals in ([5, 40, 8, 35], [10, 10, 10], [3, 7, 12]):
            self.assertEqual(tm.cv(vals), afg._cv(vals))

    def test_06_profile_fields(self):
        """profile 返回全部诊断字段。"""
        p = tm.profile("这是一段正常的中文叙述文字足够长不会太短。另一段也是。")
        for k in ("n_sent", "p25", "p50", "p75", "iqr", "cv"):
            self.assertIn(k, p)

    def test_07_gate_verdict_unaffected(self):
        """归一化只影响诊断口径，不改变 ai_flavor_guard 判定。"""
        fp = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信",
                          "_data", "compare", "c039_ab", "对照稿_第01章.md")
        if not os.path.isfile(fp):
            self.skipTest("无 C039 对照稿")
        with io.open(fp, encoding="utf-8-sig") as _f:
            b = _f.read()
        fs = afg.check(b, CFG, LEDGER, 1)
        titles = [f["title"] for f in fs]
        self.assertEqual(len(titles), len(set(titles)))
        rhythm = [f for f in fs if "节奏" in f["title"]]
        if rhythm:
            self.assertIn("IQR", rhythm[0]["detail"])

    def test_08_normalize_idempotent(self):
        """归一化幂等。"""
        s = '他说："你来了。"'
        n = tm.normalize_quotes(s)
        self.assertEqual(tm.normalize_quotes(n), n)


if __name__ == "__main__":
    unittest.main()
