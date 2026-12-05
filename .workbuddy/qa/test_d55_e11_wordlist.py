# -*- coding: utf-8 -*-
"""D55：C054 E11-2 词表修复回归（可证伪、不碰基线）。

锁定：① 新词表无单字通名；② 历史 C053 快照不可被修复追溯改写；
③ 前后对照判据与 PASS 结果；④ 真实文本有区分度、合成样例仍可证伪。
"""
import io
import json
import os
import sys
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.path.join(_ROOT, "engine")
_PROJ = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信")
_TOOLS = os.path.join(_PROJ, "_tools")
for _p in (_ENGINE, _TOOLS, _QA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import experts  # noqa: E402
import c053_e11_evidence as c053  # noqa: E402
import c054_e11_wordlist_ab as c054  # noqa: E402


class T55E11Wordlist(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.new = tuple(experts.E11SceneMap.SENSORY)
        cls.old = c053.SENSORY_C053
        with io.open(os.path.join(_PROJ, "_data", "compare",
                                  "c054_e11_wordlist_ab.json"), encoding="utf-8") as f:
            cls.ab = json.load(f)

    def test_01_new_wordlist_no_single_char(self):
        self.assertTrue(self.new)
        self.assertTrue(all(len(w) >= 2 for w in self.new),
                        "新词表不得含单字通名（C053 空转根因）")
        self.assertNotIn("光", self.new)
        self.assertNotIn("雨", self.new)
        self.assertNotIn("声", self.new)

    def test_02_history_snapshot_frozen(self):
        self.assertIn("冷", self.old)
        self.assertIn("光", self.old)
        self.assertNotEqual(self.old, self.new)
        # C053 脚本的 scan 必须只用冻结词表，不读引擎现值。
        body = "他离开山门，穿过长街，来到河边。"
        self.assertTrue(c053.scan(body)["e11_2_hit"])  # 旧词表：0 感官 → 命中
        self.assertTrue(c054.rate(body, self.new)["hit"])  # 新词表：同样命中

    def test_03_new_wordlist_distinguishes_real_text(self):
        # 真实文本片段（含双字感官动词）不应命中；无感官动词的切换段应命中。
        with_anchor = "他离开山门，穿过长街，看见河边灯火。"
        without = "他离开山门，穿过长街，来到河边。"
        self.assertFalse(c054.rate(with_anchor, self.new)["hit"])
        self.assertTrue(c054.rate(without, self.new)["hit"])

    def test_04_ab_pass_locked(self):
        t = self.ab["totals"]
        self.assertEqual(t["old_hits"], 0)
        self.assertEqual(t["chapters"], 4998)
        self.assertEqual(self.ab["verdict"], "PASS")
        self.assertTrue(5.0 < t["new_rate_pct"] < 40.0)
        self.assertGreater(len(set(t["per_work_new_rate"])), 1)

    def test_05_threshold_and_baseline_unchanged(self):
        self.assertEqual(self.ab["threshold"], {"switches_min": 2, "sensory_max": 0})
        with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
            cfg = json.load(f)
        self.assertIn("E1", cfg["baseline_experts"])
        self.assertIn("E11", cfg["baseline_experts"])


if __name__ == "__main__":
    unittest.main()
