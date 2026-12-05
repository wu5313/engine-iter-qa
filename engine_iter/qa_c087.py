# -*- coding: utf-8 -*-
"""C087-ITER 专项回归：玄幻完本语料重算分档句长画像。"""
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

import c087_xuanhuan_corpus as c087
import init_data
import sentence_rhythm_profile as srp
import token_length_guide as tlg

CRITERIA = c087.load_criteria()
VALID_LENGTHS = [v for _ in range(10) for v in (8, 60, 13, 44, 20, 30)]


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def _copy_criteria(tmp, name, mutate):
    data = json.loads(json.dumps(CRITERIA))
    mutate(data)
    data["criteria_hash"] = tlg.compute_criteria_hash(data)
    fp = os.path.join(tmp, name)
    _write_json(fp, data)
    return fp, data


def _chapter(no, term, n=60):
    return {"no": no, "title": "第%03d章 测试" % no,
            "body": "".join(term + "。" for _ in range(n))}


class C087Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c087_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_criteria_locked_and_rules_hash(self):
        self.assertEqual(CRITERIA["change_id"], "C087-ITER")
        self.assertEqual(CRITERIA["status"], "locked_before_running")
        self.assertEqual(CRITERIA["criteria_hash"],
                         tlg.compute_criteria_hash(CRITERIA))
        self.assertEqual(CRITERIA["imports"]["rules_hash"],
                         init_data.rules_hash(c087.CORPUS_ITEM))
        # C123-ITER：C119 已把绝对路径改为可移植相对路径（../正向基线/...），
        # 断言改为后缀匹配，兼容绝对与相对两种口径，不改变校验语义。
        self.assertTrue(
            CRITERIA["scope"]["no_touch_project"].replace("\\", "/").endswith(
                "正向基线/Hy4flash_雨夜来信"),
            CRITERIA["scope"]["no_touch_project"])

    def test_02_criteria_hash_and_project_guard_fail_closed(self):
        bad = json.loads(json.dumps(CRITERIA))
        bad["scope"]["no_model_call"] = False
        fp = os.path.join(self.tmp, "bad_hash.json")
        _write_json(fp, bad)
        with self.assertRaises(Exception) as e:
            c087.load_criteria(fp)
        self.assertIn("判据哈希不匹配", str(e.exception))

        fp2, _ = _copy_criteria(self.tmp, "same_project.json",
                               lambda d: d["scope"].update(
                                   {"target_project":
                                    d["scope"]["no_touch_project"]}))
        with self.assertRaises(c087.C087Error) as e:
            c087.load_criteria(fp2)
        self.assertIn("禁触项目", str(e.exception))

    def test_03_clean_and_split_drops_html_and_tail(self):
        _, crit = _copy_criteria(
            self.tmp, "clean.json",
            lambda d: d["source"].update({"chapter_count_expected": 2}))
        text = ('<img src="x.jpg"> <BR>内容简介：<br>测试\n正文\n'
                '第001章 开始\n甲推开石门。\n'
                '第002章 继续\n乙抬头望月。\n（未完待续）\n')
        chapters = c087.clean_and_split(crit, text)
        self.assertEqual([c["no"] for c in chapters], [1, 2])
        self.assertIn("甲推开石门。", chapters[0]["body"])
        self.assertNotIn("未完待续", chapters[1]["body"])
        self.assertNotIn("内容简介", chapters[0]["body"])

    def test_04_source_hash_fail_closed(self):
        tiny = os.path.join(self.tmp, "tiny.txt")
        with io.open(tiny, "w", encoding="utf-8") as f:
            f.write("第001章 测试\n甲。\n")
        _, crit = _copy_criteria(
            self.tmp, "source.json",
            lambda d: d["source"].update(
                {"path": tiny, "size_bytes": os.path.getsize(tiny),
                 "sha256": "0" * 64}))
        with self.assertRaises(c087.C087Error) as e:
            c087.verify_source(crit)
        self.assertIn("SHA256", str(e.exception))

    def test_05_classify_uses_keyword_density(self):
        _, crit = _copy_criteria(
            self.tmp, "classify.json",
            lambda d: d["sampling"].update({"min_chapters_per_tier": 1}))
        chapters = []
        for i in range(1, 5):
            chapters.append(_chapter(i, "杀"))
            chapters.append(_chapter(i + 100, "夜月风"))
            chapters.append(_chapter(i + 200, "他走"))
        out, meta = c087.classify(chapters, crit)
        self.assertEqual(sorted(out), ["atmosphere", "normal", "tension"])
        self.assertTrue(all(len(rows) >= 1 for rows in out.values()))
        self.assertFalse(meta["human_confirmed"])
        self.assertEqual(meta["label_source"], "keyword_density_v1")
        self.assertGreater(meta["action_cut"], 0)

    def test_06_tier_stats_and_width_fail_closed(self):
        rows = [{"lengths": VALID_LENGTHS, "n_sent": len(VALID_LENGTHS)}]
        stats = c087.tier_stats(rows, CRITERIA)
        self.assertEqual((stats["p25"], stats["p50"], stats["p75"]),
                         (13, 25, 44))
        self.assertLessEqual(stats["cv_hard_below"], stats["cv_warn_below"])
        self.assertLessEqual(stats["cv_warn_below"], stats["cv_target"][0])
        bad = [{"lengths": [13] * 60, "n_sent": 60}]
        with self.assertRaises(c087.C087Error) as e:
            c087.tier_stats(bad, CRITERIA)
        self.assertIn("宽度不足", str(e.exception))

    def test_07_corpus_item_import_and_loader_isolation(self):
        proj = os.path.join(self.tmp, "project")
        led = init_data.ledger_dir(proj)
        os.makedirs(led)
        init_data.bootstrap(proj, c087.CORPUS_ITEM)
        self.assertIsNone(srp.load_corpus(led))

        spec = c087.tier_stats(
            [{"lengths": VALID_LENGTHS, "n_sent": len(VALID_LENGTHS)}],
            CRITERIA)
        spec["label"] = "测试"
        spec["sample_chapters"] = 30
        spec["sample_sentences"] = 30 * len(VALID_LENGTHS)
        data = {
            "version": "1.0",
            "source": "qa fixture",
            "tiers": {t: dict(spec) for t in ("tension", "normal", "atmosphere")},
            "_verification": CRITERIA["imports"][c087.CORPUS_ITEM]["verification"],
        }
        src = os.path.join(self.tmp, "rhythm.json")
        _write_json(src, data)
        with self.assertRaises(ValueError) as e:
            init_data.import_item(proj, c087.CORPUS_ITEM, src, confirm=False)
        self.assertIn("显式 --confirm", str(e.exception))

        res = init_data.import_item(proj, c087.CORPUS_ITEM, src, confirm=True,
                                    note="C087 qa import")
        self.assertEqual(res["status"], "imported")
        loaded = srp.load_corpus(led)
        self.assertEqual(loaded["source"], "qa fixture")
        self.assertIsNone(srp.load(led))
        row = [r for r in init_data.status(proj)
               if r["item"] == c087.CORPUS_ITEM][0]
        self.assertEqual(row["formal"], "present")
        self.assertEqual(row["imports"], 1)
        iso = init_data.isolation(proj)
        self.assertEqual(iso["overlap"], [])
        self.assertTrue(iso["isolated"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
