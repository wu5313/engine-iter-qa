# -*- coding: utf-8 -*-
"""D2 规则精度（E1—E5）+ D14a 度量驱动器 —— 单元·组件级测试

审查对象：D:\\Workbuddy\\写作库\\engine（只读）
运行：cd D:\\Workbuddy\\写作库\\.workbuddy\\qa && python -m unittest test_d02_rules -v

设计约定（供后继维护者遵守）：
1. 断言一律写在「应有的行为」上，而不是抄现状。失败 = 缺陷，不是测试写错。
2. 每个 runner 用例自建临时项目（Project），不共享可变状态、不依赖真实时间/随机数。
3. LLM 用 StubLLM 替身（外部协作者，且工作模式恒为 dry_run）；替身会记录调用参数，
   用于观测「规则内部提取结果」而不必暴露实现细节。
4. 不在本模块调用 run_cli/run_py：绝对路径 + 子进程会绕开 trace 覆盖率统计，
   且变异测试需要把 ENGINE 整体替换（见 QA_ENGINE 环境变量）。
"""
import json
import os
import sys
import tempfile
import unittest

QA_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, QA_ROOT)
from _common import Project, DEMO_LEDGER          # noqa: E402  夹具（demo 8 表复制到临时目录）

# 变异测试通过 QA_ENGINE 指向 engine 的临时副本；默认审原始目录。
ENGINE = os.environ.get("QA_ENGINE") or r"D:\MoE-AI\engine"
if ENGINE not in sys.path:
    sys.path.insert(0, ENGINE)

from ledger import Ledger                          # noqa: E402
from experts import (E1Hard, E2State, E3Timeline,  # noqa: E402
                     E4Foreshadow, E5Naming,
                     is_negated, find_unnegated)
from gate import Gate, strip_card_preamble          # noqa: E402
from report import merge, normalize_finding        # noqa: E402
from outline_slice import slice_chapter, available_chapters, explain  # noqa: E402
import context_pack                                # noqa: E402


STATE_HEADER = ["对象", "境界", "伤势", "法宝", "灵石", "所在地", "人脉变化", "可见性", "最后更新章"]
FORESHADOW_HEADER = ["编号", "表层提示", "谜底", "可见性", "埋设章", "提点章",
                     "计划回收章", "实际回收章", "关联设定", "状态"]
NAMING_HEADER = ["类别", "正名", "禁用变体", "首次出现章", "可见性"]


class StubLLM(object):
    """语义层替身：记录 (expert, data_json)，不产出发现，不落盘任务包。"""

    def __init__(self):
        self.calls = []
        self.dry_run = True
        self.spoiler_files = []

    def enhance(self, expert_code, prompt_tpl, data_json, body, ctx):
        self.calls.append({"expert": expert_code, "data": data_json})
        return []

    def data_for(self, code):
        return [c["data"] for c in self.calls if c["expert"] == code]


class BaseCase(unittest.TestCase):
    """每个用例独立的临时项目 + 独立 Ledger；不跨用例共享。"""

    def setUp(self):
        self.proj = Project("苏雅-D2")
        self.led = Ledger(self.proj.ledger)
        self.llm = StubLLM()
        with open(os.path.join(ENGINE, "config.json"), encoding="utf-8") as f:
            self.cfg = json.load(f)

    def tearDown(self):
        self.proj.cleanup()

    # ---- 执行助手 ----
    def run_expert(self, cls, body, chapter_no=8, routed=False):
        expert = cls(self.cfg, self.led, self.llm)
        ctx = {"body": body, "outline": "", "chapter_no": chapter_no, "routed": routed}
        return [x.to_dict() if hasattr(x, "to_dict") else x for x in expert.run(ctx)]

    @staticmethod
    def sev(findings, severity):
        return [f for f in findings if f.get("severity") == severity]

    @staticmethod
    def titles(findings):
        return [f.get("title", "") for f in findings]

    def assert_no_title_contains(self, findings, needle):
        hits = [f for f in findings if needle in f.get("title", "")]
        self.assertEqual(hits, [], "不应出现含「%s」的发现，实际：%s" % (needle, self.titles(findings)))


