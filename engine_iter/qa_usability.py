# -*- coding: utf-8 -*-
"""C105-ITER 可用性测试（开发者工具口径，零第三方依赖）。

覆盖四个可证伪点：
1. 五个核心 CLI 的 --help：exit 0、必填参数列出、示例缺口落 JSON（不伪造示例）；
2. 缺必填参数：exit≠0、stderr 同时给「缺什么」与「怎么补」（usage/参数名）；
3. 提示前缀一致性审计：output/usability/prefix_audit.json，只记录、不判 critical；
4. 退出码契约：以 report.exit_code() 为唯一真相源生成 CLI_CONTRACT.md，
   并断言文档表与实现取值一致；第 4 码 3 明确标注为测试夹具字段来源。

运行：python -m pytest qa_usability.py -q
"""
from __future__ import unicode_literals

import ast
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import report  # noqa: E402  —— 退出码唯一真相源

CLIS = ("run_pipeline.py", "config_check.py", "dashboard.py",
        "quality_profile.py", "wordcount.py")
PREFIXES = ("错误：", "❌", "[ERROR]", "[fail-closed]")
USABILITY_DIR = os.path.join(HERE, "output", "usability")
HELP_AUDIT = os.path.join(USABILITY_DIR, "help_audit.json")
PREFIX_AUDIT = os.path.join(USABILITY_DIR, "prefix_audit.json")
CONTRACT_MD = os.path.join(HERE, "CLI_CONTRACT.md")


def _write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)


def _run(args, timeout=120):
    """子进程取原始 stdout/stderr；强制 UTF-8，避免 Windows cp936 误判。"""
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    cp = subprocess.run([sys.executable] + list(args), cwd=HERE, env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        encoding="utf-8", errors="replace", timeout=timeout)
    return cp.returncode, cp.stdout, cp.stderr


