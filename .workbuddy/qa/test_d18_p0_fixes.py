# -*- coding: utf-8 -*-
"""D18 三项 P0 修复回归（剧透锁旁路 / 字数能力 / 孤儿入口）

来自 T13 字数条款审查报告 P1/P2/P3 三项阻断，修复后缺陷回流长期保留。
零依赖、零网络、临时目录隔离。
"""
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

from ledger import Ledger  # noqa: E402
from run_eval import task_mode  # noqa: E402
from llm import TASK_SUBDIR  # noqa: E402
from wordcount import (count_chars, count_han, parse_budget,  # noqa: E402
                       check_chapter, describe)
from _common import ENGINE, DEMO_LEDGER  # noqa: E402

HIDDEN_NEEDLES = [
    "叶孤鸿师门已投靠魔道", "开天残片", "玉佩中寄居上古魔祖残魂",
    "为苍生倾尽一切", "金丹一层",
]


class T18P0EvalIsolation(unittest.TestCase):
    """P0-1 + P0-3：评测任务包隔离与剧透横幅。"""

    def setUp(self):
        self.out = tempfile.mkdtemp(prefix="qa_d18_eval_")
        self.addCleanup(shutil.rmtree, self.out, True)
        cfg_path = os.path.join(ENGINE, "config.json")
        with open(cfg_path, encoding="utf-8") as fh:
            self.cfg = json.load(fh)
        with open(os.path.join(ENGINE, "eval", "eval_set.json"), encoding="utf-8") as fh:
            self.cases = json.load(fh)["cases"]
        self.led = Ledger(DEMO_LEDGER)

    def test_01_task_lands_in_subdir(self):
        fp = task_mode(self.cfg, self.led, self.cases, self.out)
        self.assertEqual(os.path.basename(os.path.dirname(fp)), TASK_SUBDIR)
        self.assertTrue(os.path.exists(fp))
        self.assertFalse(os.path.exists(os.path.join(self.out, "eval_task.md")),
                         "顶层不得残留任务包（剧透锁旁路回归）")

    def test_02_spoiler_banner_present(self):
        fp = task_mode(self.cfg, self.led, self.cases, self.out)
        with open(fp, encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("本包含剧透", txt)
        self.assertIn(TASK_SUBDIR, txt)

    def test_03_judge_answers_kept(self):
        """判题必须看见 hidden 答案——隔离不等于过滤。"""
        fp = task_mode(self.cfg, self.led, self.cases, self.out)
        with open(fp, encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("hidden", txt)
        self.assertTrue(any(n in txt for n in HIDDEN_NEEDLES),
                        "判题答案不得被过滤掉")

    def test_04_no_hidden_in_author_readable_top(self):
        """顶层（作者可读区）零 hidden 原文。"""
        task_mode(self.cfg, self.led, self.cases, self.out)
        top_files = [f for f in os.listdir(self.out)
                     if f.endswith(".md") and os.path.isfile(os.path.join(self.out, f))]
        self.assertEqual(top_files, [], "顶层不应有任何任务包 md")
        for root, _dirs, files in os.walk(self.out):
            if os.path.basename(root) == TASK_SUBDIR:
                continue
            for fn in files:
                if fn.endswith(".md"):
                    with open(os.path.join(root, fn), encoding="utf-8") as f:
                        txt = f.read()
                    for nd in HIDDEN_NEEDLES:
                        self.assertNotIn(nd, txt)


class T18P0WordCount(unittest.TestCase):
    """P0-2：字数能力（计数口径、预算解析、fail-closed、注水联判）。"""

    def test_05_count_excludes_placeholders(self):
        self.assertEqual(count_chars("　　＿＿＿＿□○×"), 0)
        self.assertEqual(count_han("中文，。！？"), 2)
        self.assertEqual(count_chars("汉字正文，测试。"), 8)

    def test_06_parse_budget_markdown_and_range(self):
        card = ("### 第 8 章 A\n- **字数与场景**：2000 字。\n\n"
                "### 第 9 章 B\n- **字数分解**：2500-2700 字\n")
        b8 = parse_budget(card, 8)
        b9 = parse_budget(card, 9)
        self.assertEqual(b8["target"], 2000)
        self.assertEqual((b9["min"], b9["max"]), (2500, 2700))

    def test_07_no_budget_fail_closed(self):
        fs = check_chapter("正文" * 100, None, 8, {})
        self.assertTrue(fs)
        self.assertEqual(fs[0]["severity"], "critical")
        self.assertIn("检测不完整", fs[0]["title"])

    def test_08_wordcount_boundary(self):
        cfg = {"quality_rules": {"wordcount": {
            "enabled": True, "min_chars": 100, "max_chars": 120,
            "tolerance": 0, "han_min_ratio": 0, "fail_closed": True}}}
        body = "测" * 100
        self.assertEqual(check_chapter(body, None, 8, cfg), [])
        self.assertEqual(check_chapter("短", None, 8, cfg)[0]["severity"], "critical")
        self.assertEqual(check_chapter("测" * 121, None, 8, cfg)[0]["severity"], "warning")

    def test_09_punctuation_padding_rejected(self):
        """字数虚高（标点凑数）必须报 warning——字数达标≠信息达标。"""
        cfg = {"quality_rules": {"wordcount": {
            "enabled": True, "min_chars": 100, "max_chars": 0,
            "tolerance": 0, "han_min_ratio": 0.6, "fail_closed": True}}}
        fs = check_chapter("，。！？" * 40, None, 8, cfg)
        self.assertTrue(any("字数虚高" in f["title"] for f in fs))

    def test_10_disabled_is_noop(self):
        cfg = {"quality_rules": {"wordcount": {"enabled": False}}}
        self.assertEqual(check_chapter("", None, 8, cfg), [])
        self.assertIn("已关闭", describe(cfg))


if __name__ == "__main__":
    unittest.main(verbosity=2)