# =====================================================================
# E1 硬伤：禁词阈值 / 段落长度 / 章内重复
# =====================================================================
class TestE1Hard(BaseCase):

    def test_e1_ban_word_exactly_at_limit_no_report(self):
        """用例 1：硬禁词计数恰等于上限（深深地 上限 1，出现 1 次）→ 不报。"""
        findings = self.run_expert(E1Hard, "他深深地看见了什么。")
        self.assert_no_title_contains(findings, "禁词超标")

    def test_e1_ban_word_over_limit_warns(self):
        """用例 2：硬禁词上限 +1（深深地 出现 2 次）→ warning，且标题带实计次数。"""
        findings = self.run_expert(E1Hard, "他深深地看见了什么，深深地又听见了什么。")
        hits = self.sev(findings, "warning")
        self.assertEqual(len(hits), 1, "应恰好 1 条禁词 warning，实际：%s" % self.titles(findings))
        self.assertIn("深深地 ×2（上限 1）", hits[0]["title"])
        self.assertEqual(self.sev(findings, "critical"), [],
                         "禁词超标只是文风问题，不应升格为拦截项")

    def test_e1_ban_word_counted_across_paragraphs(self):
        """用例 3：硬禁词全文累计计数，而非逐段计数。

        两段各 1 次「深深地」：逐段口径会判为「各自未超限」而放行，
        全文口径为 2 > 1 必须报。两者结论相反，故本用例能区分口径。
        """
        body = "第一段深深地有雨落下。\n第二段深深地有风穿堂。"
        findings = self.run_expert(E1Hard, body)
        ban = [f for f in findings if "禁词超标" in f["title"]]
        self.assertEqual(len(ban), 1, "跨段落应累计为 2 次并告警，实际：%s" % self.titles(findings))
        self.assertIn("×2", ban[0]["title"])

    def test_e1_paragraph_length_boundary(self):
        """用例 4：段落 220 字不报 / 221 字报（max_par_len=220 的边界值）。"""
        max_len = self.cfg["quality_rules"]["max_par_len"]
        with self.subTest(case="恰等于上限", length=max_len):
            findings = self.run_expert(E1Hard, "啊" * max_len)
            self.assert_no_title_contains(findings, "段落超长")
        with self.subTest(case="上限+1", length=max_len + 1):
            findings = self.run_expert(E1Hard, "啊" * (max_len + 1))
            hits = [f for f in findings if "段落超长" in f["title"]]
            self.assertEqual(len(hits), 1, "221 字应报 1 条超长，实际：%s" % self.titles(findings))
            self.assertIn("221 字", hits[0]["title"])

    def test_e1_duplicate_sentence_critical(self):
        """用例 5：章内完全重复句（12 字，重复 2 次）→ critical。"""
        sent = "他缓缓抬起头看着远处的山"          # 恰 12 字
        self.assertEqual(len(sent), 12)
        findings = self.run_expert(E1Hard, "%s。\n%s。" % (sent, sent))
        crit = self.sev(findings, "critical")
        self.assertEqual(len(crit), 1, "同章重复句必须 critical，实际：%s" % self.titles(findings))
        self.assertIn("同章完全重复句出现 2 次", crit[0]["title"])

    def test_e1_non_duplicated_sentence_not_reported(self):
        """补充：单句只出现 1 次 → 不报（防止「出现即报」的假阳性）。"""
        findings = self.run_expert(E1Hard, "他缓缓抬起头看着远处的山。")
        self.assert_no_title_contains(findings, "同章完全重复句")

    def test_e1_short_duplicate_sentence_ignored(self):
        """用例 6：11 字重复句低于 min_sentence_chars=12 → 不报。"""
        sent = "他缓缓抬起头看远处的山"            # 恰 11 字
        self.assertEqual(len(sent), 11)
        findings = self.run_expert(E1Hard, "%s。\n%s。" % (sent, sent))
        self.assert_no_title_contains(findings, "同章完全重复句")

    def test_e1_repetition_threshold_ignores_cwd(self):
        """补充（增补用例）：E1 的重复句阈值不得随进程工作目录漂移。

        experts.py:152 调用 repetition.check_text(body, label=...) 未传 config_path，
        默认值 "config.json" 是**相对 CWD** 的。把 CWD 切到一个放有
        config.json（min_sentence_chars=20）的临时目录后，若引擎仍用自己的
        config.json（12），12 字重复句就该被报；若跟着 CWD 走则漏报。
        """
        sent = "他缓缓抬起头看着远处的山"          # 12 字，< 20
        decl = {"repetition": {"min_sentence_chars": 20, "ngram_size": 8,
                               "warn_chapter_count": 6, "max_repeat_chapters": 3,
                               "whitelist": [], "exclude_phrases": []}}
        alien = tempfile.mkdtemp(prefix="qa_cwd_")
        with open(os.path.join(alien, "config.json"), "w", encoding="utf-8") as f:
            json.dump(decl, f, ensure_ascii=False)
        old = os.getcwd()
        try:
            os.chdir(alien)
            findings = self.run_expert(E1Hard, "%s。\n%s。" % (sent, sent))
        finally:
            os.chdir(old)
        crit = [f for f in findings if "同章完全重复句" in f["title"]]
        self.assertEqual(
            len(crit), 1,
            "E1 的重复句检查不应受 CWD 影响（应读引擎自身 config.json 的 12 字）；"
            "实际在该 CWD 下漏报，发现：%s" % self.titles(findings))


