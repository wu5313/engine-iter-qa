# -*- coding: utf-8 -*-
"""C129-ITER 自检：MoE 稀疏激活、专家真实边际贡献、门控与参数传递一致性守卫。

本守卫断言：
1. 判据哈希冻结，且核心结论是「边际能力不满足」而不是含糊表述。
2. 真实边际贡献数字可从报告复算：171 行中 36 行是占位；E1/E4/E5/E9 有真实检出，
   E2/E3/E6/E7/E10 仅有占位，E8/E11 零出现。
3. 占位识别口径有效：任务包/跳过/无发现三类标记均被识别。
4. 三个读 routed 的专家缺省极性一致（本轮把 E3 由 False 归一为 True）。
5. 未被消费的节拍类别可被检出，且 merge_config 会输出显式告警。
6. 不覆盖既有 c099/c100 工件（哈希不变）。
7. 不新增 config 键；demo 基线三不变。

运行：python -m pytest qa_c129.py -q
"""
from __future__ import unicode_literals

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

import expert_marginal_audit as ema  # noqa: E402
import rules_loader  # noqa: E402

CRITERIA = "c129_moe_sparse_audit_criteria.json"
MARGINAL = os.path.join("output", "c129_expert_marginal", "expert_marginal.json")
C099 = os.path.join("output", "c099_expert_contribution", "expert_contribution.json")
C100 = os.path.join("output", "c100_expert_contribution", "expert_contribution_30ch.json")

EXPECTED_CRITERIA_HASH = "e3534c36a838a2956d6a0857b5415fb601e41d0fca3c14ff980562e40b2f25b4"
EXPECTED_CRITERIA_SHA256 = "4a005fd6d756a1560512aeaa7bf4507acc8fcdbe72f4857ec6d101bc57e84d48"

# C129 修正（2026-12-05，首轮 CI run 47505063020 失败后）：工件哈希改用换行无关口径。
# 首轮冻结的是作者工作区 CRLF 字节哈希，仓库 blob 为 LF，纯净克隆上必然失配——这正是
# C128 已裁决过的「跨环境不成立」模式。按 C128 前瞻规则改用 sha256_lf，原字节值保留在
# 判据 existing_artifacts_untouched.*_raw_workspace_sha256 中仅作追溯，不再参与断言。
EXPECTED_C099_SHA_LF = "4aad4e369914a80bc44ca447390d19c8571a868fb1df28b844e1e62ea62a2af7"
EXPECTED_C100_SHA_LF = "45c2f048ef5cc4b556a4ec49e0f8033d9a57787ae10f6563bfd2a68d940efde8"


def _path(*parts):
    return os.path.join(HERE, *parts)


def _load(p):
    with io.open(_path(p), encoding="utf-8") as f:
        return json.load(f)


