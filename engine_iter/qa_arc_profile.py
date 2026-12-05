# -*- coding: utf-8 -*-
"""C107-ITER / M6：人物弧线档案加载器与软信号专项回归（零依赖 unittest）。

运行：python -m pytest qa_arc_profile.py -q
证明：只读正式 arc.jsonl；不读 _init 骨架；无档案 not_available；
错位仅 warning 软信号，critical/blocking 恒 False（C3 阻断不启用）。
"""
from __future__ import unicode_literals

import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import arc_profile  # noqa: E402
import init_data  # noqa: E402


def _write_jsonl(fp, rows):
    with io.open(fp, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _good_row(**overrides):
    row = {"角色": "主角", "阶段": "成长", "价值观": "守诺", "动机": "护人",
           "关系状态": "信任"}
    row.update(overrides)
    return row


class ArcProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_arc_profile_")
        self.led = os.path.join(self.tmp, "04_台账")
        os.makedirs(os.path.join(self.led, "_init"), exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_reads_formal_only_not_init_skeleton(self):
        skeleton = os.path.join(self.led, "_init", "arc.jsonl.init")
        with io.open(skeleton, "w", encoding="utf-8") as f:
            f.write(json.dumps({"角色": "骨架专用角色"}, ensure_ascii=False))
        empty = arc_profile.load(self.led)
        self.assertEqual(empty["status"], "not_available")
        self.assertFalse(empty["available"])
        self.assertEqual(empty["rows"], [])
        self.assertNotIn("骨架专用角色", json.dumps(empty, ensure_ascii=False))
        _write_jsonl(os.path.join(self.led, "arc.jsonl"), [_good_row()])
        loaded = arc_profile.load(self.led)
        self.assertEqual(loaded["status"], "ok")
        self.assertEqual(loaded["count"], 1)
        self.assertEqual(loaded["rows"][0]["角色"], "主角")
        self.assertNotIn("骨架专用角色", json.dumps(loaded, ensure_ascii=False))

    def test_02_no_formal_file_returns_not_available(self):
        loaded = arc_profile.load(self.led)
        self.assertEqual(loaded["status"], "not_available")
        aligned = arc_profile.check_alignment(self.led)
        self.assertEqual(aligned["status"], "not_available")
        self.assertIsNone(arc_profile.finding(aligned))

    def test_03_misalignment_is_warning_only(self):
        _write_jsonl(os.path.join(self.led, "arc.jsonl"), [
            _good_row(阶段="转折", mismatch=True),
            _good_row(角色="主角", 阶段="起步"),  # 阶段倒退，软信号
            _good_row(角色="配角", 价值观=""),     # 缺必填，软信号
        ])
        aligned = arc_profile.check_alignment(self.led)
        self.assertEqual(aligned["status"], "warning")
        self.assertEqual(aligned["severity"], "warning")
        self.assertFalse(aligned["critical"])
        self.assertFalse(aligned["blocking"])
        self.assertGreaterEqual(aligned["warnings_count"], 3)
        found = arc_profile.finding(aligned)
        self.assertEqual(found["severity"], "warning")
        self.assertFalse(found["critical"])
        self.assertFalse(found["blocking"])

    def test_04_initialization_isolation_closed_loop(self):
        proj = os.path.join(self.tmp, "proj")
        led = os.path.join(proj, "04_台账")
        os.makedirs(led, exist_ok=True)
        written = init_data.bootstrap(proj, "arc")
        self.assertTrue(any(fp.endswith("arc.jsonl.init") for fp in written))
        self.assertFalse(os.path.exists(os.path.join(led, "arc.jsonl")))
        loaded = arc_profile.load(led)
        self.assertEqual(loaded["status"], "not_available")
        aligned = arc_profile.check_alignment(led)
        self.assertFalse(aligned["critical"])
        self.assertFalse(aligned["blocking"])
        self.assertIsNone(arc_profile.finding(aligned))


if __name__ == "__main__":
    unittest.main(verbosity=2)
