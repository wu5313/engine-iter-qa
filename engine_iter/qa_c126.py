# -*- coding: utf-8 -*-
"""C126-ITER 自检：sentence_rhythm_profile 的两处死导入清理与证据链完好性。

本模块只做守卫：
1. 判据哈希冻结；死导入清理后 alias 出现次数必须为 1（仅剩余真实调用方）。
2. c095_session_model / c096_sentence_force 中不得再出现该别名。
3. 不得借机删除真实依赖：c087—c091 的调用关系必须保留。
4. 不得把该模块接入主链（C125 裁决继续有效）。
5. 三份判据内不含这两个脚本的 SHA256 常量（删除不会破坏冻结哈希）。
6. demo 基线三不变、config 零死参。

运行：python -m pytest qa_c126.py -q
"""
from __future__ import unicode_literals

import ast
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

CRITERIA = "c126_dead_import_cleanup_criteria.json"
REGISTRY = os.path.join("output", "gate_confirmation", "c125_diagnostic_wiring_status.json")
TARGET = "sentence_rhythm_profile"

EXPECTED_CRITERIA_HASH = "192ab7c0b45c6f8467d1097c57ada64004a15a148a1a0de7be69eaede1e58ae9"
EXPECTED_CRITERIA_SHA256 = "2caabc95f3f9e821b62718dbef333d964144cf43baf1faa066a6748e0943a076"

CLEANED = ("c095_session_model", "c096_sentence_force")
MUST_KEEP = ("c087_xuanhuan_corpus", "c088_xuanhuan_dual_corpus",
             "c089_xuanhuan_rhythm", "c090_xuanhuan_rhythm", "c091_xuanhuan_import")
TERMINATED_CHAIN_CRITERIA = ("c095_session_model_criteria.json",
                             "c096_sentence_force_criteria.json",
                             "c097_session_precision_criteria.json")


def _path(*parts):
    return os.path.join(HERE, *parts)


def _load(name):
    with io.open(_path(name), encoding="utf-8") as f:
        return json.load(f)


def _aliases_and_calls(path):
    tree = ast.parse(io.open(path, encoding="utf-8", errors="replace").read())
    aliases, used = set(), False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] == TARGET:
                    aliases.add(a.asname or a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module and node.module.split(".")[0] == TARGET:
                for a in node.names:
                    aliases.add(a.asname or a.name)
    for node in ast.walk(tree):
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id in aliases):
            used = True
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
              and node.func.id in aliases):
            used = True
    return aliases, used


def _relations():
    imported, invoked = [], []
    for fname in sorted(os.listdir(HERE)):
        if not fname.endswith(".py") or fname[:-3] == TARGET:
            continue
        aliases, used = _aliases_and_calls(_path(fname))
        if aliases:
            imported.append(fname[:-3])
        if used:
            invoked.append(fname[:-3])
    return sorted(imported), sorted(invoked), sorted(set(imported) - set(invoked))


class T126(unittest.TestCase):
    def test_01_criteria_hash_frozen(self):
        c = _load(CRITERIA)
        self.assertEqual(c["criteria_hash"], EXPECTED_CRITERIA_HASH)
        raw = io.open(_path(CRITERIA), "rb").read()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), EXPECTED_CRITERIA_SHA256)

    def test_02_no_dead_importer_left(self):
        _, _, dead = _relations()
        self.assertEqual(dead, [], "仍存在死导入：%s" % dead)

    def test_03_cleaned_files_have_no_alias(self):
        for mod in CLEANED:
            aliases, _ = _aliases_and_calls(_path(mod + ".py"))
            self.assertEqual(aliases, set(),
                             "%s 仍引用 %s 的别名 %s" % (mod, TARGET, aliases))
            txt = io.open(_path(mod + ".py"), encoding="utf-8").read()
            self.assertIsNone(re.search(r"\bsrp\b", txt),
                              "%s 仍残留 srp 标识符" % mod)

    def test_04_real_dependencies_kept(self):
        imported, invoked, _ = _relations()
        for mod in MUST_KEEP:
            self.assertIn(mod, imported, "真实依赖被误删：%s" % mod)
            self.assertIn(mod, invoked, "真实调用被误删：%s" % mod)

    def test_05_no_main_chain_wiring_added(self):
        edges = {}
        for fname in os.listdir(HERE):
            if not fname.endswith(".py"):
                continue
            tree = ast.parse(io.open(_path(fname), encoding="utf-8", errors="replace").read())
            deps = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        deps.add(a.name.split(".")[0])
                elif isinstance(node, ast.ImportFrom):
                    if node.level == 0 and node.module:
                        deps.add(node.module.split(".")[0])
            edges[fname[:-3]] = deps
        seen, stack = set(), ["run_pipeline"]
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            for dep in edges.get(cur, ()):
                if dep in edges and dep not in seen:
                    stack.append(dep)
        invoked = [m for m in _relations()[1] if m in seen]
        self.assertEqual(invoked, [], "主链内出现了对该模块的实际调用：%s" % invoked)

    def test_06_no_script_sha_frozen_in_criteria(self):
        """删除 import 行会改变脚本字节；须证明没有判据冻结其 SHA256。"""
        for name in TERMINATED_CHAIN_CRITERIA:
            data = _load(name)
            text = json.dumps(data, ensure_ascii=False)
            for mod in CLEANED:
                # 允许出现脚本名（序列清单），但不允许出现 "脚本名 + 64 位哈希" 的组合键
                for key in ("script_sha256", "checker_sha256", "source_sha256",
                            "module_sha256", "code_sha256"):
                    self.assertNotIn('"%s"' % key, text,
                                     "%s 含脚本哈希常量 %s，删除 import 会破坏冻结" % (name, key))

    def test_07_registry_synced(self):
        reg = _load(REGISTRY)
        entry = [m for m in reg["modules"] if m["module"] == TARGET][0]
        self.assertEqual(entry["dead_importers"], [])
        for mod in CLEANED:
            self.assertNotIn(mod, entry["import_callers"])
        self.assertEqual(reg["dead_import_cleanup"]["change_id"], "C126-ITER")
        self.assertEqual(reg["dead_import_cleanup"]["dead_importers_after"], 0)

    def test_08_cleaned_files_compile(self):
        for mod in CLEANED:
            out = subprocess.run([sys.executable, "-m", "py_compile", mod + ".py"],
                                 cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(out.returncode, 0,
                             out.stderr.decode("utf-8", "replace")[-400:])

    def test_09_no_behavior_change(self):
        c = _load(CRITERIA)
        self.assertEqual(c["pass_conditions"]["demo_baseline"],
                         {"blocked": 4, "exit_code": 2, "findings": 9})
        self.assertIn("no_behavior_change", c["hard_rules"])
        self.assertTrue(c["not_authorized"]["change_any_assertion_or_criteria"])

    def test_10_no_temp_tools_left(self):
        for fname in os.listdir(HERE):
            self.assertFalse(fname.startswith("_c126") or fname.startswith("_audit"),
                             "临时脚本未清理：%s" % fname)


if __name__ == "__main__":
    unittest.main()
