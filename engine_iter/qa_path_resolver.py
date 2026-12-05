# -*- coding: utf-8 -*-
"""C103-ITER 路径解析器回归（P1-7）：占位符 / 相对路径 / fail-closed。

运行：python -m pytest qa_path_resolver.py -q。零第三方依赖、全离线。
"""
from __future__ import unicode_literals

import io
import json
import os
import sys
import tempfile
import shutil
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import path_resolver as pr


class PathResolverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_path_resolver_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_engine_root_placeholder(self):
        got = pr.resolve_path("${ENGINE_ROOT}/qa_path_resolver.py",
                              engine_root=HERE)
        self.assertEqual(got, os.path.join(HERE, "qa_path_resolver.py"))
        self.assertTrue(os.path.isfile(got))

    def test_02_user_home_placeholder(self):
        fake_home = os.path.join(self.tmp, "home")
        got = pr.resolve_path("${USER_HOME}/docs/novel.txt",
                              user_home=fake_home)
        self.assertEqual(got, os.path.normpath(
            os.path.join(fake_home, "docs", "novel.txt")))

    def test_03_relative_and_absolute_paths(self):
        base = os.path.join(self.tmp, "base")
        got = pr.resolve_path("corpus/novel.txt", base_dir=base)
        self.assertEqual(got, os.path.join(base, "corpus", "novel.txt"))
        abs_like = "%s:%s" % ("C", "/fake/path.txt")  # 不在源码里写死盘符
        if os.path.isabs(abs_like):
            self.assertEqual(pr.resolve_path(abs_like),
                             os.path.normpath(abs_like))
        self.assertTrue(pr.has_drive_letter(abs_like))

    def test_04_unknown_placeholder_and_must_exist_fail_closed(self):
        with self.assertRaises(pr.PathResolveError) as e:
            pr.resolve_path("${UNKNOWN}/x")
        self.assertIn("未知路径占位符", str(e.exception))
        with self.assertRaises(pr.PathResolveError):
            pr.resolve_path("${ENGINE_ROOT}/definitely_missing_file",
                            engine_root=self.tmp, must_exist=True)
        with io.open(os.path.join(self.tmp, "ok.txt"), "w", encoding="utf-8") as f:
            f.write("x")
        self.assertEqual(pr.resolve_path("${ENGINE_ROOT}/ok.txt",
                                         engine_root=self.tmp, must_exist=True),
                         os.path.join(self.tmp, "ok.txt"))
        self.assertTrue(os.path.isfile(pr.resolve_path(
            "${ENGINE_ROOT}/ok.txt", engine_root=self.tmp, must_exist=True)))

    def test_05_recursive_criteria_like_object(self):
        fixture = {"source": {"path": "${USER_HOME}/novels/a.txt",
                              "mirrors": ["${ENGINE_ROOT}/data/a.txt",
                                          "relative/b.txt"]},
                   "keep": 7}
        got = pr.resolve_in_obj(fixture, engine_root=HERE,
                                user_home=self.tmp)
        self.assertEqual(got["source"]["path"],
                         os.path.join(self.tmp, "novels", "a.txt"))
        self.assertEqual(got["source"]["mirrors"][0],
                         os.path.join(HERE, "data", "a.txt"))
        self.assertEqual(got["source"]["mirrors"][1],
                         os.path.join(HERE, "relative", "b.txt"))
        self.assertEqual(got["keep"], 7)


if __name__ == "__main__":
    unittest.main(verbosity=2)
