# -*- coding: utf-8 -*-
"""C103-ITER 新增模块命名与硬编码盘符回归（P1-7）。

运行：python -m pytest qa_naming_compat.py -q。零第三方依赖、全离线。
冻结判据中的历史盘符路径不改写；本用例只证明新增代码不引入盘符硬编码。
"""
from __future__ import unicode_literals

import io
import json
import os
import re
import sys
import tempfile
import shutil
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import path_resolver as pr
import token_length_guide as tlg

NEW_MODULES = ("safe_url.py", "path_resolver.py", "qa_security.py",
               "qa_path_resolver.py", "qa_naming_compat.py")
NAME_RE = re.compile(r"^[a-z][a-z0-9_]*\.py$")
FROZEN_CRITERIA = ("c087_xuanhuan_corpus_criteria.json",
                   "c088_xuanhuan_dual_corpus_criteria.json",
                   "c089_xuanhuan_rhythm_criteria.json",
                   "c090_xuanhuan_rhythm_criteria.json",
                   "c092_human_corpus_ab_criteria.json",
                   "c093_profile_schema_fix_criteria.json",
                   "c094_anchor_prompt_criteria.json")


def _iter_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for value in obj.values():
            for item in _iter_strings(value):
                yield item
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            for item in _iter_strings(value):
                yield item


class NamingCompatTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_naming_compat_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_new_modules_use_snake_case_and_import(self):
        for name in NEW_MODULES:
            self.assertRegex(name, NAME_RE)
            self.assertTrue(os.path.isfile(os.path.join(HERE, name)))
        import safe_url  # noqa: F401
        import qa_security  # noqa: F401
        import qa_path_resolver  # noqa: F401

    def test_02_no_hardcoded_drive_in_new_code(self):
        for name in NEW_MODULES:
            with io.open(os.path.join(HERE, name), encoding="utf-8") as f:
                source = f.read()
            self.assertFalse(pr.has_drive_letter(source), name)

    def test_03_frozen_criteria_untouched_and_portable_expression(self):
        for name in FROZEN_CRITERIA:
            with io.open(os.path.join(HERE, name), encoding="utf-8-sig") as f:
                data = json.load(f)
            self.assertEqual(data.get("criteria_hash"),
                             tlg.compute_criteria_hash(data), name)
            self.assertTrue(any(pr.has_drive_letter(s)
                                for s in _iter_strings(data)), name)
        portable = "${USER_HOME}/Desktop/novel.txt"
        got = pr.resolve_path(portable, user_home=self.tmp)
        self.assertEqual(got, os.path.join(self.tmp, "Desktop", "novel.txt"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
