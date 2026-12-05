# -*- coding: utf-8 -*-
"""阶段1逆向校准回归：禁词分级 / 段落两级 / 汉字占比 / shadow 排除表。"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.environ.get("QA_ENGINE") or os.path.join(_ROOT, "engine")
for _p in (_ENGINE, _QA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from experts import E1Hard  # noqa: E402
from _common import Project, run_cli  # noqa: E402


def _cfg():
    with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
        return json.load(f)


def _e1(cfg, body):
    return E1Hard(cfg, None, None).run({"body": body})


class T25Stage1Calibration(unittest.TestCase):
    def setUp(self):
        self.cfg = _cfg()

    def test_01_density_aggregated_and_shadow(self):
        """三个风格词超密度只聚合为一条 warning；enforce 前不拦截。"""
        body = "仿佛" * 3 + "瞬间" * 3 + "似乎" * 2 + "普通叙述内容" * 5
        fs = _e1(self.cfg, body)
        density = [x for x in fs if "风格词密度超标" in x.title]
        self.assertEqual(len(density), 1, [x.title for x in fs])
        self.assertEqual(density[0].severity, "warning")
        self.assertIn("仿佛", density[0].title)
        self.assertIn("共 3 词", density[0].title)

    def test_02_density_enforce_escalates_only_above_critical(self):
        """显式开启 enforce 后，超 critical 才升为 critical。"""
        cfg = json.loads(json.dumps(self.cfg))
        cfg["quality_rules"]["density_enforce"] = True
        cfg["quality_rules"]["ban_words_density"] = {
            "仿佛": {"warn": 1.0, "critical": 2.0}}
        # 1 次 / 约 6665 字符 ≈ 1.5/万，落在 warn(1) 与 critical(2) 之间
        filler = "普通文字" * 2221
        low = _e1(cfg, "仿佛" + filler)
        high = _e1(cfg, "仿佛" * 4 + filler)
        low_f = [x for x in low if "风格词密度超标" in x.title]
        high_f = [x for x in high if "风格词密度超标" in x.title]
        self.assertEqual(len(low_f), 1)
        self.assertEqual(low_f[0].severity, "warning")
        self.assertEqual(len(high_f), 1)
        self.assertEqual(high_f[0].severity, "critical")

    def test_03_hard_ban_still_absolute(self):
        """硬禁词仍按绝对计数，一次不报、两次报。"""
        qr = self.cfg["quality_rules"]
        self.assertIn("深深地", qr["ban_words"])
        self.assertNotIn("仿佛", qr["ban_words"])
        one = [x for x in _e1(self.cfg, "深深地走进房间") if "禁词超标" in x.title]
        two = [x for x in _e1(self.cfg, "深深地深深地走进房间") if "禁词超标" in x.title]
        self.assertEqual(len(one), 0)
        self.assertEqual(len(two), 1)

    def test_04_paragraph_two_levels(self):
        """220 字告警；超过 355 字拦截。"""
        body220 = "甲" * 221 + "\n乙" * 2
        body356 = "甲" * 356 + "\n乙" * 2
        warn = [x for x in _e1(self.cfg, body220) if "段落超长" in x.title]
        crit = [x for x in _e1(self.cfg, body356) if "段落超长" in x.title]
        self.assertEqual(len(warn), 1)
        self.assertEqual(warn[0].severity, "warning")
        self.assertEqual(len(crit), 1)
        self.assertEqual(crit[0].severity, "critical")
        self.assertEqual(self.cfg["quality_rules"]["critical_par_len"], 355)

    def test_05_han_ratio_raised_to_08(self):
        """纯汉字占比 0.8 为硬门槛，0.7 必须拦截。"""
        from wordcount import check_chapter
        cfg = {"quality_rules": {"wordcount": self.cfg["quality_rules"]["wordcount"]}}
        body = "汉" * 70 + "，。！？" * 8 + "12"  # 70 汉字 / 100 字符 = 0.70
        fs = check_chapter(body, chapter_no=8, cfg=cfg,
                           budget={"min": 10, "max": 200, "source": "测试"})
        self.assertTrue(any("字数虚高" in x["title"] and x["severity"] == "critical"
                            for x in fs), fs)
        self.assertEqual(cfg["quality_rules"]["wordcount"]["han_min_ratio"], 0.8)

    def test_06_exclude_phrases_present(self):
        """实测套语进入排除表，至少 5 条。"""
        rc = self.cfg["repetition"]
        self.assertGreaterEqual(len(rc["exclude_phrases"]), 5)
        self.assertIn("的看着眼前的一幕", rc["exclude_phrases"])

    def test_07_demo_baseline_unchanged(self):
        """密度告警只替换原禁词告警；C030 后 demo 为 9 发现 / 4 拦截（R3 新增 1 条）。"""
        out = tempfile.mkdtemp(prefix="qa_d25_demo_")
        self.addCleanup(shutil.rmtree, out, True)
        rc, so, se = run_cli("run_pipeline.py", [
            "--chapter", os.path.join(_ENGINE, "demo", "chapter.md"),
            "--chapter-no", "8",
            "--ledger-dir", os.path.join(_ENGINE, "demo", "ledger"),
            "--out", out])
        self.assertEqual(rc, 2, so + se)
        with io.open(os.path.join(out, "report_C008.md"), encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("发现总数：9", txt)
        self.assertIn("拦截项：4", txt)
        self.assertIn("风格词密度超标", txt)


if __name__ == "__main__":
    unittest.main()
