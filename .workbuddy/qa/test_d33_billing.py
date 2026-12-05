# -*- coding: utf-8 -*-
"""D33：WorkBuddy + 外部 API 合并账单回归。

验收口径：
- API 有 usage → 精确 token 与金额；无 usage → 金额 0，不伪造账单。
- WorkBuddy 无真实 token → chars/token→估算积分，按 元/积分 折算（10 元 200 积分 = 0.05），status=proxy，按 hash 幂等。
- 报告同时显示 proxy 与 api_usage，模块汇总按输入/输出 token、积分、金额分列。
"""
import io
import json
import math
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

import config_check  # noqa: E402
import cost_ledger  # noqa: E402
import llm  # noqa: E402


def _cfg():
    with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
        return json.load(f)


class T33Billing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_d33_")
        self.out = os.path.join(self.tmp, "out")
        self.task_dir = os.path.join(self.out, llm.TASK_SUBDIR)
        os.makedirs(self.task_dir, exist_ok=True)
        self.ledger = os.path.join(self.out, "cost_ledger.csv")
        self.cfg = _cfg()
        self.cfg["workbuddy_billing"].update({
            "enabled": True,
            "currency": "CNY",
            "cny_per_credit": 0.05,
            "credits_per_1k_tokens": 1.0,
            "prompt_chars_per_token": 2.0,
            "completion_chars_per_token": 2.0,
            "result_suffix": ".result.md",
        })

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_workbuddy_row_marked_proxy_and_priced(self):
        cost_ledger.record_workbuddy(
            self.ledger, chapter_no=8, module="workbuddy.task",
            prompt_tokens=100, completion_tokens=50,
            credits=40, cny_per_credit=0.05,
            currency="CNY", note="input=task_C008_E3.md;sha=abc123")
        rows = cost_ledger.rows(self.ledger, 8)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["status"], "proxy")
        self.assertEqual(r["model"], "workbuddy")
        self.assertEqual(int(r["credits"]), 40)
        self.assertIn("proxy_workbuddy", r["note"])
        self.assertIn("currency=CNY", r["note"])
        self.assertIn("credits=40", r["note"])
        self.assertAlmostEqual(float(r["cost_estimate"]), 2.0, places=6)
        self.assertTrue(cost_ledger.has_note(
            self.ledger, "workbuddy.task", "sha=abc123"))
        self.assertFalse(cost_ledger.has_note(
            self.ledger, "workbuddy.task", "sha=missing"))

    def test_02_api_usage_missing_is_zero_not_fabricated(self):
        cost_ledger.record_usage(
            self.ledger, 8, "light", "m", usage={},
            prompt_price=0.001, completion_price=0.002)
        cost_ledger.record_usage(
            self.ledger, 8, "light", "m",
            usage={"prompt_tokens": 1000, "completion_tokens": 500},
            prompt_price=0.001, completion_price=0.002)
        s = cost_ledger.summary(self.ledger, 8)
        self.assertEqual(s["total_tokens"], 1500)
        self.assertAlmostEqual(s["cost_estimate"], 0.002, places=6)
        self.assertEqual(s["statuses"]["usage_not_reported"], 1)
        self.assertEqual(s["statuses"]["ok"], 1)
        missing = [r for r in cost_ledger.rows(self.ledger, 8)
                   if r["status"] == "usage_not_reported"]
        self.assertEqual(float(missing[0]["cost_estimate"]), 0.0)

    def test_03_llm_chat_records_exact_and_missing_usage(self):
        cfg = _cfg()
        cfg["meta"]["mode"] = "api"
        cfg["model_tiers"]["light"] = {
            "base_url": "https://example.invalid/v1", "api_key": "k",
            "model": "m", "max_context_tokens": 1000,
            "prompt_price_per_1k": 0.001, "completion_price_per_1k": 0.002}
        payloads = [
            {"choices": [{"message": {"content": "ok1"}}]},
            {"choices": [{"message": {"content": "ok2"}}],
             "usage": {"prompt_tokens": 200, "completion_tokens": 100}},
        ]
        responses = []
        for p in payloads:
            class Resp(object):
                def __init__(self_inner, payload):
                    self_inner.payload = payload

                def read(self_inner):
                    return json.dumps(self_inner.payload).encode("utf-8")
            responses.append(Resp(p))
        client = llm.LLMClient(cfg, out_dir=self.out)
        with mock.patch.object(llm.urllib.request, "urlopen",
                               side_effect=responses):
            self.assertEqual(client.chat("light", "s", "u", chapter_no=9), "ok1")
            self.assertEqual(client.chat("light", "s", "u", chapter_no=9), "ok2")
        rows = cost_ledger.rows(self.ledger, 9)
        self.assertEqual(len(rows), 2)
        missing = [r for r in rows if r["status"] == "usage_not_reported"][0]
        exact = [r for r in rows if r["status"] == "ok"][0]
        self.assertEqual(float(missing["cost_estimate"]), 0.0)
        self.assertEqual(int(exact["total_tokens"]), 300)
        self.assertAlmostEqual(float(exact["cost_estimate"]), 0.0004, places=6)

    def test_04_workbuddy_task_records_input_proxy_once(self):
        client = llm.LLMClient(self.cfg, out_dir=self.out)
        ctx = {"chapter_no": 8, "outline": "章纲"}
        fp = client.workbuddy_task("E3", "时间线专家", "检查%s", {"a": 1},
                                   "正文" * 100, ctx)
        self.assertTrue(os.path.exists(fp))
        with io.open(fp, encoding="utf-8") as f:
            text = f.read()
        rows = [r for r in cost_ledger.rows(self.ledger, 8)
                if r["module"] == "workbuddy.task"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "proxy")
        pt = int(math.ceil(len(text) / 2.0))
        self.assertEqual(int(rows[0]["total_tokens"]), pt)
        self.assertEqual(int(rows[0]["credits"]), int(math.ceil(pt / 1000.0)))
        self.assertAlmostEqual(float(rows[0]["cost_estimate"]),
                               int(math.ceil(pt / 1000.0)) * 0.05, places=6)
        self.assertIn(os.path.basename(fp), rows[0]["note"])
        client.workbuddy_task("E3", "时间线专家", "检查%s", {"a": 1},
                              "正文" * 100, ctx)
        rows2 = [r for r in cost_ledger.rows(self.ledger, 8)
                 if r["module"] == "workbuddy.task"]
        self.assertEqual(len(rows2), 1)

    def test_05_result_scan_records_output_and_is_idempotent(self):
        fp = os.path.join(self.task_dir, "task_C008_E3.result.md")
        with io.open(fp, "w", encoding="utf-8") as f:
            f.write('[{"severity":"info","title":"ok"}]')
        with io.open(fp, encoding="utf-8") as f:
            text = f.read()
        first = llm.record_workbuddy_results(self.out, self.cfg, 8)
        self.assertEqual(first["recorded"], 1)
        self.assertEqual(first["files"], ["task_C008_E3.result.md"])
        rows = [r for r in cost_ledger.rows(self.ledger, 8)
                if r["module"] == "workbuddy.result"]
        self.assertEqual(len(rows), 1)
        ct = int(math.ceil(len(text) / 2.0))
        self.assertEqual(int(rows[0]["completion_tokens"]), ct)
        self.assertEqual(int(rows[0]["credits"]), int(math.ceil(ct / 1000.0)))
        self.assertEqual(int(rows[0]["prompt_tokens"]), 0)
        second = llm.record_workbuddy_results(self.out, self.cfg, 8)
        self.assertEqual(second["recorded"], 0)
        self.assertEqual(second["skipped"], 1)
        fp2 = os.path.join(self.task_dir, "task_C009_E3.result.md")
        with io.open(fp2, "w", encoding="utf-8") as f:
            f.write("[]")
        scoped = llm.record_workbuddy_results(self.out, self.cfg, 8)
        self.assertEqual(scoped["recorded"], 0)
        all_chapters = llm.record_workbuddy_results(self.out, self.cfg)
        self.assertEqual(all_chapters["recorded"], 1)

    def test_06_report_splits_workbuddy_and_api(self):
        cost_ledger.record_workbuddy(
            self.ledger, chapter_no=8, module="workbuddy.task",
            prompt_tokens=100, credits=2, cny_per_credit=0.05,
            currency="CNY", note="input=t.md;sha=a")
        cost_ledger.record_workbuddy(
            self.ledger, chapter_no=8, module="workbuddy.result",
            completion_tokens=50, credits=1, cny_per_credit=0.05,
            currency="CNY", note="result=t.result.md;sha=b")
        cost_ledger.record_usage(
            self.ledger, chapter_no=8, model="m",
            usage={"prompt_tokens": 10, "completion_tokens": 5},
            prompt_price=0.001, completion_price=0.002)
        cost_ledger.record_usage(
            self.ledger, chapter_no=8, model="m", usage={})
        fp, s = cost_ledger.report(self.out, 8)
        with io.open(fp, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("WorkBuddy proxy", text)
        self.assertIn("usage_not_reported", text)
        self.assertIn("workbuddy.task", text)
        self.assertIn("workbuddy.result", text)
        self.assertIn("api.chat", text)
        self.assertEqual(s["statuses"]["proxy"], 2)
        self.assertEqual(s["credits"], 3)
        self.assertAlmostEqual(s["cost_estimate"], 0.15002, places=6)
        self.assertGreater(s["modules"]["workbuddy.task"]["prompt_tokens"], 0)
        self.assertGreater(s["modules"]["workbuddy.result"]["completion_tokens"], 0)

    def test_07_config_keys_are_consumed(self):
        self.assertIn("workbuddy_billing", self.cfg)
        for key in ("enabled", "currency", "cny_per_credit",
                    "credits_per_1k_tokens", "prompt_chars_per_token",
                    "completion_chars_per_token", "result_suffix"):
            self.assertIn(key, self.cfg["workbuddy_billing"])
        dead = [r for r in config_check.audit(_ENGINE) if not r["used"]]
        self.assertEqual(dead, [])


if __name__ == "__main__":
    unittest.main()
