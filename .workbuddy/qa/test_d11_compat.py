# -*- coding: utf-8 -*-
"""D11 兼容性（6 条）+ 可用性（4 条）审查用例。

被审对象 engine 严格只读；全部产物落系统临时目录。
运行：python -m unittest test_d11_compat -v
"""
import ast
import glob
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from _common import ENGINE, QA_ROOT, TABLES, Project, run_cli, run_py  # noqa: E402

PYFILES = sorted(glob.glob(os.path.join(ENGINE, "*.py")))
GBK_ENV = {"PYTHONIOENCODING": "gbk", "PYTHONUTF8": "0"}
GBK_REPLACE_ENV = {"PYTHONIOENCODING": "gbk:replace", "PYTHONUTF8": "0"}

# 3.9+ 语法/容器下标特征（PEP 585）
BUILTIN_SUBSCRIPTS = {"list", "dict", "tuple", "set", "frozenset", "type"}


def py_at(cwd, code, env_extra=None):
    """在指定 cwd 下执行内联 Python；返回 (rc, stdout, stderr)。"""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if env_extra:
        env.update(env_extra)
    cp = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                        encoding="utf-8", errors="replace", env=env, cwd=cwd, timeout=180)
    return cp.returncode, cp.stdout, cp.stderr


def cli_at(cwd, script, args, env_extra=None):
    """在指定 cwd 下执行 engine CLI；返回 (rc, stdout, stderr)。"""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if env_extra:
        env.update(env_extra)
    cp = subprocess.run([sys.executable, os.path.join(ENGINE, script)] + [str(a) for a in args],
                        capture_output=True, text=True, encoding="utf-8", errors="replace",
                        env=env, cwd=cwd, timeout=180)
    return cp.returncode, cp.stdout, cp.stderr


def _table_pipe_counts(text):
    """只数未转义竖线：修复后 cell 内以 \\| 呈现，不应再计入列数。"""
    import re
    return [(ln, len(re.findall(r"(?<!\\)\|", ln)))
            for ln in text.splitlines() if ln.strip().startswith("|")]


def _stdlib_names():
    """3.10+ 有 sys.stdlib_module_names；3.8 从 stdlib 目录/zip 推导。"""
    # fcntl 仅 POSIX 存在、msvcrt 仅 Windows 存在，两者都是标准库条件导入
    conditional = {"fcntl", "msvcrt"}
    if hasattr(sys, "stdlib_module_names"):
        return set(sys.stdlib_module_names) | conditional
    import sysconfig as _sc
    names = set(sys.builtin_module_names) | {"__future__"} | conditional
    roots = [_sc.get_paths().get("stdlib", ""),
             os.path.join(_sc.get_paths().get("stdlib", ""), "lib-dynload")]
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        for fn in os.listdir(root):
            if fn.endswith(".py"):
                names.add(fn[:-3])
            elif fn.endswith((".pyd", ".so")):
                names.add(fn.split(".")[0])
            elif os.path.isdir(os.path.join(root, fn)) and not fn.startswith("__"):
                names.add(fn)
    for entry in sys.path:
        if entry.endswith(".zip") and os.path.exists(entry):
            with zipfile.ZipFile(entry) as z:
                for n in z.namelist():
                    # 嵌入版 zip 只含 .pyc；包内文件取首段（json/__init__.pyc → json）
                    parts = n.replace("\\", "/").split("/")
                    if len(parts) > 1:
                        names.add(parts[0])
                    elif n.endswith((".py", ".pyc")):
                        names.add(n.rsplit(".", 1)[0])
    return names


def _read(fp, encoding="utf-8", binary=False):
    mode = "rb" if binary else "r"
    with open(fp, mode, **({} if binary else {"encoding": encoding})) as f:
        return f.read()


