# -*- coding: utf-8 -*-
"""C088-ITER 专项回归：双玄幻语料重算，保持 C087 宽度判据不变。"""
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
import c088_xuanhuan_dual_corpus as c088
import init_data
import token_length_guide as tlg

CRITERIA = c088.load_criteria()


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


def _chapter(no, term, n=60, book="测试"):
    return {"no": no, "book": book, "title": "第%03d章 测试" % no,
            "body": "".join(term + "。" for _ in range(n))}


class C088Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c088_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_criteria_locked_and_width_unchanged(self):
        old = c087.load_criteria()
        self.assertEqual(CRITERIA["change_id"], "C088-ITER")
        self.assertEqual(CRITERIA["criteria_hash"],
                         tlg.compute_criteria_hash(CRITERIA))
        self.assertEqual(CRITERIA["sampling"]["width_factor"],
                         old["sampling"]["width_factor"])
        self.assertEqual(CRITERIA["statistics"], old["statistics"])
        self.assertEqual(CRITERIA["imports"]["rules_hash"],
                         init_data.rules_hash(c088.CORPUS_ITEM))
        self.assertEqual(len(CRITERIA["sources"]), 2)

    def test_02_criteria_guard_fail_closed(self):
        bad = json.loads(json.dumps(CRITERIA))
        bad["scope"]["width_rule_unchanged_from_c087"] = False
        fp = os.path.join(self.tmp, "tampered.json")
        _write_json(fp, bad)
        with self.assertRaises(Exception) as e:
            c088.load_criteria(fp)
        self.assertIn("判据哈希不匹配", str(e.exception))

        fp2, _ = _copy_criteria(
            self.tmp, "width_changed.json",
            lambda d: d["sampling"].update({"width_factor": 1.0}))
        with self.assertRaises(c088.C088Error) as e:
            c088.load_criteria(fp2)
        self.assertIn("宽度/样本/统计口径", str(e.exception))

    def test_03_source_hash_fail_closed(self):
        tiny = os.path.join(self.tmp, "tiny.txt")
        with io.open(tiny, "w", encoding="utf-8") as f:
            f.write("第001章 测试\n甲。\n")
        _, crit = _copy_criteria(
            self.tmp, "source.json",
            lambda d: d["sources"][0].update(
                {"path": tiny, "size_bytes": os.path.getsize(tiny),
                 "sha256": "0" * 64}))
        with self.assertRaises(c088.C088Error) as e:
            c088.verify_sources(crit)
        self.assertIn("SHA256", str(e.exception))

    def test_04_markdown_chapter_split(self):
        src = dict(CRITERIA["sources"][1])
        src["chapter_count_expected"] = 2
        text = ('# 绝世武神\n> 作者：净无痕\n## 内容简介\n简介\n'
                '## 第1章 开始\n甲推开石门。（全书完）\n'
                '## 第2章 继续\n乙抬头望月。\n')
        chapters = c088.clean_and_split_source(CRITERIA, src, text)
        self.assertEqual([c["no"] for c in chapters], [1, 2])
        self.assertIn("甲推开石门。", chapters[0]["body"])
        self.assertNotIn("全书完", chapters[0]["body"])
        self.assertEqual(chapters[0]["book"], "绝世武神")

    def test_05_dual_classification(self):
        _, crit = _copy_criteria(
            self.tmp, "classify.json",
            lambda d: d["sampling"].update({"min_chapters_per_tier": 1}))
        chapters = []
        for i in range(1, 5):
            chapters.append(_chapter(i, "杀", book="遮天"))
            chapters.append(_chapter(i + 100, "夜月风", book="绝世武神"))
            chapters.append(_chapter(i + 200, "他走", book="遮天"))
        out, meta = c087.classify(chapters, crit)
        self.assertEqual(sorted(out), ["atmosphere", "normal", "tension"])
        self.assertTrue(all(len(rows) >= 1 for rows in out.values()))
        self.assertEqual(meta["label_source"], "keyword_density_v1_dual")

    def test_06_update_project_uses_temp_path(self):
        proj = os.path.join(self.tmp, "xuanhuan")
        _, crit = _copy_criteria(
            self.tmp, "project.json",
            lambda d: d["scope"].update({"target_project": proj}))
        got, led = c088.update_project(crit)
        self.assertEqual(got, proj)
        with io.open(os.path.join(led, "project.json"), encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["name"], "玄幻双样本基线")
        self.assertEqual(data["genre"], "东方玄幻")
        iso = init_data.isolation(proj)
        self.assertTrue(iso["isolated"])
        self.assertEqual(iso["overlap"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
