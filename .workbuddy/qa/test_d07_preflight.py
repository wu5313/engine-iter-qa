# -*- coding: utf-8 -*-
"""D7 事前控制验收用例（16 条，八模式覆盖）

约定：
- 被审仓库 engine 只读；所有 --out 落临时项目目录内的临时文件，tearDown 删除。
- 断言以「需求规定的验收判据」为准，不以「代码当前输出」为准；不一致即为缺陷。
- 严重度在 docstring 中标注：期望通过 / 期望拦截 / 期望告警。
"""
import os
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, r"D:\MoE-AI\.workbuddy\qa")
from _common import (ENGINE, Project, run_cli, engine_on_path)  # noqa: E402

HOOKS = ("悬念", "危机", "期待")

engine_on_path()
import symbolic  # noqa: E402  仅用于绕过 CLI 直调分析函数（判断「分析错」还是「接线错」）
from ledger import Ledger  # noqa: E402


# ---------------------------------------------------------------- fixtures
def build_skeleton(base, version="v1.0"):
    """五层文档齐全的干净项目（按 init_project 的命名约定）。"""
    Project.write(os.path.join(base, "00_创作总案.md"),
                  "# 《测试书名》创作总案\n\n> 版本 %s\n\n"
                  "## 一、一句话故事\n\n少年复仇。\n\n"
                  "## 四、不可动的地基\n\n卷一末，叶孤鸿血洗青云剑宗。\n" % version)
    Project.write(os.path.join(base, "01_设定", "01_设定圣经.md"),
                  "# 设定圣经\n\n> 版本 %s\n\n## 一、世界规则\n\n灵气复苏。\n" % version)
    Project.write(os.path.join(base, "02_大纲", "01_六卷总纲.md"),
                  "# 六卷总纲\n\n> 版本 %s\n\n## 主线因果链\n\n"
                  "| 节点ID | 卷 | 事件 | 起因 | 冲突 | 结果 | 不可逆改变 | 信息增量 |\n"
                  "|---|---|---|---|---|---|---|---|\n"
                  "| N-01 | 1 | 出关 | 闭关结束 | 决斗 | N-02 | 结怨 | 新增对手 |\n"
                  "| N-02 | 1 | 夺宝 | N-01 | 争抢 | N-03 | 得玉 | 秘境 |\n"
                  "| N-03 | 2 | 归宗 | N-02 | 内斗 | | 掌权 | 势力 |\n\n"
                  "## 支线表\n\n| 支线ID | 触发章 | 核心冲突 | 汇入主线章 | 状态 | 对主线的贡献 |\n"
                  "|---|---|---|---|---|---|\n\n"
                  "## 关键转折清单\n\n| 转折ID | 章 | 类型 | 前置铺垫章 | 影响范围 | 删掉会导致结局不成立吗 |\n"
                  "|---|---|---|---|---|---|\n" % version)
    Project.write(os.path.join(base, "02_大纲", "02_卷纲_第一卷.md"),
                  "# 卷一 卷纲\n\n> 版本 %s\n\n本卷一句话：出关复仇。\n\n"
                  "卷首状态：叶尘筑基七层，左臂旧伤\n\n卷末状态：叶尘筑基九层，结仇叶孤鸿\n\n"
                  "章范围 1—80\n\n第 60 章 叶尘突破筑基。\n" % version)
    Project.write(os.path.join(base, "03_正文", "第0001章.md"),
                  "# 第 1 章 出关\n\n叶尘走出洞府。\n")
    return base


def build_card(base, version="v1.0", hook="rotate", emotion="压 → 扬",
               chapters=3, extra_fields=(), omit_fields=(), target_extra="",
               title_extra=""):
    """章卡：默认填满 11 项中的关键可判字段。"""
    tpl = "# 《测试书名》章卡\n\n> 版本 %s\n\n## 章卡字段速查\n\n| 项 | 说明 |\n|---|---|\n" % version
    for i in range(1, chapters + 1):
        hk = HOOKS[(i - 1) % 3] if hook == "rotate" else hook
        tpl += "### 第 %d 章 出关%s\n\n" % (i, title_extra if i == chapters else "")
        tpl += "① 目标：本章推进出关复仇%s\n" % (target_extra if i == chapters else "")
        tpl += "② 冲突：叶尘 vs 叶孤鸿\n"
        if "情绪曲线" not in omit_fields:
            tpl += "⑥ 情绪曲线：%s\n" % emotion
        if "章末钩子" not in omit_fields:
            tpl += "④ 章末钩子（%s）：山门来人\n" % hk
        for label, text in (("字数分解", "⑨ 字数分解：1800 字"),
                            ("不许清单", "⑩ 不许清单：不得引入新设定"),
                            ("出场人物", "⑧ 出场人物：叶尘、叶孤鸿"),
                            ("节点保护", "⑪ 节点保护：不得兑现卷一末屠宗")):
            if label in omit_fields:
                continue
            tpl += text + "\n"
        tpl += "\n"
    Project.write(os.path.join(base, "02_大纲", "03_章卡_第1-30章.md"), tpl)