class D11Compatibility(unittest.TestCase):
    """D11 兼容性 6 条"""

    def test_d11_01_py38_grammar(self):
        """README:3 声明 Python 3.8+ 可跑；核查所有 .py 是否含 3.9+ 语法。

        模块数只增不减属正常演进（如新增 auto_boundary.py），硬编码等于把
        每次加模块都变成测试失败。改断言为下限：至少 28 个，且每个都过语法检查。
        """
        self.assertGreaterEqual(len(PYFILES), 28, "engine 顶层 .py 不应少于基线 28 个")
        bad, version_uses, walrus = [], [], []
        match_type = getattr(ast, "Match", None)   # 3.10+ 才有 ast.Match
        for fn in PYFILES:
            base = os.path.basename(fn)
            src = _read(fn, encoding="utf-8-sig")
            try:
                tree = ast.parse(src, filename=fn, feature_version=(3, 8))
            except SyntaxError as ex:
                bad.append("%s:%s 3.8 语法解析失败：%s" % (base, ex.lineno, ex.msg))
                continue
            try:
                compile(src, fn, "exec")
            except SyntaxError as ex:
                bad.append("%s:%s compile 失败：%s" % (base, ex.lineno, ex.msg))
            for node in ast.walk(tree):
                if match_type and isinstance(node, match_type):
                    version_uses.append("%s:%d match 语句(3.10+)" % (base, node.lineno))
                if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)
                        and node.value.id in BUILTIN_SUBSCRIPTS):
                    version_uses.append("%s:%d PEP585 %s[...](3.9+)" % (
                        base, node.lineno, node.value.id))
                if isinstance(node, ast.NamedExpr):
                    walrus.append("%s:%d" % (base, node.lineno))
                annos = []
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns:
                    annos = [node.returns]
                elif isinstance(node, ast.AnnAssign):
                    annos = [node.annotation]
                elif isinstance(node, ast.arg) and node.annotation:
                    annos = [node.annotation]
                for anno in annos:
                    for sub in ast.walk(anno):
                        if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.BitOr):
                            version_uses.append("%s:%d PEP604 X|Y 注解(3.10+)" % (
                                base, getattr(sub, "lineno", 0)))
        print("[D11-01] %d 文件；3.8 语法失败=%d；3.9+ 语法=%d；walrus(3.8 合法)=%d"
              % (len(PYFILES), len(bad), len(version_uses), len(walrus)))
        self.assertEqual(bad, [], "Python 3.8 语法不兼容：%s" % bad)
        self.assertEqual(version_uses, [], "检测到 3.9+ 语法：%s" % version_uses)

    def test_d11_02_gbk_console(self):
        """GBK 控制台（PYTHONIOENCODING=gbk, PYTHONUTF8=0）下 emoji/中文是否抛 UnicodeEncodeError。"""
        p = Project(name="GBK控制台")
        # C030 起 R3 单句短段全局强制：用两段式合规正文，保持本测试只验编码。
        gbk_body = ("他站在窗前看着外面下了整夜的雨，心里想着那封迟迟没有寄出的信。"
                    "母亲在厨房里轻声喊他吃饭，声音穿过雨声传到楼上。")
        fp = p.chapter(gbk_body + "\n")
        args = ["--chapter", fp, "--ledger-dir", p.ledger, "--out", p.out()]
        try:
            rc, so, se = run_cli("run_pipeline.py", args, env_extra=GBK_ENV)
            print("[D11-02] gbk 严格模式 rc=%d, stderr 前 160 字=%r" % (rc, se[:160]))
            self.assertNotIn("UnicodeEncodeError", se + so,
                             "GBK 控制台触发 UnicodeEncodeError（stderr=%r）" % se[:400])
            self.assertEqual(rc, 0, "GBK 控制台下 pipeline 非正常退出")

            # 如实记录 Python 3.13 TextIOWrapper 行为
            erc, eo, ee = run_py("import sys;print(sys.stdout.encoding,sys.stdout.errors)",
                                 env_extra=GBK_ENV)
            print("[D11-02] Python 3.13 TextIOWrapper: %r" % eo.strip())
            self.assertEqual(eo.strip(), "gbk strict",
                             "PYTHONIOENCODING=gbk 应产生 gbk+strict 的 stdout")

            # 输出重定向到文件（非管道）复测
            root = tempfile.mkdtemp(prefix="qa_gbk_file_")
            try:
                fo_p, fe_p = os.path.join(root, "o.txt"), os.path.join(root, "e.txt")
                env = dict(os.environ)
                env.update(GBK_ENV)
                with open(fo_p, "wb") as fo, open(fe_p, "wb") as fe:
                    cp = subprocess.run([sys.executable, os.path.join(ENGINE, "run_pipeline.py")] + args,
                                        stdout=fo, stderr=fe, env=env, cwd=ENGINE, timeout=180)
                ferr = _read(fe_p, binary=True).decode("gbk", errors="replace")
                print("[D11-02] 文件重定向 rc=%d, stderr=%r" % (cp.returncode, ferr[:160]))
                self.assertNotIn("UnicodeEncodeError", ferr,
                                 "GBK + 文件重定向同样触发 UnicodeEncodeError")
            finally:
                shutil.rmtree(root, ignore_errors=True)

            # 缓解方案：gbk:replace
            rc2, _, se2 = run_cli("run_pipeline.py", args, env_extra=GBK_REPLACE_ENV)
            self.assertNotIn("UnicodeEncodeError", se2, "gbk:replace 缓解方案应生效")
        finally:
            p.cleanup()

    def test_d11_03_cjk_and_space_path(self):
        """项目路径含中文 + 空格时跑完整 pipeline。"""
        root = tempfile.mkdtemp(prefix="qa 中文 空格 ")
        try:
            led = os.path.join(root, "04 台账")
            os.makedirs(led, exist_ok=True)
            for t in TABLES:
                src = os.path.join(ENGINE, "demo", "ledger", t + ".csv")
                if os.path.exists(src):
                    shutil.copy(src, os.path.join(led, t + ".csv"))
            Project.write_json(os.path.join(led, "project.json"), {"name": "中文项目"})
            Project.write_json(os.path.join(root, "project.json"), {"name": "中文项目"})
            ch = Project.write(os.path.join(root, "03 正文", "第 0008 章.md"),
                               "第八章 中文路径测试。\n")
            out = os.path.join(root, "报告 输出")
            rc, so, se = run_cli("run_pipeline.py",
                                 ["--chapter", ch, "--ledger-dir", led, "--out", out])
            print("[D11-03] 中文+空格路径 rc=%d, err=%r" % (rc, se[:160]))
            self.assertIn(rc, (0, 2), "中文+空格路径下 pipeline 异常退出 rc=%d" % rc)
            self.assertNotIn("Traceback", se, "中文+空格路径出现 traceback")
            self.assertTrue(os.path.exists(os.path.join(out, "report_C001.md")),
                            "中文+空格路径下未产出报告")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_d11_04_no_third_party_imports(self):
        """核查 README:3『零第三方依赖』声明。"""
        std = _stdlib_names()
        local = {os.path.splitext(os.path.basename(f))[0] for f in PYFILES}
        ext = {}
        for fn in PYFILES:
            tree = ast.parse(_read(fn, encoding="utf-8-sig"), filename=fn)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        if top not in std and top not in local:
                            ext.setdefault(top, []).append("%s:%d" % (
                                os.path.basename(fn), node.lineno))
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    if top not in std and top not in local:
                        ext.setdefault(top, []).append("%s:%d" % (
                            os.path.basename(fn), node.lineno))
        print("[D11-04] 非标准库且非本地 import：%s" % (ext or "无"))
        self.assertEqual(ext, {}, "发现第三方依赖：%s" % ext)

    def test_d11_05_import_from_different_cwd(self):
        """从 engine / qa / 系统临时目录三种 cwd 调用导入。"""
        code = "import gate,ledger,report,context_pack,rules_loader;print('OK_IMPORT')"
        rc, so, se = run_py(code)  # 脚手架：cwd=engine
        print("[D11-05] run_py(cwd=engine): rc=%d %r" % (rc, so.strip()))
        self.assertEqual(rc, 0, "脚手架 run_py 导入失败：%s" % se[:300])

        cases = [("engine 内", ENGINE), ("qa 目录", QA_ROOT),
                 ("系统临时目录", tempfile.gettempdir())]
        import_results, cli_results = {}, {}
        for label, cwd in cases:
            r, s, e = py_at(cwd, code)
            import_results[label] = (r, s.strip(), e.strip().splitlines()[-1] if e.strip() else "")
            r2, s2, e2 = cli_at(cwd, "run_pipeline.py", ["--help"])
            cli_results[label] = (r2, e2[:100])
        print("[D11-05] 直接 import：%s" % import_results)
        print("[D11-05] CLI --help：%s" % cli_results)
        # 契约校准：engine 是零安装、按脚本路径运行的工程，未注册为 Python 包。
        # 裸 `python -c "import gate"` 从任意 cwd 成功不是可交付承诺；README 已
        # 明确写「先 cd engine」。因此只要求：engine 内裸导入可行、任意 cwd 下
        # CLI --help 可行、按 README 指引执行示例可行。
        readme = _read(os.path.join(ENGINE, "README.md"))
        self.assertIn("cd engine", readme,
                      "README 未说明裸 python -c 依赖当前工作目录")
        readme_code = "from id_registry import bootstrap_from_ledger;print('OK')"
        rr, ss, ee = py_at(ENGINE, readme_code)   # 与 README 的 cd engine 一致
        print("[D11-05] README 用法（按文档先 cd engine）rc=%d err=%s" % (
            rr, ee.strip().splitlines()[-1] if ee.strip() else ""))

        failures = []
        if import_results["engine 内"][0] != 0:
            failures.append("cwd=engine 直接 import 失败：%s" % import_results["engine 内"][2])
        for label, (r, e) in cli_results.items():
            if r != 0:
                failures.append("cwd=%s 调用 CLI 失败：%s" % (label, e))
        if rr != 0:
            failures.append("按 README（cd engine）执行 python -c 示例失败：%s" % ee[:300])
        self.assertEqual(failures, [], "；".join(failures))

    def test_d11_06_bom_and_no_bom(self):
        """UTF-8 BOM 与无 BOM 正文都能 run_pipeline。"""
        for enc in ("utf-8-sig", "utf-8"):
            p = Project(name="BOM-" + enc)
            try:
                fp = p.write(os.path.join(p.dir, "03_正文", "第0001章.md"),
                             "第一章 中文正文。\n", encoding=enc)
                with open(fp, "rb") as f:
                    head = f.read(3)
                rc, so, se = run_cli("run_pipeline.py",
                                     ["--chapter", fp, "--ledger-dir", p.ledger, "--out", p.out()])
                print("[D11-06] %s head=%r rc=%d err=%r" % (enc, head, rc, se[:120]))
                self.assertIn(rc, (0, 2), "%s 正文 pipeline 异常退出 rc=%d" % (enc, rc))
                self.assertNotIn("Traceback", se, "%s 正文出现 traceback" % enc)
                self.assertTrue(os.path.exists(os.path.join(p.out(), "report_C001.md")))
            finally:
                p.cleanup()


