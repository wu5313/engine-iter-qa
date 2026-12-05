# -*- coding: utf-8 -*-
"""C105-ITER 验收 UAT 的开发者代理验证（非真实用户验收）。

重要：用户睡眠、无真实作者在岗签字。本文件只执行 `uat/UAT_PLAN.md` 中
可离线复现的场景（UAT-1/2/3/5）；UAT-4 需作者真实项目画像，标跳过。
产物 `output/uat_proxy/uat_proxy_report.json` 的 status 固定为
`developer_proxy_not_user_uat`，禁止解释为真实 UAT 通过。

运行：python -m pytest qa_uat_proxy.py -q
"""
from __future__ import unicode_literals

import datetime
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

import report  # noqa: E402 —— 退出码与检测不完整真相源

PROXY_DIR = os.path.join(HERE, "output", "uat_proxy")
PROXY_REPORT = os.path.join(PROXY_DIR, "uat_proxy_report.json")
UAT_PLAN = os.path.join(HERE, "uat", "UAT_PLAN.md")
STATUS = "developer_proxy_not_user_uat"
DISCLAIMER = ("开发者代理验证，非真实用户验收；用户睡眠、无真实作者签字。"
              "criteria_matched 仅代表离线判据匹配，不代表真实 UAT 通过或需求符合性确认。")

GOOD_BODY = (
    "# 第 1 章 雨夜来信\n\n"
    "雨点敲在窗棂上，林砚把油灯往桌角挪了半寸。信纸边缘被水汽洇软，落款处只写着一个陌生的名字，"
    "他读完最后一行，手指停在烛台旁边，心里忽然生出一种说不清的预感。\n\n"
    "门外传来轻微的脚步声，来人在廊下站了片刻才轻轻叩门。林砚收好信纸，起身开门，"
    "见一位披着蓑衣的老者递上一只湿漉漉的木匣，并说这东西必须在天亮前送到城西的驿站。\n\n"
    "林砚接过木匣，发现匣盖上刻着几道细密的纹路，像某种古老地图的残片。"
    "老者转身走入雨幕，背影很快被夜色吞没，他站在门口良久，"
    "最终把油灯吹灭，决定先按信上的地址走一趟城西驿站。\n"
)
SHORT_BODY = (
    "# 第 1 章 短章\n\n"
    "林砚把油灯挪到桌角，雨夜的封信上只有一个陌生名字，他读完最后一行，手指停在烛台旁，"
    "心里生出说不出的预感，决定天亮前走一趟城西驿站。\n"
)
BAD_BODY = (
    "# 第 1 章 对话\n\n"
    "“你终于来了。”\n\n"
    "夜色沉沉。\n\n"
    "他站在门口，手里攥着一封没有署名的信，纸上墨迹尚未干透，窗外的风把帘子吹得轻轻晃动，"
    "屋里只剩下两个人的呼吸声，谁也没有先开口说话。\n"
)
CARD_OK = "### 第 1 章\n**字数与场景**：200-400 字\n"
CARD_SHORT = "### 第 1 章\n**字数与场景**：800-1000 字\n"


def _write(path, text):
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _read(path):
    if not os.path.isfile(path):
        return ""
    with io.open(path, encoding="utf-8") as f:
        return f.read()


def _clean_ledger(dst):
    """只保留 demo 台账表头 + project.json：避免脏台账引入无关 critical。"""
    os.makedirs(dst, exist_ok=True)
    src = os.path.join(HERE, "demo", "ledger")
    for fn in os.listdir(src):
        if fn.endswith(".csv"):
            with io.open(os.path.join(src, fn), encoding="utf-8-sig") as f:
                head = f.read().splitlines()[0]
            _write(os.path.join(dst, fn), head + "\n")
        elif fn == "project.json":
            shutil.copy(os.path.join(src, fn), os.path.join(dst, fn))


def _run_cli(args, timeout=180):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    cp = subprocess.run([sys.executable] + list(args), cwd=HERE, env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        encoding="utf-8", errors="replace", timeout=timeout)
    return cp.returncode, cp.stdout