class D07Base(unittest.TestCase):
    def fresh(self, version="v1.0", **card_kw):
        base = tempfile.mkdtemp(prefix="qa_d07_")
        self.addCleanup(shutil.rmtree, base, True)
        build_skeleton(base, version=version)
        build_card(base, version=version, **card_kw)
        return base

    @staticmethod
    def out(base, mode):
        return os.path.join(base, "out_%s.md" % mode)

    def preflight(self, base, mode, *extra):
        o = self.out(base, mode)
        rc, so, se = run_cli("preflight.py",
                             ["--project", base, "--mode", mode] + list(extra) + ["--out", o])
        return rc, so, se, o

    @staticmethod
    def body(rows, header):
        return [dict(zip(header, r)) for r in rows]


# ---------------------------------------------------------------- 1
class T01OpenbookPass(D07Base):
    """1. openbook：五层文档齐备 → 通过（退出码 0）。"""

    def test_openbook_five_layers_pass(self):
        base = self.fresh()
        rc, so, se, o = self.preflight(base, "openbook")
        self.assertEqual(rc, 0, "五层齐备应为通过；实际 %d\n%s\n%s" % (rc, so, se))
        self.assertIn("结论：通过", so)


# ---------------------------------------------------------------- 2
class T02OpenbookMissingAndVersion(D07Base):
    """2. openbook：缺 L1 / 版本号不一致 → 必须拦截或告警，且级别可见。"""

    def test_missing_L1_warns(self):
        base = self.fresh()
        os.remove(os.path.join(base, "01_设定", "01_设定圣经.md"))
        rc, so, se, o = self.preflight(base, "openbook")
        self.assertEqual(rc, 1, "缺 L1 应至少为警告（退出码 1）；实际 %d\n%s" % (rc, so))
        self.assertIn("L1 设定圣经 缺失", so)

    def test_version_mismatch_warns(self):
        base = self.fresh()
        fp = os.path.join(base, "02_大纲", "01_六卷总纲.md")
        Project.write(fp, Project.read(fp).replace("版本 v1.0", "版本 v1.2"))
        rc, so, se, o = self.preflight(base, "openbook")
        self.assertEqual(rc, 1, "版本并存应为警告；实际 %d\n%s" % (rc, so))
        self.assertIn("版本号并存", so)


# ---------------------------------------------------------------- 3 / 4
class T03BatchTerminalEarly(D07Base):
    """3. batch：卷级终局节点在第 3 章章卡提前兑现 → 必须拦截（退出码 2）。

    两种真实章卡写法都要覆盖：事件写在「① 目标」行（最常见）、写在标题行。
    governance.CARD_EVENT_PREFIX 声明「标题行与目标行描述本章事件」。
    """

    def test_heading_line_early_terminal(self):
        base = self.fresh(title_extra="叶尘突破筑基一举灭门")
        rc, so, se, o = self.preflight(base, "batch")
        self.assertEqual(rc, 2, "标题行提前兑现终局必须拦截；实际 %d\n%s" % (rc, so))
        self.assertIn("提前出现卷级终局节点", so)

    def test_target_line_early_terminal(self):
        """① 目标行写终局事件 → 同样必须拦截（当前实现漏检）。"""
        base = self.fresh(target_extra="，叶尘突破筑基，一举灭门")
        rc, so, se, o = self.preflight(base, "batch")
        self.assertEqual(rc, 2,
                         "「① 目标」行提前兑现终局未被拦截——章卡最常用写法漏检；"
                         "实际 %d\n%s" % (rc, so))
        self.assertIn("提前出现卷级终局节点", so)