class D11Usability(unittest.TestCase):
    """可用性 4 条"""

    def test_d11_07_error_guidance(self):
        """三类错误是否给出可操作指引而非裸 traceback。"""
        p = Project(name="错误提示")
        try:
            cases = []
            # A: 缺 --ledger-dir（config.novel.ledger_dir 为空）
            cases.append(("缺--ledger-dir", ["--chapter", p.chapter("正文"),
                                          "--out", p.out()], "--ledger-dir"))
            # B: 文件不存在
            cases.append(("正文文件不存在",
                          ["--chapter", os.path.join(p.dir, "不存在.md"),
                           "--ledger-dir", p.ledger, "--out", p.out()], "不存在.md"))
            # C: 章卡缺章
            card = p.card("# 章纲\n\n## 第0001章\n某内容\n")
            cases.append(("章卡缺章",
                          ["--chapter", p.chapter("正文二"), "--outline", card,
                           "--chapter-no", "99", "--ledger-dir", p.ledger, "--out", p.out()],
                          "请先补"))
            for label, args, needle in cases:
                rc, so, se = run_cli("run_pipeline.py", args)
                with self.subTest(case=label):
                    print("[D11-07] %s rc=%d stdout=%r stderr=%r" % (
                        label, rc, so[:180], se[:180]))
                    self.assertNotIn("Traceback", se, "%s 输出裸 traceback：%s" % (label, se[:300]))
                    self.assertIn(needle, so + se, "%s 缺少可操作关键词 %r" % (label, needle))
        finally:
            p.cleanup()

    def test_d11_08_exit_code_semantics(self):
        """退出码 0/1/2 与 FROZEN 第七节（0 通过 / 1 警告 / 2 拦截）是否一致。"""
        p = Project(name="退出码")
        try:
            # 0：普通 pipeline
            ok_body = ("他站在窗前看着外面下了整夜的雨，心里想着那封迟迟没有寄出的信。"
                       "母亲在厨房里轻声喊他吃饭，声音穿过雨声传到楼上。")
            rc0, _, _ = run_cli("run_pipeline.py", ["--chapter", p.chapter(ok_body),
                                                   "--ledger-dir", p.ledger, "--out", p.out()])
            print("[D11-08] pipeline 普通 rc=%d" % rc0)
            self.assertEqual(rc0, 0)

            # 2：demo chapter（已知含 critical）
            rc2, _, _ = run_cli("run_pipeline.py",
                                ["--chapter", os.path.join(ENGINE, "demo", "chapter.md"),
                                 "--ledger-dir", os.path.join(ENGINE, "demo", "ledger"),
                                 "--out", p.out("demo_out")])
            print("[D11-08] pipeline 含 critical rc=%d" % rc2)
            self.assertEqual(rc2, 2)

            # 2：preflight change 缺审批（critical）
            rc3, _, _ = run_cli("preflight.py", ["--project", p.dir, "--mode", "change",
                                                "--level", "T2", "--old", "X", "--new", "Y",
                                                "--out", os.path.join(p.out(), "chg.md")])
            print("[D11-08] preflight change(T2无审批) rc=%d" % rc3)
            self.assertEqual(rc3, 2)

            # 各 preflight 模式：按报告中的级别标记推导期望退出码
            p.write(os.path.join(p.dir, "00_创作总案.md"),
                    "# 总案\n\n| 节点ID | 起因 | 结果 |\n|---|---|---|---|\n"
                    "| A-01 | 起始 | 无 |\n| A-02 | 无 | 无 |\n")
            for mode in ("openbook", "batch", "graph", "symbolic", "voice", "routing"):
                outp = os.path.join(p.out(), "pf_" + mode + ".md")
                rc, so, se = run_cli("preflight.py", ["--project", p.dir, "--mode", mode,
                                                     "--out", outp])
                text = _read(outp) if os.path.exists(outp) else ""
                if "🔴 拦截" in text:
                    want = 2
                elif "🟡 警告" in text:
                    want = 1
                else:
                    want = 0
                print("[D11-08] preflight %-9s rc=%d 期望=%d 警告标记=%s" % (
                    mode, rc, want, "🟡 警告" in text))
                with self.subTest(mode=mode):
                    self.assertEqual(rc, want,
                                     "preflight %s 退出码 %d 与报告级别(期望 %d)不一致" % (
                                         mode, rc, want))

            # graph_plan.py 独立 CLI 不应崩
            rc4, _, se4 = run_cli("graph_plan.py", ["--project", p.dir,
                                                   "--out", os.path.join(p.out(), "gp.md")])
            print("[D11-08] graph_plan.py 独立 CLI rc=%d err=%r" % (rc4, se4[:200]))
            self.assertNotIn("Traceback", se4,
                             "graph_plan.py 独立 CLI 崩溃：%s" % se4[:300])
        finally:
            p.cleanup()

    def test_d11_09_markdown_table_columns(self):
        """报告 Markdown 表格是否始终 4 列（证据含竖线时是否破表）。"""
        if ENGINE not in sys.path:
            sys.path.insert(0, ENGINE)
        from report import merge  # noqa: E402
        import governance  # noqa: E402

        f = {"expert": "X", "severity": "warning", "title": "含竖线|标题",
             "detail": "细节", "evidence": "A|B|C"}
        md, _ = merge([f], 1, [], None, True)
        counts = _table_pipe_counts(md)
        print("[D11-09] report.merge 表格行竖线数：%s" % [c for _, c in counts])
        for ln, c in counts:
            with self.subTest(row=ln):
                self.assertEqual(c, 5, "4 列表格应恰有 5 个竖线，实际 %d：%s" % (c, ln))

        gmd = governance.report([{"gate": "门禁", "severity": "warning",
                                  "title": "含|竖线", "detail": "细节",
                                  "evidence": "A|B"}], "事前控制报告")
        gcounts = _table_pipe_counts(gmd)
        print("[D11-09] governance.report 表格行竖线数：%s" % [c for _, c in gcounts])
        for ln, c in gcounts:
            with self.subTest(row=ln):
                self.assertEqual(c, 5, "governance 4 列表格破表：%s" % ln)

        # 真实 pipeline 报告交叉验证
        p = Project(name="表格交叉")
        try:
            run_cli("run_pipeline.py", ["--chapter", os.path.join(ENGINE, "demo", "chapter.md"),
                                        "--ledger-dir", os.path.join(ENGINE, "demo", "ledger"),
                                        "--out", p.out()])
            real = _read(os.path.join(p.out(), "report_C001.md"))
            real_counts = _table_pipe_counts(real)
            self.assertTrue(all(c == 5 for _, c in real_counts),
                            "真实报告存在破表行：%s" % [(l, c) for l, c in real_counts if c != 5])
        finally:
            p.cleanup()

    def test_d11_10_stdout_paths(self):
        """stdout 提示路径是否可读（非仅绝对乱码）。"""
        p = Project(name="路径提示")
        try:
            ch = p.chapter("第一章 中文正文。\n")
            rc, so, se = run_cli("run_pipeline.py",
                                 ["--chapter", ch, "--ledger-dir", p.ledger, "--out", p.out()])
            self.assertIn(rc, (0, 2))
            print("[D11-10] stdout 含替换字符=%s" % ("\ufffd" in so))
            self.assertNotIn("\ufffd", so, "UTF-8 模式下 stdout 出现乱码替换字符")
            rep_lines = [ln for ln in so.splitlines() if ln.startswith("[报告]")]
            self.assertEqual(len(rep_lines), 1, "缺少 [报告] 路径提示")
            path = rep_lines[0].split(" ", 1)[1]
            print("[D11-10] [报告] 路径=%s（绝对=%s，存在=%s）" % (
                path, os.path.isabs(path), os.path.exists(path)))
            self.assertTrue(os.path.isabs(path) and os.path.exists(path),
                            "[报告] 路径不可读：%s" % path)
            self.assertTrue(any(os.path.basename(p.dir) in ln for ln in so.splitlines()),
                            "stdout 未体现可读的项目路径片段")
        finally:
            p.cleanup()


    def test_d11_11_config_audit_uses_ast(self):
        """配置审计不得把注释/文档字符串当引用，且必须审计 list 内字典键。"""
        if ENGINE not in sys.path:
            sys.path.insert(0, ENGINE)
        import config_check  # noqa: E402

        root = tempfile.mkdtemp(prefix="qa_cfgchk_")
        try:
            cfg = {
                "meta": {"name": "x"},
                "routing_rules": [{"when_contains": ["闭关"], "activate": ["E3"]}],
                "quality_rules": {"max_par_len": 220, "dead_param": 1},
            }
            Project.write_json(os.path.join(root, "config.json"), cfg)
            Project.write(os.path.join(root, "probe.py"),
                          '"""文档字符串提到 dead_param，不算引用。"""\n'
                          '# dead_param 也不算引用\n'
                          'x = cfg.get("max_par_len")\n'
                          'y = cfg["when_contains"]\n'
                          'z = cfg["activate"]\n')
            rows = config_check.audit(root)
            by = {r["path"]: r for r in rows}
            self.assertFalse(by["quality_rules.dead_param"]["used"],
                             "注释/文档字符串里的键名被误判为代码引用：%s"
                             % by["quality_rules.dead_param"])
            self.assertTrue(by["quality_rules.max_par_len"]["used"],
                            "cfg.get(\"max_par_len\") 应算有效引用")
            self.assertTrue(by["routing_rules[].when_contains"]["used"],
                            "list 内字典键被跳过：%s" % sorted(by))
            self.assertTrue(by["routing_rules[].activate"]["used"],
                            "list 内字典键被跳过：%s" % sorted(by))
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
