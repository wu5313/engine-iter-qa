# -*- coding: utf-8 -*-
"""C139-ITER 守卫：E1-E11 三对一致性 + G1-G4 rubric/示例源。

1. 判据双哈希自洽（sha256_lf 写常量）。
2. E7 tier=llm 且 tier_for 仍 standard，零行为变化。
3. 11 专家契约审计全过：tier 与实现类规则/语义层一致。
4. G1-G4 新 rubric 候选总分不全等，评分为可区分项。
5. example_source 真接项目池；缺省 builtin。
6. config_check 160/0；demo 9/4/rc=2。
7. C135/C137/C138 判据哈希与产物不变，历史守卫复跑全绿。
8. 执行器 G1-G6 全过、裁决 EXPERT_GEN_CONSISTENCY_CLOSED。

运行：python -m pytest qa_c139.py -q
"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

CRITERIA = "c139_expert_generation_consistency_criteria.json"
RESULT = os.path.join("output", "c139_expert_generation", "result.json")
EXPECTED_HASH = "5c7c20635c5d50997b5e9abffeb521478eebf311ccb98d16273d71aab96517df"
EXPECTED_SHA_LF = "5d8a8eca92f73357e59b4fb15699c9061c0bf9546f6e35f497457958eda1e949"
HIST = {
    "c135_closure_criteria.json": "8cbe674a70d5c3d80ed9a78e8daec9f7b5fc67a18723d19a2fc3a9cf8839348f",
    "c137_closure_defect_fix_criteria.json": "94411964321901475f974af5273d44d1cf3e0cd698e476bdc39d652cea528e49",
    "c138_route_semantics_criteria.json": "2a63a77f10b4158d4ec29c54216c618245b704bc9aeec2154c88d4c8806a908b",
}


def _path(*parts):
    return os.path.join(HERE, *parts)


def _read(path):
    with io.open(path, encoding="utf-8-sig") as f:
        return f.read()


def _sha256_lf(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()


def _criteria_hash(d):
    return hashlib.sha256(json.dumps(
        {k: v for k, v in d.items() if k != "criteria_hash"},
        ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()


class T139(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.crit = json.load(io.open(_path(CRITERIA), encoding="utf-8"))
        cls.result = json.load(io.open(_path(RESULT), encoding="utf-8"))
        cls.cfg = json.load(io.open(_path("config.json"), encoding="utf-8"))

    def test_01_criteria_frozen(self):
        self.assertEqual(_criteria_hash(self.crit), EXPECTED_HASH)
        self.assertEqual(self.crit["criteria_hash"], EXPECTED_HASH)
        self.assertEqual(_sha256_lf(_path(CRITERIA)), EXPECTED_SHA_LF)
        self.assertEqual(self.result["criteria_hash"], EXPECTED_HASH)

    def test_02_e7_tier_zero_behavior(self):
        self.assertEqual(self.cfg["experts"]["E7"]["tier"], "llm")
        import llm
        c = llm.LLMClient(self.cfg)
        self.assertEqual(c.tier_for("E7"), "standard")

    def test_03_expert_contract_all_ok(self):
        import experts
        a = experts.expert_contract_audit(self.cfg)
        self.assertEqual(a["total"], 11)
        self.assertTrue(a["all_contract_ok"])
        for r in a["rows"]:
            self.assertTrue(r["contract_ok"], r["code"])

    def test_04_rubric_distinguishable(self):
        for g, v in self.result["rubric"].items():
            self.assertTrue(v["distinguishable"], g + " 候选总分全等")
            self.assertIn(len(set(v["totals"])), (2, 3))
        self.assertEqual(set(self.result["rubric"]), {"G1", "G2", "G3", "G4"})

    def test_05_source_real_and_fallback(self):
        self.assertTrue(self.result["source"]["custom_ok"])
        self.assertTrue(self.result["source"]["default_ok"])

    def test_06_history_criteria_unchanged(self):
        for fp, expected in HIST.items():
            d = json.load(io.open(_path(fp), encoding="utf-8"))
            self.assertEqual(_criteria_hash(d), expected, fp)

    def test_07_history_guards_reproducible(self):
        for guard in ("qa_c135.py", "qa_c135_closure.py",
                      "qa_c137.py", "qa_c138.py"):
            r = subprocess.run([sys.executable, "-m", "pytest", guard, "-q"],
                               cwd=HERE, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, guard + ": " + r.stdout[-500:])

    def test_08_baselines(self):
        import config_check
        rows = config_check.audit(HERE)
        self.assertEqual(len(rows), 160)
        self.assertEqual(sum(1 for r in rows if not r["used"]), 0)
        import _qa_demo_replay
        rc, findings, blocks, _text = _qa_demo_replay.replay()
        self.assertEqual((rc, findings, blocks), (2, 9, 4))

    def test_09_verdict_gates(self):
        self.assertEqual(self.result["verdict"], "EXPERT_GEN_CONSISTENCY_CLOSED")
        self.assertEqual(len(self.result["gates"]), 6)
        self.assertTrue(all(g["ok"] for g in self.result["gates"]))

    def test_10_no_model_no_body_write(self):
        src = _read(_path("generation.py"))
        self.assertIn("不调用外部模型", src)
        self.assertNotIn("requests.post", src)
        self.assertNotIn("urlopen", src)


if __name__ == "__main__":
    unittest.main()
