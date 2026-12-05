# -*- coding: utf-8 -*-
"""D15 · 覆盖率补齐用例（针对核心六模块未执行分支）。

原则：不靠放宽口径提覆盖率；每条用例都触发一个真实业务分支，
且断言落在「应有的行为」而非实现细节。
"""
import contextlib
import io
import json
import os
import runpy
import sys
import unittest

QA_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, QA_ROOT)
import test_d02_rules as d2  # noqa: E402  复用其临时项目夹具与 LLM 替身
from _common import Project  # noqa: E402

ENGINE = d2.ENGINE
if ENGINE not in sys.path:
    sys.path.insert(0, ENGINE)

from ledger import LEDGER_FIELDS  # noqa: E402
from experts import (E6Persona, E8Ensemble, E9CP, E10Growth,
                     LLMOnlyExpert, build_experts, cn_num, _split)  # noqa: E402
from gate import strip_card_preamble  # noqa: E402


def _row(name, **kw):
    """按台账字段模板构造一行，避免列顺序拼写错误。"""
    r = {k: "" for k in LEDGER_FIELDS[name]}
    r.update(kw)
    return [r[k] for k in LEDGER_FIELDS[name]]


class _PatchedArgv(object):
    def __init__(self, argv):
        self.argv = argv
        self.old = None

    def __enter__(self):
        self.old = sys.argv
        sys.argv = self.argv
        return self

    def __exit__(self, *_):
        sys.argv = self.old


