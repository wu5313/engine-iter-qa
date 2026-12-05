# -*- coding: utf-8 -*-
r"""C098-ITER 专项回归：MoE 成本闸门与可观测性优化。

覆盖：
  ①成本限额=60000；不误伤真实章峰值/demo；超限即 block；单位口径 tokens 优先
  ②model_baseline 基线：absent→match、篡改受监视段→changed、strict 下 ok=false
  ③baseline 专家贡献度审计只读（配置零改动）
  ④路由激活→执行闭环差集断言
  ⑤dashboard 标注 api 热备未启用
  ⑥A/B 口径边界文档存在
"""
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

import token_length_guide as tlg
import cost_ledger as cl
import model_baseline as mb

CRITERIA = os.path.join(HERE, "c098_cost_gate_criteria.json")


def _read(fp):
    with io.open(fp, encoding="utf-8") as f:
        return f.read()


class C098CriteriaTests(unittest.TestCase):
    def test_01_criteria_locked(self):
        c = tlg.load_criteria(CRITERIA)
        self.assertEqual(c["change_id"], "C098-ITER")
        self.assertEqual(c["decision_labels"], ["PASS", "FAIL"])
        self.assertEqual(c["criteria_hash"], tlg.compute_criteria_hash(
            {k: v for k, v in c.items() if k != "criteria_hash"}))


class C098CostGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c098_")
        self.cfg = json.loads(_read(os.path.join(HERE, "config.json")))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_02_limit_is_enabled(self):
        # C099 起阈值由 60000 收紧为 25000；此处改为语义断言（阈值必须兜住实测峰值），
        # 不再硬编码具体数字，避免配置合法调整导致旧断言过期。精确冻结值由 qa_c099 校验。
        limit = self.cfg["moe_scheduler"]["cost_limit_per_chapter"]
        self.assertGreater(limit, 0)
        self.assertGreater(limit, 20121)  # 实测真实章峰值，阈值必须高于它才不误伤

    def test_03_real_chapters_not_blocked(self):
        limit = self.cfg["moe_scheduler"]["cost_limit_per_chapter"]
        ledger = os.path.join(HERE, "output", "cost_ledger.csv")
        if not os.path.isfile(ledger):
            self.fail("真实账本缺失：%s（产物必须存在，不得静默跳过）" % ledger)
        for ch in (1, 2, 8):
            ok, info = cl.check(ledger, ch, limit_chars=limit)
            self.assertTrue(ok, "ch%d 被误 block: %s" % (ch, info))
            self.assertEqual(info.get("limit"), limit)

    def test_04_demo_empty_not_blocked(self):
        limit = self.cfg["moe_scheduler"]["cost_limit_per_chapter"]
        fp = os.path.join(self.tmp, "empty.csv")
        ok, info = cl.check(fp, 1, limit_chars=limit)
        self.assertTrue(ok)

    def test_05_oversize_blocked(self):
        limit = self.cfg["moe_scheduler"]["cost_limit_per_chapter"]
        fp = os.path.join(self.tmp, "big.csv")
        cl.record_workbuddy(fp, chapter_no=1, prompt_tokens=limit + 10000,
                            credits=70, cny_per_credit=0.05)
        ok, info = cl.check(fp, 1, limit_chars=limit)
        self.assertFalse(ok)
        self.assertTrue(info.get("enabled"))
        self.assertTrue(info.get("over"))
        self.assertEqual(info.get("unit"), "tokens")

    def test_06_unset_limit_disables_gate(self):
        fp = os.path.join(self.tmp, "x.csv")
        ok, info = cl.check(fp, 1, limit_chars=0)
        self.assertTrue(ok)
        self.assertFalse(info.get("enabled"))
        self.assertIn("未配置", info.get("reason", ""))


class C098BaselineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c098_b_")
        self.cfg = json.loads(_read(os.path.join(HERE, "config.json")))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_07_absent_then_match(self):
        absent = mb.check(self.cfg, self.tmp, strict=True)
        self.assertEqual(absent["status"], "absent")
        self.assertTrue(absent["ok"])
        fp, data = mb.snapshot(self.cfg, self.tmp, name="qa")
        self.assertTrue(os.path.isfile(fp))
        matched = mb.check(self.cfg, self.tmp, strict=True)
        self.assertEqual(matched["status"], "match")
        self.assertTrue(matched["ok"])

    def test_08_changed_detected_strict_fails(self):
        mb.snapshot(self.cfg, self.tmp, name="qa")
        mutated = json.loads(json.dumps(self.cfg))
        mutated["routing_rules"] = list(mutated.get("routing_rules") or []) + [
            {"when_contains": ["__qa__"], "activate": ["E9"]}]
        res = mb.check(mutated, self.tmp, strict=True)
        self.assertFalse(res["ok"])
        self.assertIn("routing_rules", res["changed"])
        # 非 strict 不阻断
        res2 = mb.check(mutated, self.tmp, strict=False)
        self.assertTrue(res2["ok"])


class C098ObservabilityTests(unittest.TestCase):
    def test_09_expert_audit_is_read_only(self):
        # ③ 审计脚本存在且不得改 config
        audit = os.path.join(HERE, "audit_baseline_experts.py")
        self.assertTrue(os.path.isfile(audit))
        before = _read(os.path.join(HERE, "config.json"))
        import audit_baseline_experts
        audit_baseline_experts.audit()
        after = _read(os.path.join(HERE, "config.json"))
        self.assertEqual(before, after)

    def test_10_route_execution_closure_exists(self):
        # ④ 闭环模块存在且 fail-closed
        closure = os.path.join(HERE, "route_exec_closure.py")
        self.assertTrue(os.path.isfile(closure))
        import route_exec_closure as rec
        r = rec.compare(["E1", "E2"], ["E1", "E9"])
        self.assertEqual(r["missing"], ["E2"])
        self.assertEqual(r["unexpected"], ["E9"])
        self.assertFalse(r["ok"])
        r2 = rec.compare(["E1", "E2"], ["E2", "E1"])
        self.assertTrue(r2["ok"])

    def test_11_dashboard_api_backup_note(self):
        # ⑤ dashboard 显式标注热备未启用
        text = _read(os.path.join(HERE, "dashboard.py"))
        self.assertIn("workbuddy", text.lower())
        self.assertIn("热备", text)

    def test_12_ab_boundary_doc_exists(self):
        # ⑥ A/B 口径边界文档
        doc = os.path.join(HERE, "AB_口径边界.md")
        self.assertTrue(os.path.isfile(doc))
        t = _read(doc)
        self.assertIn("ab_log", t)
        self.assertIn("C 系列", t)


if __name__ == "__main__":
    unittest.main(verbosity=2)
