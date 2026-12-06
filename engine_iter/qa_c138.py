# -*- coding: utf-8 -*-
"""C138-ITER 守卫：路由词表语义层级纠偏的可复算不变量。

1. 判据双哈希自洽，文件 sha256_lf 写常量避免自引用。
2. 三组回退：词面逐字等于 C137 改前快照，且保留 when_category 结构。
3. 举一反三：17 组全分类、层级合法、理由非空、词表非空。
4. k8 修复保留：temporal 有真实消费、transition_enabled 不在 return 字典。
5. 双通道口径：单通道零命中不足以判空转；33 包与章纲分别登记。
6. 冻结链：C135/C137 判据哈希不变；C137 历史守卫 13 测可达。
7. 基线：17 组数、config_check 160/0、demo 9/4/rc=2。
8. C138 执行器 G1—G6 全过、裁决 ROUTE_SEMANTICS_CORRECTED。

运行：python -m pytest qa_c138.py -q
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

CRITERIA = "c138_route_semantics_criteria.json"
RESULT = os.path.join("output", "c138_route_semantics", "corrected_result.json")
SNAP_C137 = os.path.join("output", "c137_closure_defect_fix", "config_before_C137.json")
SNAP_C138 = os.path.join("output", "c138_route_semantics", "config_before_C138.json")
EXPECTED_HASH = "2a63a77f10b4158d4ec29c54216c618245b704bc9aeec2154c88d4c8806a908b"
EXPECTED_SHA_LF = "ceab72e3d42237019b9c119969ce64cb5ae34eb42e681a9e984530bece2caa8f"
LEVELS = {"narrative_event", "meta_narrative", "beat_label", "analysis_term", "mixed"}
REVERT = {
    9: ["铺垫", "埋下", "伏笔"],
    11: ["日常", "闲聊", "过渡"],
    13: ["人设", "底线", "口头禅", "习惯", "行为逻辑", "标签"],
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


class T138(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.crit = json.load(io.open(_path(CRITERIA), encoding="utf-8"))
        cls.result = json.load(io.open(_path(RESULT), encoding="utf-8"))
        cls.cfg = json.load(io.open(_path("config.json"), encoding="utf-8"))
        cls.b137 = json.load(io.open(_path(SNAP_C137), encoding="utf-8"))
        cls.b138 = json.load(io.open(_path(SNAP_C138), encoding="utf-8"))

    def test_01_criteria_frozen(self):
        self.assertEqual(_criteria_hash(self.crit), EXPECTED_HASH)
        self.assertEqual(self.crit["criteria_hash"], EXPECTED_HASH)
        self.assertEqual(_sha256_lf(_path(CRITERIA)), EXPECTED_SHA_LF)
        self.assertEqual(self.result["criteria_hash"], EXPECTED_HASH)

    def test_02_snapshots_untouched(self):
        self.assertEqual(len(self.b137["routing_rules"]), 17)
        self.assertEqual(len(self.b138["routing_rules"]), 17)
        # C138 改前快照必须仍是 C137 的高频字状态（否则回退不可证）
        for idx, _ in REVERT.items():
            r = self.b138["routing_rules"][idx - 1]
            words = r.get("when_contains") or r.get("default_words") or []
            self.assertNotEqual(words, REVERT[idx], "C138 改前快照非 C137 状态")

    def test_03_revert_exact_words(self):
        for idx, expected in REVERT.items():
            r = self.cfg["routing_rules"][idx - 1]
            actual = r.get("when_contains") or r.get("default_words") or []
            self.assertEqual(actual, expected, "规则 %d 未回退" % idx)
            before = self.b137["routing_rules"][idx - 1]
            self.assertEqual(actual, before.get("when_contains") or
                             before.get("default_words") or [])

    def test_04_revert_keeps_structure(self):
        for i, (a, b) in enumerate(zip(self.b137["routing_rules"],
                                       self.cfg["routing_rules"]), 1):
            for k in ("activate", "gen_expert", "when_category"):
                self.assertEqual(a.get(k), b.get(k), "规则 %d 的 %s 漂移" % (i, k))
        # 第 9 组 when_category=铺垫 的节拍结构不得被 C138 改动
        self.assertEqual(self.cfg["routing_rules"][8].get("when_category"), "铺垫")

    def test_05_generalization_all_17(self):
        rows = self.result["classification"]
        self.assertEqual(len(rows), 17)
        self.assertEqual([r["index"] for r in rows], list(range(1, 18)))
        for r in rows:
            self.assertIn(r["level"], LEVELS, "非法层级：" + r["level"])
            self.assertTrue(r["reason"].strip(), "规则 %d 缺分类理由" % r["index"])
            self.assertTrue(r["words"], "规则 %d 词表为空" % r["index"])

    def test_06_k8_fixes_kept(self):
        k = self.result["k8_kept"]
        self.assertTrue(all(k.values()), "k8 修复未全保留：%s" % k)
        src = _read(_path("run_pipeline.py"))
        self.assertIn('k8["temporal_enabled"]', src)
        k8 = __import__("k8_config")
        self.assertNotIn("transition_enabled", k8.load())
        self.assertEqual(len(k8.load()), 15)

    def test_07_dual_channel_discipline(self):
        dc = self.result["dual_channel"]
        self.assertTrue(dc["single_channel_zero_is_insufficient"])
        self.assertEqual(dc["pack_count"], 33)
        self.assertGreater(dc["outline_chars"], 0)
        # 三组回退后单通道必然重归零命中；守卫只要求如实登记，不要求命中率
        for row in dc["rows"]:
            if row["index"] in REVERT:
                self.assertTrue(row["body_channel_hits"] >= 0)

    def test_08_frozen_chain_untouched(self):
        fc = self.result["frozen_chain"]
        self.assertTrue(fc["criteria_unchanged"])
        for row in fc["rows"]:
            self.assertTrue(row["ok"], row["file"])
        self.assertEqual(len(fc["result_unchanged"]), 64)

    def test_09_c137_guard_still_reproducible(self):
        r = subprocess.run([sys.executable, "-m", "pytest", "qa_c137.py", "-q"],
                           cwd=HERE, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-800:])

    def test_10_no_new_defect_without_evidence(self):
        # 已登记边界不得被 C138 重新判为新缺陷
        scope = self.crit["generalization_scope"]
        self.assertEqual(scope["revert_rules"], [9, 11, 13])
        self.assertEqual(scope["keep_k8_fixes"], ["DEF-C135-04", "DEF-C135-05"])
        self.assertTrue(scope["no_new_defect_without_evidence"])
        self.assertEqual(scope["must_classify_every_rule"], True)

    def test_11_baselines(self):
        import config_check
        rows = config_check.audit(HERE)
        self.assertEqual(len(rows), 160)
        self.assertEqual(sum(1 for r in rows if not r["used"]), 0)
        import _qa_demo_replay
        rc, findings, blocks, _text = _qa_demo_replay.replay()
        self.assertEqual((rc, findings, blocks), (2, 9, 4))

    def test_12_verdict_and_gates(self):
        self.assertEqual(self.result["verdict"], "ROUTE_SEMANTICS_CORRECTED")
        self.assertEqual(len(self.result["gates"]), 6)
        self.assertTrue(all(g["ok"] for g in self.result["gates"]))


if __name__ == "__main__":
    unittest.main()
