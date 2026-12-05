# -*- coding: utf-8 -*-
"""D34：P3 本地三项闭环（巡检归档 / 冷库恢复 / 合并后语义回归）。"""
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

import branch_merge  # noqa: E402
import branch_scope  # noqa: E402
import inspection_archive  # noqa: E402
import llm  # noqa: E402
import merge_regression  # noqa: E402
import snapshot_restore  # noqa: E402
from _common import Project  # noqa: E402


class T34P3(unittest.TestCase):
    def setUp(self):
        self.proj = Project(name="P3测试")
        self.tmp = tempfile.mkdtemp(prefix="qa_d34_")
        self.out = os.path.join(self.tmp, "out")
        os.makedirs(self.out, exist_ok=True)
        self.archive = os.path.join(self.tmp, "archive")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        self.proj.cleanup()

    def test_01_inspection_archived_by_date(self):
        res = inspection_archive.build_and_archive(
            self.out, self.proj.ledger, 8, "daily", self.proj.dir, self.archive)
        self.assertTrue(res["applied"])
        self.assertTrue(os.path.exists(res["archive"]))
        self.assertIn(res["date"], res["archive"])
        self.assertEqual(os.path.basename(res["archive"]),
                         os.path.basename(res["source"]))
        with io.open(res["archive"], encoding="utf-8") as f:
            text = f.read()
        self.assertIn("每日巡检清单", text)
        self.assertIn("R03", text)

    def test_02_auto_adds_weekly_on_monday(self):
        weekday = inspection_archive.auto(
            self.out, self.proj.ledger, 8, self.proj.dir, self.archive,
            weekday=1, apply=False)
        monday = inspection_archive.auto(
            self.out, self.proj.ledger, 8, self.proj.dir, self.archive,
            weekday=0, apply=False)
        self.assertEqual([r["period"] for r in weekday], ["daily"])
        self.assertEqual([r["period"] for r in monday], ["daily", "weekly"])
        self.assertTrue(all(not r["applied"] for r in monday))

    def test_03_snapshot_restore_requires_apply_and_backs_up(self):
        hot = os.path.join(self.tmp, "hot")
        vd = os.path.join(hot, ".versions", "第0008章.md")
        os.makedirs(vd, exist_ok=True)
        target = os.path.join(vd, "001_manual.txt")
        with io.open(target, "w", encoding="utf-8") as f:
            f.write("current")
        cold = os.path.join(self.tmp, "cold")
        src = os.path.join(cold, "第0008章.md", "001_manual.txt")
        os.makedirs(os.path.dirname(src), exist_ok=True)
        with io.open(src, "w", encoding="utf-8") as f:
            f.write("v1-archived")
        with io.open(os.path.join(cold, "archive_log.jsonl"), "w",
                     encoding="utf-8") as f:
            f.write(json.dumps({"status": "archived", "name": "001_manual.txt",
                                "file_key": "第0008章.md", "source": target,
                                "destination": src, "timestamp": "2026-12-02T18:00:00"},
                               ensure_ascii=False) + "\n")
        preview = snapshot_restore.restore(cold, name="001_manual.txt")
        self.assertEqual(preview["count"], 1)
        self.assertEqual(preview["results"][0]["status"], "planned")
        with io.open(target, encoding="utf-8") as f:
            current = f.read()
        self.assertEqual(current, "current")
        done = snapshot_restore.restore(
            cold, name="001_manual.txt", apply=True,
            backup_dir=os.path.join(self.tmp, "bak"))
        self.assertEqual(done["results"][0]["status"], "restored")
        with io.open(target, encoding="utf-8") as f:
            archived = f.read()
        self.assertEqual(archived, "v1-archived")
        self.assertTrue(os.path.exists(src))  # 冷库副本保留
        self.assertTrue(os.path.exists(done["results"][0]["backup"]))
        self.assertTrue(os.path.exists(done["log"]))
        with io.open(done["log"], encoding="utf-8") as f:
            log_text = f.read()
        self.assertIn("restored", log_text)

    def test_04_merge_regression_package_from_confirmation(self):
        branch_scope.create(self.proj.dir, "trial", chapter=8)
        with self.assertRaises(FileNotFoundError):
            merge_regression.build(self.proj.dir, "trial", self.out, 8)
        branch_merge.plan(self.proj.dir, "trial", self.out, 8)
        state = os.path.join(self.proj.ledger, "state.csv")
        if os.path.exists(state):
            with io.open(state, "rb") as f:
                before = f.read()
        else:
            before = b""
        branch_merge.confirm(
            self.proj.dir, "trial", self.out,
            {"run_manifest.json": "保留，已复核"}, "作者")
        res = merge_regression.build(
            self.proj.dir, "trial", self.out, 8, self.proj.ledger)
        self.assertTrue(os.path.exists(res["file"]))
        self.assertIn(llm.TASK_SUBDIR, res["file"])
        self.assertFalse(res["writes_ledger"])
        with io.open(res["file"], encoding="utf-8") as f:
            text = f.read()
        self.assertIn("人工确认结论", text)
        self.assertIn("run_manifest.json", text)
        self.assertIn("境界/伤势/成长阶段", text)
        self.assertIn("merge_plan_trial.md", text)
        if os.path.exists(state):
            with io.open(state, "rb") as f:
                after = f.read()
        else:
            after = b""
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