# =====================================================================
# E2 状态：台账 ↔ 正文矛盾
# =====================================================================
class TestE2State(BaseCase):

    def test_e2_conflict_positive(self):
        """用例 7：state 记录「左臂断」+ 正文出现「双手」→ critical，且证据指向台账。"""
        findings = self.run_expert(E2State, "叶尘双手持剑，剑光如虹。")
        crit = self.sev(findings, "critical")
        self.assertEqual(len(crit), 1, "应报 1 条状态矛盾，实际：%s" % self.titles(findings))
        self.assertIn("左臂断", crit[0]["title"])
        self.assertIn("双手", crit[0]["title"])
        self.assertIn("state.csv", crit[0]["evidence"])

    def test_e2_no_misfire_when_hands_belong_to_another(self):
        """用例 8（精度反例，关键边界）：「双手」属于叶孤鸿，不是叶尘 → 不应报叶尘矛盾。

        demo/state.csv 只有叶尘登记「左臂断(旧伤未愈)」，叶孤鸿无伤势。
        正文「叶孤鸿双手负后」在语义上不构成叶尘的状态矛盾；
        若此时报 critical，run_pipeline 会 hold=True、退出码 2，把正确稿件拦在门外。
        """
        body = "叶尘左臂垂着，脸色发白。叶孤鸿双手负后，冷冷地看着他。"
        findings = self.run_expert(E2State, body)
        crit = self.sev(findings, "critical")
        self.assertEqual(
            crit, [],
            "「双手」的施动者是叶孤鸿，不应判为叶尘的状态矛盾（正文归属未判定即报=误报）；"
            "实际：%s" % self.titles(crit))

    def test_e2_no_misfire_in_negated_context(self):
        """用例 9：否定语境「他抬不起双手」→ 行为未发生，不应报矛盾。

        同一引擎的 E6 已经用 find_unnegated() 排除了否定语境（experts.py:358），
        E2 没有做同类排除，属口径不一致。
        """
        body = "叶尘左臂垂着，他抬不起双手，只能单手握剑。"
        findings = self.run_expert(E2State, body)
        crit = self.sev(findings, "critical")
        self.assertEqual(crit, [], "否定语境不应构成状态矛盾；实际：%s" % self.titles(crit))

    def test_e2_semantic_layer_gated_by_routing(self):
        """混合专家分层：语义层只在被路由命中时启用（config.split_hybrid_experts）。

        这条不变量一旦破了，每章都会生成一个 E2 任务包，白烧会话上下文；
        破在反方向（永不启用）则语义检查静默消失——两种都要能被测出来。
        """
        self.run_expert(E2State, "叶尘突破至筑基八层。", routed=True)
        self.assertTrue(self.llm.data_for("E2"), "路由命中时 E2 的语义层必须启用")
        self.llm.calls.clear()
        self.run_expert(E2State, "叶尘突破至筑基八层。", routed=False)
        self.assertEqual(self.llm.data_for("E2"), [],
                         "未路由时基线专家只跑规则层，不得生成任务包")

    def test_e2_empty_state_table_reports_info(self):
        """用例 10：state 表为空 → 必须 info 明示「跳过」，不得静默通过。"""
        self.proj.overwrite_table("state", STATE_HEADER, [])
        findings = self.run_expert(E2State, "叶尘走进洞府，四下无人。")
        info = self.sev(findings, "info")
        self.assertEqual(len(info), 1, "空表必须产出 1 条 info 说明，实际：%s" % self.titles(findings))
        self.assertIn("状态追踪表为空", info[0]["title"])
        self.assert_no_title_contains(findings, "状态矛盾")


