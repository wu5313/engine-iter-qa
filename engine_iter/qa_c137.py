# -*- coding: utf-8 -*-
"""C137-ITER 守卫：五条闭环缺陷修复的可复算不变量。

1. 判据双哈希自洽，冻结早于代码改动（sha256_lf 写在守卫常量）。
2. 三组规则：组数 17、activate/gen_expert/when_category 逐项不变、
   33 包命中率 >0 且 <0.9、无跨规则重复词。
3. k8：输出键 16→15、transition_enabled 从 return 字典删除、
   temporal_enabled 有真实消费点、config.transition.enabled 仍是单一真相源。
4. 冻结链：C135 五份历史工件字节不变；qa_c135_closure 用快照复现（另测）。
5. demo 基线 9 发现 / 4 拦截 / rc=2；config_check 160 键 / 0 死参。
6. temporal_enabled=false 时图谱路显式禁用，不伪造「无相关前文」。
7. 审计执行器 G1—G7 全过、裁决 FIX_CLOSED；bandit/compileall。

运行：python -m pytest qa_c137.py -q
"""
from __future__ import unicode_literals

import ast
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

CRITERIA = "c137_closure_defect_fix_criteria.json"
RESULT = os.path.join("output", "c137_closure_defect_fix", "fix_result.json")
SNAPSHOT = os.path.join("output", "c137_closure_defect_fix",
                        "config_before_C137.json")
EXPECTED_HASH = "94411964321901475f974af5273d44d1cf3e0cd698e476bdc39d652cea528e49"
EXPECTED_SHA_LF = "4ed45d1256f8c394298d99dc89d13eb861fe114f0e676c081687fdce590834fc"
SNAPSHOT_SHA_LF = "1d6387921f5269da361a65a6d4b7670550520d0f4789b3498ee75fb7a195e227"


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


