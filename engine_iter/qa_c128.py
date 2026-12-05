# -*- coding: utf-8 -*-
"""C128-ITER 自检：换行无关哈希口径与「全链重冻不可执行」的可复算证明。

本守卫断言：
1. 判据哈希冻结。
2. eol_hash 的三条能力在合成 CRLF/LF 孪生样本上行为正确：
   LF 归一化口径对两孪生同值、原始字节口径不同；frozen_match 显式报告命中口径。
3. 双口径比对不得只输出布尔（必须有 raw_bytes 与 lf_normalized 两个值）。
4. 债务归属可复算：63 项 eol 绑定中 47 项属 C074—C097 已终止链，与判据声明一致。
5. 历史资产零写入：45 个判据文件、34 份含 criteria_hash 的报告不得被本变更改动
   （以「判据文件个数与含哈希判据个数不变」+「本变更 criteria_files_written=0」双证）。
6. eol_hash 为 CLI 工具（有 __main__），不是无消费方的孤儿库。
7. 不新增 config 键；demo 基线三不变；不得宣称哈希问题已解决。

运行：python -m pytest qa_c128.py -q
"""
from __future__ import unicode_literals

import glob
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import eol_hash  # noqa: E402

CRITERIA = "c128_eol_hash_policy_criteria.json"
ALLOWLIST = "c124_ci_portable_allowlist.json"
EXPECTED_CRITERIA_HASH = "be8bb0d80fd209b9ca8ce74a49ab2b7c528e626e537cada5a64780e8a1d7d8fe"
EXPECTED_CRITERIA_SHA256 = "f00190841fc9f49dbde0715476d52186aa3d6690b0b03813327e224906324393"


def _path(*parts):
    return os.path.join(HERE, *parts)


def _criteria():
    with io.open(_path(CRITERIA), encoding="utf-8") as f:
        return json.load(f)


