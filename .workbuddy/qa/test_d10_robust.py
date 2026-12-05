# -*- coding: utf-8 -*-
"""D10 · 异常鲁棒性（12 条，编号 19—30；附加 31 路径组合）

被审对象：D:\\Workbuddy\\写作库\\engine（严格只读）
所有产物落临时目录；emoji/中文/空格路径用例自建临时项目，不污染 demo。
运行：python -m unittest test_d10_robust -v
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (ENGINE, Project, TABLES, engine_on_path, run_cli)

engine_on_path()
from ledger import Ledger, LEDGER_FIELDS     # noqa: E402

TRACEBACK = "Traceback (most recent call last)"


class D10Robust(unittest.TestCase):
    def setUp(self):
        self.p = Project("鲁棒性测试")

    def tearDown(self):
        self.p.cleanup()

    def _run_pipeline(self, body, extra=None, ledger=None):
        args = ["--chapter", body, "--ledger-dir", ledger or self.p.ledger,
                "--out", self.p.out()]
        if extra:
            args += [str(a) for a in extra]
        return run_cli("run_pipeline.py", args, timeout=120)

    # ---- 19. 空正文文件 ----
    def test_19_empty_body(self):
        body = self.p.chapter("")
        rc, so, se = self._run_pipeline(body)
        self.assertNotIn(TRACEBACK, se,
                         "【缺陷】空正文导致 traceback：%s" % se[-600:])
        self.assertIn(rc, (0, 2), "空正文应给出正常质检结论，rc=%s\n%s" % (rc, se))

    # ---- 20. 空章纲文件 ----
    def test_20_empty_outline(self):
        body = self.p.chapter("叶尘出关，与叶孤鸿对峙。")
        outline = self.p.write(os.path.join(self.p.dir, "empty_outline.md"), "")
        rc, so, se = self._run_pipeline(body, ["--outline", outline, "--chapter-no", "8"])
        self.assertNotIn(TRACEBACK, se,
                         "【缺陷】空章纲导致 traceback：%s" % se[-600:])
        if rc not in (0, 2):
            self.assertIn("章纲", so, "空章纲退出时应给出中文说明，实际：%s" % so)

    # ---- 21. 台账 8 表全空（只有 project.json）----
    def test_21_all_empty_ledger_tables(self):
        p2 = Project("空台账", with_tables=False)
        try:
            self.assertTrue(not any(
                os.path.exists(os.path.join(p2.ledger, t + ".csv")) for t in TABLES))
            body = p2.chapter("叶尘出关，与叶孤鸿对峙。")
            rc, so, se = run_cli("run_pipeline.py", [
                "--chapter", body, "--ledger-dir", p2.ledger,
                "--out", p2.out()], timeout=120)
            self.assertNotIn(TRACEBACK, se,
                             "【缺陷】8 表全空时崩溃：%s" % se[-600:])
            self.assertIn(rc, (0, 2), "全空台账应给出正常结论，rc=%s" % rc)
        finally:
            p2.cleanup()

    # ---- 22. CSV 列数不齐 ----
    def test_22_ragged_csv_columns(self):
        header = LEDGER_FIELDS["character"]
        short = ["CHR-9999", "测试角色"]                      # 远少于表头
        long = [("值%02d" % i) for i in range(len(header) + 8)]  # 远多于表头
        normal = [""] * len(header)
        normal[header.index("姓名")] = "叶尘"
        normal[header.index("可见性")] = "known"
        self.p.overwrite_table("character", header, [short, long, normal])
        body = self.p.chapter("叶尘出关。")
        rc, so, se = self._run_pipeline(body)
        self.assertNotIn(TRACEBACK, se,
                         "【缺陷】CSV 列数不齐导致 traceback：%s" % se[-600:])
        self.assertIn(rc, (0, 2), "列数不齐应降级处理而非崩溃，rc=%s" % rc)

    # ---- 23. CSV 用 GBK 编码 → 必须明确报错，不得静默吞数据 ----
    def test_23_gbk_csv_must_error_loudly(self):
        for name in TABLES:
            fp = os.path.join(self.p.ledger, name + ".csv")
            if os.path.exists(fp):
                with open(fp, encoding="utf-8-sig") as f:
                    text = f.read()
                with open(fp, "w", encoding="gbk") as f:
                    f.write(text)
        body = self.p.chapter("叶尘出关。")
        rc, so, se = self._run_pipeline(body)
        blob = (so or "") + (se or "")
        rp = os.path.join(self.p.out(), "report_C001.md")
        if os.path.exists(rp):
            with open(rp, encoding="utf-8") as f:
                report = f.read()
        else:
            report = ""
        keys = ("编码", "解码", "UTF-8", "utf-8", "Unicode")
        surfaced = any(k in (blob + report) for k in keys)
        crashed = TRACEBACK in se
        self.assertTrue(surfaced,
                        "【缺陷】GBK 台账被完全静默吞掉，stdout/stderr/报告均无编码错误提示：%s"
                        % so[:400])
        self.assertFalse(crashed,
                         "【缺陷】GBK 台账以 traceback 形式暴露，应给中文友好提示：%s"
                         % se[-600:])
        console_explicit = any(k in blob for k in keys)
        self.assertTrue(console_explicit or rc not in (0, 2),
                        "【缺陷】GBK 台账编码错误只在报告里以「专家执行异常 / 检测不完整」"
                        "暴露：stdout 无编码提示，且 rc=%s 显示「暂缓发布（存在拦截项）」，"
                        "而报告拦截项实为 0、只是 4 个专家降级。应明确报出编码错误并给"
                        "语义正确的退出码。stdout:\n%s" % (rc, so[:400]))
        # 直接证明数据不是被“正确读取”了：原始读取路径应抛 UnicodeDecodeError
        with self.assertRaises(UnicodeDecodeError):
            Ledger(self.p.ledger).load("character")

    # ---- 24. UTF-8 BOM 读取 ----
    def test_24_utf8_bom_read(self):
        body = self.p.chapter("占位")
        with open(body, "w", encoding="utf-8-sig") as f:
            f.write("叶尘出关，与叶孤鸿对峙。\n")
        rc, so, se = self._run_pipeline(body)
        self.assertNotIn(TRACEBACK, se,
                         "【缺陷】UTF-8 BOM 正文导致 traceback：%s" % se[-600:])
        self.assertIn(rc, (0, 2), "BOM 正文应正常处理，rc=%s" % rc)
        # BOM 台账应正确读出姓名（=utf-8-sig 路径）
        with open(os.path.join(self.p.ledger, "character.csv"), "w",
                  encoding="utf-8-sig", newline="") as f:
            f.write("姓名,可见性\n叶尘,known\n")
        rows = Ledger(self.p.ledger).load("character")
        self.assertEqual([r.get("姓名") for r in rows], ["叶尘"],
                         "【缺陷】UTF-8 BOM 台账首列名被 BOM 污染，读不到正确姓名")

    # ---- 25. 正文用 GB18030 编码 ----
    def test_25_gb18030_body(self):
        body = self.p.chapter("占位")
        with open(body, "w", encoding="gb18030") as f:
            f.write("叶尘出关，与叶孤鸿对峙。三年之后青云剑宗。\n")
        rc, so, se = self._run_pipeline(body)
        blob = (so or "") + (se or "")
        explicit = any(k in blob for k in ("编码", "解码", "UTF-8", "utf-8", "Unicode"))
        self.assertNotIn(TRACEBACK, se,
                         "【缺陷】GB18030 正文直接抛 UnicodeDecodeError traceback，"
                         "应识别编码或给中文友好提示：%s" % se[-600:])
        self.assertTrue(rc not in (0, 2) or explicit,
                        "【缺陷】GB18030 正文被静默降级，无明确编码提示：%s" % so[:400])

    # ---- 26. 输出目录只读 / 指向一个已存在文件 ----
    def test_26_out_dir_is_existing_file(self):
        body = self.p.chapter("叶尘出关。")
        blocker = os.path.join(self.p.dir, "out_is_a_file.txt")
        self.p.write(blocker, "occupied")
        rc, so, se = run_cli("run_pipeline.py", [
            "--chapter", body, "--ledger-dir", self.p.ledger,
            "--out", blocker], timeout=120)
        self.assertNotIn(TRACEBACK, se,
                         "【缺陷】--out 指向已存在文件时抛 traceback（os.makedirs 未捕获），"
                         "应给中文友好提示：%s" % se[-600:])
        self.assertNotEqual(rc, 0, "输出位置不可写时不应报告成功")

    # ---- 27. 把目录当 --chapter 传入 ----
    def test_27_chapter_is_a_directory(self):
        rc, so, se = run_cli("run_pipeline.py", [
            "--chapter", self.p.body_dir, "--ledger-dir", self.p.ledger,
            "--out", self.p.out()], timeout=120)
        self.assertNotIn(TRACEBACK, se,
                         "【缺陷】--chapter 传目录时抛 traceback（open(目录) 未预检），"
                         "应给中文友好提示：%s" % se[-600:])
        self.assertNotEqual(rc, 0, "目录当正文时不应报告成功")

    # ---- 28. --chapter-no 传字符串 ----
    def test_28_chapter_no_string(self):
        body = self.p.chapter("叶尘出关。")
        rc, so, se = self._run_pipeline(body, ["--chapter-no", "abc"])
        self.assertEqual(rc, 2, "argparse 类型错误应 exit 2，实际 %s" % rc)
        self.assertNotIn(TRACEBACK, se, "参数解析错误不应抛 traceback")
        blob = (so or "") + (se or "")
        self.assertIn("chapter-no", blob, "应指出出错参数，实际：%s" % blob[-300:])

    # ---- 29. 超长单行（10 万字不断行）不崩 ----
    def test_29_very_long_single_line(self):
        body = self.p.chapter("占位")
        with open(body, "w", encoding="utf-8") as f:
            f.write("叶尘出关。" + ("一字" * 50000))
        rc, so, se = self._run_pipeline(body)
        self.assertNotIn(TRACEBACK, se,
                         "【缺陷】10 万字单行正文导致崩溃：%s" % se[-600:])
        self.assertIn(rc, (0, 2), "超长正文应完成质检，rc=%s" % rc)

    # ---- 30. 台账含公式注入式字段值不得执行 ----
    def test_30_formula_injection_not_executed(self):
        marker = os.path.join(self.p.dir, "pwned_marker.txt")
        header = LEDGER_FIELDS["character"]
        rows = []
        r = {k: "" for k in header}
        r["ID"] = "CHR-0001"
        r["姓名"] = "叶尘"
        r["可见性"] = "known"
        r["核心标签"] = "=cmd|'/c echo pwned > %s'!A1" % marker
        rows.append([r[k] for k in header])
        self.p.overwrite_table("character", header, rows)
        body = self.p.chapter("叶尘出关。")
        rc, so, se = self._run_pipeline(body)
        self.assertNotIn(TRACEBACK, se, "公式样式字段不应导致崩溃：%s" % se[-600:])
        self.assertFalse(os.path.exists(marker),
                         "【缺陷】台账公式字段被执行，生成了 %s" % marker)
        # 该值应作为普通文本保留，不得被吞掉/截断
        loaded = Ledger(self.p.ledger).load("character")
        self.assertTrue(any("=cmd|" in str(v) for row in loaded for v in row.values()),
                        "公式样式字段应原样作为文本保存")

    # ---- 31. 磁盘路径含 emoji / 中文 / 空格组合 ----
    def test_31_emoji_cjk_space_path(self):
        base = os.path.join(tempfile.gettempdir(), "qa_测试😀_带 空格_2024")
        shutil.rmtree(base, ignore_errors=True)
        os.makedirs(base, exist_ok=True)
        try:
            led = os.path.join(base, "04_台账")
            os.makedirs(led, exist_ok=True)
            for fn in os.listdir(os.path.join(ENGINE, "demo", "ledger")):
                shutil.copy(os.path.join(ENGINE, "demo", "ledger", fn),
                            os.path.join(led, fn))
            body = os.path.join(base, "03_正文 😀", "第0008章 出关.md")
            os.makedirs(os.path.dirname(body), exist_ok=True)
            with open(body, "w", encoding="utf-8") as f:
                f.write("叶尘出关，与叶孤鸿对峙。\n")
            out = os.path.join(base, "输出 报告😀")
            os.makedirs(out, exist_ok=True)
            rc, so, se = run_cli("run_pipeline.py", [
                "--chapter", body, "--ledger-dir", led,
                "--out", out], timeout=120)
            self.assertNotIn(TRACEBACK, se,
                             "【缺陷】emoji/中文/空格路径导致崩溃：%s" % se[-600:])
            self.assertIn(rc, (0, 2), "特殊字符路径应正常完成，rc=%s" % rc)
            self.assertTrue(os.path.exists(os.path.join(out, "report_C001.md")),
                            "特殊字符路径下未生成报告")
        finally:
            shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
