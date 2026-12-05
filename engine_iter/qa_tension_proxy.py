# -*- coding: utf-8 -*-
"""M7 张力代理专项回归（C106-ITER，零依赖 unittest）。

运行：python -m pytest qa_tension_proxy.py -q
证明四件事：
1. 输出显式边界：deterministic_proxy / not_100_endings / model_calls=0 /
   observation_only，顶层与 boundary 子对象一致；
2. 分数有可核对的依据信号（句长 CV、转折词、情绪词、段落 CV）与固定权重；
3. 同一输入完全可复现；明显的紧张文本得分高于平铺直叙文本（可证伪）；
4. 调用过程不导入模型/网络模块，不产 critical，样本不足时只给 insufficient。
"""
from __future__ import unicode_literals

import builtins
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import tension_proxy  # noqa: E402

TENSE = (
    "夜色压下来。\n"
    "他猛地推开门，突然看到血迹！她却笑了，声音颤抖，原来一切都没结束。\n"
    "没想到杀手就在背后，灯忽然灭了，他转身想逃，却发现门外站着她。\n"
    "恐惧像潮水涌来。他终于明白：那声惊叫不是求救，而是陷阱。"
)
FLAT = (
    "今天天气很好。\n"
    "我们吃饭。然后散步。天空很蓝。大家都很平静。\n"
    "这样的日子很普通。每天都是这样。没有什么变化。\n"
    "晚上我们休息。第二天照常开始。\n"
    "我们记录下这些小事。没有谁提高声音。夜里也没有风声。"
)


class TensionProxyTests(unittest.TestCase):
    def test_01_boundary_is_explicit_and_copied(self):
        out = tension_proxy.analyze(TENSE, 8)
        expected = {
            "method": "deterministic_proxy",
            "not_100_endings": True,
            "model_calls": 0,
            "verdict": "observation_only",
        }
        self.assertEqual(out["boundary"], expected)
        for key, value in expected.items():
            self.assertEqual(out[key], value)
        self.assertIn("不是 100-Endings 张力真值", out["note"])
        self.assertEqual(out["chapter"], 8)

    def test_02_signals_and_weights_are_auditable(self):
        out = tension_proxy.analyze(TENSE)
        sig = out["signals"]
        for key in ("sentence_cv", "sentence_cv_norm", "turn_hits",
                    "turn_density_per_100_chars", "turn_density_norm",
                    "emotion_hits", "emotion_density_per_100_chars",
                    "emotion_density_norm", "paragraph_cv",
                    "paragraph_cv_norm", "chars", "sentences", "paragraphs"):
            self.assertIn(key, sig)
            self.assertIsInstance(sig[key], (int, float))
        self.assertGreater(sig["turn_hits"], 0)
        self.assertGreater(sig["emotion_hits"], 0)
        self.assertEqual(out["weights"], tension_proxy.WEIGHTS)
        for name, detail in out["components"].items():
            self.assertEqual(detail["weight"], tension_proxy.WEIGHTS[name])
            self.assertEqual(detail["cap"], tension_proxy.CAPS[name])
            self.assertGreaterEqual(detail["normalized"], 0.0)
            self.assertLessEqual(detail["normalized"], 1.0)
        expected = sum(detail["weight"] * detail["normalized"]
                       for detail in out["components"].values())
        self.assertAlmostEqual(out["score"], round(expected, 4), places=4)
        self.assertGreaterEqual(out["score"], 0.0)
        self.assertLessEqual(out["score"], 1.0)

    def test_03_deterministic_and_falsifiable(self):
        self.assertEqual(tension_proxy.analyze(TENSE),
                         tension_proxy.analyze(TENSE))
        tense = tension_proxy.analyze(TENSE)
        flat = tension_proxy.analyze(FLAT)
        self.assertTrue(tense["sample_ok"])
        self.assertTrue(flat["sample_ok"])
        self.assertGreater(tense["signals"]["turn_hits"],
                           flat["signals"]["turn_hits"])
        self.assertGreater(tense["signals"]["emotion_hits"],
                           flat["signals"]["emotion_hits"])
        self.assertGreater(tense["score"], flat["score"])
        self.assertIn(tense["grade"], ("low", "medium", "high", "very_high"))

    def test_04_zero_model_calls_even_when_import_is_guarded(self):
        banned = ("llm", "requests", "urllib", "http", "socket", "subprocess")
        real_import = builtins.__import__

        def guarded(name, *args, **kwargs):
            if name.split(".")[0] in banned:
                raise AssertionError("张力代理不应导入 %s" % name)
            return real_import(name, *args, **kwargs)

        with mock.patch.object(builtins, "__import__", guarded):
            out = tension_proxy.analyze(TENSE)
        self.assertEqual(out["model_calls"], 0)
        self.assertEqual(out["boundary"]["model_calls"], 0)

    def test_05_no_critical_and_insufficient_sample(self):
        out = tension_proxy.analyze(TENSE)
        self.assertNotIn("severity", out)
        self.assertNotIn("critical", out["components"])
        self.assertEqual(out["verdict"], "observation_only")

        short = tension_proxy.analyze("短。")
        self.assertEqual(short["status"], "proxy_available")
        self.assertFalse(short["sample_ok"])
        self.assertEqual(short["grade"], "insufficient")
        self.assertEqual(short["score"], 0.0)
        self.assertEqual(short["boundary"]["verdict"], "observation_only")


if __name__ == "__main__":
    unittest.main(verbosity=2)
