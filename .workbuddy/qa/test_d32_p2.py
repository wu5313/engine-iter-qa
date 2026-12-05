# -*- coding: utf-8 -*-
"""D32 P2：快照归档、巡检、分支合并、token 成本、多模型热备回归。"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.environ.get("QA_ENGINE") or os.path.join(_ROOT, "engine")
for _p in (_ENGINE, _QA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import branch_merge  # noqa: E402
import branch_scope  # noqa: E402
import cost_ledger  # noqa: E402
import inspection  # noqa: E402
import llm  # noqa: E402
import model_router  # noqa: E402
import review_queue  # noqa: E402
import run_manifest  # noqa: E402
import snapshot_policy  # noqa: E402
from _common import Project  # noqa: E402


def _cfg():
    with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
        return json.load(f)


class T32P2(unittest.TestCase):
    def setUp(self):
        self.proj = Project(name="P2测试")
        self.tmp = tempfile.mkdtemp(prefix="qa_d32_")
        self.out = os.path.join(self.tmp, "out")
        os.makedirs(self.out, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        self.proj.cleanup()

    def test_01_snapshot_archive_keeps_recent_and_permanent(self):
        root = self.tmp
        vd = os.path.join(root, ".versions", "第0008章.md")
        os.makedirs(vd, exist_ok=True)
        for n in range(1, 7):
            label = "节点" if n == 2 else "manual"
            with open(os.path.join(vd, "%03d_%s.txt" % (n, label)),
                      "w", encoding="utf-8") as f:
                f.write("v%d" % n)
        pr = snapshot_policy.plan(root, keep_recent=2)
        archived_names = [x["name"] for x in pr["entries"]]
        self.assertEqual(archived_names, ["001_manual.txt", "003_manual.txt",
                                          "004_manual.txt"])
        res = snapshot_policy.archive(root, pr, apply=True)
        self.assertTrue(all(r["status"] == "archived" for r in res["results"]))
        self.assertFalse(os.path.exists(os.path.join(vd, "001_manual.txt")))
        self.assertTrue(os.path.exists(os.path.join(
            res["cold_root"], "第0008章.md", "001_manual.txt")))
        self.assertTrue(os.path.exists(os.path.join(vd, "002_节点.txt")))
        self.assertTrue(os.path.exists(os.path.join(res["log"])))

    def test_02_inspection_reports_risk_codes(self):
        run_manifest.begin(os.path.join(self.out, "run_manifest.json"), 8, "k1")
        run_manifest.finish(os.path.join(self.out, "run_manifest.json"), 8,
                            run_manifest.FAILED)
        cost_ledger.append(os.path.join(self.out, "cost_ledger.csv"), 8,
                           "experts", chars_in=50, chars_out=10)
        daily = inspection.build(self.out, self.proj.ledger, 8, "daily",
                                 self.proj.dir)
        text = self.proj.read(daily["file"])
        self.assertIn("R03", text)
        self.assertIn("R02", text)
        self.assertIn("每日巡检清单", text)
        weekly = inspection.build(self.out, self.proj.ledger, 8, "weekly",
                                  self.proj.dir)
        self.assertIn("周度复盘", self.proj.read(weekly["file"]))

    def test_03_branch_merge_plan_and_confirm_do_not_write_ledger(self):
        state = os.path.join(self.proj.ledger, "state.csv")
        if os.path.exists(state):
            with open(state, "rb") as f:
                before = f.read()
        else:
            before = b""
        branch_scope.create(self.proj.dir, "trial", chapter=8)
        plan = branch_merge.plan(self.proj.dir, "trial", self.out, 8)
        self.assertIn("禁止自动写回八表事实字段", self.proj.read(plan["file"]))
        fp, payload = branch_merge.confirm(self.proj.dir, "trial", self.out,
                                           {"run_manifest.json": "保留"}, "作者")
        self.assertFalse(payload["writes_ledger"])
        self.assertTrue(os.path.exists(fp))
        if os.path.exists(state):
            with open(state, "rb") as f:
                after = f.read()
        else:
            after = b""
        self.assertEqual(before, after)

    def test_04_cost_ledger_records_exact_tokens(self):
        fp = os.path.join(self.out, "cost_ledger.csv")
        cost_ledger.record_usage(fp, 8, "light", "m1",
                                 usage={"prompt_tokens": 1000,
                                        "completion_tokens": 500},
                                 prompt_price=0.001, completion_price=0.002)
        s = cost_ledger.summary(fp, 8)
        self.assertEqual(s["prompt_tokens"], 1000)
        self.assertEqual(s["completion_tokens"], 500)
        self.assertEqual(s["total_tokens"], 1500)
        self.assertAlmostEqual(s["cost_estimate"], 0.002, places=6)
        ok, info = cost_ledger.check(fp, 8, 2000)
        self.assertTrue(ok)
        self.assertEqual(info["unit"], "tokens")

    def test_05_llm_chat_records_api_usage(self):
        cfg = _cfg()
        cfg["meta"]["mode"] = "api"
        cfg["model_tiers"]["light"] = {
            "base_url": "https://example.invalid/v1", "api_key": "k",
            "model": "m", "max_context_tokens": 1000,
            "prompt_price_per_1k": 0.001, "completion_price_per_1k": 0.002}
        payload = {"choices": [{"message": {"content": "ok"}}],
                   "usage": {"prompt_tokens": 200, "completion_tokens": 100}}
        class Resp(object):
            def read(self_inner):
                return json.dumps(payload).encode("utf-8")
        with mock.patch.object(llm.urllib.request, "urlopen", return_value=Resp()):
            client = llm.LLMClient(cfg, out_dir=self.out)
            out = client.chat("light", "sys", "user", chapter_no=9)
        self.assertEqual(out, "ok")
        s = cost_ledger.summary(os.path.join(self.out, "cost_ledger.csv"), 9)
        self.assertEqual(s["total_tokens"], 300)
        self.assertAlmostEqual(s["cost_estimate"], 0.0004, places=6)

    def test_06_model_router_plan_respects_mode_and_backups(self):
        cfg = _cfg()
        work = model_router.plan(cfg, "standard")
        self.assertEqual(work["mode"], "workbuddy")
        self.assertTrue(all(c["status"] == "workbuddy_mode"
                            for c in work["candidates"]))
        api = _cfg()
        api["meta"]["mode"] = "api"
        api["model_tiers"]["light"]["base_url"] = "https://example.invalid/v1"
        api["model_tiers"]["light"]["api_key"] = "k"
        pr = model_router.plan(api, "light")
        self.assertEqual(pr["candidates"][0]["status"], "ready")
        self.assertEqual(pr["candidates"][1]["tier"], "standard")
        self.assertNotEqual(pr["candidates"][1]["status"], "ready")
        model_router.record_health(self.out, "light", "ok")
        self.assertTrue(os.path.exists(os.path.join(self.out, "model_health.csv")))

    def test_07_model_router_failover_with_mock(self):
        cfg = _cfg()
        cfg["meta"]["mode"] = "api"
        cfg["model_tiers"]["light"] = {
            "base_url": "https://example.invalid/v1", "api_key": "k",
            "model": "m", "max_context_tokens": 1000}
        cfg["model_tiers"]["standard"] = {
            "base_url": "https://example2.invalid/v1", "api_key": "k",
            "model": "m2", "max_context_tokens": 1000}
        with mock.patch.object(llm.LLMClient, "chat",
                               side_effect=[None, "backup-ok"]):
            out = model_router.chat_with_failover(
                cfg, "light", "sys", "user", out_dir=self.out, chapter_no=8)
        self.assertIsNotNone(out)
        self.assertEqual(out["tier"], "standard")
        self.assertEqual(out["content"], "backup-ok")


if __name__ == "__main__":
    unittest.main()
