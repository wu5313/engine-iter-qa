# -*- coding: utf-8 -*-
"""D59：误报白名单人工落地闭环回归。

锁定：① 只接受已 rejected 且有理由的显式短语；② 工单状态变化时拒绝；
③ 多来源任一未驳回即拒绝；④ 只改 whitelist 数组、文本级最小补丁；
⑤ 幂等 + 审计；⑥ 落地后 repetition 真正放行（排除「写了不调用」）。
"""
import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.path.join(_ROOT, "engine")
for _p in (_ENGINE, _QA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import repetition  # noqa: E402
import review_queue  # noqa: E402
import whitelist_apply as wa  # noqa: E402

PHRASE = "我不会再让任何人替我决定"
CANON = "我不会再让任何人替我决定"


class T59WhitelistApply(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_d59_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.queue = os.path.join(self.tmp, "review_queue.csv")
        self.config = os.path.join(self.tmp, "config.json")
        self.audit = os.path.join(self.tmp, "audit.jsonl")
        self.cfg = {"meta": {"version": "A/2.0"},
                    "repetition": {"whitelist": [], "ngram_size": 8},
                    "baseline_experts": ["E1", "E2", "E4", "E5"]}
        self._write_cfg(self.cfg)
        self.iid = self._rejected_sample(PHRASE)

    def _read_text(self, path):
        with io.open(path, encoding="utf-8") as f:
            return f.read()

    def _load_cfg(self):
        return json.loads(self._read_text(self.config))

    def _write_cfg(self, cfg):
        with io.open(self.config, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
            f.write("\n")

    def _add(self, phrase, title="同章完全重复句"):
        finding = {"severity": "critical", "title": title,
                   "detail": "核心台词「%s」被误判" % phrase}
        row, _ = review_queue.add(self.queue, finding, chapter_no=3)
        return row["issue_id"]

    def _rejected_sample(self, phrase):
        iid = self._add(phrase)
        review_queue.transition(self.queue, iid, "rejected",
                                "人工判定：核心台词有意复现")
        return iid

    def _audit_rows(self):
        if not os.path.exists(self.audit):
            return []
        with io.open(self.audit, encoding="utf-8") as f:
            return [json.loads(l) for l in f if l.strip()]

    def test_01_apply_with_human_evidence(self):
        out = wa.apply(self.config, self.queue, [PHRASE], self.audit, "tester")
        self.assertEqual(out["applied"], [CANON])
        cfg = self._load_cfg()
        self.assertEqual(cfg["repetition"]["whitelist"], [CANON])
        rows = self._audit_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["actor"], "tester")
        self.assertEqual(rows[0]["sources"][0]["sources"][0]["issue_id"], self.iid)
        self.assertEqual(rows[0]["phrases"], [CANON])

    def test_02_idempotent_no_duplicate_audit(self):
        wa.apply(self.config, self.queue, [PHRASE], self.audit)
        out = wa.apply(self.config, self.queue, [PHRASE], self.audit)
        self.assertEqual(out["applied"], [])
        self.assertEqual(out["skipped"], [CANON])
        self.assertEqual(len(self._audit_rows()), 1)
        cfg = self._load_cfg()
        self.assertEqual(cfg["repetition"]["whitelist"], [CANON])

    def test_03_explicit_phrase_required(self):
        with self.assertRaises(wa.WhitelistError):
            wa.apply(self.config, self.queue, [], self.audit)

    def test_04_unknown_phrase_refused(self):
        with self.assertRaises(wa.WhitelistError):
            wa.apply(self.config, self.queue, ["没有证据的短语"], self.audit)
        self.assertFalse(os.path.exists(self.audit))

    def test_05_reopened_issue_refused(self):
        review_queue.transition(self.queue, self.iid, "confirmed", "复核后确认真问题")
        with self.assertRaises(wa.WhitelistError):
            wa.apply(self.config, self.queue, [PHRASE], self.audit)
        cfg = self._load_cfg()
        self.assertEqual(cfg["repetition"]["whitelist"], [])

    def test_06_empty_reason_refused(self):
        rows = review_queue.issues(self.queue)
        for r in rows:
            if r["issue_id"] == self.iid:
                r["decision"] = "   "
        with io.open(self.queue, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=review_queue.HEADER)
            w.writeheader()
            for r in rows:
                w.writerow(r)
        with self.assertRaises(wa.WhitelistError):
            wa.apply(self.config, self.queue, [PHRASE], self.audit)

    def test_07_any_unrejected_source_refuses_global_release(self):
        other = self._add(PHRASE, title="另一处同章完全重复句")
        review_queue.transition(self.queue, other, "confirmed", "另一处是真问题")
        with self.assertRaises(wa.WhitelistError):
            wa.apply(self.config, self.queue, [PHRASE], self.audit)

    def test_08_dry_run_does_not_write(self):
        before = self._read_text(self.config)
        out = wa.apply(self.config, self.queue, [PHRASE], self.audit, dry_run=True)
        self.assertEqual(out["applied"], [CANON])
        self.assertTrue(out["dry_run"])
        self.assertEqual(self._read_text(self.config), before)
        self.assertFalse(os.path.exists(self.audit))

    def test_09_bad_config_schema_fail_closed(self):
        self._write_cfg({"repetition": {"whitelist": "not a list"}})
        with self.assertRaises(wa.WhitelistError):
            wa.apply(self.config, self.queue, [PHRASE], self.audit)

    def test_10_landed_phrase_is_actually_consumed(self):
        body = "%s。%s。" % (CANON, CANON)
        self.assertEqual(len(repetition.check_text(
            body, self.config, config=self.cfg)), 1)
        wa.apply(self.config, self.queue, [PHRASE], self.audit)
        cfg = self._load_cfg()
        self.assertEqual(repetition.check_text(
            body, self.config, config=cfg), [])

    def test_11_minimal_text_patch(self):
        before = self._read_text(self.config).splitlines()
        wa.apply(self.config, self.queue, [PHRASE], self.audit)
        after = self._read_text(self.config).splitlines()
        self.assertEqual(len(before), len(after))
        diff = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
        self.assertEqual(len(diff), 1)
        self.assertIn(CANON, after[diff[0]])

    def test_12_cli_dry_run_and_fail_closed(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = _ENGINE + os.pathsep + env.get("PYTHONPATH", "")
        script = os.path.join(_ENGINE, "whitelist_apply.py")
        common = [sys.executable, script, "--queue", self.queue,
                  "--config", self.config, "--phrase", PHRASE]
        p = subprocess.run(common + ["--dry-run"], cwd=self.tmp, env=env,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["applied"], [CANON])
        bad = subprocess.run(common[:-1] + ["未确认短语"], cwd=self.tmp, env=env,
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("fail-closed", bad.stderr)


    def test_13_punctuated_candidate_lands_as_checker口径(self):
        """误报文案里的逗号不能进白名单——消费端按去标点句子精确匹配。"""
        self._rejected_sample("有计划，有步骤")
        out = wa.apply(self.config, self.queue, ["有计划，有步骤"], self.audit)
        self.assertEqual(out["applied"], ["有计划有步骤"])
        cfg = self._load_cfg()
        self.assertEqual(cfg["repetition"]["whitelist"], ["有计划有步骤"])


if __name__ == "__main__":
    unittest.main()
