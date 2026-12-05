# -*- coding: utf-8 -*-
"""D50：第二部玄幻语料 + 玄幻项目画像/章卡（C046）。"""
from __future__ import unicode_literals

import importlib.util
import io
import json
import math
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.join(_HERE, "..", "..")
sys.path.insert(0, os.path.join(_ROOT, "engine"))

import cv_criteria as cc  # noqa: E402
import release_gate as rg  # noqa: E402

PROJ = os.path.join(_ROOT, "正向基线", "大奉打更人_玄幻")
LEDGER = os.path.join(PROJ, "04_台账")
AUDIT = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信", "_data",
                     "compare", "c043_cv_crosswork.json")


def _load(name, fp):
    spec = importlib.util.spec_from_file_location(name, fp)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CW = _load("c043_cv_crosswork", os.path.join(
    _ROOT, "正向基线", "Hy4flash_雨夜来信", "_tools", "c043_cv_crosswork.py"))


class TestXuanhuanProject(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        with io.open(AUDIT, encoding="utf-8") as f:
            cls.audit = json.load(f)
        cls.by_label = {s["label"]: s for s in cls.audit["sources"]}

    def test_01_cn_chapter_numbers(self):
        """中文数字章号可解析：第一章 / 第一百二十一章。"""
        text = "第一章 牢狱之灾\n\n正文内容。\n\n第一百二十一章 终章\n\n更多正文。"
        self.assertEqual(len(CW.canonical(text)[0]), 2)

    def test_02_mixed_chapter_formats(self):
        """阿拉伯数字与中文数字格式互不干扰。"""
        text = ("第1章 A\n\n正文一。\n\n## 第0002章 B\n\n正文二。\n\n"
                "第三章 C\n\n正文三。")
        self.assertEqual(len(CW.canonical(text)[0]), 3)

    def test_03_romance_regression(self):
        """新增中文数字正则不得改变前两部数据。"""
        self.assertEqual(self.by_label["豪门宠婚，爵少你别闹"]["cv"]["p50"], 0.66)
        self.assertEqual(self.by_label["爱如死局，无路可逃"]["cv"]["p50"], 0.68)

    def test_04_xuanhuan_two_works(self):
        """两部玄幻语料都进入审计，且 CV 差异显著。"""
        a = self.by_label["绝世武神"]["cv"]["p50"]
        b = self.by_label["大奉打更人"]["cv"]["p50"]
        self.assertEqual(a, 0.77)
        self.assertEqual(b, 0.63)
        self.assertGreater(abs(a - b), 0.12)

    def test_05_dafeng_chapters(self):
        """大奉打更人 913 raw / 912 唯一章。"""
        s = self.by_label["大奉打更人"]
        self.assertEqual(s["raw_sections"], 913)
        self.assertEqual(s["unique_chapters"], 912)
        self.assertEqual(s["chapters_used"], 912)

    def test_06_cv_profile_from_project(self):
        """新项目 CV 判据来自自身画像，不是言情 0.66。"""
        crit = cc.load(LEDGER)
        self.assertEqual(crit["cv_target"], 0.63)
        self.assertEqual(crit["cv_safe"], [0.55, 0.75])
        self.assertNotEqual(crit["cv_target"],
                            cc.load(os.path.join(_ROOT, "正向基线",
                                                 "Hy4flash_雨夜来信", "04_台账"))["cv_target"])

    def test_07_gate_targets_present(self):
        """C030 门禁字段已从语料实测写入。"""
        with io.open(os.path.join(LEDGER, "style_profile.json"),
                     encoding="utf-8") as f:
            prof = json.load(f)
        self.assertEqual(prof["sentence_chars"]["p50"], 19.5)
        self.assertEqual(prof["paragraph_chars"]["p50"], 24.0)
        self.assertIn("实测", prof["sentence_chars"]["_note"])

    def test_08_gate_enabled(self):
        """画像加载后 R5/R7 真的启用，不是静默跳过。"""
        body = ("这是一段足够长的叙述段落用来触发门禁检查而不会产生误报的判定结果。"
                "这是另一段足够长的叙述段落用来触发门禁检查而不会产生误报的判定结果。") * 4
        fs = rg.check(body, "", 1,
                      {"quality_rules": {"release_gate": {"enabled": True}}},
                      LEDGER)
        titles = [f["title"] for f in fs]
        self.assertTrue(any("R5" in t for t in titles))
        self.assertTrue(any("R7" in t for t in titles))

    def test_09_cards_single_variable(self):
        """对照/实验卡只差一行，且判据来自项目画像。"""
        d = os.path.join(PROJ, "_data", "compare", "ab_rhythm", "pair1")
        with io.open(os.path.join(d, "对照卡.md"), encoding="utf-8") as f:
            c = f.read()
        with io.open(os.path.join(d, "实验卡.md"), encoding="utf-8") as f:
            e = f.read()
        extra = [l for l in e.splitlines() if l not in c.splitlines()]
        self.assertEqual(len(extra), 1)
        self.assertIn("9—13 字", extra[0])
        with io.open(os.path.join(PROJ, "_data", "compare", "ab_rhythm",
                                  "cards_manifest.json"), encoding="utf-8") as f:
            m = json.load(f)
        self.assertEqual(m["criteria"]["cv_target"], 0.63)
        self.assertEqual(m["criteria"]["source"], cc.CRITERIA_SOURCE)

    def test_10_real_ab_report_not_fabricated(self):
        """C049 已跑真实 A/B：报告存在且为 INEFFECTIVE，非伪造成功。

        C046 当时断言「report.json 不存在」是前置条件锁；A/B 真实执行后
        该状态已推进，此处改锁真实结论，防止把未跑说成已跑或把失败说成成功。
        """
        ab = os.path.join(PROJ, "_data", "compare", "ab_rhythm", "report.json")
        self.assertTrue(os.path.exists(ab))
        with io.open(ab, encoding="utf-8") as f:
            rep = json.load(f)
        self.assertEqual(rep["verdict"], "INEFFECTIVE")
        self.assertEqual(rep["good_pairs"], 0)

    def test_11_third_xuanhuan_high_group(self):
        """第三部玄幻《斗破苍穹》落回高位，全距不扩大。"""
        s = self.by_label["斗破苍穹"]
        self.assertEqual(s["cv"]["p50"], 0.76)
        self.assertEqual(s["raw_sections"], 1639)
        self.assertEqual(s["unique_chapters"], 1586)
        cvs = [v["cv"]["p50"] for v in self.audit["sources"]]
        self.assertAlmostEqual(max(cvs) - min(cvs), 0.14, places=2)

    def test_12_xuanhuan_high_low_split(self):
        """三部玄幻呈高低两组，非均匀分布。"""
        x = [s["cv"]["p50"] for s in self.audit["sources"] if s["genre"] == "玄幻"]
        self.assertEqual(len(x), 3)
        high = sorted(x)[-2:]
        low = min(x)
        self.assertLess(abs(high[0] - high[1]), 0.02)
        self.assertGreater(sum(high) / 2.0 - low, 0.12)

    def test_13_corr_all_below_mixed_claim(self):
        """五部人类语料内部 CV-IQR 相关全部远低于混合样本 0.702。"""
        for s in self.audit["sources"]:
            self.assertLess(s["corr_cv_iqr"], 0.5)

    def test_14_between_vs_within_corr_split(self):
        """C047：组间相关远高于组内，C039 的 0.702 是组间效应。"""
        src = self.audit["sources"]
        cvs = [s["cv"]["p50"] for s in src]
        iqrs = [s["iqr"]["p50"] for s in src]
        mc, mi = sum(cvs) / len(cvs), sum(iqrs) / len(iqrs)
        num = sum((a - mc) * (b - mi) for a, b in zip(cvs, iqrs))
        den = math.sqrt(sum((a - mc) ** 2 for a in cvs) *
                        sum((b - mi) ** 2 for b in iqrs))
        between = num / den
        within_max = max(s["corr_cv_iqr"] for s in src)
        self.assertGreater(between, 0.85)
        self.assertLess(within_max, 0.36)
        self.assertGreater(between - within_max, 0.5)


if __name__ == "__main__":
    unittest.main()
