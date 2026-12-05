# -*- coding: utf-8 -*-
r"""C100-ITER 专项回归：30 章扩样逐章贡献度审计 + 零贡献降级。

覆盖：
  ①判据锁定（C100/30章/章节31-60/台账/噪音局限）
  ②正则含 RG、E 编号；章号去重；两套判据兼容（C099/C100）
  ③样本充分（>=30）时零贡献专家进降级候选；样本不足 fail-closed
  ④批量产物 manifest 完整（30/30 report）
  ⑤噪音局限已写入审计报告
"""
from __future__ import unicode_literals

import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import token_length_guide as tlg
import audit_expert_contribution as aec

CRITERIA = os.path.join(HERE, "c100_expert_contribution_30ch_criteria.json")


def _read(fp):
    with io.open(fp, encoding="utf-8") as f:
        return f.read()


class C100CriteriaTests(unittest.TestCase):
    def test_01_criteria_locked(self):
        c = tlg.load_criteria(CRITERIA)
        self.assertEqual(c["change_id"], "C100-ITER")
        self.assertEqual(c["sample"]["chapter_count"], 30)
        self.assertEqual(c["sample"]["chapter_numbers"], list(range(31, 61)))
        self.assertEqual(c["sample"]["ledger_dir"], "demo/ledger")
        self.assertIn("noise_limitation", c["sample"])
        self.assertEqual(c["downgrade_decision_tree"]["min_chapters_for_downgrade"], 30)
        self.assertEqual(c["criteria_hash"], tlg.compute_criteria_hash(
            {k: v for k, v in c.items() if k != "criteria_hash"}))

    def test_02_regex_includes_rg(self):
        text = u"| 🔴 拦截 | E4 | 伏笔超期 | foreshadow.csv |\n" \
               u"| 🔴 拦截 | RG | [R3] 单句 | 正文 |\n" \
               u"| 🟡 警告 | E1 | 风格词 | 正文 |\n"
        self.assertEqual(aec.ROW_RE.findall(text), ["E4", "RG", "E1"])

    def test_03_both_criteria_load(self):
        c99 = aec.load_criteria(os.path.join(HERE, "c099_cost_and_expert_criteria.json"))
        c100 = aec.load_criteria(CRITERIA)
        self.assertEqual(c99["change_id"], "C099-ITER")
        self.assertEqual(c100["change_id"], "C100-ITER")


class C100AuditLogicTests(unittest.TestCase):
    def _make_reports(self, tmp, chapters, expert_by_ch):
        """造 n 章报告：每章列出指定专家的 finding 行。"""
        for ch in chapters:
            with io.open(os.path.join(tmp, "report_C%03d.md" % ch), "w",
                         encoding="utf-8") as f:
                f.write(u"# 本章质检报告 · 第 %d 章\n\n" % ch)
                for e in expert_by_ch.get(ch, []):
                    f.write(u"| 🟡 警告 | %s | 发现 | 证据 |\n" % e)

    def test_04_sample_sufficient_downgrade_zero_only(self):
        crit = aec.load_criteria(CRITERIA)
        tmp = tempfile.mkdtemp(prefix="qa_c100_")
        try:
            # 30 章；用当前 config 的 baseline，故意让除 E1 外的专家零贡献。
            # baseline 来自 config.json（C100 后 E11 已降级移除，现为 E1/E2/E4/E5）。
            import json as _json
            cfg = _json.loads(_read(os.path.join(HERE, "config.json")))
            baseline = cfg["baseline_experts"]
            chapters = list(range(1, 31))
            experts = {ch: ["E1"] for ch in chapters}  # 只有 E1 有贡献
            self._make_reports(tmp, chapters, experts)
            rep = aec.audit(criteria=crit, root=tmp)
            self.assertTrue(rep["sample_sufficient"])
            self.assertIn("data_sufficient_apply_downgrade", rep["decision"])
            cand = sorted(rep["downgrade_candidates"])
            expected = sorted([e for e in baseline if e != "E1"])
            self.assertEqual(cand, expected)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_05_insufficient_sample_never_downgrades(self):
        crit = aec.load_criteria(CRITERIA)
        tmp = tempfile.mkdtemp(prefix="qa_c100_b_")
        try:
            self._make_reports(tmp, [1, 2], {1: ["E1"], 2: ["E2"]})
            rep = aec.audit(criteria=crit, root=tmp)
            self.assertFalse(rep["sample_sufficient"])
            self.assertEqual(rep["downgrade_candidates"], [])
            self.assertIn("fail_closed", rep["decision"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_06_audit_never_changes_config(self):
        before = _read(os.path.join(HERE, "config.json"))
        aec.audit(criteria=aec.load_criteria(CRITERIA))
        self.assertEqual(before, _read(os.path.join(HERE, "config.json")))


class C100BatchTests(unittest.TestCase):
    def test_07_batch_manifest_complete_if_present(self):
        manifest = os.path.join(HERE, "output", "c100_expert_samples",
                                "batch_manifest.json")
        if not os.path.isfile(manifest):
            self.fail("批量产物缺失：%s（产物必须存在，不得静默跳过）" % manifest)
        d = json.loads(_read(manifest))
        self.assertEqual(d["criteria_hash"], tlg.load_criteria(CRITERIA)["criteria_hash"])
        self.assertEqual(d["chapters_requested"], 30)
        self.assertEqual(d["chapters_with_report"], 30)
        self.assertTrue(d["complete"])

    def test_08_audit_report_has_noise_limitation(self):
        rep = os.path.join(HERE, "output", "c100_expert_contribution",
                           "expert_contribution_30ch.json")
        if not os.path.isfile(rep):
            self.fail("审计报告缺失：%s（产物必须存在，不得静默跳过）" % rep)
        d = json.loads(_read(rep))
        self.assertIn("台账", d.get("note", ""))
        self.assertGreaterEqual(d["independent_chapters"], 30)


if __name__ == "__main__":
    unittest.main(verbosity=2)
