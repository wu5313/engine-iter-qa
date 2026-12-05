# -*- coding: utf-8 -*-
"""D52：C050 五项授权改动的回归锁定。

1. E11 场景/地图专家：规则层 + transition 复用 + 不进基线；
2. transition 接入 run_pipeline：--scenes 显式执行，未给时不静默；
3. G1—G4 采样型生成专家：示例池/策略/候选评分/采样记录；
4. P25/CV/IQR 发布门禁：项目画像来源、fail-closed、不回退硬编码；
5. 文档/配置一致性：原 MoE 方案 A/2.0 对齐、config 无死参数。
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
_ENGINE = os.environ.get("QA_ENGINE") or os.path.join(_ROOT, "engine")
for _p in (_ENGINE, _QA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import config_check  # noqa: E402
import experts  # noqa: E402
import generation  # noqa: E402
import gate as gate_mod  # noqa: E402
import release_gate  # noqa: E402


def _cfg():
    with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
        return json.load(f)


class _Ledger(object):
    base = ""

    def __init__(self, rows=None):
        self.rows = rows or []

    def load(self, table):
        return self.rows if table == "naming" else []


class _LLM(object):
    def __init__(self):
        self.calls = []

    def enhance(self, code, prompt, data, body, ctx):
        self.calls.append((code, prompt, data))
        return []


class T52C050(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_d52_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = _cfg()

    # ---------- E11 ----------
    def test_01_e11_registered_and_baseline(self):
        # C051 原断言为「E11 不进基线」；C059 按 C050 条件②（每章可证伪
        # 失败面，C058 V2/V3 已证明）升基线，此处随配置语义更新。
        self.assertIn("E11", self.cfg["experts"])
        self.assertIn("E11", self.cfg["baseline_experts"])
        self.assertIn("E11", experts.EXPERT_CLASSES)

    def test_02_e11_route_hit(self):
        g = gate_mod.Gate(os.path.join(_ENGINE, "config.json"))
        base, routed, gen, log, hit_base = g.route("初到秘境，环顾四周", "")
        # 进基线后命中记录从 routed 移到 hit_baseline（gate.route 既有语义），
        # 不是「路由失效」：E11 仍每章参与，只是位置变了。
        self.assertIn("E11", base)
        self.assertIn("E11", hit_base)
        self.assertNotIn("E11", routed)

    def test_03_e11_transition_reuse(self):
        e = experts.E11SceneMap(self.cfg, _Ledger(), _LLM())
        doc = {"chapter": 1, "scenes": [{
            "scene_id": "S1", "orientation": "action",
            "preconditions": [], "postconditions": ["获得线索L"],
            "forbidden_states": ["获得线索L"], "info_gain": "读者得知线索存在"}]}
        fs = e.run({"body": "他在山门前站定。", "chapter_no": 1, "scenes_doc": doc})
        sev = [x.severity for x in fs]
        titles = " ".join(x.title for x in fs)
        self.assertIn("critical", sev)
        self.assertIn("禁止状态", titles)

    def test_04_e11_no_duplicate_when_main_reports(self):
        e = experts.E11SceneMap(self.cfg, _Ledger(), _LLM())
        fs = e.run({"body": "他在山门前站定。", "chapter_no": 1,
                    "transition_findings": [{"severity": "critical",
                                             "title": "TR 命中禁止状态",
                                             "detail": "", "evidence": "S1"}],
                    "transition_findings_in_report": True})
        self.assertFalse(any("TR 命中禁止状态" in x.title for x in fs))
        self.assertFalse(any("未提供场景序列" in x.title for x in fs))

    # ---------- generation sampling ----------
    def test_05_generation_sampling_candidates(self):
        cands = generation.sample_candidates("G1", None, {}, self.tmp,
                                             chapter_no=1, cfg=self.cfg)
        self.assertEqual(len(cands), int(self.cfg["generation_sampling"]["sample_count"]))
        self.assertEqual(len(set(c["strategy"] for c in cands)), len(cands))
        self.assertTrue(all(c["score"]["total"] > 0 for c in cands))

    def test_06_generation_writes_guide_and_samples(self):
        fp = generation.build_guide("G2", None, {"outline": "本章目标：翻案",
                                                  "body": "雨落在窗上。"},
                                    self.tmp, 2, cfg=self.cfg)
        self.assertTrue(os.path.isfile(fp))
        self.assertTrue(os.path.isfile(fp[:-3] + ".samples.json"))
        with io.open(fp, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("采样记录", text)
        self.assertIn("不调用外部模型", text)
        self.assertIn("本章章纲", text)

    def test_07_generation_unknown_fail_closed(self):
        self.assertEqual(generation.build_guide("G9", None, {}, self.tmp), "")

    # ---------- rhythm release gate ----------
    def _write_profile(self, ledger, with_cv=True):
        os.makedirs(ledger, exist_ok=True)
        data = {"sentence_chars": {"p50": 26},
                "paragraph_chars": {"p50": 42}, "source": "qa"}
        if with_cv:
            data["sentence_cv"] = {
                "p05": 0.55, "p25": 0.61, "p50": 0.66, "p75": 0.70, "p95": 0.78,
                "_note": "QA 项目画像"}
        with io.open(os.path.join(ledger, "style_profile.json"), "w",
                     encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

    def test_08_rhythm_p25_gate(self):
        ledger = os.path.join(self.tmp, "ledger_p25")
        self._write_profile(ledger)
        cfg = json.loads(json.dumps(self.cfg))
        rg = cfg["quality_rules"]["release_gate"]
        rg["rhythm_gate"]["require_profile"] = True
        rg["rhythm_gate"]["iqr_max"] = 0
        # 30 段，每段两句 5 字：P25 必低于 12。
        body = "\n\n".join(["雨很大。风很冷。" for _ in range(30)])
        fs = release_gate.check(body, "", 1, cfg, ledger)
        rules = [f["title"].split("]")[0].strip("[") for f in fs]
        self.assertIn("R14", rules)

    def test_09_rhythm_iqr_gate(self):
        ledger = os.path.join(self.tmp, "ledger_iqr")
        self._write_profile(ledger)
        cfg = json.loads(json.dumps(self.cfg))
        rg = cfg["quality_rules"]["release_gate"]
        rg["rhythm_gate"]["require_profile"] = True
        rg["rhythm_gate"]["p25_band"] = [1, 999]
        rg["rhythm_gate"]["cv_check"] = "safe"
        rg["rhythm_gate"]["iqr_max"] = 1
        body = "\n\n".join(["短。这是一句明显更长的句子，带着逗号和更多细节。"
                            for _ in range(30)])
        fs = release_gate.check(body, "", 1, cfg, ledger)
        rules = [f["title"].split("]")[0].strip("[") for f in fs]
        self.assertIn("R15", rules)

    def test_10_rhythm_missing_profile_fail_closed(self):
        ledger = os.path.join(self.tmp, "ledger_missing")
        os.makedirs(ledger, exist_ok=True)
        cfg = json.loads(json.dumps(self.cfg))
        cfg["quality_rules"]["release_gate"]["rhythm_gate"]["require_profile"] = True
        fs = release_gate.check("这是一段普通的正文，用来触发门禁加载。", "", 1,
                                cfg, ledger)
        self.assertTrue(any(f["title"].startswith("[R13] 检测不完整") for f in fs))

    # ---------- main-chain transition ----------
    def test_11_run_pipeline_scenes_argument(self):
        scenes = os.path.join(self.tmp, "scenes.json")
        with io.open(scenes, "w", encoding="utf-8") as f:
            json.dump({"chapter": 8, "scenes": [{
                "scene_id": "S1", "orientation": "default",
                "preconditions": [], "postconditions": [],
                "forbidden_states": [], "info_gain": "交代信息"}]}, f,
                ensure_ascii=False)
        out = os.path.join(self.tmp, "out")
        cmd = [sys.executable, os.path.join(_ENGINE, "run_pipeline.py"),
               "--chapter", os.path.join(_ENGINE, "demo", "chapter.md"),
               "--outline", os.path.join(_ENGINE, "demo", "outline.md"),
               "--chapter-no", "8",
               "--ledger-dir", os.path.join(_ENGINE, "demo", "ledger"),
               "--out", out, "--scenes", scenes]
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             cwd=_ENGINE, env=env)
        so, se = p.communicate()
        text = (so or b"").decode("utf-8", "replace") + \
               (se or b"").decode("utf-8", "replace")
        self.assertIn("[场景约束] 已执行", text)
        rep = os.path.join(out, "report_C008.md")
        self.assertTrue(os.path.isfile(rep))

    # ---------- docs/config ----------
    def test_12_doc_aligned_and_config_no_dead_keys(self):
        with io.open(os.path.join(_ROOT, "方法论", "02_专家混合架构MoE工程方案.md"),
                     encoding="utf-8") as f:
            doc = f.read()
        self.assertIn("A/2.0", doc)
        self.assertIn("E11", doc)
        self.assertIn("采样型", doc)
        dead = [r for r in config_check.audit(_ENGINE) if not r["used"]]
        self.assertEqual(dead, [])


if __name__ == "__main__":
    unittest.main()