def _scenario(sid, title, mode, exit_code, stdout, report_text,
              expect_exit, expect_texts):
    text_ok = all(token in (report_text or "") for token in expect_texts)
    exit_ok = (exit_code == expect_exit)
    return {
        "id": sid, "title": title, "mode": mode,
        "exit": exit_code,
        "expected_exit": expect_exit,
        "expected_report_texts": expect_texts,
        "checks": {"exit_matches": exit_ok, "report_text_matches": text_ok},
        "proxy_result": "criteria_matched" if exit_ok and text_ok else "criteria_not_matched",
        "stdout_excerpt": (stdout or "")[-1200:],
        "report_excerpt": (report_text or "")[:1600],
        "interpretation": "仅开发者代理判据匹配；非真实用户验收通过。",
    }


def _cli_scenario(sid, title, root, body, card, expect_exit, expect_texts,
                  stdout_tokens=()):
    led = os.path.join(root, "04_台账")
    _clean_ledger(led)
    ch = os.path.join(root, "第1章.md")
    _write(ch, body)
    _write(os.path.join(root, "章卡.md"), card)
    out = os.path.join(root, "out")
    rc, stdout = _run_cli(["run_pipeline.py", "--chapter", ch, "--chapter-no", "1",
                           "--ledger-dir", led, "--out", out])
    text = _read(os.path.join(out, "report_C001.md"))
    scenario = _scenario(sid, title, "developer_cli_proxy", rc, stdout, text,
                         expect_exit, expect_texts)
    scenario["stdout_tokens_expected"] = list(stdout_tokens)
    scenario["checks"]["stdout_matches"] = all(t in stdout for t in stdout_tokens)
    if not scenario["checks"]["stdout_matches"]:
        scenario["proxy_result"] = "criteria_not_matched"
    return scenario


def _uat5_scenario():
    """模块级故障注入：一个专家执行异常 + 一个激活但零发现专家。"""
    findings = [{"expert": "E1", "severity": "warning",
                 "title": "专家执行异常：E1 注入故障",
                 "detail": "开发者代理故障注入，非真实用户场景",
                 "evidence": "qa_uat_proxy fixture"}]
    active = ["E1", "E2"]
    detail = report.incomplete_detail(findings, active)
    text, hold = report.merge(findings, 1, [], "", True, active_experts=active)
    rc = report.exit_code(findings, incomplete=detail["incomplete"])
    expect = ["⚠ 检测不完整", "结论不可作为发布依据",
              "1 个专家执行异常 / 激活分母 2"]
    scenario = _scenario("UAT-5", "专家异常检测不完整", "developer_module_fault_injection_proxy",
                         rc, "[模块级注入] hold=%s incomplete=%s" % (hold, detail["incomplete"]),
                         text, 2, expect)
    scenario["stdout_tokens_expected"] = []
    scenario["checks"]["stdout_matches"] = True
    return scenario


def _build_proxy_report():
    scenarios = []
    with tempfile.TemporaryDirectory(prefix="qa_uat_proxy_") as tmp:
        scenarios.append(_cli_scenario(
            "UAT-1", "合规章 exit 0", os.path.join(tmp, "uat1"), GOOD_BODY, CARD_OK,
            0, ["拦截项：0", "结论：✅ 通过"],
            ["[字数门禁] 已执行：本章字数合规"]))
        scenarios.append(_cli_scenario(
            "UAT-2", "字数不足 exit 2", os.path.join(tmp, "uat2"), SHORT_BODY, CARD_SHORT,
            2, ["| 🔴 拦截 | WC |", "字数不足", "差 "],
            ["[字数门禁] 1 条"]))
        scenarios.append(_cli_scenario(
            "UAT-3", "裸对白 + 单句段 R3/R4 critical", os.path.join(tmp, "uat3"),
            BAD_BODY, CARD_OK, 2,
            ["[R3]", "[R4]", "| 🔴 拦截 | RG |"],
            ["[发布门禁] 2 条"]))
    scenarios.append(_uat5_scenario())
    scenarios.append({
        "id": "UAT-4", "title": "CV 越界 R13 critical",
        "mode": "skipped_requires_real_author_profile",
        "status": "skipped",
        "reason": ("UAT-4 需作者真实项目画像 04_台账/style_profile.json"
                   "（含 sentence_cv / p25_band）与真实章节；仓库无该画像，"
                   "合成画像只能证明机制、不能替代真实项目验收，故标跳过。"),
        "expected_exit": 2,
        "expected_report_texts": ["[R13] 句长 CV 越界", "🔴 拦截"],
        "checks": {"exit_matches": False, "report_text_matches": False,
                   "stdout_matches": False, "not_executed": True},
        "proxy_result": "skipped",
        "interpretation": "跳过不等于通过；待作者提供真实画像后按 UAT_PLAN.md 执行。",
    })
    order = {"UAT-1": 0, "UAT-2": 1, "UAT-3": 2, "UAT-4": 3, "UAT-5": 4}
    scenarios.sort(key=lambda s: order[s["id"]])
    return {
        "change_id": "C105-ITER",
        "status": STATUS,
        "disclaimer": DISCLAIMER,
        "uat_plan": "uat/UAT_PLAN.md",
        "executed_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "scope": "UAT-1/2/3/5 离线代理复现；UAT-4 跳过（无真实画像）",
        "scenarios": scenarios,
        "signatures": {
            "author": "", "date": "", "state": "blank_pending_real_author",
            "note": "签字栏留空；本工件不得作为真实 UAT 证据。",
        },
    }


class UatProxyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.artifact = _build_proxy_report()
        os.makedirs(PROXY_DIR, exist_ok=True)
        with io.open(PROXY_REPORT, "w", encoding="utf-8") as f:
            json.dump(cls.artifact, f, ensure_ascii=False, indent=2, sort_keys=True)

    def _by_id(self, sid):
        return next(s for s in self.artifact["scenarios"] if s["id"] == sid)

    def test_01_status_is_developer_proxy_not_user_uat(self):
        self.assertEqual(self.artifact["status"], STATUS)
        self.assertIn("非真实用户验收", self.artifact["disclaimer"])
        self.assertIn("非真实用户验收", _read(PROXY_REPORT))
        self.assertEqual(self.artifact["signatures"]["author"], "")
        self.assertEqual(self.artifact["signatures"]["date"], "")

    def test_02_uat_1_2_3_cli_scenarios_match_plan(self):
        for sid in ("UAT-1", "UAT-2", "UAT-3"):
            s = self._by_id(sid)
            self.assertEqual(s["proxy_result"], "criteria_matched",
                             "%s 判据不匹配：%s" % (sid, s["checks"]))
            self.assertTrue(all(s["checks"].values()), s["checks"])
            self.assertTrue(s["report_excerpt"], "%s 未产出报告" % sid)

    def test_03_uat4_skipped_with_explicit_reason(self):
        s = self._by_id("UAT-4")
        self.assertEqual(s["status"], "skipped")
        self.assertEqual(s["proxy_result"], "skipped")
        self.assertIn("真实项目画像", s["reason"])
        self.assertIn("style_profile.json", s["reason"])
        self.assertNotIn("criteria_matched", s["proxy_result"])

    def test_04_uat5_incomplete_detection_criteria_match(self):
        s = self._by_id("UAT-5")
        self.assertEqual(s["proxy_result"], "criteria_matched", s["checks"])
        self.assertEqual(s["exit"], 2)
        self.assertIn("检测不完整", s["report_excerpt"])
        self.assertNotIn("结论：✅ 通过", s["report_excerpt"])

    def test_05_uat_plan_marks_proxy_boundary_and_author_signatures(self):
        plan = _read(UAT_PLAN)
        self.assertTrue(plan)
        self.assertIn("非真实用户验收", plan)
        self.assertIn("developer_proxy_not_user_uat", plan)
        self.assertIn("作者已填写，2026-12-05", plan)
        self.assertIn("UAT 需求符合性以签字栏为准", plan)
        for sid in ("UAT-1", "UAT-2", "UAT-3", "UAT-4", "UAT-5"):
            self.assertIn(sid, plan)
            self.assertIn("| %s | 吴猛   | 2026-12-5 |" % sid, plan)
        self.assertNotIn("| UAT-1 | ____________ | __________ |", plan)


if __name__ == "__main__":
    unittest.main(verbosity=2)
