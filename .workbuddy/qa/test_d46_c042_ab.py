# -*- coding: utf-8 -*-
"""D46：C042 干净稿 A/B 工具与判据锁定回归。"""
from __future__ import unicode_literals

import importlib.util
import io
import json
import os
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.join(_HERE, "..", "..")
_PROJ = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信")
_TOOLS = os.path.join(_PROJ, "_tools")
_AB = os.path.join(_PROJ, "_data", "compare", "c042_ab")
_OLD = os.path.join(_PROJ, "_data", "compare", "c041_ab")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(_TOOLS, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PA = _load("c042_paired_ab")
LEDGER = os.path.join(_PROJ, "04_台账")


def _read(fp):
    with io.open(fp, encoding="utf-8-sig") as f:
        return f.read()


class TestC042AB(unittest.TestCase):

    def test_01_criteria_locked(self):
        """判据在生成前写死，脚本常量与 manifest 一致。"""
        with io.open(os.path.join(_AB, "cards_manifest.json"), encoding="utf-8") as f:
            crit = json.load(f)["criteria"]
        self.assertEqual(crit["cv_target"], PA.CV_TARGET)
        self.assertEqual(crit["cv_gain_min"], PA.CV_GAIN_MIN)
        self.assertEqual(crit["p25_band"], list(PA.P25_BAND))
        self.assertEqual(crit["need_pairs"], PA.NEED_PAIRS)
        self.assertIn("IQR", crit["diagnostic_only"])

    def test_02_cards_single_variable(self):
        """C042 两根章卡仍只差一行节奏指令。"""
        c = _read(os.path.join(_AB, "对照卡.md"))
        e = _read(os.path.join(_AB, "实验卡.md"))
        self.assertIn("句长节奏", e)
        self.assertNotIn("句长节奏", c)
        line = [x for x in e.splitlines() if x.startswith("- **句长节奏**：")][0]
        self.assertEqual(e.replace(line + "\n", "").rstrip("\r\n"),
                         c.rstrip("\r\n"))
        self.assertIn("含标点", c)
        self.assertIn("含标点", e)

    def test_03_verdict_threshold(self):
        good, vd = PA.verdict([{"ok": True}] * 4 + [{"ok": False}] * 2)
        self.assertEqual((good, vd), (4, "EFFECTIVE"))
        good, vd = PA.verdict([{"ok": True}] * 3 + [{"ok": False}] * 3)
        self.assertEqual((good, vd), (3, "INEFFECTIVE"))

    def test_04_evaluate_cleans_before_metrics(self):
        """评估器先清洗再算指标，清洗后无 critical。"""
        body = _read(os.path.join(_OLD, "pair3", "对照.md"))
        other = _read(os.path.join(_OLD, "pair3", "实验.md"))
        card = _read(os.path.join(_AB, "对照卡.md"))
        row = PA.evaluate(body, other, card, LEDGER)
        self.assertTrue(row["clean_ok"])
        self.assertEqual(row["control"]["rules"], [])
        self.assertEqual(row["experiment"]["rules"], [])
        self.assertIn("cv_gain", row)
        self.assertIn("p25_ok", row)

    def test_05_clean_failure_is_recorded(self):
        """难清洗稿若失败，记录原因而非抛异常中断整批。"""
        card = _read(os.path.join(_AB, "对照卡.md"))
        row = PA.evaluate("短句。", "另一短句。", card, LEDGER)
        self.assertFalse(row["clean_ok"])
        self.assertTrue(row["reasons"])
        self.assertFalse(row["ok"])


if __name__ == "__main__":
    unittest.main()