def _sha(p):
    with open(_path(p), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _sha_lf(p):
    """换行无关口径：CRLF 与 CR 一律归一为 LF 再求哈希（C128 前瞻规则）。"""
    with open(_path(p), "rb") as f:
        data = f.read().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return hashlib.sha256(data).hexdigest()


class T129(unittest.TestCase):
    def test_01_criteria_hash_frozen(self):
        c = _load(CRITERIA)
        self.assertEqual(c["criteria_hash"], EXPECTED_CRITERIA_HASH)
        self.assertEqual(_sha(CRITERIA), EXPECTED_CRITERIA_SHA256)

    def test_02_verdict_is_not_satisfied(self):
        c = _load(CRITERIA)
        self.assertEqual(c["verdict"], "EXPERT_MARGINAL_CAPABILITY_NOT_SATISFIED")
        self.assertIn("不是检出", c["core_finding"]["methodological_defect"])
        self.assertIn("不得混同", c["core_finding"]["not_a_claim"])
        self.assertTrue(c["not_authorized"]["claim_expert_marginal_capability_satisfied"])

    def test_03_real_vs_placeholder_recomputable(self):
        """锁定数字必须能从报告重新算出，不得硬编码一个对不上的值。"""
        c = _load(CRITERIA)
        n = c["locked_numbers"]
        rep = ema.audit(_path("output", "c100_expert_samples"),
                        baseline_experts=["E1", "E2", "E4", "E5"],
                        all_experts=list(_load("config.json")["experts"].keys()))
        self.assertEqual(rep["row_count"], n["row_count"])
        self.assertEqual(rep["placeholder_row_count"], n["placeholder_row_count"])
        self.assertEqual(rep["real_row_count"], n["real_row_count"])
        by = {e["code"]: e for e in rep["experts"]}
        for code, cnt in n["real_contributing"].items():
            self.assertEqual(by[code]["chapter_count_real_finding"], cnt,
                             "%s 的真实贡献章数与判据不符" % code)
            self.assertEqual(by[code]["status"], "real_contributing")
        for code, cnt in n["placeholder_only"].items():
            self.assertEqual(by[code]["chapter_count_real_finding"], 0,
                             "%s 不应有真实检出" % code)
            self.assertEqual(by[code]["chapter_count_placeholder_only"], cnt)
            self.assertEqual(by[code]["status"], "placeholder_only")
        for code in n["absent_in_sample"]:
            self.assertEqual(by[code]["status"], "absent_in_sample", code)

    def test_04_placeholder_markers_effective(self):
        for marker in ("语义检查已生成任务包", "规则检查跳过", "无发现"):
            self.assertIn(marker, ema.PLACEHOLDER_MARKERS)
        self.assertTrue(ema._is_placeholder("语义检查已生成任务包（WorkBuddy 会话执行）"))
        self.assertTrue(ema._is_placeholder("本章无台账人物出场，规则检查跳过"))
        self.assertFalse(ema._is_placeholder("发现 1 个名词表外专名：连连"))

    def test_05_routed_default_consistent(self):
        """三个读 routed 的专家必须用同一缺省极性。"""
        import ast
        tree = ast.parse(io.open(_path("experts.py"), encoding="utf-8").read())
        defaults = {}
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            for sub in ast.walk(node):
                if (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)
                        and sub.func.attr == "get" and sub.args
                        and isinstance(sub.args[0], ast.Constant)
                        and sub.args[0].value == "routed"):
                    val = (sub.args[1].value if len(sub.args) > 1
                           and isinstance(sub.args[1], ast.Constant) else None)
                    defaults[node.name] = val
        self.assertEqual(set(defaults), {"E2State", "E3Timeline", "E11SceneMap"},
                         "读 routed 的专家集合发生变化，须同步判据")
        self.assertEqual(len(set(defaults.values())), 1,
                         "routed 缺省极性不一致：%s" % defaults)
        self.assertIs(defaults["E3Timeline"], True, "E3 缺省应为 True")

    def test_06_unconsumed_beat_categories_detected(self):
        cats = rules_loader.unconsumed_beat_categories(
            [{"when_category": "情绪回报"}, {"when_category": "成长"}],
            {"情绪回报": ["爽"], "日常": ["唠嗑"], "转折": ["反转"]})
        self.assertEqual(cats, ["日常", "转折"])
        c = _load(CRITERIA)
        self.assertEqual(c["gate_audit"]["beat_categories_unconsumed"], cats)

    def test_07_merge_config_warns(self):
        """告警必须在真实合并路径触发，而不是只在函数里能调。"""
        import tempfile
        import shutil
        d = tempfile.mkdtemp(prefix="c129_")
        try:
            io.open(os.path.join(d, "project_rules.json"), "w", encoding="utf-8").write(
                json.dumps({"beat_vocabulary": {"日常": ["唠嗑"]}}, ensure_ascii=False))
            base = _load("config.json")
            import io as _io
            old = sys.stderr
            buf = _io.StringIO()
            sys.stderr = buf
            try:
                cfg = rules_loader.merge_config(base, d)
            finally:
                sys.stderr = old
            self.assertEqual(cfg.get("_unconsumed_beat_categories"), ["日常"])
            self.assertIn("无任何路由规则消费", buf.getvalue())
        finally:
            shutil.rmtree(d)

    def test_08_no_gate_behavior_change(self):
        c = _load(CRITERIA)
        self.assertTrue(c["hard_rules"]["no_gate_behavior_change"])
        self.assertTrue(c["not_authorized"]["change_routing_rules"])
        self.assertTrue(c["not_authorized"]["change_expert_detection_logic"])
        self.assertEqual(len(_load("config.json")["routing_rules"]), 17)
        self.assertEqual(_load("config.json")["baseline_experts"],
                         ["E1", "E2", "E4", "E5"])

    def test_09_existing_artifacts_untouched(self):
        self.assertEqual(_sha_lf(C099), EXPECTED_C099_SHA_LF, "c099 工件被改动")
        self.assertEqual(_sha_lf(C100), EXPECTED_C100_SHA_LF, "c100 工件被改动")
        c = _load(CRITERIA)
        blk = c["pass_conditions"]["existing_artifacts_untouched"]
        self.assertEqual(blk["eol_policy"], "lf_normalized")
        self.assertEqual(blk["c099_lf_sha256"], EXPECTED_C099_SHA_LF)
        self.assertEqual(blk["c100_lf_sha256"], EXPECTED_C100_SHA_LF)
        # 原字节口径仅作追溯，不参与判定；但必须仍在判据里，避免「悄悄删掉旧值」
        self.assertTrue(blk["c099_raw_workspace_sha256"])
        self.assertTrue(blk["c100_raw_workspace_sha256"])
        self.assertTrue(c["hard_rules"]["no_overwrite_existing_artifacts"])

    def test_09b_eol_policy_follows_c128_forward_rule(self):
        """自 C128 起新判据冻结文本内容哈希须声明换行无关口径，本判据不得例外。"""
        c = _load(CRITERIA)
        blk = c["pass_conditions"]["existing_artifacts_untouched"]
        self.assertEqual(blk["eol_policy"], "lf_normalized")
        rev = [r for r in c.get("revisions", []) if r.get("revision") == 2]
        self.assertEqual(len(rev), 1, "口径更正必须留痕")
        self.assertTrue(rev[0]["semantics_unchanged"], "更正不得放宽判据语义")
        att = c.get("ci_verification", {}).get("first_attempt", {})
        self.assertEqual(att.get("failing_test"),
                         "qa_c129.py::T129::test_09_existing_artifacts_untouched")

    def test_10_no_downgrade_on_polluted_data(self):
        c = _load(CRITERIA)
        self.assertTrue(c["hard_rules"]["no_downgrade_on_polluted_data"])
        self.assertTrue(c["not_authorized"]["downgrade_experts_on_unbackfilled_sample"])
        items = {x["item"]: x["status"] for x in c["not_done_and_why"]}
        self.assertIn("not_done", items.values())

    def test_11_no_config_key_added(self):
        cfg = _load("config.json")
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
        for bad in ("_unconsumed_beat_categories", "expert_marginal", "marginal_audit"):
            self.assertNotIn(bad, flat)
        out = subprocess.run([sys.executable, "config_check.py", "--quiet"],
                             cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        text = (out.stdout + out.stderr).decode("utf-8", "replace")
        self.assertIn("配置键 160 个", text)
        self.assertIn("疑似死参数 0", text)

    def test_12_tool_is_cli_and_matches_artifact(self):
        txt = io.open(_path("expert_marginal_audit.py"), encoding="utf-8").read()
        self.assertIn("__main__", txt)
        rep = _load(MARGINAL)
        for key in ("row_count", "placeholder_row_count", "real_row_count",
                    "placeholder_markers", "experts", "note"):
            self.assertIn(key, rep)
        self.assertEqual(rep["placeholder_row_count"],
                         _load(CRITERIA)["locked_numbers"]["placeholder_row_count"])

    def test_13_no_behavior_change_declared(self):
        c = _load(CRITERIA)
        self.assertEqual(c["pass_conditions"]["demo_baseline"],
                         {"findings": 9, "blocked": 4, "exit_code": 2})
        self.assertEqual(c["pass_conditions"]["local_authoritative_run"]["failed"], 0)

    def test_14_no_temp_tools_left(self):
        for fname in os.listdir(HERE):
            self.assertFalse(fname.startswith("_audit") or fname.startswith("_c129"),
                             "临时脚本未清理：%s" % fname)


if __name__ == "__main__":
    unittest.main()
