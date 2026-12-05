# -*- coding: utf-8 -*-
"""D30 MoE 调度总线与 P0 资源模块回归。"""
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.environ.get("QA_ENGINE") or os.path.join(_ROOT, "engine")
for _p in (_ENGINE, _QA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import context_budget  # noqa: E402
import cost_ledger  # noqa: E402
import gate  # noqa: E402
import memory_sync  # noqa: E402
import moe_scheduler  # noqa: E402
import review_queue  # noqa: E402
import run_manifest  # noqa: E402
from _common import DEMO_CHAPTER, DEMO_LEDGER, DEMO_OUTLINE, Project, run_cli  # noqa: E402


def _cfg():
    with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
        return json.load(f)


class T30MoEScheduler(unittest.TestCase):
    def setUp(self):
        self.proj = Project(name="MoE调度测试")
        self.tmp = tempfile.mkdtemp(prefix="qa_d30_")
        self.out = os.path.join(self.tmp, "out")
        os.makedirs(self.out, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        self.proj.cleanup()

    def test_01_gate_plan_keeps_route_contract(self):
        g = gate.Gate(os.path.join(_ENGINE, "config.json"), self.proj.ledger)
        outline = "三年后出关，生死斗"
        body = "闭关三年，今日出关。"
        base, routed, gen, log, hit_base = g.route(outline, body)
        plan = g.plan(outline, body, chapter_no=8, ledger_dir=self.proj.ledger)
        self.assertEqual(plan["experts"]["baseline"], base)
        self.assertEqual(plan["experts"]["routed"], routed)
        self.assertEqual(plan["generation"]["expert"], gen or "")
        self.assertEqual(plan["routing"]["hit_log"], log)
        self.assertEqual(plan["experts"]["hit_baseline"], hit_base)
        self.assertTrue(plan["key"])
        self.assertIn("review_queue", plan["order"])

    def test_02_build_plan_reads_resource_config(self):
        cfg = _cfg()
        cfg["moe_scheduler"]["review_warn_limit"] = 7
        cfg["moe_scheduler"]["cost_limit_per_chapter"] = 999
        plan = moe_scheduler.build_plan(8, "战斗", "刀光", self.proj.ledger,
                                        cfg=cfg)
        self.assertEqual(plan["resources"]["review_warn_limit"], 7)
        self.assertEqual(plan["resources"]["cost_limit_per_chapter"], 999)
        self.assertTrue(plan["scheduler"]["enabled"])

    def test_03_manifest_idempotent_states(self):
        fp = os.path.join(self.tmp, "manifest.json")
        a1, _, _ = run_manifest.begin(fp, 8, "key-1")
        a2, _, _ = run_manifest.begin(fp, 8, "key-1")
        run_manifest.finish(fp, 8, run_manifest.DONE)
        a3, _, _ = run_manifest.begin(fp, 8, "key-1")
        a4, _, _ = run_manifest.begin(fp, 8, "key-2")
        self.assertEqual([a1, a2, a3, a4], ["new", "resume", "duplicate", "new"])

    def test_04_context_budget_fail_closed_and_degrade(self):
        hard = context_budget.report([("正文", 100, True)], limit_chars=50,
                                     reserve_ratio=0.0)
        self.assertTrue(hard["fail_closed"])
        self.assertIn("正文", hard["fail_closed_sections"])
        soft = context_budget.report([("检索召回", 200, False)], limit_chars=100,
                                     reserve_ratio=0.0)
        self.assertFalse(soft["fail_closed"])
        self.assertEqual(soft["actions"][0]["action"], "drop_retrieval")

    def test_05_cost_ledger_summary_and_check(self):
        fp = os.path.join(self.tmp, "cost.csv")
        cost_ledger.append(fp, 8, "scheduler.plan", chars_in=100, chars_out=20)
        cost_ledger.append(fp, 8, "experts", chars_in=80, chars_out=10)
        s = cost_ledger.summary(fp, 8)
        self.assertEqual(s["records"], 2)
        self.assertEqual(s["chars_in"], 180)
        ok, info = cost_ledger.check(fp, 8, 250)
        self.assertTrue(ok)
        self.assertEqual(info["used_chars"], 210)
        ok2, _ = cost_ledger.check(fp, 8, 100)
        self.assertFalse(ok2)

    def test_06_memory_sync_rejects_fact_fields(self):
        fp = os.path.join(self.tmp, "memory.csv")
        with self.assertRaises(ValueError):
            memory_sync.mark(fp, 8, "state", "林枫", "abc", "境界")
        memory_sync.mark(fp, 8, "retrieval", "C007", "abc", "bm25_index")
        self.assertEqual(len(memory_sync.stale(fp, 8)), 1)
        memory_sync.mark_synced(fp, 8, "retrieval", "C007", "bm25_index")
        self.assertEqual(len(memory_sync.stale(fp, 8)), 0)
        self.assertEqual(memory_sync.summarize(fp, 8)["fresh"], 1)

    def test_07_review_queue_idempotent_transition(self):
        fp = os.path.join(self.tmp, "review.csv")
        finding = {"severity": "warning", "title": "钩子弱", "detail": "章末未闭环"}
        _, created1 = review_queue.add(fp, finding, 8)
        _, created2 = review_queue.add(fp, finding, 8)
        self.assertTrue(created1)
        self.assertFalse(created2)
        rows = review_queue.summary(fp, 8)
        self.assertEqual(rows["open"], 1)
        self.assertEqual(rows["P2"], 1)
        iid = review_queue.issue_id(8, finding["title"], finding["detail"])
        review_queue.transition(fp, iid, "closed", "人工确认无需修改")
        self.assertEqual(review_queue.summary(fp, 8)["closed"], 1)

    def test_08_start_run_registers_without_touching_body(self):
        body = "他握住剑柄，山风掠过。\n"
        outline = "### 第 8 章 战斗\n\n对决开始。"
        before = body
        result = moe_scheduler.start_run(8, outline, body, self.proj.ledger,
                                         self.out, cfg=_cfg())
        self.assertEqual(result["status"], "new")
        self.assertTrue(os.path.exists(os.path.join(self.out, "run_manifest.json")))
        self.assertTrue(os.path.exists(os.path.join(self.out, "cost_ledger.csv")))
        self.assertEqual(body, before)
        self.assertIn("experts", result["plan"])

    def test_09_finish_run_creates_review_from_findings(self):
        findings = [
            {"severity": "critical", "title": "字数不足", "detail": "低于预算"},
            {"severity": "warning", "title": "句长偏短", "detail": "p50=12"},
            {"severity": "info", "title": "提示", "detail": "不计工单"},
        ]
        fin = moe_scheduler.finish_run(8, self.out, findings, hold=True, cfg=_cfg())
        self.assertEqual(fin["issues_added"], 2)
        self.assertEqual(fin["review"]["open"], 2)
        self.assertEqual(fin["review"]["P0"], 1)
        self.assertEqual(fin["review"]["P2"], 1)
        rec = run_manifest.status(os.path.join(self.out, "run_manifest.json"), 8)
        self.assertEqual(rec["status"], "done")
        self.assertIn("hold=True", "".join(rec["notes"]))

    def test_10_pipeline_integration_keeps_demo_baseline(self):
        rc, so, _ = run_cli("run_pipeline.py", [
            "--chapter", DEMO_CHAPTER, "--outline", DEMO_OUTLINE,
            "--chapter-no", 8, "--ledger-dir", DEMO_LEDGER, "--out", self.out])
        self.assertEqual(rc, 2)
        m = re.search(r"产生发现\s+(\d+)\s+条", so)
        self.assertIsNotNone(m, so)
        self.assertEqual(int(m.group(1)), 8)
        self.assertIn("[HOLD]", so)
        self.assertTrue(os.path.exists(os.path.join(self.out, "run_manifest.json")))
        self.assertTrue(os.path.exists(os.path.join(self.out, "review_queue.csv")))


if __name__ == "__main__":
    unittest.main()
