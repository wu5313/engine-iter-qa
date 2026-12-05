# -*- coding: utf-8 -*-
"""D57：C057/C058 章卡禁令原子化与端到端验证回归。

锁定：① 映射只来自章卡原文、未匹配不编造；② 解禁章从原文提取；
③ 原子状态可回指章卡原文；④ 三项端到端验证全过；⑤ 基线未动。
"""
import io
import json
import os
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.path.join(_ROOT, "engine")
_PROJ = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信")
_ATOMIC = os.path.join(_PROJ, "_data", "atomic_states")
_STATES = os.path.join(_ATOMIC, "atomic_states.json")
_VERIFY = os.path.join(_ATOMIC, "verification.json")
_REPORT = os.path.join(_ROOT, "方法论", "章卡禁令原子化与状态机接入报告.md")


class T57BanAtomic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with io.open(_STATES, encoding="utf-8") as f:
            cls.states = json.load(f)
        with io.open(_VERIFY, encoding="utf-8") as f:
            cls.verify = json.load(f)

    def test_01_artifacts_exist(self):
        for fp in (_STATES, _VERIFY, _REPORT,
                   os.path.join(_ATOMIC, "overrides.csv")):
            self.assertTrue(os.path.isfile(fp), fp)
        for n in range(1, 9):
            self.assertTrue(os.path.isfile(os.path.join(
                _ATOMIC, "scenes", "第%02d章.scenes.json" % n)))

    def test_02_mapping_from_cards_no_fabrication(self):
        by_id = {s["state_id"]: s for s in self.states["states"]}
        self.assertEqual(set(by_id), {
            "SECRET_WRITER_IDENTITY", "FUTURE_NEWSPAPER_EXPLAINED",
            "BELL_TOWER_RESTORED"})
        self.assertEqual(self.states["unmapped_count"], 0)
        sec = by_id["SECRET_WRITER_IDENTITY"]
        self.assertEqual(sec["release_chapter"], 8)  # 从原文「第8章」提取
        self.assertIn("写信人身份", sec["evidence_raw"])
        self.assertEqual(len(sec["sources"]), 16)  # 不许清单+节点保护，8章各2处
        for s in self.states["states"]:
            self.assertTrue(s["sources"])
            for src in s["sources"]:
                self.assertIn("cards", src["card"])
                self.assertTrue(src["raw"])
                self.assertIn(src["field"], ("不许清单", "节点保护"))

    def test_03_no_release_no_override(self):
        by_id = {s["state_id"]: s for s in self.states["states"]}
        for sid in ("FUTURE_NEWSPAPER_EXPLAINED", "BELL_TOWER_RESTORED"):
            self.assertIsNone(by_id[sid]["release_chapter"])
        with io.open(os.path.join(_ATOMIC, "overrides.csv"), encoding="utf-8") as f:
            rows = [l.strip() for l in f if l.strip()]
        self.assertEqual(rows[0], "被推翻规则ID,生效章")
        self.assertEqual(rows[1:], ["SECRET_WRITER_IDENTITY,8"])

    def test_04_reveal_only_at_release_chapter(self):
        self.assertEqual(self.states["reveals_by_chapter"],
                         {"8": ["SECRET_WRITER_IDENTITY"]})
        for n in range(1, 8):
            fp = os.path.join(_ATOMIC, "scenes", "第%02d章.scenes.json" % n)
            with io.open(fp, encoding="utf-8") as f:
                doc = json.load(f)
            self.assertEqual(doc["scenes"][0]["postconditions"], [])
        with io.open(os.path.join(_ATOMIC, "scenes", "第08章.scenes.json"),
                     encoding="utf-8") as f:
            c8 = json.load(f)
        self.assertIn("SECRET_WRITER_IDENTITY",
                      c8["scenes"][0]["postconditions"])

    def test_05_three_way_end_to_end_verdict(self):
        v = self.verify
        self.assertEqual(v["verdict"], "PASS")
        self.assertEqual(v["V1"]["critical"], 0)
        self.assertEqual(v["V2"]["critical"], 1)
        self.assertIn("命中禁止状态", " ".join(v["V2"]["titles"]))
        self.assertEqual(v["V3"]["real_override_critical"], 0)
        self.assertGreaterEqual(v["V3"]["empty_override_critical"], 1)

    def test_06_baseline_and_real_ledger_untouched(self):
        with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
            cfg = json.load(f)
        self.assertIn("E1", cfg["baseline_experts"])
        self.assertIn("E11", cfg["baseline_experts"])
        # 真实台账目录不应出现派生的 overrides.csv
        self.assertFalse(os.path.exists(os.path.join(
            _PROJ, "04_台账", "overrides.csv")))


if __name__ == "__main__":
    unittest.main()
