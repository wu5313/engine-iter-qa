# -*- coding: utf-8 -*-
"""C124-ITER 自检：CI 可移植子集门禁的判据、清单与 workflow 一致性。

本模块只做「守卫」，不产出实验结论：
1. 判据与允许清单的哈希必须与冻结值一致（清单是不可静默扩充的冻结点）。
2. 清单每一项必须类别合法、reason 非空、node_id 能在源码 AST 中真实解析到。
3. 钩子的开关语义必须严格：不设 CI_PORTABLE_SUBSET 时零行为变化。
4. workflow 的基建修复必须属实（glob 用 bash、QA_ENGINE 注入、基线 7 项显式 deselect、
   不吞退出码），且不得出现「为了过 CI 而排除生产模块」的写法。
运行：python -m pytest qa_c124.py -q
"""
from __future__ import unicode_literals

import ast
import hashlib
import io
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

CRITERIA = "c124_ci_portable_subset_criteria.json"
ALLOWLIST = "c124_ci_portable_allowlist.json"
CONFTEST = "conftest.py"
WORKFLOW = os.path.join("..", ".github", "workflows", "qa.yml")
GITATTR = os.path.join("..", ".gitattributes")

EXPECTED_CRITERIA_SHA256 = "dc7819641684bdee061fab5aaf0125cae305b6a775cb67155fd64e1766e6a6b4"
EXPECTED_CRITERIA_HASH = "8accb325b8a286df1659de29b614d029098401d4dac7b62af7f5fb819b533692"
EXPECTED_ALLOWLIST_SHA256 = "3bb873c309a160465be1fde8e55e5eaf8d82d3dc5d46760c7f2ae200c709252c"

CATEGORIES = {
    "eol_byte_repr": 63,
    "machine_abs_path": 4,
    "runtime_asset_absent": 1,
    "upstream_cascade": 2,
}

BASELINE_DESELECTS = (
    'test_d44_c041_tools.py::TestC041Tools::test_05_wordcount_gate',
    'test_d47_c043_crosswork.py::TestC043Crosswork::test_01_c041_baseline_reproduced',
    'test_d52_c050_upgrades.py::T52C050::test_12_doc_aligned_and_config_no_dead_keys',
    'test_d53_e11_spec.py::T53E11Spec::test_11_spec_doc_clauses',
    'test_d54_e11_evidence.py::T54E11Evidence::test_01_artifacts_exist',
    'test_d54_e11_evidence.py::T54E11Evidence::test_06_baseline_unchanged_and_verdict_locked',
    'test_d56_scenes_real.py::T56RealScenes::test_04_baseline_unchanged_and_verdict',
    'test_d57_ban_atomic.py::T57BanAtomic::test_01_artifacts_exist',
    'test_d61_cpu_control.py::T61CpuControl::test_03_no_empty_is_hard_check',
    'test_d61_cpu_control.py::T61CpuControl::test_04_verdict_fail_is_explicit',
)