# =====================================================================
# E3 时间线：纪年提取 / 闭关算术 / 时长句误判
# =====================================================================
class TestE3Timeline(BaseCase):

    def test_e3_extracts_three_digit_years(self):
        """用例 20：三位纪年 409 / 412 都能被提取（而非只认四位）。

        观测点：E3 把提取结果作为 data_json 交给语义层（experts.py:247-249）。
        替身记录该参数，即可在不依赖实现细节的前提下验证提取口径。
        """
        body = "409 年，叶尘闭关。三年之后，412 年出关。"
        self.run_expert(E3Timeline, body, routed=True)
        data = self.llm.data_for("E3")
        self.assertTrue(data, "routed=True 时 E3 应调用语义层并携带提取结果")
        self.assertEqual(data[0]["正文年份"], [409, 412],
                         "三位纪年必须被提取；实际：%s" % (data[0].get("正文年份"),))

    def test_e3_closure_arithmetic(self):
        """用例 21：409 年入关 + N 年 → 出关年 = 409+N（算对不报）；不等 → critical。

        N 分别取中文数字、阿拉伯数字、多位中文数字（cn_num 的三个分支）。
        """
        cases = [
            ("算术正确-中文数字", "409 年，叶尘闭关。三年之后，412 年出关。", False),
            ("算术错误-中文数字", "409 年，叶尘闭关。三年之后，414 年出关。", True),
            ("算术正确-阿拉伯数字", "409 年，叶尘闭关。闭关 3 年之后，412 年出关。", False),
            ("算术错误-阿拉伯数字", "409 年，叶尘闭关。闭关 3 年之后，413 年出关。", True),
            ("算术正确-二十", "409 年，叶尘闭关。二十 年之后，429 年出关。", False),
        ]
        for name, body, expect in cases:
            with self.subTest(case=name):
                findings = self.run_expert(E3Timeline, body)
                crit = [f for f in findings if "时间算术错误" in f["title"]]
                if expect:
                    self.assertEqual(len(crit), 1, "%s 应报时间算术错误；实际：%s"
                                     % (name, self.titles(findings)))
                else:
                    self.assertEqual(crit, [], "%s 不应报时间算术错误；实际：%s"
                                     % (name, self.titles(crit)))

    def test_e3_duration_phrase_not_treated_as_year(self):
        """用例 22（误报边界）：时长句「他走了 15 年」不是叙事纪年，不应与台账年份比大小。

        台账（demo/timeline.csv）末条叙事年份 = 409。若把时长 15 当年份，
        会产出「正文年份 15 早于台账最新叙事年 409」的 warning —— 这是纯误报，
        因为「走了 15 年」表达的是历时，不是纪年。
        """
        body = "他走了 15 年，才回到山下。"
        findings = self.run_expert(E3Timeline, body)
        self.assert_no_title_contains(findings, "早于台账最新叙事年")

    def test_e3_same_year_as_ledger_is_not_backward(self):
        """变异 M05：年份比较 `<` 改 `<=` 会把「与台账同年」误报为回溯。"""
        findings = self.run_expert(E3Timeline, "409 年，叶尘出关。")
        self.assert_no_title_contains(findings, "早于台账最新叙事年")

    def test_e3_entry_year_forms(self):
        """补充：入关年的两种写法（正文显式「X 年…闭关」/ 只有闭关时长靠台账末年兜底）。"""
        with self.subTest(case="闭关X年（无「之后」）"):
            findings = self.run_expert(E3Timeline, "409 年，叶尘闭关 3 年，412 年出关。")
            self.assert_no_title_contains(findings, "时间算术错误")
        with self.subTest(case="入关年缺失-算术正确"):
            findings = self.run_expert(E3Timeline, "闭关 3 年之后，412 年出关。")
            self.assert_no_title_contains(findings, "时间算术错误")
        with self.subTest(case="入关年缺失-算术错误，证据须指向台账"):
            findings = self.run_expert(E3Timeline, "闭关 3 年之后，413 年出关。")
            crit = [f for f in findings if "时间算术错误" in f["title"]]
            self.assertEqual(len(crit), 1, "应报算术错误；实际：%s" % self.titles(findings))
            self.assertIn("timeline.csv 末行", crit[0]["evidence"],
                         "入关年取自台账时，证据必须指向台账行（可证伪）")

    def test_e3_long_duration_words_are_counted(self):
        """补充：百年尺度的时长必须参与算术（config 的 routing 词里就有「百年之后」）。

        「一百年」经 cn_num 应得 100；409 + 100 = 509 ≠ 600 必须报 critical。
        """
        body = "409 年，叶尘闭关。一百年之后，600 年出关。"
        findings = self.run_expert(E3Timeline, body)
        crit = [f for f in findings if "时间算术错误" in f["title"]]
        self.assertEqual(len(crit), 1,
                         "百年时长必须参与算术，否则仙侠常见的长闭关全部漏检；实际：%s"
                         % self.titles(findings))

    def test_e3_malformed_timeline_year_does_not_crash_or_false_alarm(self):
        """补充：台账「叙事年份」写得不是数字时，不得崩，也不得产出假告警。"""
        self.proj.overwrite_table(
            "timeline", ["ID", "叙事年份", "主角修龄", "触发事件", "章号", "可见性"],
            [["EVT-0001", "未知", "19", "与叶孤鸿结怨", "7", "known"]])
        findings = self.run_expert(E3Timeline, "409 年，叶尘与叶孤鸿交手。")
        self.assertEqual(self.sev(findings, "critical"), [],
                         "脏台账不得产出拦截项；实际：%s" % self.titles(findings))
        self.assert_no_title_contains(findings, "早于台账最新叙事年")