class T04BatchNormal(D07Base):
    """4. batch：正常批次 → 通过（退出码 0）。"""

    def test_batch_normal_pass(self):
        base = self.fresh()
        rc, so, se, o = self.preflight(base, "batch")
        self.assertEqual(rc, 0, "正常批次应通过；实际 %d\n%s\n%s" % (rc, so, se))


# ---------------------------------------------------------------- 5 / 6 / 7
class T05ChangeT3(D07Base):
    """5. change T3（重设）→ 默认拒绝（退出码 2）。"""

    def test_t3_default_reject(self):
        base = self.fresh()
        Project.write(os.path.join(base, "03_正文", "第0002章.md"),
                      "# 第 2 章\n\n青云剑宗掌门从不露面。\n")
        rc, so, se, o = self.preflight(
            base, "change", "--level", "T3", "--old", "掌门从不露面",
            "--new", "掌门实为叛徒", "--source", "L4", "--target", "L1",
            "--reason", "改设定", "--approval", "主编", "--evidence", "第2章")
        self.assertEqual(rc, 2, "T3 默认禁止；实际 %d\n%s" % (rc, so))
        self.assertIn("T3 重设被默认禁止", so)
        self.assertIn("裁决：拒绝", so)


class T06ChangeT2(D07Base):
    """6. change T2 缺 --evidence 或 --approval → 拒绝（退出码 2）。"""

    def _run(self, *extra):
        base = self.fresh()
        Project.write(os.path.join(base, "03_正文", "第0002章.md"),
                      "# 第 2 章\n\n青云剑宗掌门从不露面。\n")
        return self.preflight(base, "change", "--level", "T2",
                              "--old", "掌门从不露面", "--new", "掌门实为叛徒",
                              "--source", "L4", "--target", "L1", *extra)

    def test_t2_missing_evidence(self):
        rc, so, se, o = self._run("--approval", "主编")
        self.assertEqual(rc, 2, "T2 缺证据链必须拒绝；实际 %d\n%s" % (rc, so))
        self.assertIn("缺少证据链", so)

    def test_t2_missing_approval(self):
        rc, so, se, o = self._run("--evidence", "第2章")
        self.assertEqual(rc, 2, "T2 缺审批人必须拒绝；实际 %d\n%s" % (rc, so))
        self.assertIn("缺少审批人", so)

    def test_t2_complete_allowed(self):
        rc, so, se, o = self._run("--approval", "主编", "--evidence", "第2章")
        self.assertIn("裁决：通过", so, "证据与审批齐备应通过裁决\n%s" % so)


class T07ChangeT1(D07Base):
    """7. change T1 → 允许；T1 不得用于逆向（子改父）。"""

    def test_t1_downward_allowed(self):
        base = self.fresh()
        rc, so, se, o = self.preflight(
            base, "change", "--level", "T1", "--old", "无此旧值ABC",
            "--new", "新增细节", "--source", "L3", "--target", "L4")
        self.assertEqual(rc, 0, "T1 向下细化（章卡→正文）应通过；实际 %d\n%s" % (rc, so))
        self.assertIn("裁决：通过", so)

    def test_t1_upward_blocked(self):
        base = self.fresh()
        rc, so, se, o = self.preflight(
            base, "change", "--level", "T1", "--old", "无此旧值ABC",
            "--new", "改父级", "--source", "L4", "--target", "L1")
        self.assertEqual(rc, 2, "逆向变更不得用 T1；实际 %d\n%s" % (rc, so))
        self.assertIn("逆向变更", so)


# ---------------------------------------------------------------- 8
class T08Trace(D07Base):
    """8. trace：旧值全量回溯定位（layer + 文件 + 行号）。"""

    def test_trace_lists_all_layers(self):
        base = self.fresh()
        Project.write(os.path.join(base, "03_正文", "第0003章.md"),
                      "# 第 3 章\n\n叶尘想起落霞秘境旧事。\n")
        Project.write(os.path.join(base, "01_设定", "01_设定圣经.md"),
                      Project.read(os.path.join(base, "01_设定", "01_设定圣经.md"))
                      + "\n落霞秘境为上古战场。\n")
        rc, so, se, o = self.preflight(base, "trace", "--old", "落霞秘境")
        self.assertEqual(rc, 0, "trace 为只读审计，应退出 0；实际 %d\n%s" % (rc, so))
        m = re.search(r"精确命中 (\d+) 处", so)
        self.assertTrue(m, "应输出命中计数\n%s" % so)
        self.assertGreaterEqual(int(m.group(1)), 2, "跨层命中应至少 2 处\n%s" % so)
        self.assertRegex(so, r"L[0-4R] .+:\d+ ", "每条命中须带层/文件/行号\n%s" % so)