def _sha(rel):
    with open(os.path.join(HERE, rel), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _read(rel):
    with io.open(os.path.join(HERE, rel), encoding="utf-8") as f:
        return f.read()


def _criteria():
    return json.loads(_read(CRITERIA))


def _allowlist():
    return json.loads(_read(ALLOWLIST))


def _resolve_node_id(node_id):
    """不 import 被测模块（避免副作用），用 AST 验证 class::test 真实存在。"""
    parts = node_id.split("::")
    if len(parts) == 2:
        fname, meth = parts
        klass = ""
    elif len(parts) == 3:
        fname, klass, meth = parts
    else:
        return False, "node_id 必须为 file.py::[Class::]test"
    fp = os.path.join(HERE, fname)
    if not os.path.isfile(fp):
        return False, "文件不存在：%s" % fname
    tree = ast.parse(_read(fname))
    funcs = {n.name for n in tree.body
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    if not klass:
        return (meth in funcs), ("模块级无该函数：%s" % meth if meth not in funcs else "")
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == klass:
            names = {n.name for n in node.body
                     if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
            return (meth in names), ("类中无该方法：%s" % meth if meth not in names else "")
    return False, "类不存在：%s" % klass


class _FakeItem(object):
    def __init__(self, nodeid):
        self.nodeid = nodeid
        self.marks = []

    def add_marker(self, marker):
        self.marks.append(marker)


class C124CriteriaFrozenTests(unittest.TestCase):
    def test_01_criteria_hash_locked(self):
        self.assertEqual(_sha(CRITERIA), EXPECTED_CRITERIA_SHA256)
        c = _criteria()
        self.assertEqual(c["change_id"], "C124-ITER")
        self.assertEqual(c["status"], "locked_before_running")
        self.assertEqual(c["criteria_hash"], EXPECTED_CRITERIA_HASH)

    def test_02_allowlist_hash_matches_criteria(self):
        """清单是被冻结的输入：哈希漂移即停止，防止靠扩充清单换绿灯。"""
        c = _criteria()
        self.assertEqual(_sha(ALLOWLIST), EXPECTED_ALLOWLIST_SHA256)
        self.assertEqual(c["scope"]["allowlist_sha256"], EXPECTED_ALLOWLIST_SHA256)
        self.assertEqual(c["pass_conditions"]["allowlist_sha256"],
                         EXPECTED_ALLOWLIST_SHA256)

    def test_03_allowlist_counts_frozen(self):
        c = _criteria()
        a = _allowlist()
        self.assertEqual(len(a["entries"]), 70)
        counts = {}
        for e in a["entries"]:
            counts[e["category"]] = counts.get(e["category"], 0) + 1
        self.assertEqual(counts, CATEGORIES)
        self.assertEqual(c["pass_conditions"]["allowlist_entries_total"], 70)
        self.assertEqual(c["pass_conditions"]["allowlist_category_counts"], CATEGORIES)

    def test_04_every_entry_has_valid_category_and_reason(self):
        canonical = {}
        for e in _allowlist()["entries"]:
            canonical.setdefault(e["category"], e["reason"])
        for e in _allowlist()["entries"]:
            self.assertIn(e["category"], CATEGORIES, e["node_id"])
            self.assertTrue(str(e.get("reason") or "").strip(),
                            "缺 reason：%s" % e["node_id"])
            # 类别必须与 reason 语义一致：不得把「换行」写成「资产缺失」蒙混。
            # 允许在同类标准表述后追加本条实测细节，但必须以该类标准表述开头。
            self.assertTrue(e["reason"].startswith(canonical[e["category"]]),
                            "%s 的 reason 与其类别不符" % e["node_id"])

    def test_05_allowlist_node_ids_all_resolvable(self):
        bad = []
        for e in _allowlist()["entries"]:
            ok, why = _resolve_node_id(e["node_id"])
            if not ok:
                bad.append("%s（%s）" % (e["node_id"], why))
        self.assertEqual(bad, [], "清单已腐烂，需按新变更号处置：%s" % bad)


class C124GatingTests(unittest.TestCase):
    def test_06_hook_is_noop_when_env_unset(self):
        """作者本机权威运行不得被跳过任何一项。"""
        import conftest

        old = os.environ.pop("CI_PORTABLE_SUBSET", None)
        try:
            items = [_FakeItem(e["node_id"]) for e in _allowlist()["entries"]]
            conftest.pytest_collection_modifyitems(None, items)
            self.assertEqual([i.marks for i in items if i.marks], [])
        finally:
            if old is not None:
                os.environ["CI_PORTABLE_SUBSET"] = old

    def test_07_hook_skips_only_listed_nodes_when_env_set(self):
        import conftest

        listed = _allowlist()["entries"][0]["node_id"]
        unlisted = "qa_c124.py::C124GatingTests::test_07_hook_skips_only_listed_nodes_when_env_set"
        items = [_FakeItem(listed), _FakeItem(unlisted)]
        old = os.environ.get("CI_PORTABLE_SUBSET")
        os.environ["CI_PORTABLE_SUBSET"] = "1"
        try:
            conftest.pytest_collection_modifyitems(None, items)
        finally:
            if old is None:
                os.environ.pop("CI_PORTABLE_SUBSET", None)
            else:
                os.environ["CI_PORTABLE_SUBSET"] = old
        self.assertEqual(len(items[0].marks), 1)
        self.assertEqual(items[1].marks, [])

    def test_08_categories_are_closed_enum(self):
        import conftest

        self.assertEqual(tuple(conftest.ALLOWED_CATEGORIES), tuple(CATEGORIES))
        self.assertEqual(conftest.ENV_FLAG, "CI_PORTABLE_SUBSET")


class C124WorkflowTests(unittest.TestCase):
    def test_09_engine_iter_glob_fix_present(self):
        text = _read(WORKFLOW)
        self.assertIn("CI_PORTABLE_SUBSET: '1'", text)
        step = text.split("pytest qa_*.py (engine_iter)", 1)[1]
        self.assertIn("shell: bash", step.split("config_check", 1)[0])

    def test_10_qa_engine_env_injected(self):
        text = _read(WORKFLOW)
        self.assertEqual(text.count("QA_ENGINE: ${{ github.workspace }}\\engine"), 2)

    def test_11_baseline_deselects_are_explicit_and_counted(self):
        text = _read(WORKFLOW)
        for node in BASELINE_DESELECTS:
            self.assertIn('--deselect "%s"' % node, text, node)
        self.assertEqual(text.count("--deselect"), len(BASELINE_DESELECTS))
        for tag in ("repo-excluded-asset", "author-abs-path"):
            self.assertIn(tag, text)

    def test_20_pythonutf8_env_present_in_all_jobs(self):
        """CI 的 cp1252 控制台会让子进程输出中文崩溃；三个 job 都必须统一 UTF-8。"""
        text = _read(WORKFLOW)
        self.assertEqual(text.count("PYTHONUTF8: '1'"), 3)
        self.assertIn("# C124-ITER", text)

    def test_12_no_exit_code_swallowing(self):
        for line in _read(WORKFLOW).splitlines():
            s = line.strip()
            if s.startswith("#"):
                continue  # 注释里说明「无 || true」不算吞退出码
            self.assertNotIn("|| true", s)
            self.assertNotIn("continue-on-error", s)

    def test_13_gitattributes_pins_lf(self):
        self.assertTrue(os.path.isfile(os.path.join(HERE, GITATTR)))
        text = _read(GITATTR)
        self.assertIn("* text=auto eol=lf", text)


class C124NoResidueTests(unittest.TestCase):
    def test_14_no_temp_tools_left(self):
        leftovers = [n for n in ("_c124_freeze.py",) if os.path.exists(os.path.join(HERE, n))]
        self.assertEqual(leftovers, [])

    def test_16_no_unquoted_colon_in_run_scalars(self):
        """YAML 守卫：run 的裸标量里出现「: 」会被当成映射，导致整份 workflow
        startup_failure（无任何 job 运行）。C124 首轮实测踩到此坑，故在此守护。"""
        bad = []
        for lineno, line in enumerate(_read(WORKFLOW).splitlines(), 1):
            s = line.strip()
            if not s.startswith("run: "):
                continue
            val = s[len("run: "):]
            if val[:1] in ("'", '"', ">", "|"):
                continue
            if ": " in val or val.endswith(":"):
                bad.append("第 %d 行：%s" % (lineno, val[:60]))
        self.assertEqual(bad, [], "run 裸标量含冒号会破坏 YAML：%s" % bad)

    def test_18_hook_is_console_encoding_safe(self):
        """CI（windows-latest）的 stdout 编码可能是 cp1252，钩子若 print 中文会让
        pytest 以 INTERNALERROR 崩溃（本轮实测踩到）。故钩子输出必须是纯 ASCII。"""
        import conftest

        for k, v in conftest.LABEL_ASCII.items():
            self.assertTrue(all(ord(c) < 128 for c in v), "标签非 ASCII：%s" % k)
        script = (
            "import json, conftest\n"
            "class I(object):\n"
            "    def __init__(s, n): s.nodeid = n; s.m = []\n"
            "    def add_marker(s, m): s.m.append(m)\n"
            "e = json.load(open('c124_ci_portable_allowlist.json', encoding='utf-8'))['entries']\n"
            "items = [I(x['node_id']) for x in e]\n"
            "conftest.pytest_collection_modifyitems(None, items)\n"
            "assert sum(1 for i in items if i.m) == len(e), 'not all skipped'\n"
        )
        env = dict(os.environ)
        env["CI_PORTABLE_SUBSET"] = "1"
        env["PYTHONIOENCODING"] = "cp1252"
        p = subprocess.run([sys.executable, "-c", script], cwd=HERE, env=env,
                           capture_output=True)
        self.assertEqual(p.returncode, 0,
                         p.stderr.decode("utf-8", "replace")[-800:])

    def test_19_honest_boundary_recorded(self):
        c = _criteria()
        self.assertTrue(c["not_authorized"]["claim_engine_verified_by_ci"])
        self.assertTrue(c["not_authorized"]["expand_allowlist_to_make_ci_green"])
        self.assertIn("不得写成", c["hard_rules"]["honest_label_on_ci_green"])
        self.assertIn("结构性整改", c["boundaries"]["not_fixed_in_this_change"])


if __name__ == "__main__":
    unittest.main()
