# -*- coding: utf-8 -*-
"""初始化闭环专项回归（C068-ITER，零依赖 unittest）

运行：python qa_init_closure.py
证明两件事：
1. 初始化骨架只放 04_台账/_init/，默认隔离——加载器读不到，demo 主链结论不变；
2. 导入按运行前锁定判据执行，未达标 fail-closed，达标才写正式路径并留痕。
"""
from __future__ import unicode_literals

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import cv_criteria
import init_data
import platform_profile
import quality_profile
import release_gate
import slop_profile
import style_guard
import temporal_kg
import webnovel_panel

PY = sys.executable
RUN = os.path.join(HERE, "run_pipeline.py")


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def _make_project(root):
    led = os.path.join(root, "04_台账")
    os.makedirs(led, exist_ok=True)
    src = os.path.join(HERE, "demo", "ledger")
    for fn in os.listdir(src):
        if fn.endswith(".csv") or fn == "project.json":
            shutil.copy(os.path.join(src, fn), os.path.join(led, fn))
    return root


class InitClosureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_init_closure_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------- 初始化与隔离 ----------
    def test_01_bootstrap_creates_only_init_skeletons(self):
        proj = _make_project(os.path.join(self.tmp, "p1"))
        written = init_data.bootstrap(proj)
        self.assertEqual(len(written), len(init_data.RULES))
        for fp in written:
            self.assertIn(os.path.join("04_台账", "_init"), fp)
            self.assertTrue(fp.endswith(".init"))
        for name, rule in init_data.RULES.items():
            self.assertFalse(os.path.exists(init_data._formal_path(proj, name)), name)
        rows = {r["item"]: r for r in init_data.status(proj)}
        self.assertTrue(all(r["status"] == "not_enabled" and
                            r["formal"] == "absent" and r["imports"] == 0
                            for r in rows.values()))
        iso = init_data.isolation(proj)
        self.assertTrue(iso["isolated"])
        self.assertEqual(iso["overlap"], [])

    def test_02_skeletons_inert_to_existing_loaders(self):
        proj = _make_project(os.path.join(self.tmp, "p2"))
        init_data.bootstrap(proj)
        led = init_data.ledger_dir(proj)
        # 各加载器缺文件返回 None 或 {} 属既有口径差异；统一断言「无数据」。
        self.assertFalse(slop_profile.load(led))
        self.assertFalse(style_guard.load_profile(led))
        self.assertFalse(release_gate.load_profile(led))
        self.assertFalse(platform_profile.load(led))
        self.assertIsNone(init_data.load_skeleton(proj, "slop_profile").get("_meta", {}).get("formal"))
        kg = os.path.join(led, "temporal_kg.json")
        self.assertFalse(os.path.exists(kg))
        # webnovel_reference 骨架同样不得被质量画像读到
        qp = quality_profile.collect("他推开门。她没有回头。", "", 8, led, self.tmp)
        self.assertEqual(qp["bench_percentile"]["status"], "not_measured")
        # cv_criteria 缺画像时显式失败/降级，不得因骨架存在而读到内容
        try:
            res = cv_criteria.load(led)
        except (ValueError, OSError, cv_criteria.CriteriaError):
            res = None
        self.assertFalse(bool(res) and "target" in res)

    def test_03_pipeline_result_unchanged_by_skeletons(self):
        def run(tag, bootstrap):
            proj = _make_project(os.path.join(self.tmp, tag))
            if bootstrap:
                init_data.bootstrap(proj)
            out = os.path.join(self.tmp, tag + "_out")
            cmd = [PY, RUN, "--chapter", os.path.join(HERE, "demo", "chapter.md"),
                   "--outline", os.path.join(HERE, "demo", "outline.md"),
                   "--chapter-no", "8", "--ledger-dir", os.path.join(proj, "04_台账"),
                   "--out", out, "--pack-out"]
            p = subprocess.run(cmd, cwd=HERE, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, universal_newlines=True)
            with io.open(os.path.join(out, "report_C008.md"), encoding="utf-8") as f:
                text = f.read().replace(out, "<OUT>")
            return p.returncode, text
        rc0, base = run("plain", False)
        rc1, with_init = run("boot", True)
        self.assertEqual(rc0, 2)
        self.assertEqual(rc1, rc0)
        self.assertEqual(with_init, base)

    # ---------- 导入闭环 ----------
    @staticmethod
    def _slop_source(ai_chapters, precheck=True):
        return {"phrases": [{"text": "然而", "ratio": 3}], "openers": [],
                "closers": [], "metrics": {"human_sentence_cv": 0.66},
                "_verification": {"ai_chapter_count": ai_chapters,
                                  "precheck_pass": precheck}}

    def test_04_import_rejects_unmet_locked_rules(self):
        proj = _make_project(os.path.join(self.tmp, "p4"))
        init_data.bootstrap(proj, "slop_profile")
        src = os.path.join(self.tmp, "slop_23.json")
        _write_json(src, self._slop_source(23, True))
        with self.assertRaises(ValueError) as e:
            init_data.import_item(proj, "slop_profile", src, confirm=True)
        self.assertIn("低于锁定门槛 30", str(e.exception))
        self.assertFalse(os.path.exists(
            init_data._formal_path(proj, "slop_profile")))
        src2 = os.path.join(self.tmp, "slop_30_noprecheck.json")
        _write_json(src2, self._slop_source(30, False))
        with self.assertRaises(ValueError):
            init_data.import_item(proj, "slop_profile", src2, confirm=True)
        with self.assertRaises(ValueError):
            init_data.import_item(proj, "slop_profile", src, confirm=False)

    def test_05_import_writes_formal_and_logs_only_when_qualified(self):
        proj = _make_project(os.path.join(self.tmp, "p5"))
        init_data.bootstrap(proj, "slop_profile")
        src = os.path.join(self.tmp, "slop_ok.json")
        _write_json(src, self._slop_source(30, True))
        res = init_data.import_item(proj, "slop_profile", src, confirm=True,
                                    note="用户补足 30 章后导入")
        self.assertEqual(res["status"], "imported")
        self.assertTrue(os.path.exists(res["formal"]))
        self.assertIsNotNone(slop_profile.load(init_data.ledger_dir(proj)))
        logs = init_data.import_log(proj)
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["note"], "用户补足 30 章后导入")
        row = [r for r in init_data.status(proj)
               if r["item"] == "slop_profile"][0]
        self.assertTrue(row["enabled_by_import"])
        again = init_data.import_item(proj, "slop_profile", src, confirm=True)
        self.assertEqual(again["status"], "unchanged")

    def test_06_rules_tampering_blocks_import(self):
        proj = _make_project(os.path.join(self.tmp, "p6"))
        init_data.bootstrap(proj, "arc")
        sk_fp = init_data._skeleton_path(proj, "arc")
        with io.open(sk_fp, encoding="utf-8") as f:
            sk = json.load(f)
        sk["_meta"]["rules_hash"] = "tampered"
        _write_json(sk_fp, sk)
        src = os.path.join(self.tmp, "arc.json")
        _write_json(src, {"rows": [{"角色": "甲", "阶段": "1", "价值观": "v",
                                    "动机": "m", "关系状态": "r"}]})
        with self.assertRaises(ValueError) as e:
            init_data.import_item(proj, "arc", src, confirm=True)
        self.assertIn("rules_hash", str(e.exception))

    def test_07_jsonl_import_validates_each_row(self):
        proj = _make_project(os.path.join(self.tmp, "p7"))
        init_data.bootstrap(proj, "economic_feedback")
        src = os.path.join(self.tmp, "feedback.json")
        _write_json(src, {"rows": [{"chapter": 1, "platform_status": "过审",
                                    "retention": 0.4},
                                   {"chapter": 2, "platform_status": "过审"}]})
        with self.assertRaises(ValueError) as e:
            init_data.import_item(proj, "economic_feedback", src, confirm=True)
        self.assertIn("缺字段 retention", str(e.exception))
        src2 = os.path.join(self.tmp, "feedback_ok.json")
        _write_json(src2, {"rows": [{"chapter": 1, "platform_status": "过审",
                                     "retention": 0.4}]})
        res = init_data.import_item(proj, "economic_feedback", src2, confirm=True)
        self.assertTrue(os.path.exists(res["formal"]))
        with io.open(res["formal"], encoding="utf-8") as f:
            self.assertEqual(json.loads(f.readline())["chapter"], 1)

    # ---------- C069：webnovel_reference ----------
    @staticmethod
    def _webnovel_source(tmp, chapters, human=True):
        corpus = os.path.join(tmp, "human_corpus_%d_%s" % (chapters, human))
        os.makedirs(corpus, exist_ok=True)
        for i in range(1, chapters + 1):
            with io.open(os.path.join(corpus, "第%04d章.md" % i), "w",
                         encoding="utf-8") as f:
                f.write("第%d章。他推开那扇门，雨声忽然停了。街灯照着空无一人的长街，"
                        "他知道自己不能再回头。" % i)
        src = os.path.join(tmp, "webnovel_reference_%d_%s.json" % (chapters, human))
        webnovel_panel.build_reference(corpus, src, "都市")
        with io.open(src, encoding="utf-8") as f:
            data = json.load(f)
        data["_verification"] = {
            "corpus_chapters": chapters,
            "precheck_pass": True,
            "human_authored": human,
            "source_type": "human_completed",
            "chapter_files_verified": True,
            "ai_generated_ratio": 0,
            "no_self_reference": True,
        }
        _write_json(src, data)
        return src

    def test_08_webnovel_reference_locked_human_corpus(self):
        proj = _make_project(os.path.join(self.tmp, "p8"))
        init_data.bootstrap(proj, "webnovel_reference")
        led = init_data.ledger_dir(proj)
        self.assertFalse(os.path.exists(
            init_data._formal_path(proj, "webnovel_reference")))
        qp = quality_profile.collect("他推开门。她没有回头。", "", 8, led, self.tmp)
        self.assertEqual(qp["bench_percentile"]["status"], "not_measured")

        ai_src = self._webnovel_source(self.tmp, 30, human=False)
        with self.assertRaises(ValueError) as e:
            init_data.import_item(proj, "webnovel_reference", ai_src, confirm=True)
        self.assertIn("human_authored", str(e.exception))

        short_src = self._webnovel_source(self.tmp, 23, human=True)
        with self.assertRaises(ValueError) as e:
            init_data.import_item(proj, "webnovel_reference", short_src, confirm=True)
        self.assertIn("语料章数=23", str(e.exception))

        ok_src = self._webnovel_source(self.tmp, 30, human=True)
        res = init_data.import_item(proj, "webnovel_reference", ok_src, confirm=True)
        self.assertEqual(res["status"], "imported")
        qp = quality_profile.collect("他推开门。她没有回头。", "", 8, led, self.tmp)
        self.assertEqual(qp["bench_percentile"]["status"], "proxy")
        logs = [r for r in init_data.import_log(proj)
                if r.get("item") == "webnovel_reference"]
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["rules_hash"],
                         init_data.rules_hash("webnovel_reference"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
