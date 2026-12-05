# -*- coding: utf-8 -*-
"""C102-ITER 独立冒烟入口：3 条最小可执行链路。

运行：python -m pytest qa_smoke.py -q -m smoke
1. demo 回放 rc=2 且 9 发现/4 拦截；
2. wordcount helper 纯函数口径；
3. run_eval 题库校验 + 任务包隔离目录。
产物全部落临时目录，不写 engine_iter/output，不碰冻结基线。
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import _qa_demo_replay  # noqa: E402


@pytest.mark.smoke
@pytest.mark.c102
def test_smoke_01_demo_replay_rc2_and_9_4():
    """demo 主链回放：退出码 2=HOLD，9 发现 / 4 拦截（独立硬编码，不依赖真相源文件）。"""
    rc, findings, blocks, _text = _qa_demo_replay.replay()
    assert rc == 2, "demo 退出码应为 2（HOLD），实测 %s" % rc
    assert findings == 9, "demo 发现数应为 9，实测 %s" % findings
    assert blocks == 4, "demo 拦截数应为 4，实测 %s" % blocks


@pytest.mark.smoke
@pytest.mark.c102
def test_smoke_02_wordcount_helper():
    """字数 helper：占位符/空白剔除、章卡区间预算、无预算 fail-closed。"""
    import wordcount as wc

    text = "你 好，世__界"
    assert wc.count_chars(text) == 5   # 去空白与占位符后：你好，世界
    assert wc.count_han(text) == 4     # 纯汉字：你好世界

    card = "### 第 8 章\n**字数与场景**：2500-2700 字\n"
    budget = wc.parse_budget(card, 8)
    assert budget is not None
    assert (budget["min"], budget["max"], budget["target"]) == (2500, 2700, 2600)

    cfg = {"quality_rules": {"wordcount": {
        "enabled": True, "min_chars": 0, "max_chars": 0, "fail_closed": True}}}
    findings = wc.check_chapter("测试正文", None, 8, cfg)
    assert len(findings) == 1
    assert findings[0]["severity"] == "critical"
    assert "检测不完整" in findings[0]["title"]


@pytest.mark.smoke
@pytest.mark.c102
def test_smoke_03_run_eval_isolated():
    """run_eval：零模型 check 模式一致；task 任务包固定落隔离子目录，不写 out 根。"""
    from llm import TASK_SUBDIR

    tmp = tempfile.mkdtemp(prefix="qa_smoke_eval_")
    try:
        out = os.path.join(tmp, "out")
        cli = [sys.executable, os.path.join(HERE, "run_eval.py")]
        check = subprocess.run(cli + ["--mode", "check", "--out", out],
                               cwd=HERE, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, universal_newlines=True,
                               timeout=60)
        assert check.returncode == 0, check.stdout
        assert "0 不一致" in check.stdout

        task = subprocess.run(cli + ["--mode", "task", "--out", out],
                              cwd=HERE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, universal_newlines=True,
                              timeout=60)
        assert task.returncode == 0, task.stdout
        fp = os.path.join(out, TASK_SUBDIR, "eval_task.md")
        assert os.path.isfile(fp), "任务包必须落隔离目录 %s" % TASK_SUBDIR
        assert not os.path.exists(os.path.join(out, "eval_task.md")), \
            "任务包不得落在 out 根目录（剧透隔离）"
        with io.open(fp, encoding="utf-8") as f:
            body = f.read()
        assert "本包含剧透" in body
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