# ---------------------------------------------------------------- 9
class T09GraphFourDefects(D07Base):
    """9. graph：孤儿节点 / 不可达结局 / 支线无汇入 / 铺垫晚于转折 四类拓扑缺陷。"""

    def _plan(self):
        base = self.fresh()
        Project.write(os.path.join(base, "02_大纲", "01_六卷总纲.md"),
                      "# 六卷总纲\n\n> 版本 v1.0\n\n## 主线因果链\n\n"
                      "| 节点ID | 卷 | 事件 | 起因 | 冲突 | 结果 | 不可逆改变 | 信息增量 |\n"
                      "|---|---|---|---|---|---|---|---|\n"
                      "| N-01 | 1 | 起点 | 命运 | 冲突 | N-02 | 启程 | 开局 |\n"
                      "| N-02 | 1 | 中局 | N-01 | 冲突 | | 受伤 | 情报 |\n"
                      "| N-03 | 2 | 孤儿甲 | 无 | 冲突 | | 变化 | 情报 |\n"
                      "| N-04 | 2 | 孤儿乙 | 无 | 冲突 | | 变化 | 情报 |\n"
                      "| N-05 | 3 | 结局 | 无 | 冲突 | | 终局 | 情报 |\n\n"
                      "## 支线表\n\n| 支线ID | 触发章 | 核心冲突 | 汇入主线章 | 状态 | 对主线的贡献 |\n"
                      "|---|---|---|---|---|---|\n"
                      "| S-01 | 5 | 复仇 | | 进行中 | 补足动机 |\n\n"
                      "## 关键转折清单\n\n| 转折ID | 章 | 类型 | 前置铺垫章 | 影响范围 | 删掉会导致结局不成立吗 |\n"
                      "|---|---|---|---|---|---|\n"
                      "| T-01 | 30 | 反转 | 45 | 全书 | 不成立 |\n")
        return base

    def test_four_topology_defects_detected(self):
        base = self._plan()
        rc, so, se, o = self.preflight(base, "graph")
        self.assertTrue(os.path.exists(o), "graph 模式须产出报告文件\n%s" % so)
        text = Project.read(o)
        self.assertIn("孤儿节点", text, "未检出孤儿节点\n%s" % text)
        self.assertIn("不可达", text, "未检出不可达结局\n%s" % text)
        self.assertIn("无汇入章", text, "未检出支线无汇入\n%s" % text)
        self.assertIn("前置铺垫章 45 晚于转折章 30", text, "未检出铺垫晚于转折\n%s" % text)
        # 拓扑缺陷属规划硬伤，必须影响调用方判定；warning 按 FROZEN 退出 1
        self.assertEqual(rc, 1, "graph 检出 warning 后应按退出码契约返回 1；实际 %d" % rc)


# ---------------------------------------------------------------- 10
STATE_HDR = ["ID", "对象", "境界", "伤势", "法宝", "灵石", "所在地",
             "人脉变化", "可见性", "最后更新章"]
TL_HDR = ["ID", "叙事年份", "主角修龄", "触发事件", "章号", "可见性"]