class TestCoverageFill(d2.BaseCase):
    """继承 BaseCase 的 setUp/tearDown/run_expert，不共享可变状态。"""

    # ---------------- gate.py 主入口与空前言 ----------------
    def test_gate_preamble_empty_and_main_entry(self):
        self.assertEqual(strip_card_preamble(""), "")
        buf = io.StringIO()
        with _PatchedArgv(["gate.py"]), contextlib.redirect_stdout(buf):
            runpy.run_path(os.path.join(ENGINE, "gate.py"), run_name="__main__")
        out = buf.getvalue()
        self.assertIn("基线:", out, "gate 主入口应打印路由摘要")
        self.assertIn("命中规则:", out)

    # ---------------- experts.py 注册表与工具函数 ----------------
    def test_expert_registry_cn_num_and_split(self):
        experts = build_experts(self.cfg, self.led, self.llm)
        self.assertEqual(sorted(experts), sorted(self.cfg["experts"]),
                         "配置里的每个专家都应实例化")
        self.assertEqual(cn_num("一千二百"), 1200)
        self.assertEqual(cn_num("未知"), 0)
        self.assertEqual(_split("甲、乙/ 丙"), ["甲", "乙", "丙"])

    # ---------------- E6 人设：空表、否定语境、底线违规、记忆点欠账 ----------------
    def test_e6_persona_branches(self):
        self.proj.overwrite_table("character", LEDGER_FIELDS["character"], [])
        info = self.run_expert(E6Persona, "叶尘出关。")
        self.assertTrue(any("无台账人物出场" in f["title"] for f in info))

        self.proj.overwrite_table("character", LEDGER_FIELDS["character"], [
            _row("character", 姓名="甲一", 禁忌行为="杀妇孺", 行为底层逻辑="护弱",
                 可见性="known", 上次记忆点章="1", 记忆点复现间隔="2"),
            _row("character", 姓名="乙二", 禁忌行为="撒谎", 行为底层逻辑="",
                 可见性="known", 上次记忆点章="1", 记忆点复现间隔="2"),
        ])
        body = "甲一从不杀妇孺。乙二撒谎。乙二拔剑。"
        findings = self.run_expert(E6Persona, body, chapter_no=8)
        titles = [f["title"] for f in findings]
        self.assertTrue(any("仅出现在否定语境" in t for t in titles), titles)
        self.assertTrue(any("人设底线违规：乙二" in t for t in titles), titles)
        self.assertTrue(any("乙二 未登记行为底层逻辑" in t for t in titles), titles)
        self.assertTrue(any("甲一 记忆点欠账" in t for t in titles), titles)

    # ---------------- E8 群像：席位重复、首登场无引入、欠账、共同目标 ----------------
    def test_e8_ensemble_branches(self):
        self.proj.overwrite_table("ensemble", LEDGER_FIELDS["ensemble"], [
            _row("ensemble", 角色="甲一", 功能席位="军师", 状态="活跃",
                 首次出场章="8", 引入事件="", 欠账阈值="2", 上次出场章="1"),
            _row("ensemble", 角色="乙二", 功能席位="军师", 状态="活跃",
                 首次出场章="8", 引入事件="", 欠账阈值="2", 上次出场章="1"),
        ])
        findings = self.run_expert(E8Ensemble, "甲一与乙二同行。", chapter_no=8)
        titles = [f["title"] for f in findings]
        self.assertTrue(any("群像席位重复" in t for t in titles), titles)
        self.assertTrue(any("首次登场无引入事件" in t for t in titles), titles)
        self.assertTrue(any("群像欠账" in t for t in titles), titles)
        self.assertTrue(any("缺少共同长期目标" in t for t in titles), titles)

    # ---------------- E9 CP：缺字段、阶段提前、偏爱无证据、阶段过期 ----------------
    def test_e9_cp_branches(self):
        self.proj.overwrite_table("cp", LEDGER_FIELDS["cp"], [
            _row("cp", 关系编号="CP-1", 角色A="甲一", 角色B="乙二", 状态="活跃",
                 允许下一阶段章="10", 下一阶段标志="握手 / 相拥", 偏爱证据=""),
            _row("cp", 关系编号="CP-2", 角色A="丙三", 角色B="丁四", 状态="活跃",
                 天然冲突="身份对立", 致命吸引="救命之恩", 偏爱证据="同一块饼只给他",
                 允许下一阶段章="5"),
        ])
        findings = self.run_expert(E9CP, "甲一偏爱乙二，二人握手。", chapter_no=8)
        titles = [f["title"] for f in findings]
        self.assertTrue(any("CP-1" in t and "缺少天然冲突" in t for t in titles), titles)
        self.assertTrue(any("CP-1" in t and "缺少致命吸引" in t for t in titles), titles)
        self.assertTrue(any("CP 阶段提前" in t for t in titles), titles)
        self.assertTrue(any("写到偏爱但无具象证据" in t for t in titles), titles)
        self.assertTrue(any("CP-2 阶段计划已过" in t for t in titles), titles)

    # ---------------- E10 成长：缺类型、无触发、因果倒置、反向无沉淀、起点回潮 ----------------
    def test_e10_growth_branches(self):
        self.proj.overwrite_table("growth", LEDGER_FIELDS["growth"], [
            _row("growth", 角色="甲一", 成长类型="反向成长线", 阶段序号="2",
                 触发事件="", 触发章="10", 改变章="5", 沉淀章="",
                 起点状态="懦弱 / 逃避", 状态="进行中"),
        ])
        findings = self.run_expert(E10Growth, "甲一依旧懦弱。", chapter_no=8)
        titles = [f["title"] for f in findings]
        # 成长类型已声明，故不报"未声明"；其余四类硬伤均须报出
        self.assertFalse(any("未声明成长类型" in t for t in titles), titles)
        self.assertTrue(any("已进入改变阶段但无触发事件" in t for t in titles), titles)
        self.assertTrue(any("改变章(5)早于触发章(10)" in t for t in titles), titles)
        self.assertTrue(any("反向成长缺沉淀章" in t for t in titles), titles)
        self.assertTrue(any("正文仍出现起点状态「懦弱」" in t for t in titles), titles)

    # ---------------- E7 纯语义专家：enhance 返回空也要落 info ----------------
    def test_e7_llm_only_fallback(self):
        findings = self.run_expert(LLMOnlyExpert, "叶尘出关。", chapter_no=8)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["title"], "无发现")
        # 直接实例化时沿用基类 code=E0；经 build_experts 才映射为 E7
        self.assertEqual(self.llm.data_for("E0")[0]["outline"], "")

    # ---------------- ledger.py 主入口：成功、非法 JSON、非对象、strict ----------------
    def test_ledger_cli_branches(self):
        target = os.path.join(self.proj.ledger, "state.csv")
        with _PatchedArgv(["ledger.py", "--ledger-dir", self.proj.ledger,
                           "--table", "state", "--row", '{"对象":"叶尘","境界":"淬骨"}']):
            with contextlib.redirect_stdout(io.StringIO()):
                runpy.run_path(os.path.join(ENGINE, "ledger.py"), run_name="__main__")
        self.assertTrue(os.path.exists(target), "CLI 成功路径应落盘")
        with open(target, encoding="utf-8-sig", newline="") as f:
            self.assertIn("叶尘", [r["对象"] for r in __import__("csv").DictReader(f)])

        bad_cases = [
            ["--row", "{bad"],
            ["--row", "[]"],
            ["--table", "state", "--row", '{"对象":"叶尘","拼错":"X"}', "--strict"],
        ]
        for extra in bad_cases:
            argv = ["ledger.py", "--ledger-dir", self.proj.ledger]
            if "--table" not in extra:
                argv += ["--table", "state"]
            argv += extra
            with _PatchedArgv(argv):
                with contextlib.redirect_stdout(io.StringIO()):
                    with self.assertRaises(SystemExit) as ctx:
                        runpy.run_path(os.path.join(ENGINE, "ledger.py"), run_name="__main__")
            self.assertEqual(ctx.exception.code, 1)

    # ---------------- ledger 域查询与身份判定 ----------------
    def test_ledger_domain_queries_and_identity(self):
        self.proj.overwrite_table("character", LEDGER_FIELDS["character"], [
            _row("character", 姓名="甲一", 可见性="known", 上次记忆点章="1",
                 记忆点复现间隔="2"),
            _row("character", 姓名="乙二", 可见性="hidden", 上次记忆点章="1",
                 记忆点复现间隔="2"),
        ])
        self.assertEqual([r["姓名"] for r in self.led.characters_in("甲一在场")], ["甲一"])
        self.assertEqual([r["姓名"] for r, _ in self.led.character_debt(8)], ["甲一"])
        self.assertIn("叙事年份", self.led.timeline_last_year())
        self.assertEqual(self.led.visible_rows("character")[0]["姓名"], "甲一")

        Project.write_json(os.path.join(self.proj.ledger, "project.json"), {"name": "同书"})
        other = os.path.join(self.proj.dir, "other_ledger")
        os.makedirs(other, exist_ok=True)
        Project.write_json(os.path.join(other, "project.json"), {"name": "同书"})
        self.assertEqual(self.led.project_id(), {"name": "同书"})
        self.assertTrue(self.led.same_project(other))


if __name__ == "__main__":
    unittest.main(verbosity=2)
