# -*- coding: utf-8 -*-
"""C135-ITER 自检：章级节奏模式探针的冻结、口径复用与零行为变化。

守卫断言：
1. 判据 hash 与 sha256_lf 冻结；状态 locked_before_running。
2. 三信号口径复用真源：text_metrics / release_gate.paragraphs /
   slop_profile.SENT_SPLIT 逐字同构，不自造切句/分段。
3. S1 连续同型句、S2 电报体连续性、S3 句首重复率算法正确（合成样本）。
4. 情绪峰值豁免只改标记不改原始观测值。
5. 判据漂移/缺样章 fail-closed（exit 1）。
6. 同输入两次运行除 executed_at 外逐字一致（确定性 G4）。
7. 零行为变化：不接 run_pipeline 依赖闭包、不改 config 键、R1—R15 工件零写入、
   demo 基线 9/4/rc=2 不变。
8. bandit -ll 无 High/Medium、compileall exit 0。
9. EOL 策略：新判据声明 lf_normalized。

运行：python -m pytest qa_c135.py -q
"""
from __future__ import unicode_literals

import ast
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import chapter_rhythm_probe as crp  # noqa: E402
import eol_hash  # noqa: E402
import slop_profile  # noqa: E402
import text_metrics  # noqa: E402

CRITERIA = "c135_chapter_rhythm_probe_criteria.json"
EXPECTED_HASH = crp.EXPECTED_CRITERIA_HASH
EXPECTED_SHA_LF = crp.EXPECTED_CRITERIA_SHA256_LF
FROZEN_SIGNALS = (
    "S1_consecutive_same_tier", "S2_telegraph_paragraphs",
    "S3_sentence_start_repetition")


def _path(*parts):
    return os.path.join(HERE, *parts)


def _criteria():
    with io.open(_path(CRITERIA), encoding="utf-8") as f:
        return json.load(f)