class T10SymbolicSpatiotemporal(D07Base):
    """10. symbolic：同章两地点（青石镇 + 落霞谷）→ 时空矛盾（FROZEN #13）。"""

    def _fixture(self):
        p = Project("测试书名")
        self.addCleanup(p.cleanup)
        p.overwrite_table("state", STATE_HDR,
                          [["CHR-0001", "叶尘", "淬骨", "", "", "", "青云剑宗", "", "known", "8"]])
        p.overwrite_table("timeline", TL_HDR,
                          [["EVT-0001", "414", "19", "叶尘在青石镇遭遇伏击", "8", "known"],
                           ["EVT-0002", "414", "19", "叶尘在落霞谷追踪线索", "8", "known"]])
        return p

    def test_analysis_detects_two_places(self):
        """分析层：地点词表含「镇/谷」，同章两地必须检出（FROZEN #13）。"""
        p = self._fixture()
        fs = symbolic.check_all(Ledger(p.ledger), 0, body_dir="")
        titles = " ".join(x["title"] for x in fs)
        self.assertIn("时空矛盾", titles, "同章两地未检出：%s" % fs)
        self.assertIn("落霞谷", titles)

    def test_cli_reports_without_crash(self):
        """CLI 层：symbolic 有发现时必须正常出报告（当前 KeyError 崩溃）。"""
        p = self._fixture()
        rc, so, se, o = self.preflight(p.dir, "symbolic")
        self.assertNotIn("Traceback", se, "preflight symbolic 崩溃：\n%s" % se)
        self.assertIn("时空矛盾", so, "CLI 未输出时空矛盾\n%s" % so)


# ---------------------------------------------------------------- 11
class T11SymbolicRealmAndInventory(D07Base):
    """11. symbolic：能力越级 / 物品凭空出现。"""

    def _fixture(self):
        p = Project("测试书名")
        self.addCleanup(p.cleanup)
        p.overwrite_table("state", STATE_HDR,
                          [["CHR-0001", "叶尘", "金丹", "", "半块玉佩", "", "青云剑宗", "", "known", "20"]])
        p.overwrite_table("timeline", TL_HDR,
                          [["EVT-0001", "405", "15", "叶尘淬骨初成", "5", "known"],
                           ["EVT-0002", "408", "18", "半块玉佩在坊市现世，众人争抢", "8", "known"]])
        return p

    def test_analysis_detects_realm_and_item(self):
        p = self._fixture()
        fs = symbolic.check_all(Ledger(p.ledger), 0, body_dir="")
        titles = " ".join(x["title"] for x in fs)
        self.assertIn("境界由", titles, "未检出越级：%s" % fs)
        self.assertIn("使用「半块玉佩」", titles, "未检出物品凭空出现：%s" % fs)

    def test_cli_reports_without_crash(self):
        p = self._fixture()
        rc, so, se, o = self.preflight(p.dir, "symbolic")
        self.assertNotIn("Traceback", se, "preflight symbolic 崩溃：\n%s" % se)
        self.assertIn("境界由", so)


# ---------------------------------------------------------------- 12
class T12SymbolicEmptyTables(D07Base):
    """12. symbolic：state 或 timeline 为空 → 必须 info 明示（FROZEN #14）。"""

    def test_empty_state_analysis_info(self):
        p = Project("测试书名")
        self.addCleanup(p.cleanup)
        p.overwrite_table("state", STATE_HDR, [])
        p.overwrite_table("timeline", TL_HDR, [["EVT-0001", "414", "19", "叶尘出关", "8", "known"]])
        fs = symbolic.check_all(Ledger(p.ledger), 0, body_dir="")
        info = [x for x in fs if x["severity"] == "info"]
        self.assertTrue(info, "表为空时必须给 info：%s" % fs)
        self.assertIn("state.csv", info[0]["title"])

    def test_empty_timeline_cli_info(self):
        """CLI 层：info 明示必须能打印出来（当前 KeyError 崩溃，用户只看到 traceback）。"""
        p = Project("测试书名")
        self.addCleanup(p.cleanup)
        p.overwrite_table("state", STATE_HDR,
                          [["CHR-0001", "叶尘", "淬骨", "", "", "", "青云剑宗", "", "known", "8"]])
        p.overwrite_table("timeline", TL_HDR, [])
        rc, so, se, o = self.preflight(p.dir, "symbolic")
        self.assertNotIn("Traceback", se, "preflight symbolic 崩溃：\n%s" % se)
        self.assertIn("未执行", so, "表为空时必须明示未执行\n%s" % so)
        self.assertIn("timeline.csv", so)


