# -*- coding: utf-8 -*-
"""M9 质量画像聚合增强专项回归（C106-ITER，零依赖 unittest）。

运行：python -m pytest qa_quality_profile_v2.py -q
证明四件事：
1. 聚合字段齐全，tension 真值状态仍 not_measured，但挂出 proxy_available 代理；
2. 聚合器只读 text_metrics/tension_proxy 各一次，不导入模型/网络模块；
3. 代理不产 critical、不解锁门禁，demo 回放仍为 9 findings / 4 blocks / rc=2；
4. 落盘 JSON 与 collect 返回一致，边界标注可机读。
"""
from __future__ import unicode_literals

import builtins
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import _qa_demo_replay  # noqa: E402
import quality_profile  # noqa: E402
import tension_proxy  # noqa: E402
import text_metrics  # noqa: E402

DEMO_CHAPTER = os.path.join(HERE, "demo", "chapter.md")
QG = os.path.join(HERE, "quality_gate.json")


def _read(fp):
    with io.open(fp, encoding="utf-8-sig") as f:
        return f.read()


class QualityProfileV2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_quality_profile_v2_")
        self.body = _read(DEMO_CHAPTER)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_fields_and_tension_boundary(self):
        data = quality_profile.collect(self.body, "", 8, self.tmp, self.tmp)
        for key in ("version", "chapter", "chars", "bench_percentile",
                    "tension", "rhythm", "verdict", "integration"):
            self.assertIn(key, data)

        t = data["tension"]
        self.assertEqual(t["status"], "not_measured")
        self.assertIsNone(t["curve"])
        self.assertTrue(t["proxy_available"])
        self.assertEqual(t["proxy_status"], "proxy_available")
        self.assertIn("非真值", t["note"])
        self.assertEqual(t["boundary"], tension_proxy.BOUNDARY)

        proxy = t["proxy"]
        self.assertEqual(proxy["boundary"], tension_proxy.BOUNDARY)
        self.assertEqual(proxy["chapter"], 8)
        self.assertEqual(proxy["not_100_endings"], True)
        self.assertEqual(proxy["model_calls"], 0)
        self.assertEqual(proxy["verdict"], "observation_only")
        self.assertIn("signals", proxy)
        self.assertGreaterEqual(proxy["score"], 0.0)
        self.assertLessEqual(proxy["score"], 1.0)

        self.assertEqual(data["bench_percentile"]["status"], "not_measured")
        self.assertEqual(data["rhythm"]["metrics"], text_metrics.profile(self.body))
        self.assertEqual(data["verdict"],
                         {"hold": False, "critical": 0, "warning": 0, "label": "OK"})

    def test_02_readonly_aggregation_without_model_calls(self):
        banned = ("llm", "requests", "urllib", "http", "socket", "subprocess")
        real_import = builtins.__import__

        def guarded(name, *args, **kwargs):
            if name.split(".")[0] in banned:
                raise AssertionError("聚合器不应导入 %s" % name)
            return real_import(name, *args, **kwargs)

        with mock.patch.object(quality_profile.text_metrics, "profile",
                               wraps=quality_profile.text_metrics.profile) as prof, \
                mock.patch.object(quality_profile.tension_proxy, "analyze",
                                  wraps=quality_profile.tension_proxy.analyze) as an, \
                mock.patch.object(builtins, "__import__", guarded):
            data = quality_profile.collect(self.body, "", 8, self.tmp, self.tmp)
        self.assertEqual(prof.call_count, 1)
        self.assertEqual(an.call_count, 1)
        self.assertEqual(data["tension"]["model_calls"], 0)
        self.assertEqual(data["tension"]["proxy"]["boundary"]["model_calls"], 0)
        self.assertIn("不调用模型", data["integration"])

    def test_03_gate_baseline_and_json_roundtrip(self):
        base = json.loads(_read(QG))["demo_baseline"]
        rc, findings, blocks, _report = _qa_demo_replay.replay()
        self.assertEqual((findings, blocks, rc),
                         (base["findings"], base["blocks"], base["rc"]))

        data = quality_profile.collect(self.body, "", 8, self.tmp, self.tmp,
                                       findings=[{"severity": "critical"}])
        self.assertEqual(data["verdict"]["label"], "BLOCK")
        self.assertEqual(data["verdict"]["critical"], 1)
        self.assertEqual(data["tension"]["proxy"]["verdict"], "observation_only")
        self.assertNotIn("severity", data["tension"]["proxy"])

        fp = quality_profile.write(self.tmp, data)
        with io.open(fp, encoding="utf-8") as f:
            saved = json.load(f)
        self.assertEqual(saved["tension"]["boundary"], tension_proxy.BOUNDARY)
        self.assertEqual(saved["tension"]["proxy"], data["tension"]["proxy"])
        self.assertEqual(saved["verdict"], data["verdict"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