# =====================================================================
# E4 伏笔：到期窗口 / 超期 / 已回收 / 脏数据 / 新钩子
# =====================================================================
class TestE4Foreshadow(BaseCase):

    def _rows(self, *rows):
        return [list(r) for r in rows]

    @staticmethod
    def _fs(no, plan, status="存活", real="", plant="3"):
        return [no, "提示" + no, "谜底" + no, "known", plant, "", plan, real, "", status]

    def test_e4_due_window_boundary(self):
        """用例 11：计划回收章 − 当前章 = 10 → due(warning)；= 11 → 不报。"""
        with self.subTest(case="差 10 章（窗口内）", plan=18):
            self.proj.overwrite_table("foreshadow", FORESHADOW_HEADER,
                                      self._rows(self._fs("F001", 18)))
            findings = self.run_expert(E4Foreshadow, "正文。", chapter_no=8)
            due = [f for f in findings if "距计划回收" in f["title"]]
            self.assertEqual(len(due), 1, "窗口边界 10 章应告警，实际：%s" % self.titles(findings))
        with self.subTest(case="差 11 章（窗口外）", plan=19):
            self.proj.overwrite_table("foreshadow", FORESHADOW_HEADER,
                                      self._rows(self._fs("F001", 19)))
            findings = self.run_expert(E4Foreshadow, "正文。", chapter_no=8)
            self.assertEqual(findings, [], "差 11 章在窗口外，不应有任何发现；实际：%s"
                             % self.titles(findings))

    def test_e4_overdue_critical(self):
        """用例 12：当前章 − 计划回收章 = 1 → critical 超期。"""
        self.proj.overwrite_table("foreshadow", FORESHADOW_HEADER,
                                  self._rows(self._fs("F001", 7)))
        findings = self.run_expert(E4Foreshadow, "正文。", chapter_no=8)
        crit = self.sev(findings, "critical")
        self.assertEqual(len(crit), 1, "超期应 critical，实际：%s" % self.titles(findings))
        self.assertIn("已超期未回收", crit[0]["title"])
        self.assertIn("第 7 章", crit[0]["title"])

    def test_e4_recovered_status_skipped(self):
        """用例 13：状态 = 已回收 → 完全跳过（即使已过计划章）。"""
        self.proj.overwrite_table("foreshadow", FORESHADOW_HEADER,
                                  self._rows(self._fs("F001", 5, status="已回收")))
        findings = self.run_expert(E4Foreshadow, "正文。", chapter_no=8)
        self.assertEqual(findings, [], "已回收的伏笔不应再参与到期/超期；实际：%s"
                         % self.titles(findings))

    def test_e4_non_numeric_plan_skipped_without_crash(self):
        """用例 14：计划回收章为「abc」/空/「第9章」→ 跳过且不崩。"""
        self.proj.overwrite_table("foreshadow", FORESHADOW_HEADER,
                                  self._rows(self._fs("F001", "abc"),
                                             self._fs("F002", ""),
                                             self._fs("F003", "第9章")))
        findings = self.run_expert(E4Foreshadow, "正文。", chapter_no=8)
        self.assertEqual(findings, [], "脏计划章应安全跳过；实际：%s" % self.titles(findings))

    def test_e4_reveal_without_new_hook(self):
        """用例 15：本章回收 1 条、新埋 0 条 → warning（new_hook_per_reveal=1）。"""
        self.proj.overwrite_table("foreshadow", FORESHADOW_HEADER,
                                  self._rows(self._fs("F001", 8, real="8", plant="3")))
        findings = self.run_expert(E4Foreshadow, "正文。", chapter_no=8)
        hook = [f for f in findings if "仅新埋" in f["title"]]
        self.assertEqual(len(hook), 1, "应报新钩子欠账，实际：%s" % self.titles(findings))
        self.assertIn("本章回收 1 条伏笔，仅新埋 0 条", hook[0]["title"])
        # 计划章恰等于当前章属「到期」而非「超期」，绝不能被升格为 critical
        self.assertEqual(self.sev(findings, "critical"), [],
                         "计划回收章 = 当前章 是到期（warning），不是超期（critical）；实际：%s"
                         % self.titles(self.sev(findings, "critical")))


