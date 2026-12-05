# -*- coding: utf-8 -*-
"""D58：C059 E11 进基线与语义层门控回归。

锁定：① E11 在 baseline_experts；② 命中路由词时进 hit_baseline 而非 routed；
③ 无场景语义命中时 E11 不生成任务包（进基线不等于每章语义层全开）；
④ demo 基线维持 9 发现/4 拦截；⑤ 其他专家行为不变。
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.path.join(_ROOT, "engine")
for _p in (_ENGINE, _QA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import experts  # noqa: E402
import gate as gate_mod  # noqa: E402


class T58E11Baseline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_d58_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
            self.cfg = json.load(f)

    def test_01_e11_in_baseline(self):
        self.assertIn("E11", self.cfg["baseline_experts"])
        self.assertEqual(len(self.cfg["baseline_experts"]), 5)

    def test_02_hit_goes_to_hit_baseline(self):
        g = gate_mod.Gate(os.path.join(_ENGINE, "config.json"))
        base, routed, gen, log, hit_base = g.route("初到秘境，环顾四周", "")
        self.assertIn("E11", base)
        self.assertIn("E11", hit_base)
        self.assertNotIn("E11", routed)

    def test_03_semantic_gate_when_not_routed(self):
        """未命中场景词时 E11 只跑规则层，不产出语义 finding。"""
        cfg = json.loads(json.dumps(self.cfg))
        # 用最小 ledger/llm，确保只有门控决定是否调 enhance
        led = type("L", (), {"load": lambda self, t: [],
                             "base": ""})()
        llm = _LLM()
        e = experts.E11SceneMap(cfg, led, llm)
        fs = e.run({"body": "他在山门前站定。", "chapter_no": 1,
                    "scenes_doc": {"chapter": 1, "scenes": [{
                        "scene_id": "S1", "orientation": "default",
                        "preconditions": [], "postconditions": [],
                        "forbidden_states": [], "info_gain": "交代信息"}]},
                    "routed": False})
        self.assertEqual(llm.calls, [])
        self.assertTrue(all("语义检查" not in str(x.title) for x in fs))

    def test_04_semantic_enabled_when_routed(self):
        led = type("L", (), {"load": lambda self, t: [], "base": ""})()
        llm = _LLM()
        e = experts.E11SceneMap(self.cfg, led, llm)
        e.run({"body": "他在山门前站定。", "chapter_no": 1,
               "scenes_doc": {"chapter": 1, "scenes": [{
                   "scene_id": "S1", "orientation": "default",
                   "preconditions": [], "postconditions": [],
                   "forbidden_states": [], "info_gain": "交代信息"}]},
               "routed": True})
        self.assertEqual(len(llm.calls), 1)
        self.assertEqual(llm.calls[0][0], "E11")

    def test_05_demo_baseline_unchanged(self):
        out = os.path.join(self.tmp, "out")
        cmd = [sys.executable, os.path.join(_ENGINE, "run_pipeline.py"),
               "--chapter", os.path.join(_ENGINE, "demo", "chapter.md"),
               "--outline", os.path.join(_ENGINE, "demo", "outline.md"),
               "--chapter-no", "8",
               "--ledger-dir", os.path.join(_ENGINE, "demo", "ledger"),
               "--out", out]
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             cwd=_ENGINE, env=env)
        so, se = p.communicate()
        text = (so or b"").decode("utf-8", "replace") + \
               (se or b"").decode("utf-8", "replace")
        self.assertIn("基线 ['E1', 'E2', 'E4', 'E5', 'E11']", text)
        rep = os.path.join(out, "report_C008.md")
        with io.open(rep, encoding="utf-8") as f:
            report = f.read()
        self.assertIn("发现总数：9", report)
        self.assertIn("拦截项：4", report)


class _LLM(object):
    def __init__(self):
        self.calls = []

    def enhance(self, code, prompt, data, body, ctx):
        self.calls.append((code, prompt, data))
        return []


if __name__ == "__main__":
    unittest.main()
