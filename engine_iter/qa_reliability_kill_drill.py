# -*- coding: utf-8 -*-
"""C114-ITER 真实进程 kill 演练专项（零依赖）。

覆盖判据哈希、预检、子进程存活时 kill、报告/台账/锁残留、同命令重跑恢复。
运行：python -m pytest qa_reliability_kill_drill.py -q
"""
from __future__ import unicode_literals

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import reliability_kill_drill as rkd  # noqa: E402


class ReliabilityKillDrillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = rkd.check_all(perform_kill=True)
        cls.by_name = {c["name"]: c for c in cls.report["checks"]}

    def test_01_criteria_hash_locked(self):
        self.assertEqual(rkd.sha256_file(rkd.DEFAULT_CRITERIA),
                         rkd.EXPECTED_CRITERIA_SHA256)

    def test_02_dry_run_precheck_passes(self):
        dry = rkd.check_all(perform_kill=False)
        self.assertTrue(dry["ok"])
        self.assertEqual(dry["counts"]["total"], 4)
        self.assertFalse(dry["kill_performed"])

    def test_03_full_drill_passes(self):
        self.assertTrue(self.report["ok"])
        self.assertEqual(self.report["verdict"],
                         "FOUR_DIMENSIONS_CONFIRMED_PENDING_SIGNATURE")
        self.assertEqual(self.report["counts"]["total"], 11)
        self.assertTrue(self.report["kill_performed"])
        self.assertTrue(self.report["boundary"]["temporary_workspace_only"])
        self.assertEqual(self.report["boundary"]["local_model_calls"], 0)

    def test_04_child_killed_while_alive(self):
        self.assertTrue(self.by_name["child_alive_before_kill"]["ok"])
        self.assertTrue(self.by_name["child_exit_nonzero"]["ok"])
        self.assertIn("returncode", self.by_name["child_exit_nonzero"]["detail"])

    def test_05_no_partial_report_or_ledger_pollution(self):
        self.assertTrue(self.by_name["no_final_report_after_kill"]["ok"])
        self.assertTrue(self.by_name["ledger_unchanged_after_kill"]["ok"])
        self.assertTrue(self.by_name["no_lock_or_tmp_residue"]["ok"])

    def test_06_rerun_restores_demo_baseline(self):
        self.assertTrue(self.by_name["rerun_demo_baseline"]["ok"])
        self.assertTrue(self.by_name["rerun_report_conclusion"]["ok"])
        self.assertIn("rc=2", self.by_name["rerun_demo_baseline"]["detail"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