def _cli_spec(filename):
    """从 AST 提取 argparse 必填项；display 对齐 argparse usage 写法。"""
    path = os.path.join(HERE, filename)
    with io.open(path, encoding="utf-8-sig") as f:
        tree = ast.parse(f.read(), filename=path)
    has_parser, required = False, []

    def _str_list(node):
        if isinstance(node, (ast.List, ast.Tuple)):
            return [e.value for e in node.elts
                    if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        return []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr == "ArgumentParser":
            has_parser = True
        if node.func.attr != "add_argument" or not node.args:
            continue
        first = node.args[0]
        if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
            continue
        name = first.value
        kw = {k.arg: k.value for k in node.keywords}
        display = name
        if name.startswith("-"):
            flag = kw.get("required")
            is_required = (isinstance(flag, ast.Constant) and flag.value is True)
        else:
            is_required = True
            nargs = kw.get("nargs")
            if isinstance(nargs, ast.Constant) and nargs.value in ("?", "*"):
                is_required = False
            choices = _str_list(kw["choices"]) if "choices" in kw else []
            if choices:
                display = "{%s}" % ",".join(choices)
        if is_required:
            required.append({"name": name, "display": display})
    # 去重且保持源码顺序
    seen, uniq = set(), []
    for item in required:
        if item["name"] not in seen:
            seen.add(item["name"])
            uniq.append(item)
    return {"has_argparse": has_parser, "required": uniq}


def _source_line(filename, needle):
    with io.open(os.path.join(HERE, filename), encoding="utf-8-sig") as f:
        for no, line in enumerate(f, 1):
            if needle in line:
                return no
    return 0


def _truth_rows():
    """真实调用 report.exit_code() 生成文档行，绝不手抄常量。"""
    critical = [{"severity": "critical", "title": "示例拦截项"}]
    warning = [{"severity": "warning", "title": "示例警告项"}]
    specs = [
        ("empty", "通过", "findings=[] 且 incomplete=False、error=False",
         "report.exit_code([])"),
        ("error", "错误 / 前置校验失败", "error=True（路径、台账、配置等入参错误）",
         "report.exit_code([], error=True)"),
        ("warning", "警告按错误处理", "warning_as_error=True 且存在 warning",
         "report.exit_code(warning, warning_as_error=True)"),
        ("critical", "拦截 / 检测不完整", "存在 critical 或 incomplete=True",
         "report.exit_code(critical)"),
        ("incomplete", "拦截 / 检测不完整", "incomplete=True（专家执行异常等）",
         "report.exit_code([], incomplete=True)"),
    ]
    calls = {
        "empty": lambda: report.exit_code([]),
        "error": lambda: report.exit_code([], error=True),
        "warning": lambda: report.exit_code(warning, warning_as_error=True),
        "critical": lambda: report.exit_code(critical),
        "incomplete": lambda: report.exit_code([], incomplete=True),
    }
    return [{"key": key, "code": calls[key](), "meaning": meaning,
             "condition": condition, "call": call}
            for key, meaning, condition, call in specs]


def _render_contract(rows):
    c097 = _source_line("qa_c097.py", "baseline_exit_code")
    rp = _source_line("run_pipeline.py", '"baseline_exit_code": planned_exit')
    truth_line = _source_line("report.py", "def exit_code(")
    grouped = {}
    for row in rows:
        g = grouped.setdefault(row["code"], {"meaning": [], "condition": [], "call": []})
        if row["meaning"] not in g["meaning"]:
            g["meaning"].append(row["meaning"])
        g["condition"].append(row["condition"])
        g["call"].append(row["call"])
    lines = [
        "# CLI 退出码契约（C105-ITER）",
        "",
        "> 本文件由 `qa_usability.py` 从 `report.exit_code()` 生成，禁止手工改表。",
        "> 真相源：`report.py:%d`（全引擎唯一 findings→退出码映射）。" % truth_line,
        "",
        "| 退出码 | 语义 | 触发条件 | 真相源调用 |",
        "|---|---|---|---|",
    ]
    for code in sorted(grouped):
        g = grouped[code]
        lines.append("| %d | %s | %s | %s |" % (
            code, " / ".join(g["meaning"]), "；".join(g["condition"]),
            "、".join("`%s`" % c for c in g["call"])))
    lines += [
        "",
        "## 第 4 码 3 的来源（非进程退出码，不得新增为 CLI 契约）",
        "",
        "- `qa_c097.py:%d` 断言工具产物 `gate.baseline_exit_code == 3`；"
        "该值由 `run_pipeline.py:%d` 的 `_gate_snapshot(planned_exit)` 写入，"
        "是测试夹具注入的**基线快照字段**，不是 `sys.exit(3)`，也不是 report 的返回值。" % (
            c097, rp),
        "- `report.exit_code()` 的返回集合只有 0/1/2；CLI 不得把 3 当作新的进程退出码。",
        "",
        "## CLI 观测补充（数值相同、语义需区分）",
        "",
        "- `run_pipeline.py --help` → 0；缺 `--chapter` → 2（argparse 解析错误，"
        "与 report 的 2=HOLD **数值相同但语义不同**）；"
        "正文存在但缺台账 → 1（前置错误）。",
        "- `dashboard.py` / `quality_profile.py` 缺必填参数 → 2（argparse 解析错误）。",
        "- `wordcount.py` 是纯函数模块、无 argparse CLI；`--help` 返回 0 但无 usage，"
        "该缺口记入 `output/usability/help_audit.json`，不伪造用法。",
        "",
    ]
    return "\n".join(lines)


class UsabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.help_audit = cls._build_help_audit()
        _write_json(HELP_AUDIT, cls.help_audit)
        cls.prefix_audit = cls._build_prefix_audit()
        _write_json(PREFIX_AUDIT, cls.prefix_audit)

    @staticmethod
    def _build_help_audit():
        records, gaps = [], []
        for cli in CLIS:
            rc, out, err = _run([cli, "--help"])
            spec = _cli_spec(cli)
            usage, collecting = "", False
            for line in out.splitlines():
                if line.startswith("usage:"):
                    usage, collecting = line, True
                    continue
                if collecting:
                    if not line.strip():
                        break
                    usage += "\n" + line
            has_example = bool(re.search(
                r"(示例|example|for example|e\.g\.|python\s+\S+\.py\s+-)", out, re.I))
            record = {"cli": cli, "exit_code": rc, "has_argparse": spec["has_argparse"],
                      "required": [i["name"] for i in spec["required"]],
                      "usage_first_line": usage, "has_copyable_example": has_example}
            records.append(record)
            if not spec["has_argparse"]:
                gaps.append({"cli": cli, "gap": "no_argparse_cli",
                             "detail": "--help 返回 0 但无 usage/必填参数；模块仅提供纯函数"})
            if not has_example:
                gaps.append({"cli": cli, "gap": "no_copyable_example_in_help",
                             "detail": "--help 未提供可复制命令示例；开发者需从 README 取示例"})
        return {"change_id": "C105-ITER", "status": "advisory_gaps_recorded",
                "note": "示例缺口只记录、不判失败；不伪造不存在的示例。",
                "records": records, "gaps": gaps}

    @staticmethod
    def _build_prefix_audit():
        hits = []
        for fn in sorted(os.listdir(HERE)):
            if not fn.endswith(".py"):
                continue
            with io.open(os.path.join(HERE, fn), encoding="utf-8-sig") as f:
                text = f.read()
            for prefix in PREFIXES:
                n = text.count(prefix)
                if n:
                    hits.append({"file": fn, "prefix": prefix, "count": n})
        counts = {p: sum(h["count"] for h in hits if h["prefix"] == p) for p in PREFIXES}
        by_file = {}
        for h in hits:
            by_file.setdefault(h["file"], set()).add(h["prefix"])
        mixed = sorted(k for k, v in by_file.items() if len(v) > 1)
        return {"change_id": "C105-ITER", "status": "advisory_not_critical",
                "scope": "engine_iter/*.py 源码字面量（含 qa_*.py）",
                "prefixes": list(PREFIXES), "counts": counts,
                "files_with_multiple_prefixes": mixed, "hits": hits,
                "recommendation": "开发者工具口径：统一为『错误：』+[ERROR] 仅用于前置校验；"
                                  "本轮只记录不一致，不下 critical 判定。",
                "note": "不写 critical 字段；一致性报告供主理人复验。"}

    def test_01_help_exit_zero_and_required_flags_listed(self):
        for rec in self.help_audit["records"]:
            self.assertEqual(rec["exit_code"], 0,
                             "%s --help 应 exit 0，实测 %s" % (rec["cli"], rec["exit_code"]))
            spec = _cli_spec(rec["cli"])
            if spec["has_argparse"]:
                self.assertTrue(rec["usage_first_line"],
                                "%s --help 缺 usage" % rec["cli"])
                for item in spec["required"]:
                    self.assertTrue(item["name"] in rec["usage_first_line"] or
                                    item["display"] in rec["usage_first_line"],
                                    "%s --help 未列出必填 %s" % (rec["cli"], item["name"]))
        # 缺口必须被记录，而不是被伪装成示例
        gaps = self.help_audit["gaps"]
        self.assertTrue(any(g["cli"] == "wordcount.py" and
                            g["gap"] == "no_argparse_cli" for g in gaps))
        self.assertTrue(all(g["gap"] in ("no_argparse_cli", "no_copyable_example_in_help")
                            for g in gaps))

    def test_02_missing_required_args_are_actionable(self):
        for cli in CLIS:
            spec = _cli_spec(cli)
            if not spec["has_argparse"] or not spec["required"]:
                continue  # config_check.py 无必填项；wordcount.py 无 CLI
            rc, out, err = _run([cli])
            self.assertNotEqual(rc, 0, "%s 缺参不应返回 0" % cli)
            self.assertIn("usage:", err.lower(), "%s 缺参未给用法（怎么补）" % cli)
            self.assertIn("required", err.lower(), "%s 缺参未说明缺什么" % cli)
            for item in spec["required"]:
                self.assertTrue(item["name"] in err or item["display"] in err,
                                "%s 缺参提示未列出 %s" % (cli, item["name"]))
        # 语义层缺参（argparse 通过但前置校验拒绝）必须给中文可操作提示
        tmp = tempfile.mkdtemp(prefix="qa_usability_")
        try:
            rc, out, err = _run(["run_pipeline.py", "--chapter",
                                 os.path.join(HERE, "demo", "chapter.md"),
                                 "--ledger-dir", "", "--out", tmp])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        text = out + err
        self.assertEqual(rc, 1, text)
        self.assertIn("未指定台账目录", text)
        self.assertIn("--ledger-dir", text)

    def test_03_prefix_audit_is_advisory_and_written(self):
        self.assertTrue(os.path.isfile(PREFIX_AUDIT))
        with io.open(PREFIX_AUDIT, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["status"], "advisory_not_critical")
        self.assertNotIn("severity", data)
        self.assertTrue(data["counts"]["错误："] > 0)
        self.assertTrue(data["counts"]["[ERROR]"] > 0)
        self.assertIn("run_pipeline.py", data["files_with_multiple_prefixes"])

    def test_04_exit_code_contract_generated_from_truth_source(self):
        rows = _truth_rows()
        doc = _render_contract(rows)
        with io.open(CONTRACT_MD, "w", encoding="utf-8") as f:
            f.write(doc)
        with io.open(CONTRACT_MD, encoding="utf-8") as f:
            on_disk = f.read()
        self.assertEqual(on_disk, doc)
        self.assertEqual([r["code"] for r in rows][:2], [0, 1])
        self.assertEqual({r["code"] for r in rows}, {0, 1, 2})
        for row in rows:
            self.assertIn("| %d |" % row["code"], on_disk)
            self.assertIn(row["meaning"], on_disk)
        self.assertIn("baseline_exit_code == 3", on_disk)
        self.assertIn("不是 `sys.exit(3)`", on_disk)
        # 文档表必须与实现逐格一致（重新取 truth source，不缓存）
        # 重新调用真相源，避免文档与实现共用缓存常量形成自证
        warning = [{"severity": "warning", "title": "示例警告项"}]
        critical = [{"severity": "critical", "title": "示例拦截项"}]
        fresh = {
            "empty": report.exit_code([]),
            "error": report.exit_code([], error=True),
            "warning": report.exit_code(warning, warning_as_error=True),
            "critical": report.exit_code(critical),
            "incomplete": report.exit_code([], incomplete=True),
        }
        for row in rows:
            self.assertEqual(fresh[row["key"]], row["code"],
                             "%s 文档与实现漂移" % row["call"])
        with io.open(os.path.join(HERE, "report.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("return 3", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
