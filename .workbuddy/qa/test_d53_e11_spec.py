# -*- coding: utf-8 -*-
"""D53：E11 实现规格（C052）的可证伪回归。

锁定契约：结构非法 fail-closed；未提供场景序列不假通过；
环境锚点阈值；地点登记豁免；主链去重；规格文档关键条款。
"""
import contextlib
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

import experts  # noqa: E402
import transition  # noqa: E402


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
    def enhance(self, code, prompt, data, body, ctx):
        return []


def _valid_doc(chapter=1):
    return {"chapter": chapter, "scenes": [{
        "scene_id": "S1", "orientation": "default",
        "preconditions": [], "postconditions": [],
        "forbidden_states": [], "info_gain": "交代信息"}]}


class T53E11Spec(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_d53_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = _cfg()

    def _expert(self, rows=None):
        return experts.E11SceneMap(self.cfg, _Ledger(rows or []), _LLM())

    # ---------- 结构契约 ----------
    def test_01_invalid_top_level_fail_closed(self):
        fs = transition.check([], block_on_forbidden=True)
        self.assertTrue(any(x["severity"] == "critical" and
                            "结构非法" in x["title"] for x in fs))

    def test_02_invalid_scene_fields_fail_closed(self):
        docs = [
            {"scenes": [1]},
            {"scenes": [{"scene_id": 1}]},
            {"scenes": [{"preconditions": "获得线索"}]},
            {"scenes": [{"postconditions": [7]}]},
            {"scenes": [{"info_gain": 5}]},
            {"scenes": [{"forbidden_states": None, "orientation": 3}]},
        ]
        for doc in docs:
            fs = transition.check(doc, block_on_forbidden=True)
            self.assertTrue(any(x["severity"] == "critical" and
                                "结构非法" in x["title"] for x in fs), doc)

    def test_03_empty_scenes_is_warning_not_pass(self):
        fs = transition.check({"scenes": []}, block_on_forbidden=True)
        self.assertTrue(any(x["severity"] == "warning" and
                            "场景序列为空" in x["title"] for x in fs))
        self.assertFalse(any(x.get("severity") == "critical" for x in fs))

    def test_04_valid_doc_has_no_structure_finding(self):
        fs = transition.check(_valid_doc(), block_on_forbidden=True)
        self.assertFalse(any("结构非法" in x["title"] or
                             "场景序列为空" in x["title"] for x in fs))

    def test_05_e11_self_call_invalid_doc(self):
        e = self._expert()
        fs = e.run({"body": "他在山门前站定。", "chapter_no": 1, "scenes_doc": []})
        self.assertTrue(any(x.severity == "critical" and
                            "结构非法" in x.title for x in fs))

    # ---------- 不假通过 ----------
    def test_06_missing_scenes_no_fake_finding(self):
        e = self._expert()
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            fs = e.run({"body": "他在山门前站定。", "chapter_no": 1})
        self.assertEqual(fs, [])
        self.assertIn("未执行（不是检查通过）", err.getvalue())
        self.assertFalse(any("未提供场景序列" in x.title for x in fs))

    # ---------- 规则层阈值 ----------
    def test_07_environment_anchor_threshold(self):
        e = self._expert()
        body = "他离开山门，穿过长街，来到河边。"
        fs = e.run({"body": body, "chapter_no": 1, "scenes_doc": _valid_doc()})
        self.assertTrue(any("多场景切换但全章无环境锚点" in x.title for x in fs))
        fs2 = e.run({"body": body + "他看见灯火。", "chapter_no": 1,
                     "scenes_doc": _valid_doc()})
        self.assertFalse(any("多场景切换但全章无环境锚点" in x.title for x in fs2))

    def test_08_registered_place_exempt(self):
        rows = [{"类别": "地点", "正名": "青石镇"}]
        e = self._expert(rows)
        fs = e.run({"body": "青石镇。落霞峰。", "chapter_no": 1,
                    "scenes_doc": _valid_doc()})
        cand = [x for x in fs if "地点候选未登记" in x.title]
        self.assertEqual(len(cand), 1)
        self.assertIn("落霞峰", cand[0].title)
        self.assertNotIn("青石镇", cand[0].title)

    def test_09_main_chain_dedup_keeps_other_rules(self):
        e = self._expert()
        fs = e.run({"body": "他离开山门，穿过长街，来到河边。", "chapter_no": 1,
                    "scenes_doc": _valid_doc(),
                    "transition_findings": [{"severity": "critical",
                                             "title": "TR 命中禁止状态",
                                             "detail": "", "evidence": "S1"}],
                    "transition_findings_in_report": True})
        self.assertFalse(any("TR 命中禁止状态" in x.title for x in fs))
        self.assertTrue(any("多场景切换但全章无环境锚点" in x.title for x in fs))

    # ---------- 主链与文档 ----------
    def test_10_run_pipeline_invalid_scenes_reported(self):
        scenes = os.path.join(self.tmp, "bad_scenes.json")
        with io.open(scenes, "w", encoding="utf-8") as f:
            f.write("[]")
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
        self.assertIn("[场景约束] 已执行：1 条发现", text)
        rep = os.path.join(out, "report_C008.md")
        self.assertTrue(os.path.isfile(rep))
        with io.open(rep, encoding="utf-8") as f:
            report = f.read()
        self.assertIn("结构非法", report)
        self.assertIn("| TR |", report)

    def test_11_spec_doc_clauses(self):
        fp = os.path.join(_ROOT, "方法论", "E11_场景地图专家实现规格.md")
        self.assertTrue(os.path.isfile(fp))
        with io.open(fp, encoding="utf-8") as f:
            doc = f.read()
        for clause in ("场景序列结构非法", "未执行（不是检查通过）",
                       "transition_findings_in_report", "不进基线",
                       "block_on_forbidden", "GENERATION_DROP", "多场景切换但全章无环境锚点"):
            self.assertIn(clause, doc)


if __name__ == "__main__":
    unittest.main()
