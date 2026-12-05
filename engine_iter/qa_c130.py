# -*- coding: utf-8 -*-
"""C130-ITER 自检：路由 ON/OFF 单变量对照的测量有效性与结论边界守卫。

本守卫断言：
1. 判据在运行前冻结（criteria_hash + 文件换行无关哈希）。
2. 裁决只允许四种标签；VALIDITY 七道门全部通过才允许出结果。
3. 自变量确被施加：OFF 臂 active 恒为 config.baseline_experts 且 routed 为空，
   route_off 工件的 would_route 与同章 ON 臂 routed 一致（C077 教训）。
4. OFF 独有行数为 0（OFF ⊆ ON，否则属非确定性或状态泄漏）。
5. `--route-off` 是 opt-in：store_true、缺省 False、只被同一个 if 守卫消费，
   不在 config 里新增任何键。
6. c099/c100 历史工件未被改动（口径引用 C129 判据，不复制常数）。
7. 无临时脚本残留。

运行：python -m pytest qa_c130.py -q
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

from eol_hash import sha256_lf  # noqa: E402
import c130_route_ab as ab  # noqa: E402

CRITERIA = "c130_route_onoff_ab_criteria.json"
ROOT = os.path.join("output", "c130_route_ab")
SUMMARY = os.path.join(ROOT, "ab_summary.json")
RUN_LOG = os.path.join(ROOT, "run_log.json")
C129 = "c129_moe_sparse_audit_criteria.json"

EXPECTED_CRITERIA_HASH = "d55ce01f2c5a2c6c719d0240857d0952590ae2841ee2b801008626be194a3972"
EXPECTED_CRITERIA_SHA256 = "5a9fc3ff0ae3f71a8849c558b5c5e3cacd8d44dc9a449fad8b99c734ffc5425a"

VERDICTS = {"ROUTING_MARGINAL_ZERO_OBSERVABLE", "ROUTING_MARGINAL_RULE_LAYER_ONLY",
            "ROUTING_MARGINAL_NEGATIVE", "INVALID"}


def _p(*parts):
    return os.path.join(HERE, *parts)


def _load(p):
    with io.open(_p(p), encoding="utf-8") as f:
        return json.load(f)


class T130(unittest.TestCase):
    def test_01_criteria_frozen_before_running(self):
        c = _load(CRITERIA)
        self.assertEqual(c["criteria_hash"], EXPECTED_CRITERIA_HASH)
        self.assertEqual(sha256_lf(_p(CRITERIA)), EXPECTED_CRITERIA_SHA256)
        self.assertEqual(c["status"], "locked_before_running")

    def test_02_summary_bound_to_criteria(self):
        s = _load(SUMMARY)
        c = _load(CRITERIA)
        self.assertEqual(s["criteria_hash"], c["criteria_hash"],
                         "裁决必须绑定运行前冻结的判据")
        self.assertIn(s["verdict"], VERDICTS)

    def test_03_validity_gates_all_declared_and_consistent(self):
        s = _load(SUMMARY)
        ids = [g["id"] for g in s["validity_gates"]]
        self.assertEqual(ids, ["V1", "V2", "V3", "V4", "V5", "V6", "V7"])
        self.assertEqual(s["valid"], all(g["ok"] for g in s["validity_gates"]),
                         "valid 必须是七道门的合取，不得单方面声明")

    def test_04_independent_variable_actually_applied(self):
        s = _load(SUMMARY)
        baseline = _load("config.json")["baseline_experts"]
        self.assertTrue(s["validity_gates"][1]["ok"], "V2 不通过则测量无效")
        log = _load(RUN_LOG)
        for rec in log["records"]:
            on_route = rec["on"]["stdout_route"][0]
            off_route = rec["off"]["stdout_route"][0]
            self.assertEqual(ast.literal_eval(off_route["routed"]), [],
                             "OFF 臂 routed 必须为空")
            self.assertEqual(sorted(ast.literal_eval(off_route["active"])),
                             sorted(baseline), "OFF 臂 active 必须恰为基线专家集")
            art = rec["off"].get("route_off_artifact")
            self.assertIsNotNone(art, "OFF 臂必须落 route_off 工件")
            self.assertEqual(list(art["would_route"]),
                             list(ast.literal_eval(on_route["routed"])),
                             "两臂只应差开关，不差路由结果")

    def test_05_off_is_subset_of_on(self):
        s = _load(SUMMARY)
        self.assertEqual(s["off_only_rows"], 0, "OFF 独有行存在即测量无效")
        # 从 run_log 复算，不信任 summary 自述
        log = _load(RUN_LOG)
        for rec in log["records"]:
            on_fp = set(rec["on"].get("line_fingerprints") or [])
            off_fp = set(rec["off"].get("line_fingerprints") or [])
            self.assertEqual(off_fp - on_fp, set(),
                             "第 %d 章出现 OFF 独有 finding" % rec["chapter"])

    def test_06_on_only_counts_recomputable(self):
        s = _load(SUMMARY)
        log = _load(RUN_LOG)
        total = 0
        for rec in log["records"]:
            on_fp = set(rec["on"].get("line_fingerprints") or [])
            off_fp = set(rec["off"].get("line_fingerprints") or [])
            total += len(on_fp - off_fp)
        self.assertEqual(total, s["on_only_rows"], "on_only_rows 必须可从 run_log 复算")
        cls = s["classified"]
        self.assertEqual(sum(v["count"] for v in cls.values()), total,
                         "三类分类之和必须等于 ON 独有行数")

    def test_07_routed_chapters_match_artifact(self):
        s = _load(SUMMARY)
        log = _load(RUN_LOG)
        got = [rec["chapter"] for rec in log["records"]
               if ast.literal_eval(rec["on"]["stdout_route"][0]["routed"])]
        self.assertEqual(got, s["routed_chapters"])
        self.assertTrue(got, "ON 臂必须至少 1 章发生路由，否则自变量未生效")

    def test_08_route_off_is_opt_in_default_off(self):
        src = io.open(_p("run_pipeline.py"), encoding="utf-8").read()
        tree = ast.parse(src)
        found = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "add_argument":
                names = [a.value for a in node.args if isinstance(a, ast.Constant)]
                if "--route-off" in names:
                    found.append(node)
        self.assertEqual(len(found), 1, "--route-off 必须且只能注册一次")
        kwargs = {k.arg: k.value for k in found[0].keywords}
        self.assertEqual(getattr(kwargs.get("action"), "value", None), "store_true")
        self.assertNotIn("default", kwargs, "store_true 即缺省 False，不得另设 default")

    def test_09_route_off_only_consumed_under_guard(self):
        src = io.open(_p("run_pipeline.py"), encoding="utf-8").read()
        tree = ast.parse(src)
        guarded = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.If):
                test_src = ast.dump(node.test)
                if "route_off" in test_src:
                    guarded += 1
        self.assertGreaterEqual(guarded, 1, "route_off 必须有显式守卫分支")
        # 缺省不进入该分支即零行为变化；这里断言守卫用的是 getattr 缺省写法
        self.assertIn('getattr(args, "route_off", False)', src)

    def test_10_no_config_key_added(self):
        cfg = _load("config.json")
        self.assertEqual(cfg["baseline_experts"], ["E1", "E2", "E4", "E5"])
        self.assertEqual(len(cfg["routing_rules"]), 17)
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
        for bad in ("route_off", "c130", "ab_arm"):
            self.assertNotIn(bad, flat)

    def test_11_c100_artifacts_referenced_not_copied(self):
        c129 = _load(C129)
        blk = c129["pass_conditions"]["existing_artifacts_untouched"]
        self.assertEqual(sha256_lf(_p("output", "c099_expert_contribution",
                                     "expert_contribution.json")),
                         blk["c099_lf_sha256"], "c099 工件被改动")
        self.assertEqual(sha256_lf(_p("output", "c100_expert_contribution",
                                     "expert_contribution_30ch.json")),
                         blk["c100_lf_sha256"], "c100 工件被改动")

    def test_12_cannot_conclude_is_explicit(self):
        s = _load(SUMMARY)
        joined = " ".join(s["cannot_conclude"])
        for must in ("质量", "专家", "题材", "台账"):
            self.assertIn(must, joined, "结论边界必须显式排除 %s 外推" % must)
        self.assertIn("路由机制", s["note"])

    def test_13_no_temp_tools_left(self):
        for fn in os.listdir(HERE):
            self.assertFalse(fn.startswith("_c130") or fn.startswith("_audit"),
                             "临时脚本未清理：%s" % fn)


if __name__ == "__main__":
    unittest.main()