# =====================================================================
# E5 名词：禁用变体 / 正名子串 / 表外专名阈值
# =====================================================================
class TestE5Naming(BaseCase):

    def use_naming(self, rows):
        self.proj.overwrite_table("naming", NAMING_HEADER, rows)

    def test_e5_variant_substring_of_canonical_no_misfire(self):
        """用例 16：禁用变体是正名的子串时，正确写法不得被判成禁用变体。

        正名「第三十七烽台」、变体「三十七烽台」；正文写正名 → 不报 critical。
        """
        self.use_naming([["地名", "第三十七烽台", "三十七烽台", "1", "known"]])
        findings = self.run_expert(E5Naming, "第三十七烽台之上，风很大。")
        crit = self.sev(findings, "critical")
        self.assertEqual(crit, [], "写的是正名，不应判为禁用变体；实际：%s" % self.titles(crit))

    def test_e5_variant_used_critical(self):
        """用例 17：禁用变体真实出现 → critical，并给出应改成的正名。"""
        self.use_naming([["地名", "第三十七烽台", "三十七烽台", "1", "known"]])
        findings = self.run_expert(E5Naming, "三十七烽台之上，风很大。")
        crit = self.sev(findings, "critical")
        self.assertEqual(len(crit), 1, "禁用变体必须 critical，实际：%s" % self.titles(findings))
        self.assertIn("三十七烽台", crit[0]["title"])
        self.assertIn("第三十七烽台", crit[0]["title"])

    def test_e5_out_of_table_name_threshold(self):
        """用例 18：表外专名出现 2 次 → warning；1 次 → 不报。"""
        self.use_naming([["地名", "第三十七烽台", "三十七烽台", "1", "known"]])
        with self.subTest(case="出现 2 次"):
            findings = self.run_expert(E5Naming, "「陆沉」说过。又一人喊：「陆沉」。")
            warn = [f for f in findings if "表外专名" in f["title"]]
            self.assertEqual(len(warn), 1, "出现 2 次应告警，实际：%s" % self.titles(findings))
            self.assertIn("陆沉", warn[0]["title"])
        with self.subTest(case="出现 1 次"):
            findings = self.run_expert(E5Naming, "「陆沉」说过。")
            self.assert_no_title_contains(findings, "表外专名")

    def test_e5_known_canonical_name_not_reported_as_novel(self):
        """补充（精度）：已在名词表登记的正名，出现任意次都不得被当成「表外专名」。"""
        findings = self.run_expert(E5Naming, "青云剑宗的山门。青云剑宗弟子列队而立。")
        self.assert_no_title_contains(findings, "表外专名")

    def test_e5_single_named_introduction_reported(self):
        """用例 19：「此人名叫X」这种显式命名，即使只出现 1 次也应报。

        显式命名 = 作者主动引入新专名，与「偶然出现 1 次的短语」不同：
        后者噪声大应压阈值，前者恰恰是「AI 擅造设定」的主要入口，必须报。
        """
        self.use_naming([["地名", "第三十七烽台", "三十七烽台", "1", "known"]])
        findings = self.run_expert(E5Naming, "此人名叫陆沉。")
        warn = [f for f in findings if "表外专名" in f["title"]]
        self.assertEqual(len(warn), 1,
                         "「名叫X」属显式命名，单次也应登记入名词表；实际：%s" % self.titles(findings))
        self.assertIn("陆沉", warn[0]["title"])


# =====================================================================
# 否定语境判定（E2 / E6 共用的纯函数，是「不误报」的地基）
# =====================================================================
class TestNegationHelper(unittest.TestCase):

    def test_direct_negators_detected(self):
        for body, phrase in [("他没有杀那人", "杀"), ("他未曾见过雪山", "见"), ("从不认输", "认输")]:
            with self.subTest(body=body):
                self.assertTrue(is_negated(body, body.index(phrase)),
                                "「%s」中的「%s」处于否定语境" % (body, phrase))

    def test_positive_statement_not_negated(self):
        body = "他双手持剑"
        self.assertFalse(is_negated(body, body.index("双手")))

    def test_false_friend_not_treated_as_negation(self):
        """「不禁/忍不住」含「不」但表肯定，不得被判为否定语境（否则真违规被放过）。"""
        for body in ("他不禁双手发抖", "他忍不住双手发颤"):
            with self.subTest(body=body):
                self.assertFalse(is_negated(body, body.index("双手")))

    def test_complement_negation_detected(self):
        """「V 不起 / V 不动」是汉语常见的可能补语否定，必须算否定语境。"""
        body = "他抬不起双手"
        self.assertTrue(is_negated(body, body.index("双手")),
                        "「抬不起」是补语否定，未识别会让人物状态误判为矛盾")

    def test_negation_does_not_leak_across_clauses(self):
        """否定作用域不得越过标点：前一分句的「从不」不能豁免后一分句的真实违规。"""
        body = "他从不杀妇孺，昨日却杀了守门人"
        positions = find_unnegated(body, "杀")
        self.assertEqual(positions, [body.index("杀了")],
                         "第二处「杀」是肯定语境（却），不得被前一句的「从不」豁免；实际：%s"
                         % positions)


