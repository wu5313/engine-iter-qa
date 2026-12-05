# -*- coding: utf-8 -*-
"""D1 · CLI 契约（12 条，编号 1—12）

被审对象：D:\\Workbuddy\\写作库\\engine（严格只读）
所有产物落临时目录，禁止写 engine/output。
运行：python -m unittest test_d01_contract -v
"""
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (DEMO_CHAPTER, DEMO_OUTLINE, ENGINE, Project,
                     run_cli, walk_files)

DEMO_LEDGER = os.path.join(ENGINE, "demo", "ledger")


def _has_traceback(stderr):
    return "Traceback (most recent call last)" in (stderr or "")


def _norm(text, tmpdirs):
    for d in tmpdirs:
        text = text.replace(d, "<TMP>")
        text = text.replace(d.replace("\\", "/"), "<TMP>")
    return text


class D01CLIContract(unittest.TestCase):
    def setUp(self):
        self.p = Project("测试书名")
        self.body = self.p.chapter("叶尘出关，与叶孤鸿对峙。")

    def tearDown(self):
        self.p.cleanup()

    # ---- 1. 不传 --ledger-dir 且 config 未配置 → 退出码 1 + 明确提示 ----
    def test_01_missing_ledger_dir(self):
        out = self.p.out()
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", self.body, "--out", out])
        self.assertEqual(rc, 1, "未指定台账目录应 exit 1，实际 rc=%s\n%s\n%s" % (rc, so, se))
        self.assertFalse(_has_traceback(se), "不得抛 traceback，实际 stderr:\n%s" % se)
        self.assertIn("未指定台账目录", so, "缺明确中文提示")
        self.assertIn("--ledger-dir", so, "提示中应给出可执行的修复指引")

    # ---- 2. --chapter 文件不存在 ----
    def test_02_chapter_not_found(self):
        out = self.p.out()
        missing = os.path.join(self.p.dir, "不存在的章.md")
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", missing, "--ledger-dir", self.p.ledger,
                              "--out", out])
        # 记录现状：无论是否为缺陷，先把实测类型固定下来
        crashed = _has_traceback(se)
        detail = "rc=%s traceback=%s stderr_head=%s" % (
            rc, crashed, (se or "").strip().splitlines()[:1])
        self.assertFalse(crashed,
                         "【缺陷】正文文件不存在时直接抛 traceback 而非友好提示：%s" % detail)
        self.assertEqual(rc, 1, "应 exit 1 并给中文提示，实际 %s" % detail)

    # ---- 3. --outline 指定但文件不存在 ----
    def test_03_outline_not_found(self):
        out = self.p.out()
        missing = os.path.join(self.p.dir, "不存在的章纲.md")
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", self.body, "--outline", missing,
                              "--ledger-dir", self.p.ledger, "--out", out,
                              "--chapter-no", "8"])
        self.assertIn(rc, (0, 2), "章纲缺失不应影响主流程，rc=%s\n%s" % (rc, se))
        warned = ("章纲" in so and ("不存在" in so or "未找到" in so or "忽略" in so))
        self.assertTrue(warned,
                        "【缺陷】--outline 显式指定但文件不存在时静默降级为「无章纲」，"
                        "无任何告警。stdout:\n%s" % so)

    # ---- 4. 章卡有标记但缺该章 → exit 1 ----
    def test_04_card_missing_chapter(self):
        out = self.p.out()
        card = self.p.card("### 第 3 章 试炼\n\n叶尘试炼。\n")
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", self.body, "--outline", card,
                              "--ledger-dir", self.p.ledger, "--out", out,
                              "--chapter-no", "8"])
        self.assertEqual(rc, 1, "章卡缺该章应 exit 1，实际 %s\n%s" % (rc, so))
        self.assertIn("找不到第 8 章", so + se, "应明确告出缺哪一章")

    # ---- 5. 章卡无章节标记 → 提示「按单章文件整体使用」 ----
    def test_05_card_without_mark(self):
        out = self.p.out()
        card = self.p.card("① 本章目标：叶尘出关\n⑧ 出场人物：叶尘\n")
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", self.body, "--outline", card,
                              "--ledger-dir", self.p.ledger, "--out", out,
                              "--chapter-no", "8"])
        self.assertIn(rc, (0, 2))
        self.assertIn("按单章文件整体使用", so,
                      "无章节标记时应提示按单章整体使用，stdout:\n%s" % so)

    # ---- 6. --chapter-no 0 / 负数 / 1000 ----
    def test_06_chapter_no_edge_values(self):
        for no in (0, -1, 1000):
            with self.subTest(chapter_no=no):
                out = self.p.out("out_%s" % no)
                rc, so, se = run_cli("run_pipeline.py",
                                     ["--chapter", self.body, "--ledger-dir", self.p.ledger,
                                      "--out", out, "--chapter-no", str(no)])
                self.assertFalse(_has_traceback(se),
                                 "chapter-no=%s 抛 traceback:\n%s" % (no, se))
                reports = [os.path.basename(f) for f in walk_files(out)
                           if os.path.basename(f).startswith("report_C")]
                self.assertEqual(len(reports), 1,
                                 "chapter-no=%s 应产出 1 份报告，实际 %s\n%s" % (no, reports, so))
                expect = "report_C%03d.md" % no
                self.assertEqual(reports[0], expect,
                                 "chapter-no=%s 报告名应为 %s，实际 %s" % (no, expect, reports[0]))

    # ---- 7. 第 1000 章命名 C1000（%03d 不得截断） ----
    def test_07_report_name_1000(self):
        out = self.p.out("out_1000")
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", self.body, "--ledger-dir", self.p.ledger,
                              "--out", out, "--chapter-no", "1000"])
        names = [os.path.basename(f) for f in walk_files(out)]
        self.assertIn("report_C1000.md", names,
                      "第 1000 章报告应为 report_C1000.md，实际 %s" % names)

    # ---- 8. --pack-out 输出章号 N+1 ----
    def test_08_pack_out_next_chapter(self):
        out = self.p.out("out_pack")
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", self.body, "--ledger-dir", self.p.ledger,
                              "--out", out, "--chapter-no", "8", "--pack-out"])
        names = [os.path.basename(f) for f in walk_files(out)]
        self.assertIn("contextpack_C009.md", names,
                      "--pack-out 应产出下一章 contextpack_C009.md，实际 %s\n%s" % (names, so))

    # ---- 9. 同参数连跑两次：覆盖、内容一致 ----
    def test_09_idempotent_rerun(self):
        out = self.p.out("out_idem")
        args = ["--chapter", self.body, "--ledger-dir", self.p.ledger,
                "--out", out, "--chapter-no", "8", "--pack-out"]
        rc1, so1, se1 = run_cli("run_pipeline.py", args)
        rep = os.path.join(out, "report_C008.md")
        with open(rep, encoding="utf-8") as f:
            first = f.read()
        first_files = sorted(os.path.basename(f) for f in walk_files(out))
        rc2, so2, se2 = run_cli("run_pipeline.py", args)
        with open(rep, encoding="utf-8") as f:
            second = f.read()
        second_files = sorted(os.path.basename(f) for f in walk_files(out))
        self.assertEqual(rc1, rc2, "两次运行退出码应一致：%s vs %s" % (rc1, rc2))
        self.assertEqual(_norm(first, [self.p.dir]), _norm(second, [self.p.dir]),
                         "同参数两次运行报告内容应完全一致（除路径）")
        self.assertEqual(first_files, second_files,
                         "第二次运行不得新增文件（无累积）：%s vs %s" % (first_files, second_files))

    # ---- 10. 中文 + 空格路径 ----
    def test_10_chinese_space_path(self):
        root = tempfile.mkdtemp(prefix="qa_")
        proj = os.path.join(root, "测 试 项目")
        led = os.path.join(proj, "04_台账")
        os.makedirs(led, exist_ok=True)
        import shutil
        for fn in os.listdir(DEMO_LEDGER):
            shutil.copy(os.path.join(DEMO_LEDGER, fn), os.path.join(led, fn))
        body = Project.write(os.path.join(proj, "03_正文", "第 8 章.md"), "叶尘出关。")
        card = Project.write(os.path.join(proj, "02_大纲", "03_章卡 第1-30章.md"),
                             "### 第 8 章 出关\n\n叶尘出关。\n")
        out = os.path.join(proj, "05_质检 输出")
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", body, "--outline", card, "--ledger-dir", led,
                              "--out", out, "--chapter-no", "8"])
        self.assertFalse(_has_traceback(se), "中文+空格路径抛 traceback:\n%s" % se)
        self.assertIn(rc, (0, 2), "中文+空格路径应正常完成，rc=%s\n%s\n%s" % (rc, so, se))
        self.assertTrue(os.path.exists(os.path.join(out, "report_C008.md")),
                        "中文+空格路径下报告未落盘")
        import shutil as _sh
        _sh.rmtree(root, ignore_errors=True)

    # ---- 11. --out 不存在 → 自动创建 ----
    def test_11_out_autocreate(self):
        out = os.path.join(self.p.dir, "不存在的", "多层", "输出")
        self.assertFalse(os.path.exists(out))
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", self.body, "--ledger-dir", self.p.ledger,
                              "--out", out, "--chapter-no", "8"])
        self.assertTrue(os.path.isdir(out), "--out 不存在时应自动创建，rc=%s\n%s" % (rc, se))
        self.assertTrue(os.path.exists(os.path.join(out, "report_C008.md")),
                        "自动创建目录后报告应落盘\n%s" % so)

    # ---- 12. 三类产物按声明落盘 ----
    def test_12_three_artifact_kinds(self):
        out = self.p.out("out_kinds")
        card = self.p.card("### 第 8 章 生死斗\n\n② 冲突：叶尘 vs 叶孤鸿，战斗对决。\n")
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", self.body, "--outline", card,
                              "--ledger-dir", self.p.ledger, "--out", out,
                              "--chapter-no", "8"])
        files = [os.path.relpath(f, out) for f in walk_files(out)]
        base = [os.path.basename(f) for f in files]
        self.assertIn("report_C008.md", base, "缺质检报告，实际 %s" % files)
        self.assertTrue(any(re.match(r"^guide_C008_G\d\.md$", b) for b in base),
                        "缺生成指导 guide_C008_Gx.md，实际 %s" % files)
        tasks = [f for f in files if f.replace("\\", "/").startswith("质检任务/")]
        self.assertTrue(tasks, "缺质检任务 task_*.md，实际 %s\nstdout:\n%s" % (files, so))
        for t in tasks:
            self.assertRegex(os.path.basename(t), r"^task_C008_E\d+\.md$",
                             "任务包命名不符 task_C%03d_Exx.md：%s" % (8, t))


if __name__ == "__main__":
    unittest.main(verbosity=2)
