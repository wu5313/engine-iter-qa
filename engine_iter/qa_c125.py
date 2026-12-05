# -*- coding: utf-8 -*-
"""C125-ITER 自检：只读诊断库的「接线状态」与文档口径一致性守卫。

本模块只做守卫，不产出能力结论：
1. 判据与注册表哈希必须与冻结值一致（防止事后放宽口径）。
2. 注册表 `wired_to_main_chain` 必须与代码真实接线状态一致 —— 这是本轮把
   「模块/规则/文档是否经迭代同步」变成可执行不变量的那一条。
3. 生产侧不得出现对这 4 个模块的调用点（本变更授权范围仅口径修正）。
4. README 索引行必须显式写明「无生产调用点」与「软信号不产出」。
5. 本变更不得改行为：demo 基线 9 发现 / 4 拦截 / rc=2 必须不变。
6. 不得新增 config 键（否则立即制造死参）。

运行：python -m pytest qa_c125.py -q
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

CRITERIA = "c125_diagnostic_wiring_criteria.json"
REGISTRY = os.path.join("output", "gate_confirmation", "c125_diagnostic_wiring_status.json")

EXPECTED_CRITERIA_HASH = "535f06e960a31878438da6f840e0e9e5bfdeb587e37e72a01bbe0ccdea19ee63"
EXPECTED_CRITERIA_SHA256 = "1d3c6c187c6be3e6a2bf4b56531af5f8cb6b577bd037ff935eb6b7b06f46a442"

MODULES = ("arc_profile", "economic_feedback", "path_resolver", "sentence_rhythm_profile")
CONFIG_KEYS_EXPECTED = 160


def _path(*parts):
    return os.path.join(HERE, *parts)


def _load(name):
    with io.open(_path(name), encoding="utf-8") as f:
        return json.load(f)


def _imports_of(path):
    try:
        tree = ast.parse(io.open(path, encoding="utf-8", errors="replace").read())
    except SyntaxError:
        return set()
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                out.add(a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                out.add(node.module.split(".")[0])
    return out


def _is_production_module(fname):
    if not fname.endswith(".py"):
        return False
    stem = fname[:-3]
    if stem.startswith("qa_") or stem.startswith("_") or stem.startswith("conftest"):
        return False
    if re.match(r"^c\d{3}", stem) or re.match(r"^run_c\d{3}", stem):
        return False
    return True


def _production_callers(module):
    """返回生产侧直接 import 该模块的模块名列表（排除自身）。"""
    out = []
    for fname in sorted(os.listdir(HERE)):
        if not _is_production_module(fname):
            continue
        stem = fname[:-3]
        if stem == module:
            continue
        if module in _imports_of(_path(fname)):
            out.append(stem)
    return out


def _relations(module):
    """按「实际调用」口径复算某模块的导入与调用关系。

    导入（imported）：出现 `import X` / `import X as a` / `from X import f`。
    调用（used）：出现别名属性访问 `a.y`，或 from-import 具名调用 `f(...)`。
    死导入（dead）：导入但从未调用——这是「可导入到达」被误读为「已接入」的成因。
    """
    imported_by, invoked_by = [], []
    for fname in sorted(os.listdir(HERE)):
        if not fname.endswith(".py") or fname[:-3] == module:
            continue
        try:
            tree = ast.parse(io.open(_path(fname), encoding="utf-8", errors="replace").read())
        except SyntaxError:
            continue
        aliases, fromnames, imported = set(), set(), False
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name.split(".")[0] == module:
                        imported = True
                        aliases.add(a.asname or a.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module and node.module.split(".")[0] == module:
                    imported = True
                    for a in node.names:
                        fromnames.add(a.asname or a.name)
        used = False
        for node in ast.walk(tree):
            if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id in aliases):
                used = True
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                  and node.func.id in fromnames):
                used = True
        if imported:
            imported_by.append(fname[:-3])
        if used:
            invoked_by.append(fname[:-3])
    return {
        "import_callers": sorted(imported_by),
        "invoked_by": sorted(invoked_by),
        "dead_importers": sorted(set(imported_by) - set(invoked_by)),
    }


def _main_chain_closure():
    """run_pipeline 的直接+传递依赖闭包。"""
    edges = {}
    for fname in sorted(os.listdir(HERE)):
        if fname.endswith(".py"):
            edges[fname[:-3]] = _imports_of(_path(fname))
    seen, stack = set(), ["run_pipeline"]
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        for dep in edges.get(cur, ()):
            if dep in edges and dep not in seen:
                stack.append(dep)
    return seen


class T125(unittest.TestCase):
    def test_01_criteria_hash_frozen(self):
        c = _load(CRITERIA)
        self.assertEqual(c["criteria_hash"], EXPECTED_CRITERIA_HASH)
        raw = io.open(_path(CRITERIA), "rb").read()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), EXPECTED_CRITERIA_SHA256)

    def test_02_registry_records_criteria_hash(self):
        c, r = _load(CRITERIA), _load(REGISTRY)
        self.assertEqual(r["criteria_hash"], c["criteria_hash"])
        self.assertEqual(r["change_id"], c["change_id"])

    def test_03_registry_module_list_complete(self):
        r = _load(REGISTRY)
        listed = tuple(sorted(m["module"] for m in r["modules"]))
        self.assertEqual(listed, tuple(sorted(MODULES)))

    def test_04_registry_matches_code_wiring_state(self):
        """核心不变量：注册表说的接线状态必须与代码真实状态一致。"""
        r = _load(REGISTRY)
        closure = _main_chain_closure()
        for entry in r["modules"]:
            mod = entry["module"]
            self.assertTrue(os.path.exists(_path(mod + ".py")), mod)
            rel = _relations(mod)
            invoked_in_chain = sorted(x for x in rel["invoked_by"] if x in closure)
            actual_wired = bool(invoked_in_chain)
            self.assertEqual(
                entry["wired_to_main_chain"], actual_wired,
                "注册表 wired_to_main_chain=%r 与代码实际接线=%r 不一致（%s）——"
                "接线状态变更必须同步更新注册表与文档，且须新变更号授权"
                % (entry["wired_to_main_chain"], actual_wired, mod))
            self.assertEqual(sorted(entry["import_callers"]), rel["import_callers"],
                             "%s 的 import 记录与代码不符" % mod)
            self.assertEqual(sorted(entry["invoked_by"]), rel["invoked_by"],
                             "%s 的调用记录与代码不符" % mod)
            self.assertEqual(sorted(entry["dead_importers"]), rel["dead_importers"],
                             "%s 的死导入记录与代码不符" % mod)
            self.assertEqual(sorted(entry["invoked_in_chain"]), invoked_in_chain,
                             "%s 的主链内调用记录与代码不符" % mod)
            self.assertEqual(sorted(entry["production_callers"]), _production_callers(mod),
                             "%s 的生产调用点记录与代码不符" % mod)

    def test_05_no_production_call_site_added(self):
        """本变更授权范围仅口径修正，不得新增任何实际调用点。"""
        for mod in MODULES:
            rel = _relations(mod)
            self.assertEqual(rel["invoked_by"][:0] + [
                x for x in rel["invoked_by"] if x in _main_chain_closure()], [],
                "%s 在主链内出现了实际调用，超出 C125 授权范围" % mod)
            self.assertEqual(_production_callers(mod), [],
                             "%s 出现了生产侧导入，超出 C125 授权范围" % mod)

    def test_06_modules_have_no_main_entry(self):
        r = _load(REGISTRY)
        for entry in r["modules"]:
            txt = io.open(_path(entry["module"] + ".py"),
                          encoding="utf-8", errors="replace").read()
            self.assertEqual(entry["has_main"], "__main__" in txt,
                             "%s 的 has_main 记录与代码不符" % entry["module"])

    def test_07_each_module_has_qa_coverage(self):
        r = _load(REGISTRY)
        for entry in r["modules"]:
            for t in entry["qa_tests"]:
                self.assertTrue(os.path.exists(_path(t + ".py")),
                                "注册表引用的测试文件不存在：%s" % t)
        # 注册表记录的 qa 覆盖必须与代码实际 import 关系一致
        for entry in r["modules"]:
            actual = []
            for fname in sorted(os.listdir(HERE)):
                if fname.startswith("qa_") and fname.endswith(".py"):
                    if entry["module"] in _imports_of(_path(fname)):
                        actual.append(fname[:-3])
            self.assertEqual(sorted(entry["qa_tests"]), actual,
                             "%s 的 qa 覆盖记录与代码不符" % entry["module"])

    def test_08_every_module_states_why_not_wired(self):
        r = _load(REGISTRY)
        for entry in r["modules"]:
            self.assertTrue(entry["why_not_wired"].strip(), entry["module"])
            self.assertTrue(entry["preconditions_to_wire"], entry["module"])
            self.assertGreaterEqual(len(entry["preconditions_to_wire"]), 2, entry["module"])
            # 未接线的模块必须给出诚实标签，且标签本身不得暗示已生效
            if not entry["wired_to_main_chain"]:
                self.assertIn("无生产调用点", entry["honest_label"], entry["module"])

    def test_09_wiring_requires_new_change_id_rule(self):
        c = _load(CRITERIA)
        self.assertIn("新变更号", c["hard_rules"]["wiring_requires_new_change_id"])
        self.assertIn("用户显式授权", c["hard_rules"]["wiring_requires_new_change_id"])
        self.assertTrue(c["not_authorized"]["add_production_call_site_for_any_listed_module"])
        self.assertTrue(c["not_authorized"]["claim_capability_upgrade"])
        self.assertTrue(c["not_authorized"]["override_c086_or_c103_frozen_decisions"])

    def test_10_readme_states_unwired(self):
        """README 索引行必须同时出现「无生产调用点」与「软信号不产出」。"""
        txt = io.open(_path("README.md"), encoding="utf-8").read()
        self.assertIn("C125-ITER", txt, "README 缺 C125 索引段")
        seg_start = txt.find("C125-ITER")
        segment = txt[seg_start:seg_start + 2000]
        self.assertIn("无生产调用点", segment)
        self.assertIn("软信号不产出", segment)
        for mod in MODULES:
            self.assertIn(mod, segment, "README 索引段未提及 %s" % mod)

    def test_11_frozen_section_appended_not_rewritten(self):
        """历史节不得回改：只允许追加第一百二十六节。"""
        txt = io.open(_path("FROZEN.md"), encoding="utf-8").read()
        self.assertIn("第一百二十六节", txt)
        idx_new = txt.find("第一百二十六节")
        # 新节必须在第 110/106/112/89 节之后（即追加在文末方向）
        for older in ("第一百零六节", "第一百一十节", "第一百一十二节", "第八十九节"):
            self.assertLess(txt.find(older), idx_new, "%s 应早于第一百二十六节" % older)
        self.assertIn("C125-ITER", txt)

    def test_12_no_new_config_key(self):
        """口径修正不得顺手加配置键，否则立刻制造死参。"""
        cfg = _load("config.json")
        keys = set()

        def walk(node):
            if isinstance(node, dict):
                for v in node.values():
                    keys.add(id(v))
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    keys.add(id(v))
                    walk(v)

        walk(cfg)
        flat = set()

        def collect(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    flat.add(k)
                    collect(v)
            elif isinstance(node, list):
                for v in node:
                    collect(v)

        collect(cfg)
        self.assertNotIn("diagnostics", flat, "config 不得出现 diagnostics 死参段")
        self.assertNotIn("diagnostic", flat, "config 不得出现 diagnostic 死参键")
        # 与 config_check 的口径对齐：160 个参数键、0 死参
        out = subprocess.run([sys.executable, "config_check.py", "--quiet"],
                             cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        text = out.stdout.decode("utf-8", "replace") + out.stderr.decode("utf-8", "replace")
        self.assertIn("配置键 %d 个" % CONFIG_KEYS_EXPECTED, text, text[-400:])
        self.assertIn("疑似死参数 0", text, text[-400:])

    def test_13_no_behavior_change_in_criteria(self):
        c = _load(CRITERIA)
        pc = c["pass_conditions"]
        self.assertEqual(pc["demo_baseline"], {"blocked": 4, "exit_code": 2, "findings": 9})
        self.assertEqual(pc["config_dead_keys"], 0)
        self.assertEqual(pc["local_authoritative_run"]["failed"], 0)
        self.assertEqual(pc["local_authoritative_run"]["skipped"], 0)
        self.assertIn("no_behavior_change", c["hard_rules"])

    def test_14_no_temp_tools_left(self):
        for fname in os.listdir(HERE):
            self.assertFalse(fname.startswith("_audit"),
                             "临时审计脚本未清理：%s" % fname)

    def test_15_summary_not_overclaiming(self):
        r = _load(REGISTRY)
        s = r["summary"]
        self.assertIn("不是行为缺陷", s["classification"])
        self.assertIn("不接线", s["resolution"])
        self.assertIn("不计入", s["not_a_capability_gap"])


if __name__ == "__main__":
    unittest.main()
