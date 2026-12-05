# -*- coding: utf-8 -*-
"""C102-ITER / P1-4：demo 基线单一真相源断言（零依赖 unittest）。

真相源：quality_gate.json 的 demo_baseline。
历史 c098/c099/c100 判据数字保留，但以 superseded_by 指向真相源；
本模块读取真相源并实跑 demo 章，逐项断言 findings / blocks / rc。
运行：python -m pytest qa_demo_baseline.py -q
"""
from __future__ import unicode_literals

import io
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import _qa_demo_replay  # noqa: E402
import token_length_guide as tlg  # noqa: E402

QG = os.path.join(HERE, "quality_gate.json")
LEGACY = (
    "c098_cost_gate_criteria.json",
    "c099_cost_and_expert_criteria.json",
    "c100_expert_contribution_30ch_criteria.json",
)


def _read(fp):
    with io.open(fp, encoding="utf-8") as f:
        return f.read()


def _gate():
    return json.loads(_read(QG))


class DemoBaselineSourceTests(unittest.TestCase):
    def test_01_truth_source_shape(self):
        # C102-ITER: 单一真相源字段齐全且口径可机读
        base = _gate()["demo_baseline"]
        self.assertEqual(base["findings"], 9)
        self.assertEqual(base["blocks"], 4)
        self.assertIsNone(base["work_orders"])
        self.assertEqual(base["rc"], 2)
        self.assertIn("口径定义", base)
        for key in ("findings", "blocks", "rc", "work_orders"):
            self.assertIn(key, base["口径定义"])

    def test_02_legacy_criteria_superseded_but_hash_frozen(self):
        # 历史数字保留 + 标注被取代 + 判据哈希零漂移
        for name in LEGACY:
            fp = os.path.join(HERE, name)
            c = json.loads(_read(fp))
            self.assertEqual(c.get("superseded_by"), "quality_gate.demo_baseline", name)
            self.assertIn("regression_baseline", c, name)
            self.assertEqual(c["criteria_hash"], tlg.compute_criteria_hash(c), name)

    def test_03_readme_stale_numbers_removed(self):
        # README:277/308 旧 8/3 已同步；历史 FROZEN 记录不在本断言范围
        text = _read(os.path.join(HERE, "README.md"))
        self.assertNotIn("保持 demo 8 发现 / 3 拦截", text)
        self.assertNotIn("保持 demo 8 发现/3 拦截", text)

    def test_04_demo_replay_matches_truth_source(self):
        # 实跑 demo 章，逐项对齐真相源（findings / blocks / rc）
        base = _gate()["demo_baseline"]
        rc, findings, blocks, _text = _qa_demo_replay.replay()
        self.assertEqual(findings, base["findings"],
                         "findings 漂移：实测 %s / 真相源 %s" % (findings, base["findings"]))
        self.assertEqual(blocks, base["blocks"],
                         "blocks 漂移：实测 %s / 真相源 %s" % (blocks, base["blocks"]))
        self.assertEqual(rc, base["rc"],
                         "rc 漂移：实测 %s / 真相源 %s" % (rc, base["rc"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