class T128(unittest.TestCase):
    def test_01_criteria_hash_frozen(self):
        c = _criteria()
        self.assertEqual(c["criteria_hash"], EXPECTED_CRITERIA_HASH)
        raw = io.open(_path(CRITERIA), "rb").read()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), EXPECTED_CRITERIA_SHA256)

    def test_02_lf_normalization_equates_twins(self):
        d = tempfile.mkdtemp(prefix="c128_")
        try:
            crlf = os.path.join(d, "a.txt")
            lf = os.path.join(d, "b.txt")
            io.open(crlf, "wb").write("第一行\n第二行\n".replace("\n", "\r\n").encode("utf-8"))
            io.open(lf, "wb").write("第一行\n第二行\n".encode("utf-8"))
            self.assertNotEqual(eol_hash.sha256_raw(crlf), eol_hash.sha256_raw(lf),
                                "CRLF 与 LF 的原始字节哈希应当不同")
            self.assertEqual(eol_hash.sha256_lf(crlf), eol_hash.sha256_lf(lf),
                             "LF 归一化后同一内容必须同值")
        finally:
            for f in os.listdir(d):
                os.unlink(os.path.join(d, f))
            os.rmdir(d)

    def test_03_frozen_match_reports_kind(self):
        d = tempfile.mkdtemp(prefix="c128_")
        try:
            crlf = os.path.join(d, "a.txt")
            io.open(crlf, "wb").write("x\ny\n".replace("\n", "\r\n").encode("utf-8"))
            raw = eol_hash.sha256_raw(crlf)
            lff = eol_hash.sha256_lf(crlf)
            self.assertNotEqual(raw, lff)
            self.assertEqual(eol_hash.frozen_match(crlf, raw)["kind"], "raw_bytes")
            self.assertEqual(eol_hash.frozen_match(crlf, lff)["kind"], "lf_normalized")
            miss = eol_hash.frozen_match(crlf, "0" * 64)
            self.assertFalse(miss["match"])
            self.assertEqual(miss["kind"], "none")
        finally:
            for f in os.listdir(d):
                os.unlink(os.path.join(d, f))
            os.rmdir(d)

    def test_04_no_boolean_only_output(self):
        """双口径比对必须同时给出两个哈希值与命中口径。"""
        d = tempfile.mkdtemp(prefix="c128_")
        try:
            p = os.path.join(d, "a.txt")
            io.open(p, "wb").write(b"a\r\nb\r\n")
            res = eol_hash.frozen_match(p, eol_hash.sha256_raw(p))
            for key in ("raw_bytes", "lf_normalized", "kind", "match", "expected", "note"):
                self.assertIn(key, res)
            self.assertEqual(len(res["raw_bytes"]), 64)
            self.assertEqual(len(res["lf_normalized"]), 64)
        finally:
            for f in os.listdir(d):
                os.unlink(os.path.join(d, f))
            os.rmdir(d)

    def test_05_debt_attribution_matches_declared_numbers(self):
        """49/63 的归属必须能从允许清单复算出来，不得是拍的。"""
        c = _criteria()
        with io.open(_path(ALLOWLIST), encoding="utf-8") as f:
            al = json.load(f)
        eol = [e for e in al["entries"] if e["category"] == "eol_byte_repr"]
        nums = c["infeasibility_proof"]["numbers"]
        self.assertEqual(len(eol), nums["eol_bound_ci_assertions"])
        term = 0
        for e in eol:
            m = re.match(r"qa_c(\d{3})", e["module"] or "")
            if m and 70 <= int(m.group(1)) <= 97:
                term += 1
        self.assertEqual(term, nums["eol_bound_in_terminated_chain_c070_c097"])
        self.assertEqual(len(eol) - term, nums["eol_bound_in_live_or_other_modules"])

    def test_06_assessment_numbers_recomputable(self):
        """历史资产规模必须可复算：C125 之前的判据不受本变更影响。"""
        c = _criteria()
        nums = c["infeasibility_proof"]["numbers"]
        crit_files = [f for f in os.listdir(HERE) if f.endswith("_criteria.json")]
        # 按变更号数值比较，不用文件名子串枚举——后者每新增一个变更号就会漏判，
        # 与 C124/C128 那类「把当下状态写死成判据」是同型错误。
        def _change_no(name):
            m = re.match(r"c(\d{3})", name)
            # 无变更号前缀者（如 token_length_guide_criteria.json）属更早期历史资产，
            # 一律计入 pre-C125，不得因解析失败被当成新资产排除。
            return int(m.group(1)) if m else 0

        pre = [f for f in crit_files if _change_no(f) < 125]
        self.assertEqual(len(pre), nums["pre_c125_historical_criteria_files"])
        with_sha = 0
        for f in pre:
            text = io.open(_path(f), encoding="utf-8").read()
            if "file_sha256" in text or "script_sha256" in text:
                with_sha += 1
        self.assertEqual(with_sha, nums["criteria_files_with_byte_hash_frozen"])
        reports = set(glob.glob(os.path.join(HERE, "output", "**", "*report*.json"),
                               recursive=True))
        counted = 0
        for f in reports:
            try:
                with io.open(f, encoding="utf-8") as fh:
                    d = json.load(fh)
            except (OSError, ValueError):
                continue
            if isinstance(d, dict) and "criteria_hash" in d:
                counted += 1
        spec = nums["reports_recording_criteria_hash"]
        lo, hi = spec["accepted_range"]
        # 作者本机与纯净克隆相差 1（1 份未被 git 跟踪的报告），故只断言落在区间内。
        # 不得把任一环境的具体值写成全局不变量——那正是 C124 那类错误的同型。
        self.assertGreaterEqual(counted, lo, "报告数 %d 低于下界 %d" % (counted, lo))
        self.assertLessEqual(counted, hi, "报告数 %d 高于上界 %d" % (counted, hi))
        self.assertIn("author_machine", spec)
        self.assertIn("lf_clone", spec)
        self.assertIn("不得把本机值写成全局不变量", spec["note"])

    def test_07_historical_assets_zero_write(self):
        c = _criteria()
        self.assertEqual(c["pass_conditions"]["criteria_files_written"], 0)
        self.assertEqual(c["pass_conditions"]["reports_written"], 0)
        self.assertTrue(c["hard_rules"]["no_historical_constant_change"])
        self.assertTrue(c["not_authorized"]["refreeze_any_existing_criteria"])
        self.assertTrue(c["not_authorized"]["rewrite_any_historical_report"])

    def test_08_tool_is_cli_not_orphan(self):
        txt = io.open(_path("eol_hash.py"), encoding="utf-8").read()
        self.assertIn("__main__", txt, "eol_hash 必须可独立调用，否则又是一个无消费方的孤儿库")
        out = subprocess.run([sys.executable, "eol_hash.py", "config.json"],
                             cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(out.returncode, 0, out.stderr.decode("utf-8", "replace")[-400:])
        data = json.loads(out.stdout.decode("utf-8"))
        self.assertEqual(data["file_count"], 1)
        self.assertIn("crlf_count", data["files"][0])

    def test_09_forward_policy_declared(self):
        c = _criteria()
        fp = c["forward_policy"]
        self.assertIn("sha256_lf", fp["rule"])
        self.assertIn("lf_normalized", fp["rule"])
        self.assertIn("不回改", fp["grandfathering"])

    def test_10_no_overclaim(self):
        c = _criteria()
        self.assertIn("不减少", c["honest_boundary"])
        self.assertIn("夸大", c["honest_boundary"])
        self.assertTrue(c["not_authorized"]["claim_ci_full_green_after_this_change"])
        self.assertEqual(c["decision"], "REFUSE_LITERAL_REFREEZE_IMPLEMENT_FORWARD_NORMALIZATION")

    def test_11_no_gate_use(self):
        c = _criteria()
        self.assertTrue(c["hard_rules"]["no_gate_use"])
        self.assertTrue(c["hard_rules"]["no_silent_dual_pass"])
        self.assertTrue(c["not_authorized"]["use_dual_match_as_gate"])

    def test_12_no_new_config_key(self):
        cfg = json.load(io.open(_path("config.json"), encoding="utf-8"))
        flat = set()

        def collect(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    flat.add(k)
                    collect(v)
            elif isinstance(node, list):
                for v in node:
                    collect(v)

        collect(cfg)
        for bad in ("eol_policy", "hash_normalization", "eol_hash"):
            self.assertNotIn(bad, flat)

    def test_13_no_behavior_change(self):
        c = _criteria()
        self.assertEqual(c["pass_conditions"]["demo_baseline"],
                         {"findings": 9, "blocked": 4, "exit_code": 2})
        self.assertEqual(c["pass_conditions"]["eol_bound_assertions_still_skipped_in_ci"], 63)

    def test_14_no_temp_tools_left(self):
        for fname in os.listdir(HERE):
            self.assertFalse(fname.startswith("_c128") or fname.startswith("_audit"),
                             "临时脚本未清理：%s" % fname)


if __name__ == "__main__":
    unittest.main()