# ---------------------------------------------------------------- 13
class T13Voice(D07Base):
    """13. voice：两角色腔调相似度 ≥0.85 报警、≥0.92 判同一人。"""

    LINES_A = ["师兄今日可曾见过那块玉佩的模样",
               "你为何总在剑穗上系一根红绳呢",
               "落霞秘境的事情你究竟知道多少",
               "山门外的雪今年来得比往年更早",
               "这一剑我练了三年却还是没能练成"]

    def _body(self, lines_b):
        p = Project("测试书名")
        self.addCleanup(p.cleanup)
        txt = "# 第 1 章\n\n"
        for q in self.LINES_A:
            txt += "叶尘说道：「%s。」\n\n" % q
        for q in lines_b:
            txt += "叶孤鸿说道：「%s。」\n\n" % q
        Project.write(os.path.join(p.body_dir, "第0001章.md"), txt)
        return p

    def test_identical_bags_is_critical(self):
        p = self._body(self.LINES_A)
        rc, so, se, o = self.preflight(p.dir, "voice")
        self.assertIn("对白腔调趋同", so, "完全同腔调未检出\n%s\n%s" % (so, se))
        self.assertIn("critical", so.lower(), "相似度≥0.92 应判 critical\n%s" % so)
        self.assertEqual(rc, 2, "critical 应退出 2；实际 %d\n%s" % (rc, so))

    def test_moderate_overlap_is_warning(self):
        """4 句相同 + 1 句不同：期望落在 0.85—0.92 的 warning 带。"""
        p = self._body(self.LINES_A[:4] + ["我从不与人谈条件只谈价钱"])
        rc, so, se, o = self.preflight(p.dir, "voice")
        self.assertIn("对白腔调趋同", so, "0.85 以上应报警\n%s\n%s" % (so, se))
        self.assertEqual(rc, 1, "warning 应按 FROZEN 退出 1（不拦截但非通过）；实际 %d\n%s" % (rc, so))


# ---------------------------------------------------------------- 14
class T14Routing(D07Base):
    """14. routing：四层统计，区分「全书零命中」与「尚未写到」。"""

    def test_four_layer_status(self):
        base = self.fresh()
        # L1 设定：只放「突破」（第 4 组关键词）→ 仅设定层
        Project.write(os.path.join(base, "01_设定", "01_设定圣经.md"),
                      "# 设定圣经\n\n> 版本 v1.0\n\n境界体系：突破需代价。\n")
        # L2 总纲/卷纲 + L3 章卡：不得含「突破/进阶/晋升/破境」，否则无法构造「仅设定层」
        Project.write(os.path.join(base, "02_大纲", "01_六卷总纲.md"),
                      "# 六卷总纲\n\n> 版本 v1.0\n\n主角初见心动，后成道侣。\n")
        Project.write(os.path.join(base, "02_大纲", "02_卷纲_第一卷.md"),
                      "# 卷一 卷纲\n\n> 版本 v1.0\n\n本卷一句话：出关复仇。\n")
        Project.write(os.path.join(base, "02_大纲", "03_章卡_第1-30章.md"),
                      "# 章卡\n\n> 版本 v1.0\n\n### 第 1 章 出关\n\n① 目标：推进复仇\n")
        # L4 正文：放「重伤」（第 5 组）→ 已生效
        Project.write(os.path.join(base, "03_正文", "第0001章.md"),
                      "# 第 1 章\n\n叶尘重伤昏迷。\n")
        rc, so, se, o = self.preflight(base, "routing")
        self.assertTrue(os.path.exists(o), so)
        text = Project.read(o)
        rows = {}
        for line in text.splitlines():
            m = re.match(r"\|\s*(\d+)\s*\|\s*([^|]*)\|\s*([^|]*)\|\s*([^|]*)\|", line)
            if m:
                rows[int(m.group(1))] = m.group(3).strip()
        self.assertTrue(rows, "未解析到路由统计表\n%s" % text)
        self.assertEqual(rows.get(4), "仅设定层",
                         "设定层有、正文无 → 应为「仅设定层」；实际 %r\n%s" % (rows.get(4), text))
        self.assertEqual(rows.get(15), "规划层",
                         "仅总纲有 → 应为「规划层」；实际 %r" % rows.get(15))
        self.assertEqual(rows.get(5), "已生效",
                         "正文有 → 应为「已生效」；实际 %r" % rows.get(5))
        self.assertIn("全书零命中", " ".join(rows.values()),
                      "四层全无的组应判「全书零命中」")
        self.assertIn("全书零命中", so)
        self.assertIn("正文未写到", so, "须区分「尚未写到」与「零命中」\n%s" % so)


