# -*- coding: utf-8 -*-
"""D31 P1：派生刷新、误报样本、分支隔离、模型基线、文本看板回归。"""
import io
import json
import os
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

import ab_log  # noqa: E402
import branch_scope  # noqa: E402
import dashboard  # noqa: E402
import memory_sync  # noqa: E402
import model_baseline  # noqa: E402
import moe_scheduler  # noqa: E402
import review_queue  # noqa: E402
from _common import Project  # noqa: E402


def _cfg():
    with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
        return json.load(f)


class T31P1(unittest.TestCase):
    def setUp(self):
        self.proj = Project(name="P1测试")
        self.tmp = tempfile.mkdtemp(prefix="qa_d31_")
        self.out = os.path.join(self.tmp, "out")
        os.makedirs(self.out, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        self.proj.cleanup()

    def test_01_memory_refresh_plan_and_apply(self):
        body_dir = os.path.join(self.tmp, "body")
        os.makedirs(body_dir, exist_ok=True)
        self.proj.write(os.path.join(body_dir, "第0001章_试剑.md"),
                        "剑光骤起，山风掠过。\n")
        fp = os.path.join(self.out, "memory_sync.csv")
        memory_sync.mark(fp, 8, "retrieval", "C001", "h1", "bm25_index")
        memory_sync.mark(fp, 8, "retrieval", "C001", "h1", "vector_index")
        tasks = memory_sync.plan_refresh(fp, 8)
        self.assertEqual([t["action"] for t in tasks],
                         ["rebuild_bm25", "rebuild_vector"])
        derived = os.path.join(self.out, "_derived")
        results = memory_sync.apply_refresh(fp, body_dir, self.proj.ledger,
                                            derived, 8)
        self.assertTrue(all(r["status"] == "ok" for r in results), results)
        self.assertTrue(os.path.exists(os.path.join(derived, "bm25.json")))
        self.assertTrue(os.path.exists(os.path.join(derived, "vector.json")))
        self.assertEqual(memory_sync.stale(fp, 8), [])

    def test_02_memory_refresh_manual_target_never_fabricates(self):
        fp = os.path.join(self.out, "memory_sync.csv")
        memory_sync.mark(fp, 8, "summary", "C008", "h1", "summary_cache")
        tasks = memory_sync.plan_refresh(fp, 8)
        self.assertEqual(tasks[0]["action"], "manual")
        results = memory_sync.apply_refresh(fp, "", self.proj.ledger, self.out, 8)
        self.assertEqual(results[0]["status"], "manual")
        self.assertEqual(len(memory_sync.stale(fp, 8)), 1)

    def test_03_rejected_ticket_requires_reason_and_creates_sample(self):
        fp = os.path.join(self.out, "review_queue.csv")
        finding = {"severity": "warning", "title": "固定收束句",
                   "detail": "「很短」疑似套语"}
        row, _ = review_queue.add(fp, finding, 8)
        iid = row["issue_id"]
        with self.assertRaises(ValueError):
            review_queue.transition(fp, iid, "rejected", "")
        review_queue.transition(fp, iid, "rejected", "这是人物口头禅")
        self.assertEqual(review_queue.false_positive_summary(fp, 8)["total"], 1)
        phrases = [p["phrase"] for p in review_queue.suggest_whitelist(fp, 8)]
        self.assertIn("很短", phrases)

    def test_04_branch_id_written_and_cache_scoped(self):
        branch_scope.create(self.proj.dir, "trial", chapter=8)
        for pf in (os.path.join(self.proj.dir, "project.json"),
                   os.path.join(self.proj.ledger, "project.json")):
            with open(pf, encoding="utf-8") as f:
                self.assertEqual(json.load(f).get("branch_id"), "trial")
        scoped = branch_scope.scope_dir(self.proj.dir, self.out)
        self.assertEqual(scoped, os.path.join(self.out, "branches", "trial"))
        with self.assertRaises(ValueError):
            branch_scope.assert_scoped(self.proj.dir,
                                       os.path.join(self.out, "run_manifest.json"))

    def test_05_scheduler_uses_branch_scoped_paths(self):
        branch_scope.create(self.proj.dir, "alt", chapter=8)
        result = moe_scheduler.start_run(8, "战斗", "剑光", self.proj.ledger,
                                         self.out, cfg=_cfg(),
                                         project_root=self.proj.dir)
        self.assertEqual(result["branch"], "alt")
        self.assertIn(os.path.join("branches", "alt"), result["paths"]["manifest"])
        self.assertTrue(os.path.exists(result["paths"]["manifest"]))

    def test_06_model_baseline_detects_config_change(self):
        cfg = _cfg()
        model_baseline.snapshot(cfg, self.out, "base")
        self.assertEqual(model_baseline.check(cfg, self.out)["status"], "match")
        changed = _cfg()
        changed["moe_scheduler"]["review_warn_limit"] = 999
        result = model_baseline.check(changed, self.out)
        self.assertEqual(result["status"], "changed")
        self.assertIn("moe_scheduler", result["changed"])
        self.assertFalse(result["ok"])

    def test_07_baseline_change_blocks_scheduler(self):
        cfg = _cfg()
        model_baseline.snapshot(cfg, self.out, "base")
        changed = _cfg()
        changed["moe_scheduler"]["review_warn_limit"] = 999
        result = moe_scheduler.start_run(8, "日常", "闲聊", self.proj.ledger,
                                         self.out, cfg=changed,
                                         project_root=self.proj.dir)
        self.assertEqual(result["status"], "blocked")
        self.assertIn("模型基线已变更", result.get("detail", ""))

    def test_08_ab_log_records_runs(self):
        ab_log.record(self.out, 8, config_hash="h1", decision="hold",
                      metrics={"findings": 3})
        ab_log.record(self.out, 8, config_hash="h2", decision="pass",
                      metrics={"findings": 0})
        s = ab_log.summary(self.out, 8)
        self.assertEqual(s["total"], 2)
        self.assertEqual(s["decisions"], {"hold": 1, "pass": 1})
        self.assertEqual(set(s["config_hashes"]), {"h1", "h2"})

    def test_09_finish_run_records_ab_and_false_positive_summary(self):
        findings = [{"severity": "warning", "title": "AI味", "detail": "套语偏高"}]
        fin = moe_scheduler.finish_run(8, self.out, findings, hold=True,
                                       cfg=_cfg(), project_root=self.proj.dir)
        self.assertTrue(fin["ab_run_id"])
        self.assertEqual(fin["false_positive"]["total"], 0)
        self.assertEqual(ab_log.summary(self.out, 8)["total"], 1)

    def test_10_dashboard_filters_hidden_rows(self):
        fs_header = ["编号", "表层提示", "谜底", "可见性", "埋设章", "提点章",
                     "计划回收章", "实际回收章", "关联设定", "状态"]
        self.proj.overwrite_table("foreshadow", fs_header, [
            ["F1", "旧玉佩", "真身是玉玺", "known", "3", "", "20", "", "", "未回收"],
            ["F2", "黑衣人", "主角师父", "hidden", "5", "", "30", "", "", "未回收"],
        ])
        result = dashboard.build(self.proj.ledger, self.out, chapter_no=8)
        text = self.proj.read(result["file"])
        self.assertIn("旧玉佩", text)
        self.assertNotIn("主角师父", text)
        self.assertIn("当前分支：main", text)


if __name__ == "__main__":
    unittest.main()