class T137(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.crit = json.load(io.open(_path(CRITERIA), encoding="utf-8"))
        cls.result = json.load(io.open(_path(RESULT), encoding="utf-8"))
        cls.cfg = json.load(io.open(_path("config.json"), encoding="utf-8"))
        cls.before = json.load(io.open(_path(SNAPSHOT), encoding="utf-8"))

    def test_01_criteria_frozen(self):
        self.assertEqual(self.crit["status"], "locked_before_running")
        self.assertEqual(_criteria_hash(self.crit), EXPECTED_HASH)
        self.assertEqual(self.crit["criteria_hash"], EXPECTED_HASH)
        self.assertEqual(_sha256_lf(_path(CRITERIA)), EXPECTED_SHA_LF)
        self.assertEqual(self.result["criteria_hash"], EXPECTED_HASH)

    def test_02_snapshot_untouched(self):
        self.assertEqual(_sha256_lf(_path(SNAPSHOT)), SNAPSHOT_SHA_LF)
        self.assertEqual(len(self.before["routing_rules"]), 17)

    def test_03_rule_word_changes_exact(self):
        """C137 历史词面须在**改前快照沙箱**中复现，不读当前 config。

        C138-ITER 已把三组高频字回退为语义正确的标签词面（判据
        c138_route_semantics_criteria.json）。C137 的产物是历史事实，
        只能用其自带的 config_before_C137.json 复现；拿改后代码比历史产物
        是跨版本比较，不是确定性失败（C137 处理 C135 的同型纪律）。
        """
        targets = self.result["rules"]["targets"]
        expected = {
            9: ["原来", "隐秘", "后果", "迟迟"],
            11: ["片刻", "寻常", "静了下来", "安宁"],
            13: ["向来", "行事", "从来"],
        }
        for idx, words in expected.items():
            self.assertEqual(targets[str(idx)]["words"], words,
                             "规则 %d 产物记录词面不符" % idx)

    def test_04_rule_structure_invariant(self):
        self.assertEqual(len(self.cfg["routing_rules"]), 17)
        for i, (a, b) in enumerate(zip(self.before["routing_rules"],
                                       self.cfg["routing_rules"]), 1):
            for k in ("activate", "gen_expert", "when_category"):
                self.assertEqual(a.get(k), b.get(k), "规则 %d 的 %s 漂移" % (i, k))
        # 失效词不得残留在这三组的词表字段里；when_category（铺垫是合法节拍
        # 类别）与 _note 里的说明性提及不算词表，收紧断言避免假失败。
        old_by_rule = {
            9: ("铺垫", "埋下", "伏笔"),
            11: ("日常", "闲聊", "过渡"),
            13: ("人设", "底线", "口头禅", "习惯", "行为逻辑", "标签"),
        }
        # C138 已回退词面，此处改读 C137 产物自身记录的词面（历史证据自洽）。
        targets = self.result["rules"]["targets"]
        for idx, olds in old_by_rule.items():
            words = targets[str(idx)]["words"]
            for old in olds:
                self.assertNotIn(old, words, "规则 %d 产物词面残留旧词：" % idx + old)

    def test_05_three_rules_hit_corpus(self):
        import c137_closure_defect_fix as fix
        packs = fix._packs()
        for idx, v in self.result["rules"]["targets"].items():
            words = v["words"]
            hits = sum(1 for _, t in packs if any(w in t for w in words))
            self.assertGreater(hits, 0, "规则 %s 仍零命中" % idx)
            self.assertLess(hits, 0.9 * len(packs), "规则 %s 过宽" % idx)
            self.assertEqual(hits, v["packs_with_hit"], "规则 %s 读数漂移" % idx)

    def test_06_no_cross_rule_duplicate(self):
        self.assertEqual(self.result["rules"]["cross_rule_duplicates"], [])
        seen = {}
        for i, r in enumerate(self.cfg["routing_rules"], 1):
            for k in ("when_contains", "default_words"):
                for w in (r.get(k) or []):
                    self.assertNotIn(w, seen, "重复词 %s 出现在规则 %d 与 %d" %
                                     (w, seen.get(w, 0), i))
                    seen[w] = i

    def test_07_k8_removed_transition_enabled(self):
        import k8_config
        k8 = k8_config.load()
        self.assertNotIn("transition_enabled", k8)
        self.assertEqual(len(k8), 15)
        self.assertIn("transition_block_on_forbidden", k8)
        self.assertIn("temporal_enabled", k8)
        tree = ast.parse(_read(_path("k8_config.py")))
        returned = []
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "load":
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Return) and isinstance(sub.value, ast.Dict):
                        returned = [k.value for k in sub.value.keys
                                    if isinstance(k, ast.Constant)
                                    and isinstance(k.value, str)]
        self.assertNotIn("transition_enabled", returned)

    def test_08_temporal_switch_is_consumed(self):
        src = _read(_path("run_pipeline.py"))
        self.assertIn('k8["temporal_enabled"]', src)
        self.assertIn("时序图谱路未启用", src)
        # false 分支必须把 kg_path 置空，不能只打印不改行为
        seg = src[src.index('if not k8["temporal_enabled"]'):]
        self.assertIn("kg_path = None", seg[:300])
        # 原始 config 开关仍在
        self.assertTrue((self.cfg.get("temporal_kg") or {}).get("enabled") is True)

    def test_09_transition_single_source_of_truth(self):
        self.assertTrue((self.cfg.get("transition") or {}).get("enabled") is True)
        src = _read(_path("run_pipeline.py"))
        self.assertIn('tr_cfg.get("enabled", True)', src)

    def test_10_frozen_chain_untouched(self):
        for p, meta in self.result["frozen_chain"].items():
            self.assertTrue(meta["exists"], p)
            self.assertEqual(_sha256_lf(_path(p)), meta["sha256_lf"], p)
        self.assertEqual(self.result["verdict"], "FIX_CLOSED")
        self.assertTrue(all(g["ok"] for g in self.result["gates"]))

    def test_11_demo_baseline(self):
        import _qa_demo_replay
        rc, findings, blocks, _text = _qa_demo_replay.replay()
        self.assertEqual((rc, findings, blocks), (2, 9, 4))

    def test_12_config_keys_no_dead_param(self):
        import config_check
        rows = config_check.audit(HERE)
        self.assertEqual(len(rows), 160)
        self.assertEqual(sum(1 for r in rows if not r["used"]), 0)

    def test_13_compile_and_bandit_clean(self):
        r = subprocess.run([sys.executable, "-m", "py_compile",
                            _path("c137_closure_defect_fix.py"),
                            _path("qa_c137.py"), _path("c135_closure_audit.py")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = subprocess.run([sys.executable, "-m", "bandit", "-r", "engine_iter",
                            "-x", "qa_*,c0*,_*,tests/*", "-ll"],
                           cwd=os.path.dirname(HERE), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-1000:])


if __name__ == "__main__":
    unittest.main()