# =====================================================================
# 组件级：report / outline_slice / context_pack
# （本节只为 D14a 覆盖率提供执行驱动 + 守住「本单元自己的契约」；
#   跨模块验收口径属 D8 / D3 / D6 的责任域，不在本节扩张。）
# =====================================================================
class TestGateRouting(BaseCase):
    """门控路由：确定性可审计，必须能回答「该触发的触发了吗」。"""

    def gate(self):
        return Gate(os.path.join(ENGINE, "config.json"), self.proj.ledger)

    def test_strip_card_preamble_isolates_template_text(self):
        """章卡前言里的示例词（爽点/反转）不得污染路由。"""
        text = "前言：玄幻写爽点，悬疑写反转。\n### 第 8 章 生死斗\n闭关三年后出关"
        out = strip_card_preamble(text)
        self.assertTrue(out.startswith("### 第 8 章"), "前言必须被剥离；实际：%r" % out[:20])
        self.assertEqual(strip_card_preamble(""), "")
        self.assertEqual(strip_card_preamble(None), "")

    def test_route_baseline_and_routed_split(self):
        base, routed, gen, log, hit_base = self.gate().route("主角闭关三年后出关", "")
        self.assertIn("E1", base, "E1 属基线专家，每章必跑")
        self.assertIn("E3", routed, "「闭关/出关」应路由 E3")
        self.assertNotIn("E3", base, "E3 非基线，不应混入基线")
        self.assertTrue(log, "命中规则组明细不得为空（否则无法诊断规则永不触发）")
        e3 = [e for e in log if "E3" in e.get("activated", [])]
        self.assertTrue(e3, "日志里应记录 E3 的激活明细")
        self.assertEqual(e3[0]["source"], "outline")

    def test_route_baseline_expert_goes_to_hit_baseline(self):
        """基线专家的路由命中要单独记录，否则其语义层永不激活。"""
        base, routed, gen, log, hit_base = self.gate().route("他突破至筑基", "")
        self.assertIn("E2", hit_base, "E2 是基线专家，命中应记入 hit_baseline")
        self.assertNotIn("E2", routed, "基线专家不重复进 routed")

    def test_route_scans_full_body(self):
        """路由按正文全文匹配；前 500 字窗口会让后段关键词整章漏检。"""
        body_far = "啊" * 600 + "闭关"
        _b, routed_far, _g, _l, _h = self.gate().route("", body_far)
        self.assertIn("E3", routed_far, "第 601 字的词也必须被路由看到（全文扫描）")
        body_near = "闭关" + "啊" * 600
        _b2, routed_near, _g2, _l2, _h2 = self.gate().route("", body_near)
        self.assertIn("E3", routed_near, "第 1 字的词必须被看到")

    def test_route_gen_expert_once(self):
        _b, _r, gen, _l, _h = self.gate().route("两人生死斗", "")
        self.assertEqual(gen, "G1", "战斗类规则应选定生成专家 G1，且只取第一个")

    def test_route_category_rule_reports_word_source(self):
        """节拍类规则（when_category）必须能命中，并标注用词来自通用默认还是本书词典。

        这条元信息是「规则永不触发」的唯一诊断手段，缺了就只能靠猜。
        """
        _b, _r, _g, log, _h = self.gate().route("这一巴掌打得全场震惊", "")
        cat = [e for e in log if e.get("category")]
        self.assertTrue(cat, "情绪回报类节拍规则应被展开并命中；实际命中组：%s"
                        % [e.get("when_contains") for e in log])
        self.assertEqual(cat[0]["category"], "情绪回报")
        self.assertEqual(cat[0]["hit_source_word"], "通用默认",
                         "本项目未提供 project_rules.json，用词应来自通用默认")

    def test_route_category_rule_prefers_project_vocabulary(self):
        """项目层 beat_vocabulary 覆盖后，命中应标注为本书词典。"""
        self.proj.write_json(
            os.path.join(self.proj.ledger, "project_rules.json"),
            {"name": "测试项目", "beat_vocabulary": {"情绪回报": ["解气"]}})
        _b, _r, _g, log, _h = self.gate().route("他心里只有一个念头：解气", "")
        cat = [e for e in log if e.get("category")]
        self.assertTrue(cat, "本项目词「解气」应命中情绪回报节拍")
        self.assertEqual(cat[0]["hit_source_word"], "本书词典")


class TestReportMerge(unittest.TestCase):
    def test_merge_hold_only_on_critical(self):
        with self.subTest(case="仅 warning"):
            _, hold = merge([{"expert": "E1", "severity": "warning", "title": "w"}],
                            8, [], None, True)
            self.assertFalse(hold, "只有 warning 时不得拦截")
        with self.subTest(case="含 critical"):
            _, hold = merge([{"expert": "E1", "severity": "critical", "title": "c"}],
                            8, [], None, True)
            self.assertTrue(hold, "critical 必须拦截")

    def test_merge_normalizes_foreign_findings(self):
        """governance 的 finding 没有 expert 键，旧实现会 KeyError 崩掉整条流水线。"""
        got = normalize_finding({"gate": "GOV", "severity": "bogus"})
        self.assertEqual(got["expert"], "GOV")
        self.assertEqual(got["severity"], "info", "未知级别必须降级为 info")
        self.assertEqual(got["title"], "（未命名发现）")

    def test_merge_flags_incomplete_detection(self):
        """专家大面积执行异常时，「没查」不能显示为「通过」。"""
        findings = [{"expert": "E%d" % i, "severity": "warning",
                     "title": "专家执行异常：boom"} for i in (1, 2)]
        md, hold = merge(findings, 8, [], None, True)
        self.assertTrue(hold, "检测不完整必须 hold")
        self.assertIn("检测不完整", md)

    def test_merge_route_log_both_formats(self):
        md_dict, _ = merge([], 8, [{"when_contains": ["闭关", "出关"], "source": "body"}], "G1", True)
        self.assertIn("闭关/出关[正文]", md_dict)
        md_list, _ = merge([], 8, [["闭关", "出关"]], None, True)
        self.assertIn("闭关/出关", md_list)


