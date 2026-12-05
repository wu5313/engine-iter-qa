# -*- coding: utf-8 -*-
"""完本逆向阶段2回归：复现白名单接线 / 风格指纹守卫 / 钩子信号。"""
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

from repetition import check_text  # noqa: E402
import style_guard  # noqa: E402
from rules_loader import merge_config  # noqa: E402
from config_check import audit  # noqa: E402
from _common import Project  # noqa: E402


def _cfg():
    with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
        return json.load(f)


class T26ReverseCalibration(unittest.TestCase):
    def setUp(self):
        self.cfg = _cfg()
        self.proj = Project(name="逆向校准")
        self.tmp = tempfile.mkdtemp(prefix="qa_sg_")
        self.profile = {
            "sentence_chars": {"p50": 27},
            "clause_chars": {"p50": 7},
            "hook_distribution": {"危机": 100},
        }

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_profile(self, obj=None):
        fp = os.path.join(self.proj.ledger, "style_profile.json")
        self.proj.write_json(fp, self.profile if obj is None else obj)
        return fp

    def test_01_whitelist_silences_intentional_repeat(self):
        """whitelist 原先只在跨章生效，章内 E1 忽略：诗词复现被误判 critical。"""
        sent = "三十功名尘与土八千里路云和月"
        cfg = {"repetition": {"min_sentence_chars": 12, "whitelist": [sent]}}
        body = "%s。\n%s。" % (sent, sent)
        self.assertEqual(len(check_text(body, config=cfg)), 0)
        cfg2 = {"repetition": {"min_sentence_chars": 12, "whitelist": []}}
        self.assertEqual(len(check_text(body, config=cfg2)), 1)

    def test_02_whitelist_exact_not_fuzzy(self):
        """白名单按归一句精确匹配，不能把一个词写进白名单就放行所有含该词的句子。"""
        allow = "莫愁前路无知己天下谁人不识君"
        other = "莫愁前路无知己但是此处文字完全不同啊"
        cfg = {"repetition": {"min_sentence_chars": 12, "whitelist": [allow]}}
        hits = check_text("%s。\n%s。\n%s。\n%s。" % (other, other, allow, allow), config=cfg)
        self.assertEqual(len(hits), 1)
        self.assertIn("不同", hits[0]["detail"])

    def test_03_profile_missing_keeps_report_baseline(self):
        """指纹缺失不改报告发现数（保 demo 8 基线），但 load_profile 明确返回 None。"""
        cfg = {"quality_rules": {"style_guard": {"enabled": True}}}
        self.assertIsNone(style_guard.load_profile(self.proj.ledger))
        self.assertEqual(style_guard.check("普通正文。", "", 1, cfg,
                                           self.proj.ledger), [])

    def test_04_hook_signal_missing_warning(self):
        """章卡声明危机，正文末尾无！/？/…… → warning。"""
        self._write_profile()
        cfg = {"quality_rules": {"style_guard": {
            "enabled": True, "tolerance": 0.35, "hook_signal_chars": 120}}}
        card = "### 第 8 章 测试\n\n- **章末钩子**（危机）：他转身离开。\n"
        fs = style_guard.check("他转身离开，什么也没有说。", card, 8, cfg, self.proj.ledger)
        self.assertTrue(any(x["title"] == "章末钩子信号缺失" for x in fs), fs)
        fs2 = style_guard.check("他转身离开，什么也没有说！", card, 8, cfg, self.proj.ledger)
        self.assertFalse(any(x["title"] == "章末钩子信号缺失" for x in fs2), fs2)

    def test_05_hook_check_skips_undeclared_and_closed(self):
        """未声明钩子类型或收束类不报——避免对全部章节刷屏。"""
        self._write_profile()
        cfg = {"quality_rules": {"style_guard": {"enabled": True, "tolerance": 0.35}}}
        for card in ("", "### 第 8 章 测试\n\n- **章末钩子**（收束）：结束了。\n"):
            fs = style_guard.check("他转身离开，什么也没有说。", card, 8, cfg, self.proj.ledger)
            self.assertFalse(any("钩子信号" in x["title"] for x in fs), fs)

    def test_06_style_deviation_warning_and_tolerance(self):
        """句长偏离成品中位数超过容差才 warning；在容差内不报。"""
        self._write_profile()
        cfg = {"quality_rules": {"style_guard": {"enabled": True, "tolerance": 0.35}}}
        far = "。".join(["短"] * 40)
        near = "。".join(["测试句" * 9] * 20)  # 每句 27 字，等于指纹 p50
        f1 = style_guard.check(far, "", 1, cfg, self.proj.ledger)
        self.assertTrue(any("句长中位数偏离" in x["title"] for x in f1), f1)
        f2 = style_guard.check(near, "", 1, cfg, self.proj.ledger)
        self.assertFalse(any("句长中位数偏离" in x["title"] for x in f2), f2)

    def test_07_config_keys_referenced(self):
        """新增 style_guard 三个键必须被代码引用，不得成为死参数。"""
        dead = [r["path"] for r in audit(_ENGINE) if not r["used"]]
        for path in ("quality_rules.style_guard.enabled",
                     "quality_rules.style_guard.tolerance",
                     "quality_rules.style_guard.hook_signal_chars"):
            self.assertNotIn(path, dead, dead)

    def test_08_project_whitelist_merged(self):
        """项目层 repetition.whitelist 必须经 merge_config 进入生效配置。"""
        self.proj.write_json(os.path.join(self.proj.ledger, "project_rules.json"), {
            "name": "逆向校准",
            "repetition": {"whitelist": ["三十功名尘与土八千里路云和月"]},
        })
        cfg = merge_config(_cfg(), self.proj.ledger)
        self.assertIn("三十功名尘与土八千里路云和月",
                      cfg["repetition"]["whitelist"])


if __name__ == "__main__":
    unittest.main()
