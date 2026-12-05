# -*- coding: utf-8 -*-
"""C127-ITER 自检：M14 五关口契约的可校验性。

契约不能只是文档。本守卫断言：
1. 契约文件哈希冻结；
2. 每条 gate 的 impl（module.function）在源码里真实存在；
3. 每条 gate 的实现模块都在 run_pipeline 的直接+传递依赖闭包内（表上有、链上也要有）；
4. 五关口顺序与 gate.py 的 order 一致（G4 对应段落在 order 中按序出现）；
5. HOLD 草稿态物理隔离真实存在（draft_state.draft_chapters）；
6. 未实现项被显式标注，且契约禁止宣称 M14 全部达成；
7. 不新增 config 键、demo 基线三不变。

运行：python -m pytest qa_c127.py -q
"""
from __future__ import unicode_literals

import ast
import hashlib
import io
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

CONTRACT = "c127_five_gate_contract.json"
EXPECTED_CRITERIA_HASH = "eb61c00d8ab846b4518ca7b01858f936fcd81745626de77da2b2df2c09ae0409"
EXPECTED_CONTRACT_SHA256 = "0a0eff42d5e88a6099b0f1f6c11e5b19539bbe256952cd57361e1df426f5382a"


def _path(*parts):
    return os.path.join(HERE, *parts)


def _contract():
    with io.open(_path(CONTRACT), encoding="utf-8") as f:
        return json.load(f)


def _defs(module):
    """返回该模块顶层 def/class 名集合。"""
    tree = ast.parse(io.open(_path(module + ".py"), encoding="utf-8",
                             errors="replace").read())
    return {n.name for n in tree.body if isinstance(n, (ast.FunctionDef,
                                                        ast.AsyncFunctionDef,
                                                        ast.ClassDef))}


def _methods(module, cls):
    """返回该模块某类内部的方法名集合。"""
    tree = ast.parse(io.open(_path(module + ".py"), encoding="utf-8",
                             errors="replace").read())
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == cls:
            return {n.name for n in node.body
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    return set()


def _closure():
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
    return seen


class T127(unittest.TestCase):
    def test_01_contract_hash_frozen(self):
        c = _contract()
        self.assertEqual(c["criteria_hash"], EXPECTED_CRITERIA_HASH)
        raw = io.open(_path(CONTRACT), "rb").read()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), EXPECTED_CONTRACT_SHA256)

    def test_02_five_gates_declared(self):
        c = _contract()
        self.assertEqual(len(c["gates"]), 5)
        self.assertEqual([g["id"] for g in c["gates"]], ["G1", "G2", "G3", "G4", "G5"])
        for g in c["gates"]:
            self.assertTrue(g["name"] and g["question"] and g["call_site"])
            self.assertTrue(g["failure_semantics"])

    def test_03_every_impl_symbol_exists(self):
        c = _contract()
        for g in c["gates"]:
            self.assertTrue(g["impl"], "%s 无实现映射" % g["id"])
            for ref in g["impl"]:
                module, _, func = ref.partition(".")
                self.assertTrue(module and func, "非法引用格式：%s" % ref)
                self.assertTrue(os.path.exists(_path(module + ".py")),
                                "%s 引用的模块不存在：%s" % (g["id"], module))
                defs = _defs(module)
                if "." in func:
                    cls, _, meth = func.partition(".")
                    self.assertIn(cls, defs, "%s 引用的类不存在：%s" % (g["id"], ref))
                    self.assertIn(meth, _methods(module, cls),
                                  "%s 引用的方法不存在：%s" % (g["id"], ref))
                else:
                    self.assertIn(func, defs,
                                  "%s 引用的符号不存在：%s" % (g["id"], ref))

    def test_04_every_gate_in_main_chain(self):
        c = _contract()
        closure = _closure()
        for g in c["gates"]:
            mods = [ref.partition(".")[0] for ref in g["impl"]]
            for m in mods:
                self.assertIn(m, closure,
                              "%s 的实现模块 %s 不在 run_pipeline 闭包内——表上有、链上无"
                              % (g["id"], m))
            self.assertTrue(g["in_main_chain"])

    def test_05_gate_order_matches_gate_order_list(self):
        """G4 对应的主链阶段必须按 gate.py 的 order 依次出现。"""
        c = _contract()
        g4 = [g for g in c["gates"] if g["id"] == "G4"][0]
        self.assertIn("gate.plan", g4["call_site"])
        src = io.open(_path("gate.py"), encoding="utf-8").read()
        tree = ast.parse(src)
        order = None
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                for k, v in zip(node.keys, node.values):
                    if isinstance(k, ast.Constant) and k.value == "order":
                        order = [e.value for e in v.elts]
        self.assertIsNotNone(order, "gate.py 未找到 order 声明")
        self.assertEqual(order, ["preflight", "gate.plan", "context_pack", "experts",
                                 "guards", "merge", "review_queue", "memory_sync",
                                 "snapshot"])
        # G3 对应 preflight、G4 对应 gate.plan/experts/guards/merge、G5 对应 review_queue
        self.assertIn("preflight", order)
        for stage in ("gate.plan", "experts", "guards", "merge", "review_queue"):
            self.assertIn(stage, order)

    def test_06_hold_draft_isolation_present(self):
        c = _contract()
        g5 = [g for g in c["gates"] if g["id"] == "G5"][0]
        self.assertIn("draft_state.draft_chapters", g5["impl"])
        self.assertIn("draft_chapters", _defs("draft_state"))
        # 必须真的被主链使用，而不是只有定义
        self.assertIn("draft_state", _closure())

    def test_07_not_implemented_explicit(self):
        c = _contract()
        items = c["not_implemented"]
        self.assertTrue(items)
        rbac = [x for x in items if "RBAC" in x["item"]]
        self.assertTrue(rbac, "必须显式标注角色权限未实现")
        self.assertEqual(rbac[0]["status"], "not_implemented")
        self.assertTrue(rbac[0]["reason"].strip())
        self.assertIn("不得", rbac[0]["must_not_claim"])

    def test_08_no_overclaim_rule_present(self):
        c = _contract()
        self.assertIn("不得写成", c["hard_rules"]["no_overclaim_on_m14"])
        self.assertTrue(c["not_authorized"]["claim_m14_fully_implemented"])
        self.assertTrue(c["not_authorized"]["add_rbac_or_role_matrix"])

    def test_09_no_new_config_key(self):
        cfg = json.load(io.open(_path("config.json"), encoding="utf-8"))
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
        for bad in ("five_gate", "five_gates", "gates", "gate_contract", "rbac"):
            self.assertNotIn(bad, flat, "config 不得新增关口表键 %s" % bad)

    def test_10_no_behavior_change_declared(self):
        c = _contract()
        self.assertEqual(c["pass_conditions"]["demo_baseline"],
                         {"findings": 9, "blocked": 4, "exit_code": 2})
        self.assertIn("no_behavior_change", c["hard_rules"])
        self.assertTrue(c["not_authorized"]["change_any_detector_or_gate_behavior"])

    def test_11_no_temp_tools_left(self):
        for fname in os.listdir(HERE):
            self.assertFalse(fname.startswith("_c127") or fname.startswith("_audit"),
                             "临时脚本未清理：%s" % fname)


if __name__ == "__main__":
    unittest.main()