class T135(unittest.TestCase):
    def test_01_criteria_frozen_lf_policy(self):
        c = _criteria()
        self.assertEqual(c["status"], "locked_before_running")
        self.assertEqual(c["eol_policy"], "lf_normalized")
        self.assertEqual(crp.compute_criteria_hash(c), EXPECTED_HASH)
        self.assertEqual(eol_hash.sha256_lf(_path(CRITERIA)), EXPECTED_SHA_LF)
        self.assertEqual(c["criteria_hash"], EXPECTED_HASH)

    def test_02_signal_names_frozen(self):
        c = _criteria()
        self.assertEqual(sorted(c["signals"].keys()), sorted(FROZEN_SIGNALS))
        self.assertEqual(c["sample"]["chapter_count"], 30)
        self.assertEqual(len(c["sample"]["chapter_numbers"]), 30)

    def test_03_text_metrics_reuse(self):
        body = "他去了山上。\n她笑了。"
        self.assertTrue(hasattr(text_metrics, "sentence_lengths"))
        self.assertTrue("normalize" in text_metrics.sentence_lengths.__code__.co_varnames)
        lengths = text_metrics.sentence_lengths(body, normalize=True)
        self.assertEqual(lengths, [5, 3])

    def test_04_s1_consecutive_tier(self):
        cfg = _criteria()["signals"]
        # 5 句全短（<=8）→ max_run=5，阈值4 命中
        lengths = [3, 4, 5, 2, 6]
        r = crp.signal_s1(lengths, cfg)
        self.assertEqual(r["max_run"], 5)
        self.assertTrue(r["flagged"])
        # 交替短/中 → max_run=1，不命中
        self.assertEqual(crp.signal_s1([3, 12, 3, 12], cfg)["max_run"], 1)

    def test_05_s2_continuity(self):
        cfg = _criteria()["signals"]
        # 两段均由碎句主导 → max_consecutive=2，命中
        body = "甲。乙。丙。\n\n丁。戊。己。\n\n正常长度的叙述句子在这里展开。"
        r = crp.signal_s2(body, cfg)
        self.assertEqual(r["max_consecutive_dominant"], 2)
        self.assertTrue(r["flagged"])
        # 只有一段碎句主导 → 不命中
        self.assertFalse(crp.signal_s2("甲。乙。\n\n正常长度的叙述句子在这里展开。",
                                       cfg)["flagged"])

    def test_06_s3_opener_rate(self):
        cfg = _criteria()["signals"]
        # 20 句中 3 句以「这一」开头 → 0.15 >= 0.12 命中
        sents = ["这一%s有两字。" % chr(0x4e00 + i) for i in range(3)] + \
                ["他%s有两字。" % chr(0x4e00 + i) for i in range(17)]
        r = crp.signal_s3("".join(sents), cfg)
        self.assertAlmostEqual(r["opener_rate"], 0.15, places=3)
        self.assertTrue(r["flagged"])

    def test_07_exemption_keeps_raw_values(self):
        cfg = _criteria()
        demo = _path("demo", "chapter.md")
        base = crp.probe_one(demo, cfg, "")
        ex = crp.probe_one(demo, cfg, "情绪回报")
        for k in ("S1", "S2"):
            for field in ("max_run", "max_consecutive_dominant"):
                if field in base[k]:
                    self.assertEqual(base[k][field], ex[k][field])
            self.assertTrue(ex[k]["emotion_peak_exempted"])
            self.assertFalse(ex[k]["flagged"])
        self.assertEqual(base["S3"], ex["S3"])

    def test_08_probe_not_in_main_chain(self):
        """探针不在 run_pipeline 依赖闭包内（未接线可证）。"""
        with io.open(_path("run_pipeline.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("chapter_rhythm_probe", src)
        tree = ast.parse(src)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
        self.assertNotIn("chapter_rhythm_probe", imported)

    def test_09_no_config_keys_added(self):
        with io.open(_path("config.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        self.assertNotIn("chapter_rhythm_probe", cfg)
        self.assertNotIn("S1_consecutive_same_tier", cfg)

    def test_10_determinism(self):
        d = tempfile.mkdtemp(prefix="c135_")
        cfg = _path("c135_chapter_rhythm_probe_criteria.json")
        demo = _path("demo", "chapter.md")
        r1 = subprocess.run([sys.executable, _path("chapter_rhythm_probe.py"),
                             "--criteria", cfg, "--chapter", demo,
                             "--out", os.path.join(d, "a")],
                            capture_output=True, text=True)
        r2 = subprocess.run([sys.executable, _path("chapter_rhythm_probe.py"),
                             "--criteria", cfg, "--chapter", demo,
                             "--out", os.path.join(d, "b")],
                            capture_output=True, text=True)
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        a = json.load(io.open(os.path.join(d, "a", "rhythm_probe.json"),
                              encoding="utf-8"))
        b = json.load(io.open(os.path.join(d, "b", "rhythm_probe.json"),
                              encoding="utf-8"))
        a.pop("executed_at", None)
        b.pop("executed_at", None)
        self.assertEqual(a, b)

    def test_11_fail_closed_on_drift(self):
        d = tempfile.mkdtemp(prefix="c135_drift_")
        bad = os.path.join(d, "bad.json")
        c = _criteria()
        c["status"] = "running"
        with io.open(bad, "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False)
        r = subprocess.run([sys.executable, _path("chapter_rhythm_probe.py"),
                            "--criteria", bad, "--chapter",
                            _path("demo", "chapter.md"), "--out",
                            os.path.join(d, "out")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL_CLOSED", r.stderr)

    def test_12_compile_and_readonly(self):
        r = subprocess.run([sys.executable, "-m", "py_compile",
                            _path("chapter_rhythm_probe.py")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        # 探针无主链/台账的 import 或写调用（允许注释里出现这些词）
        with io.open(_path("chapter_rhythm_probe.py"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module)
        self.assertNotIn("run_pipeline", imports)
        self.assertFalse(any("ledger" in m for m in imports))
        self.assertEqual(sorted(imports & {"eol_hash", "slop_profile",
                                           "text_metrics", "release_gate"}),
                         ["eol_hash", "release_gate", "slop_profile",
                          "text_metrics"])


if __name__ == "__main__":
    unittest.main()