# ---------------------------------------------------------------- 15
class T15CardCompletenessTemplate(D07Base):
    """15. card_completeness：模板原文 + 只填 3 项 → 必须报缺字段（FROZEN #8）。"""

    def _template_project(self):
        base = tempfile.mkdtemp(prefix="qa_d07_tpl_")
        self.addCleanup(shutil.rmtree, base, True)
        rc, so, se = run_cli("init_project.py", ["--project", base, "--name", "测试书名"])
        self.assertEqual(rc, 0, "init_project 失败：%s %s" % (so, se))
        return base

    def test_template_untouched_reports_no_chapter(self):
        base = self._template_project()
        rc, so, se, o = self.preflight(base, "openbook")
        self.assertIn("尚无章节正文", so,
                      "模板原文应明确「尚无章节正文」而非静默通过\n%s" % so)

    def test_template_three_fields_reports_missing(self):
        base = self._template_project()
        card = os.path.join(base, "02_大纲", "03_章卡_第1-30章.md")
        text = Project.read(card)
        text += ("### 第 1 章 出关\n\n"
                 "① 目标：叶尘出关\n\n"
                 "② 冲突：叶尘 vs 叶孤鸿\n\n"
                 "③ 信息量：新增对手\n\n")
        Project.write(card, text)
        rc, so, se, o = self.preflight(base, "openbook")
        self.assertIn("缺「字数分解」", so,
                      "只填 3 项、缺 5 项必须报缺字段（共因失效回归）\n%s" % so)
        self.assertIn("缺「不许清单」", so)
        self.assertEqual(rc, 1, "缺人工字段应为 warning 退出 1；实际 %d\n%s" % (rc, so))


# ---------------------------------------------------------------- 16
class T16NodeProtectionAndCardQuality(D07Base):
    """16. node_protection 自动提取 + 正文出现即 critical；hook_rotation / emotion_arc。"""

    def test_node_protection_critical_in_pipeline(self):
        p = Project("测试书名")
        self.addCleanup(p.cleanup)
        build_skeleton(p.dir)
        build_card(p.dir)
        Project.write(os.path.join(p.dir, "03_正文", "第0008章.md"),
                      "# 第 8 章\n\n叶孤鸿血洗青云剑宗，山门血流成河，叶尘跪在雪里。\n")
        out = os.path.join(p.dir, "out")
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", os.path.join(p.dir, "03_正文", "第0008章.md"),
                              "--chapter-no", "8", "--ledger-dir", p.ledger, "--out", out])
        self.assertEqual(rc, 2, "正文出现终局节点必须拦截；实际 %d\n%s\n%s" % (rc, so, se))
        self.assertIn("[节点保护]", so)
        rep = os.path.join(out, "report_C008.md")
        self.assertTrue(os.path.exists(rep), so)
        self.assertIn("终局节点", Project.read(rep))

    def test_extract_prints_nodes(self):
        base = self.fresh()
        rc, so, se, o = self.preflight(base, "openbook")
        self.assertIn("自动提取节点保护", so, "须从总案/卷纲自动提取节点\n%s" % so)
        self.assertIn("叶孤鸿血洗青云剑宗", so)

    def test_hook_rotation_warns(self):
        base = self.fresh(hook="悬念", chapters=4)
        rc, so, se, o = self.preflight(base, "openbook")
        self.assertIn("钩子同为「悬念」", so, "同类钩子连用未报警\n%s" % so)
        self.assertEqual(rc, 1)

    def test_hook_rotation_exactly_three(self):
        """FROZEN 口径「连用 >3 章报警」：恰好 3 章是容忍窗口，不应报警。"""
        base = self.fresh(hook="悬念", chapters=3)
        rc, so, se, o = self.preflight(base, "openbook")
        self.assertNotIn("钩子同为「悬念」", so,
                         "实现按 ≥3 章报警，与 FROZEN「>3 章」口径相差一章\n%s" % so)

    def test_emotion_arc_flat_and_single(self):
        base = self.fresh(emotion="压 → 压 → 压")
        rc, so, se, o = self.preflight(base, "openbook")
        self.assertIn("无起伏", so, "全同段应判无起伏\n%s" % so)
        base2 = self.fresh(emotion="压抑")
        rc2, so2, se2, o2 = self.preflight(base2, "openbook")
        self.assertIn("无走向", so2, "单段应判无走向\n%s" % so2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
