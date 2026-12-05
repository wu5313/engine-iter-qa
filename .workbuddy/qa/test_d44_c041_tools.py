# -*- coding: utf-8 -*-
"""D44：C041 判据锁定、章卡单变量、字数门禁与评估器回归。"""
from __future__ import unicode_literals

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.join(_HERE, "..", "..")
_PROJ = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信")
_TOOLS = os.path.join(_PROJ, "_tools")
_AB = os.path.join(_PROJ, "_data", "compare", "c041_ab")
OLD_AB = os.path.join(_PROJ, "_data", "compare", "c040_ab")


def _load(name, filename):
    fp = os.path.join(_TOOLS, filename)
    spec = importlib.util.spec_from_file_location(name, fp)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestC041Tools(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.mc = _load("c041_make_cards", "c041_make_cards.py")
        cls.pa = _load("c041_paired_ab", "c041_paired_ab.py")
        cls.gate = os.path.join(_TOOLS, "c041_wordcount_gate.py")

    def test_01_cards_single_variable(self):
        """两根卡只差一行节奏指令，字数口径同时改为含标点。"""
        with io.open(os.path.join(_AB, "对照卡.md"), encoding="utf-8-sig") as f:
            c = f.read()
        with io.open(os.path.join(_AB, "实验卡.md"), encoding="utf-8-sig") as f:
            e = f.read()
        self.assertEqual(e, c + "\n" + self.mc.RHYTHM + "\n")
        self.assertIn("含标点", c)
        self.assertIn("含标点", e)

    def test_08_canonical_cards_caliber_propagated(self):
        """8 张正式章卡与大纲源均已统一字数口径（举一反三）。"""
        paths = [os.path.join(_PROJ, "02_大纲", "03_章卡_第1-30章.md")]
        paths += [os.path.join(_PROJ, "_data", "cards", "第%02d章.md" % i)
                  for i in range(1, 9)]
        for fp in paths:
            with io.open(fp, encoding="utf-8-sig") as f:
                self.assertIn("含标点，按引擎 count_chars 口径", f.read(), fp)

    def test_02_manifest_criteria_locked(self):
        """manifest 判据与脚本常量一致，防止事后改判据。"""
        with io.open(os.path.join(_AB, "cards_manifest.json"), encoding="utf-8") as f:
            crit = json.load(f)["criteria"]
        self.assertEqual(crit["cv_target"], self.pa.CV_TARGET)
        self.assertEqual(crit["cv_gain_min"], self.pa.CV_GAIN_MIN)
        self.assertEqual(crit["p25_band"], list(self.pa.P25_BAND))
        self.assertEqual(crit["char_range"], [self.pa.LO, self.pa.HI])
        self.assertEqual(crit["need_pairs"], self.pa.NEED_PAIRS)

    def test_03_cv_calibration_band(self):
        """人类语料逐章标定给出 CV 目标带 0.61/0.66/0.70。"""
        fp = os.path.join(_PROJ, "_data", "compare", "c041_cv_calibration.json")
        if not os.path.isfile(fp):
            self.skipTest("无 C041 标定数据")
        with io.open(fp, encoding="utf-8") as f:
            data = json.load(f)
        cv = data["cv"]
        self.assertAlmostEqual(cv["p25"], 0.61, delta=0.01)
        self.assertAlmostEqual(cv["p50"], 0.66, delta=0.01)
        self.assertAlmostEqual(cv["p75"], 0.70, delta=0.01)
        self.assertGreaterEqual(data["chapters_used"], 500)

    def test_04_verdict_threshold(self):
        """6 组中至少 4 组通过才判 EFFECTIVE。"""
        good, vd = self.pa.verdict([{"ok": True}] * 4 + [{"ok": False}] * 2)
        self.assertEqual(good, 4)
        self.assertEqual(vd, "EFFECTIVE")
        good, vd = self.pa.verdict([{"ok": True}] * 3 + [{"ok": False}] * 3)
        self.assertEqual(good, 3)
        self.assertEqual(vd, "INEFFECTIVE")

    def test_05_wordcount_gate(self):
        """字数门禁按 count_chars 含标点口径返回 0/1。"""
        fd, fp = tempfile.mkstemp(suffix=".md")
        try:
            with io.open(fp, "w", encoding="utf-8") as f:
                f.write("雨夜的钟楼前，她停下脚步。" * 120)
            p = subprocess.run([sys.executable, self.gate, fp],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               universal_newlines=True)
            data = json.loads(p.stdout.strip().splitlines()[-1])
            self.assertEqual(data["ok"], 1400 <= data["count_chars"] <= 1600)
            self.assertEqual(p.returncode, 0 if data["ok"] else 1)
        finally:
            os.close(fd)
            os.remove(fp)

    def test_07_style_profile_cv_band(self):
        """CV 目标带已持久化到画像，但不改冻结门禁。"""
        fp = os.path.join(_PROJ, "04_台账", "style_profile.json")
        with io.open(fp, encoding="utf-8-sig") as f:
            cv = json.load(f)["sentence_cv"]
        self.assertEqual(cv["p25"], self.pa.CV_BAND[0])
        self.assertEqual(cv["p50"], self.pa.CV_TARGET)
        self.assertEqual(cv["p75"], self.pa.CV_BAND[1])
        self.assertEqual(cv["p05"], self.pa.CV_SAFE[0])
        self.assertEqual(cv["p95"], self.pa.CV_SAFE[1])

    def test_06_evaluate_real_pair(self):
        """用 C040 实体稿跑评估器，字段完整且 fail-closed。"""
        cf = os.path.join(OLD_AB, "pair1", "对照.md")
        ef = os.path.join(OLD_AB, "pair1", "实验.md")
        card = os.path.join(_AB, "对照卡.md")
        if not (os.path.isfile(cf) and os.path.isfile(ef)):
            self.skipTest("无 C040 实体稿")
        with io.open(cf, encoding="utf-8-sig") as f:
            cb = f.read()
        with io.open(ef, encoding="utf-8-sig") as f:
            eb = f.read()
        with io.open(card, encoding="utf-8-sig") as f:
            card_text = f.read()
        row = self.pa.evaluate(cb, eb, card_text)
        for key in ("cv_gain", "chars_ok", "cv_ok", "p25_ok", "new_rules",
                    "reasons", "ok"):
            self.assertIn(key, row)
        self.assertIsInstance(row["reasons"], list)
        self.assertFalse(row["chars_ok"])


if __name__ == "__main__":
    unittest.main()
