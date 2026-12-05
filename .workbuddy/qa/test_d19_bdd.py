# -*- coding: utf-8 -*-
"""D19 可执行 BDD：零第三方依赖的 Gherkin 子集 runner。

读取 features/t13_core_journey.feature，逐 Scenario 执行 Given/When/Then/And。
目的：把「BDD 零 .feature」的阻断变成可复跑证据，而不是只放一个文本文件。
"""
import os
import re
import shutil
import sys
import tempfile
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
if _QA not in sys.path:
    sys.path.insert(0, _QA)
from _common import DEMO_CHAPTER, DEMO_LEDGER, DEMO_OUTLINE, Project, run_cli  # noqa: E402
from _common import engine_on_path  # noqa: E402
engine_on_path()
from llm import TASK_SUBDIR  # noqa: E402

FEATURE = os.path.join(_QA, "features", "t13_core_journey.feature")


def parse_feature(path=FEATURE):
    scenarios = []
    current = None
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if line.startswith("Scenario:"):
                current = {"name": line.split(":", 1)[1].strip(), "steps": []}
                scenarios.append(current)
            elif current and re.match(r"^(Given|When|Then|And)\s+", line):
                current["steps"].append(line)
    return scenarios


class T19BDDCoreJourney(unittest.TestCase):
    def setUp(self):
        self.ctx = {"proj": None, "out": None, "rc": None, "stdout": "", "stderr": "",
                    "report": "", "task_out": None}

    def tearDown(self):
        if self.ctx.get("proj"):
            self.ctx["proj"].cleanup()
        if self.ctx.get("task_out") and os.path.isdir(self.ctx["task_out"]):
            shutil.rmtree(self.ctx["task_out"], ignore_errors=True)

    # ---- steps ----
    def _given_no_card(self, _):
        p = Project("BDD无章卡")
        self.ctx["proj"] = p
        self.ctx["out"] = p.out("out")
        # 真正的临时项目：正文/章纲/台账都落临时目录，而不是借 demo 路径冒充。
        self.ctx["body"] = p.chapter(Project.read(DEMO_CHAPTER), name="第0008章.md")
        self.ctx["outline"] = p.write(os.path.join(p.dir, "outline.md"),
                                       Project.read(DEMO_OUTLINE))
        self.ctx["ledger"] = p.ledger

    def _given_card_budget(self, _):
        p = Project("BDD字数不足")
        p.write(os.path.join(p.dir, "02_大纲", "章卡.md"),
                "### 第 8 章\n- **字数分解**：1000 字\n")
        self._prepare_custom(p)

    def _given_card_missing_budget(self, _):
        p = Project("BDD缺预算")
        p.write(os.path.join(p.dir, "02_大纲", "章卡.md"),
                "### 第 7 章\n- **字数分解**：1000 字\n")
        self._prepare_custom(p)

    def _given_card_root(self, _):
        p = Project("BDD根目录章卡")
        p.write(os.path.join(p.dir, "章卡.md"),
                "### 第 8 章\n- **字数分解**：1000 字\n")
        self._prepare_custom(p)

    def _prepare_custom(self, p):
        self.ctx["proj"] = p
        self.ctx["out"] = p.out("out")
        self.ctx["body"] = p.chapter("测" * 100)
        self.ctx["outline"] = None
        self.ctx["ledger"] = p.ledger

    def _given_task_out(self, _):
        self.ctx["task_out"] = tempfile.mkdtemp(prefix="qa_bdd_eval_")

    def _when_demo_pipeline(self, _):
        args = ["--chapter", self.ctx["body"], "--outline", self.ctx["outline"],
                "--chapter-no", "8", "--ledger-dir", self.ctx["ledger"],
                "--out", self.ctx["out"]]
        self.ctx["rc"], self.ctx["stdout"], self.ctx["stderr"] = run_cli("run_pipeline.py", args)

    def _when_custom_pipeline(self, _):
        args = ["--chapter", self.ctx["body"], "--chapter-no", "8",
                "--ledger-dir", self.ctx["ledger"], "--out", self.ctx["out"]]
        if self.ctx.get("outline"):
            args += ["--outline", self.ctx["outline"]]
        self.ctx["rc"], self.ctx["stdout"], self.ctx["stderr"] = run_cli("run_pipeline.py", args)
        rp = os.path.join(self.ctx["out"], "report_C008.md")
        if os.path.exists(rp):
            with open(rp, encoding="utf-8") as f:
                self.ctx["report"] = f.read()
        else:
            self.ctx["report"] = ""

    def _when_eval_task(self, _):
        self.ctx["rc"], self.ctx["stdout"], self.ctx["stderr"] = run_cli(
            "run_eval.py", ["--mode", "task", "--ledger-dir", DEMO_LEDGER,
                            "--out", self.ctx["task_out"]])
        fp = os.path.join(self.ctx["task_out"], TASK_SUBDIR, "eval_task.md")
        if os.path.exists(fp):
            with open(fp, encoding="utf-8") as f:
                self.ctx["report"] = f.read()
        else:
            self.ctx["report"] = ""

    def _then_demo_baseline(self, _):
        self.assertEqual(self.ctx["rc"], 2, self.ctx["stdout"] + self.ctx["stderr"])
        rp = os.path.join(self.ctx["out"], "report_C008.md")
        with open(rp, encoding="utf-8") as f:
            txt = f.read()
        # C030 起 R3 单句独立成段全局强制：demo 2 处短段合并为 1 条 critical。
        self.assertIn("发现总数：9", txt)
        self.assertIn("拦截项：4", txt)
        self.assertIn("[字数门禁] 未启用", self.ctx["stdout"])

    def _then_shortage(self, _):
        self.assertEqual(self.ctx["rc"], 2, self.ctx["stdout"] + self.ctx["stderr"])
        self.assertIn("字数不足", self.ctx["report"])

    def _then_incomplete(self, _):
        self.assertEqual(self.ctx["rc"], 2, self.ctx["stdout"] + self.ctx["stderr"])
        self.assertIn("检测不完整", self.ctx["report"])

    def _then_task_isolated(self, _):
        self.assertEqual(self.ctx["rc"], 0, self.ctx["stdout"] + self.ctx["stderr"])
        base = self.ctx["task_out"]
        fp = os.path.join(base, TASK_SUBDIR, "eval_task.md")
        self.assertTrue(os.path.exists(fp), "任务包必须落质检任务子目录")
        top_md = [f for f in os.listdir(base) if f.endswith(".md")]
        self.assertEqual(top_md, [], "顶层不得残留任务包")
        self.assertIn("本包含剧透", self.ctx["report"])
        self.assertIn("[剧透提示]", self.ctx["stdout"])

    HANDLERS = [
        (r"临时项目无章卡", _given_no_card),
        (r"临时项目章卡预算 1000$", _given_card_budget),
        (r"临时项目章卡缺本章预算$", _given_card_missing_budget),
        (r"临时项目章卡在根目录且预算 1000$", _given_card_root),
        (r"临时输出目录$", _given_task_out),
        (r"运行 demo 流水线$", _when_demo_pipeline),
        (r"运行本章流水线$", _when_custom_pipeline),
        (r"运行 run_eval task 模式$", _when_eval_task),
        (r"退出码为 2 且报告含 9 发现$", _then_demo_baseline),
        (r"stdout 提示字数门禁未启用$", _then_demo_baseline),
        (r"退出码为 2 且报告含字数不足$", _then_shortage),
        (r"退出码为 2 且报告含检测不完整$", _then_incomplete),
        (r"任务包落在质检任务子目录且顶层无任务包$", _then_task_isolated),
    ]

    def _run_step(self, step):
        text = re.sub(r"^\w+\s+", "", step).strip()
        for pattern, handler in self.HANDLERS:
            if re.search(pattern, text):
                handler(self, text)
                return
        self.fail("未实现的 BDD 步骤：%s" % step)

    def test_feature_exists(self):
        self.assertTrue(os.path.exists(FEATURE))
        scenarios = parse_feature()
        self.assertGreaterEqual(len(scenarios), 5)

    def test_run_all_scenarios(self):
        for sc in parse_feature():
            with self.subTest(scenario=sc["name"]):
                self.setUp()
                try:
                    for step in sc["steps"]:
                        self._run_step(step)
                finally:
                    self.tearDown()


if __name__ == "__main__":
    unittest.main(verbosity=2)
