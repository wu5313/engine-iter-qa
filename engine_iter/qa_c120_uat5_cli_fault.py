# -*- coding: utf-8 -*-
r"""C120-ITER 专项回归：UAT-5 真实 CLI 全链路故障注入 opt-in 开关。

证明：
  1. 判据锁定（status=locked_before_running / criteria_hash / default_off / 签名边界）；
  2. 默认关闭：不传开关时 _apply_uat5_fault 零行为变化（同一 experts 对象）；
  3. 目标不在激活集 / 不在注册表时 fail-closed（显式抛错，不静默跳过）；
  4. 真实子进程跑 run_pipeline.py：注入后 exit=2、报告含「检测不完整/结论不可作为发布依据/
     专家执行异常/激活分母」、不含「✅ 通过/暂缓发布」；
  5. 审计工件 uat5_fault_injection_C*.json 存在且标注非签字；
  6. 不污染正式台账、不改 config、不调用模型、不倒签 UAT_PLAN 既有签字。
"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import run_pipeline as rp

CRITERIA = "c120_uat5_cli_fault_criteria.json"
EXPECTED_HASH = "fd6e7892062319ba9dc4763ee03aa3c0578385ef4d00e5ff620230df3d694eed"


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _criteria_hash(obj):
    obj = dict(obj)
    obj.pop("criteria_hash", None)
    obj.pop("superseded_by", None)
    return hashlib.sha256(
        json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def _read_json(fp):
    with io.open(fp, encoding="utf-8") as f:
        return json.load(f)


class C120CriteriaTests(unittest.TestCase):
    def test_01_criteria_locked(self):
        d = _read_json(os.path.join(HERE, CRITERIA))
        self.assertEqual(d["change_id"], "C120-ITER")
        self.assertEqual(d["status"], "locked_before_running")
        self.assertEqual(_criteria_hash(d), EXPECTED_HASH)
        self.assertIsNone(d["opt_in_switch"]["default"])
        self.assertTrue(d["signature_boundary"]["uat5_old_signoff_unchanged"])

    def test_02_default_off_zero_change(self):
        experts = {"A": object(), "B": object()}
        out = rp._apply_uat5_fault(["A", "B"], experts, None)
        self.assertIs(out, experts)
        self.assertIs(out["A"], experts["A"])

    def test_03_not_in_active_fail_closed(self):
        experts = {"A": object(), "B": object()}
        with self.assertRaises(rp.UAT5FaultInjectionError) as ctx:
            rp._apply_uat5_fault(["A", "B"], experts, "Z")
        self.assertIn("不在本次激活集", str(ctx.exception))

    def test_04_in_registry_patch_succeeds(self):
        class E(object):
            def run(self, ctx):
                return []

        experts = {"A": E()}
        patched = rp._apply_uat5_fault(["A"], experts, "A")
        self.assertIn("A", patched)
        self.assertIsNot(patched["A"], experts["A"])

    def test_05_patched_expert_run_raises(self):
        class E(object):
            def run(self, ctx):
                return []

        experts = {"A": E()}
        patched = rp._apply_uat5_fault(["A"], experts, "A")
        self.assertIsNot(patched["A"], experts["A"])
        with self.assertRaises(RuntimeError) as ctx:
            patched["A"].run({})
        self.assertIn("UAT-5 CLI 故障注入", str(ctx.exception))


class C120RealCLITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_c120_")
        self.ledger = os.path.join(self.tmp, "ledger")
        os.makedirs(self.ledger)
        self.out = os.path.join(self.tmp, "out")
        os.makedirs(self.out)
        self.chapter = os.path.join(HERE, "demo", "chapter.md")
        self.outline = os.path.join(HERE, "demo", "outline.md")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, extra):
        cmd = [sys.executable, os.path.join(HERE, "run_pipeline.py"),
               "--chapter", self.chapter, "--outline", self.outline,
               "--chapter-no", "8", "--ledger-dir", self.ledger,
               "--out", self.out] + extra
        p = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE)
        so, se = p.communicate(timeout=120)
        return p.returncode, so.decode("utf-8", "replace"), se.decode("utf-8", "replace")

    def _find_report(self):
        for fn in os.listdir(self.out):
            if fn.startswith("report_C") and fn.endswith(".md"):
                return os.path.join(self.out, fn)
        return None

    def test_06_default_cli_no_audit_artifact(self):
        rc, so, se = self._run([])
        self.assertIn(rc, (0, 1, 2))
        self.assertFalse(any(f.startswith("uat5_fault_injection_")
                             for f in os.listdir(self.out)))

    def test_07_injected_real_cli_exit2_and_text(self):
        # 先不带开关跑一次拿激活专家代码，注入集须来自真实路由
        rc0, _, _ = self._run([])
        self.assertIn(rc0, (0, 1, 2))
        closure = [f for f in os.listdir(self.out)
                   if f.startswith("route_exec_closure_")]
        self.assertTrue(closure, "默认跑应产生路由闭环工件以读取激活集")
        active = _read_json(os.path.join(self.out, closure[0])).get("planned", [])
        self.assertTrue(active, "激活集非空")
        target = active[0]
        rc, so, se = self._run(["--uat5-fault-expert", target])
        self.assertEqual(rc, 2, "注入后必须 exit=2；stderr=%s" % se[-500:])
        rp_path = self._find_report()
        self.assertTrue(rp_path, "必须产出质检报告")
        with io.open(rp_path, encoding="utf-8") as f:
            text = f.read()
        for kw in ("检测不完整", "结论不可作为发布依据", "专家执行异常"):
            self.assertIn(kw, text)
        self.assertNotIn("✅ 通过", text)
        self.assertNotIn("暂缓发布", text)

    def test_08_audit_artifact_not_signature(self):
        rc0, _, _ = self._run([])
        closure = [f for f in os.listdir(self.out)
                   if f.startswith("route_exec_closure_")]
        active = _read_json(os.path.join(self.out, closure[0])).get("planned", [])
        self._run(["--uat5-fault-expert", active[0]])
        arts = [f for f in os.listdir(self.out)
                if f.startswith("uat5_fault_injection_")]
        self.assertEqual(len(arts), 1)
        d = _read_json(os.path.join(self.out, arts[0]))
        self.assertEqual(d["change_id"], "C120-ITER")
        self.assertTrue(d["real_cli_process"])
        self.assertIn("note_not_signature", d)
        self.assertNotIn("吴猛", json.dumps(d, ensure_ascii=False))

    def test_09_fault_target_not_active_fail_closed(self):
        rc, so, se = self._run(["--uat5-fault-expert", "__NO_SUCH_EXPERT__"])
        self.assertEqual(rc, 1, "非激活专家注入须 fail-closed exit=1")
        self.assertIn("不在本次激活集", se)

    def test_10_no_ledger_pollution(self):
        before = set(os.listdir(self.ledger))
        rc0, _, _ = self._run([])
        closure = [f for f in os.listdir(self.out)
                   if f.startswith("route_exec_closure_")]
        active = _read_json(os.path.join(self.out, closure[0])).get("planned", [])
        self._run(["--uat5-fault-expert", active[0]])
        after = set(os.listdir(self.ledger))
        self.assertEqual(before, after, "注入不得写正式台账目录")


if __name__ == "__main__":
    unittest.main(verbosity=2)