class TestOutlineSlice(unittest.TestCase):
    CARD = ("### 第 7 章 出关\n出场人物：叶尘、叶孤鸿\n第七章正文\n"
            "### 第 8 章 生死斗\n出场人物：叶尘\n第八章正文\n"
            "### 第 9 章 收尾\n第九章正文\n")

    def test_slice_chapter_status(self):
        with self.subTest(case="命中"):
            text, st = slice_chapter(self.CARD, 8)
            self.assertEqual(st, "sliced")
            self.assertIn("第八章正文", text)
            self.assertNotIn("第七章正文", text, "切片不得带入相邻章")
        with self.subTest(case="无标记=单章"):
            self.assertEqual(slice_chapter("无标记正文", 1), ("无标记正文", "single"))
        with self.subTest(case="有标记但无该章"):
            self.assertEqual(slice_chapter(self.CARD, 99), ("", "missing"))
        with self.subTest(case="空文本"):
            self.assertEqual(slice_chapter("", 1), ("", "missing"))

    def test_available_and_explain(self):
        self.assertEqual(available_chapters(self.CARD), [7, 8, 9])
        self.assertEqual(available_chapters(""), [])
        self.assertEqual(explain("sliced", 8, "c.md", [7, 8, 9]), "")
        self.assertIn("按单章文件整体使用", explain("single", 8, "c.md", None))
        msg = explain("missing", 99, "c.md", [7, 8, 9])
        self.assertIn("找不到第 99 章", msg)
        self.assertIn("7—9", msg)


class TestContextPack(BaseCase):

    def test_generation_pack_hides_spoilers(self):
        """生成态：hidden 行与伏笔谜底一律不得进入上下文。"""
        pack = context_pack.build_pack(self.cfg, self.led, {"summaries": self.proj.ledger},
                                       9, "", for_generation=True, body="叶尘拔剑")
        text = context_pack.pack_to_text(pack)
        self.assertNotIn("开天残片", text, "伏笔谜底永不进入生成上下文")
        self.assertNotIn("柳三", text, "可见性=hidden 的群像行不得注入")
        self.assertIn("叶尘", text, "known 角色必须注入")
        self.assertIn("cast", pack, "relevant 模式应记录本章判定结果供审计")

    def test_check_pack_keeps_full_ledger(self):
        pack = context_pack.build_pack(self.cfg, self.led, {"summaries": self.proj.ledger},
                                       9, "", for_generation=False, body="叶尘拔剑")
        titles = [s["title"] for s in pack["sections"]]
        self.assertFalse([t for t in titles if t.startswith("伏笔到期提醒")],
                         "检查态不应产出仅供生成用的动态提醒节；实际：%s" % titles)

    def test_naming_dedup_drops_character_rows(self):
        """relevant 模式下去重：人物类名词不再占用名词表（由人物卡单一来源提供）。"""
        pack = context_pack.build_pack(self.cfg, self.led, {"summaries": self.proj.ledger},
                                       9, "", for_generation=True, body="叶尘拔剑")
        naming = [s for s in pack["sections"] if s["title"].startswith("名词表")]
        self.assertTrue(naming, "名词表节应存在")
        self.assertNotIn("叶尘", naming[0]["text"], "人物类名词应被去重剔除")

    def test_total_budget_trim(self):
        """总预算裁剪必须真的生效（原实现键名对不上导致 BUDGET 形同虚设）。"""
        cfg = json.loads(json.dumps(self.cfg))
        cfg["quality_rules"]["inject_budget_chars"] = 300
        pack = context_pack.build_pack(cfg, self.led, {"summaries": self.proj.ledger},
                                       9, "章纲" * 50, for_generation=True, body="叶尘拔剑")
        size = sum(len(s["text"]) for s in pack["sections"])
        outline = [s for s in pack["sections"] if s["title"].startswith("本章章纲")]
        self.assertTrue(outline and outline[0]["text"].strip(),
                        "本章章纲在裁剪顺序里永不裁剪，必须保留")
        self.assertLessEqual(size, 300 + 200, "总预算裁剪后不应严重超限；实际 %d 字符" % size)


if __name__ == "__main__":
    unittest.main(verbosity=2)
