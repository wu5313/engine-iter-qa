# -*- coding: utf-8 -*-
"""C113-ITER UAT 证据一致性专项（零依赖，明确 supersedes C112）。

覆盖：判据哈希、C112 历史判据未篡改、签字行独立解析、文档诚实口径、
稳定工件哈希与代理语义指纹、画像带、UAT-4 客观证据、UAT-5 代理边界、只读落盘。运行：
python -m pytest qa_uat_evidence_consistency.py -q
"""
from __future__ import unicode_literals

import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import uat_evidence_consistency as ue  # noqa: E402

WATCHED = [
    "uat/UAT_PLAN.md",
    "uat/候选画像认领清单.md",
    "output/uat_prepared/uat_prepared.json",
    "output/uat_prepared_with_profile/uat_prepared.json",
    "output/uat_proxy/uat_proxy_report.json",
]


class UatEvidenceConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_uat_evidence_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _read(self, rel):
        with open(os.path.join(HERE, rel), encoding="utf-8") as f:
            return f.read()

    def _watched_hashes(self):
        return {p: ue.sha256_file(os.path.join(HERE, p)) for p in WATCHED}

    def test_01_criteria_hash_locked(self):
        self.assertEqual(ue.sha256_file(ue.DEFAULT_CRITERIA),
                         ue.EXPECTED_CRITERIA_SHA256)
        criteria = ue.load_json(ue.DEFAULT_CRITERIA)
        self.assertEqual(criteria["change_id"], "C113-ITER")
        self.assertEqual(criteria["status"], "locked_before_running")
        self.assertEqual(criteria["supersedes"], "C112-ITER")
        # C112 历史判据保留原字节，不因 supersede 回改。
        self.assertEqual(ue.sha256_file(os.path.join(
            HERE, "c112_uat_evidence_consistency_criteria.json")),
            "3a14be7a50f751adc6fbd8b0bed809c1f7ef8ce18d33335ad4d57e8d7681c7da")

    def test_02_dry_run_all_checks_pass(self):
        report = ue.check_all()
        self.assertTrue(report["ok"])
        self.assertEqual(report["verdict"], "EVIDENCE_CONSISTENT_V2")
        self.assertEqual(report["counts"]["failed"], 0)
        self.assertEqual(report["counts"]["total"], 37)
        self.assertTrue(report["boundary"]["does_not_change_gate"])
        self.assertTrue(report["boundary"]["supersedes_c112"])
        self.assertEqual(report["boundary"]["local_model_calls"], 0)

    def test_03_signature_rows_independently_parsed(self):
        plan = self._read("uat/UAT_PLAN.md")
        rows = ue.parse_sign_table(plan, {"UAT-1", "UAT-2", "UAT-3", "UAT-4", "UAT-5"})
        self.assertEqual(sorted(rows), ["UAT-1", "UAT-2", "UAT-3", "UAT-4", "UAT-5"])
        for sid, row in rows.items():
            self.assertEqual(row["signer"], "吴猛")
            self.assertEqual(row["date"], "2026-12-5")
        self.assertEqual(rows["UAT-1"]["exit"], "0")
        for sid in ("UAT-2", "UAT-3", "UAT-4", "UAT-5"):
            self.assertEqual(rows[sid]["exit"], "2")
        self.assertIn("检测不完整", rows["UAT-5"]["conclusion"])

    def test_04_documents_honest_wording_and_checkbox_trail(self):
        plan = self._read("uat/UAT_PLAN.md")
        claim = self._read("uat/候选画像认领清单.md")
        self.assertIn("UAT 需求符合性以签字栏为准", plan)
        self.assertNotIn("仓库无作者实测画像", plan)
        self.assertNotIn("|  |  |  |  |", plan)
        self.assertNotIn("签字日期待本人填", claim)
        self.assertIn("☑ 是", claim)
        self.assertIn("代填形式标记", claim)
        parsed = ue.parse_claim_table(claim)
        self.assertEqual(parsed["signer"], "吴猛")
        self.assertEqual(parsed["date"], "2026-12-5")
        self.assertIn("大奉打更人", parsed["path"])

    def test_05_locked_artifact_hashes_unchanged(self):
        criteria = ue.load_json(ue.DEFAULT_CRITERIA)
        locked = criteria["locked_artifacts"]
        for rel, expected in locked.items():
            if rel in ("external_profile", "proxy_semantic"):
                continue
            self.assertEqual(ue.sha256_file(os.path.join(HERE, rel)), expected)
        ext = locked["external_profile"]
        self.assertEqual(ue.sha256_file(ext["path"]), ext["sha256"])
        proxy_cfg = locked["proxy_semantic"]
        self.assertEqual(ue.proxy_semantic_sha256(os.path.join(
            HERE, proxy_cfg["path"])), proxy_cfg["sha256"])

    def test_06_uat4_evidence_from_with_profile_artifact(self):
        report = ue.check_all()
        u4 = next(c for c in report["checks"]
                  if c["name"] == "with_profile_evidence:UAT-4")
        self.assertTrue(u4["ok"])
        data = ue.load_json(os.path.join(
            HERE, "output/uat_prepared_with_profile/uat_prepared.json"))
        s = [x for x in data["scenarios"] if x["id"] == "UAT-4"][0]
        self.assertEqual(s["exit"], 2)
        self.assertTrue(any("[R13] 句长 CV 越界" in e for e in s["evidence"]))
        self.assertTrue(any("目标来自 style_profile.sentence_cv" in e
                            for e in s["evidence"]))

    def test_07_uat5_proxy_not_cli_e2e(self):
        report = ue.check_all()
        u5 = next(c for c in report["checks"]
                  if c["name"] == "proxy_evidence:UAT-5")
        self.assertTrue(u5["ok"])
        data = ue.load_json(os.path.join(
            HERE, "output/uat_proxy/uat_proxy_report.json"))
        self.assertEqual(data["status"], "developer_proxy_not_user_uat")
        s = [x for x in data["scenarios"] if x.get("id") == "UAT-5"][0]
        self.assertEqual(s["exit"], 2)
        self.assertEqual(s["mode"], "developer_module_fault_injection_proxy")
        self.assertEqual(s["proxy_result"], "criteria_matched")
        self.assertIn("结论不可作为发布依据", s["report_excerpt"])

    def test_08_run_writes_report_without_source_mutation(self):
        before = self._watched_hashes()
        out = os.path.join(self.tmp, "uat_evidence_report.json")
        rc = ue.main(["--out", out])
        self.assertEqual(rc, 0)
        self.assertTrue(os.path.isfile(out))
        with open(out, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["verdict"], "EVIDENCE_CONSISTENT_V2")
        self.assertEqual(self._watched_hashes(), before)

    def test_09_dry_run_does_not_write_default_report(self):
        default = os.path.join(HERE, "output/uat_evidence/uat_evidence_report.json")
        existed = os.path.isfile(default)
        before = ue.sha256_file(default) if existed else ""
        rc = ue.main(["--dry-run"])
        self.assertEqual(rc, 0)
        self.assertEqual(os.path.isfile(default), existed)
        self.assertEqual(ue.sha256_file(default), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
