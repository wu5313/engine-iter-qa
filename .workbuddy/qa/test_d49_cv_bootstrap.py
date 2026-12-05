# -*- coding: utf-8 -*-
"""D49：cv_profile_bootstrap 画像自动构建（C045，零依赖）。"""
from __future__ import unicode_literals

import io
import json
import os
import shutil
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.join(_HERE, "..", "..")
sys.path.insert(0, os.path.join(_ROOT, "engine"))

import cv_criteria as cc  # noqa: E402
import cv_profile_bootstrap as bs  # noqa: E402

AUDIT = os.path.join(_ROOT, "正向基线", "Hy4flash_雨夜来信", "_data",
                     "compare", "c043_cv_crosswork.json")


class TestCvBootstrap(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.sources = bs.load_audit(AUDIT)

    def test_01_xuanhuan_values(self):
        """玄幻画像分位来自已审计 JSON，不重算。"""
        profile, meta = bs.build(self.sources, label="绝世武神")
        sc = profile["sentence_cv"]
        self.assertEqual(sc["p50"], 0.77)
        self.assertEqual(sc["p05"], 0.61)
        self.assertEqual(sc["p95"], 0.93)
        self.assertEqual(meta["chapters"], 2500)
        self.assertEqual(meta["genre"], "玄幻")

    def test_02_romance_values_unchanged(self):
        """言情画像从同一审计源生成，与现有画像一致。"""
        profile, _ = bs.build(self.sources, label="豪门宠婚，爵少你别闹")
        self.assertEqual(profile["sentence_cv"]["p50"], 0.66)

    def test_03_single_work_warning(self):
        """产物必须自带单作品警告与样本量，防被当题材常量。"""
        profile, _ = bs.build(self.sources, label="绝世武神")
        note = profile["sentence_cv"]["_note"]
        self.assertIn("单部作品标定", note)
        self.assertIn("非题材通用画像", note)
        self.assertIn("2500", note)
        self.assertIn("绝世武神", note)

    def test_04_source_metadata(self):
        """来源元信息含作品/题材/章数/审计源。"""
        profile, _ = bs.build(self.sources, label="绝世武神")
        src = profile["sentence_cv"]["_source"]
        self.assertEqual(src["label"], "绝世武神")
        self.assertEqual(src["genre"], "玄幻")
        self.assertEqual(src["chapters_used"], 2500)
        self.assertTrue(src["audit_source"])

    def test_05_genre_pick(self):
        """按题材选择可工作；多题材时取该题材首部。"""
        profile, meta = bs.build(self.sources, genre="玄幻")
        self.assertEqual(meta["label"], "绝世武神")
        profile, meta = bs.build(self.sources, genre="都市言情")
        self.assertEqual(meta["genre"], "都市言情")

    def test_06_unknown_label_fail_closed(self):
        """未知作品名 fail-closed。"""
        with self.assertRaises(bs.BootstrapError):
            bs.build(self.sources, label="不存在的小说")

    def test_07_no_selector_fail_closed(self):
        """未给作品名或题材 fail-closed。"""
        with self.assertRaises(bs.BootstrapError):
            bs.build(self.sources)

    def test_08_refuse_overwrite(self):
        """目标已有 sentence_cv 时拒绝覆盖。"""
        tmp = tempfile.mkdtemp()
        try:
            fp = os.path.join(tmp, cc.PROFILE_NAME)
            profile, _ = bs.build(self.sources, label="绝世武神")
            bs.write(profile, fp)
            with self.assertRaises(bs.BootstrapError):
                bs.write(profile, fp)
        finally:
            shutil.rmtree(tmp)

    def test_09_force_overwrite(self):
        """显式 --force 才允许覆盖。"""
        tmp = tempfile.mkdtemp()
        try:
            fp = os.path.join(tmp, cc.PROFILE_NAME)
            profile, _ = bs.build(self.sources, label="绝世武神")
            bs.write(profile, fp)
            self.assertFalse(bs.write(profile, fp, force=True))
        finally:
            shutil.rmtree(tmp)

    def test_10_closed_loop_readable(self):
        """生成产物必须能被 cv_criteria.load 直接读取。"""
        tmp = tempfile.mkdtemp()
        try:
            fp = os.path.join(tmp, cc.PROFILE_NAME)
            profile, _ = bs.build(self.sources, label="绝世武神")
            bs.write(profile, fp)
            crit = bs.verify_closed_loop(profile, fp)
            self.assertEqual(crit["cv_target"], 0.77)
            self.assertEqual(crit["cv_safe"], [0.61, 0.93])
            self.assertTrue(cc.verify(cc.snapshot(crit), crit))
        finally:
            shutil.rmtree(tmp)

    def test_11_no_temp_residue(self):
        """闭环校验不得在输出目录留临时文件。"""
        tmp = tempfile.mkdtemp()
        try:
            fp = os.path.join(tmp, cc.PROFILE_NAME)
            profile, _ = bs.build(self.sources, label="绝世武神")
            bs.write(profile, fp)
            bs.verify_closed_loop(profile, fp)
            self.assertEqual(os.listdir(tmp), [cc.PROFILE_NAME])
        finally:
            shutil.rmtree(tmp)

    def test_12_missing_audit_fail_closed(self):
        """审计 JSON 缺失 fail-closed。"""
        with self.assertRaises(bs.BootstrapError):
            bs.load_audit(os.path.join(_HERE, "no_such_audit.json"))


if __name__ == "__main__":
    unittest.main()
