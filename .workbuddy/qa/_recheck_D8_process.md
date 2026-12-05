# D8 复评结果 — QA流程 / 质量指标 / 全项目代码审查

> 审查员：recheck-d8 ｜ 日期：2026-12-02 ｜ 域：D14b（QA 流程/指标/代码）
> 方法：逐文件核对 file:line + 独立实测复算；未盲信任何口头声明；未修改 engine 代码。

## 结论：不通过

理由：指标**数值**在 quality_gate / _gate_result / _final_metrics 三者间一致，但**报告文案（FROZEN.md:374）仍把 90.1% 写成覆盖达标、把历史 227 写成通过数**，与 `quality_gate.json A/1.0` 的 `reference_only` 口径及统一口径裁决规则 4 直接冲突；退出码碎片化（P6）未修复；变更登记表未覆盖本轮全部改动。按裁决规则 1，本域存在「不通过」项，总体判不通过。

---

## 证据

### 1. quality_gate 与指标文件数值核对（一致）

| 指标 | quality_gate.json | 交叉证据 | 判定 |
|---|---|---|---|
| 全引擎覆盖率 38.9%（目标≥35） | `:9-13` | `_cov_report.txt:32` TOTAL 4040/2469/39% → 1571/4040=38.89%；`_final_metrics.json:20` | 一致，达标 |
| 核心六模块加权 90.1% `reference_only` | `:20-26` | `_final_metrics.json:19,53`；六模块 covered 64+370+276+46+29+163=948 / stmts 66+393+324+46+30+193=1052=90.1% | 一致，仅参考 |
| 关键模块最低 0%（target 0，暂不阻断） | `:14-18` | `_cov_report.txt:10,21,27,22` governance 10%/preflight 0%/run_pipeline 0%/repetition 29% | 一致 |
| 变异单次全量 17/18=94.4%（目标≥80） | `:29-40` | `_mutation.json:209-211` killed=17,total=18,94.4%；`_gate_result.json:6`；`_final_metrics.json:61-62` | 一致，达标 |
| 阈值单一真相源 A/1.0 | `:3,45`（`_gate_result.json:45`） | 全库 grep `≥75%`=0 命中、`18/18`=0 命中 | 一致，历史口径已废止 |

说明：`_final_metrics.json:58-60` 仍保留 `killed:18`，但同处 note 明确为「17/18 全量 + M05 单独复验两次拼合」，且 `single_run_killed:17/single_run_total:18` 并列，未作为单次放行依据，可接受。

### 2. NameError 修复（彻底，实测）

- `engine/repetition.py:24` 模块顶部 `import sys`（带修复说明注释）；`main()` 在 `:193` 调 `sys.exit`；`:196-197` `__main__` 块仅调用 `main()`，无重复 import。
- 隔离实测：`importlib.util` 单独加载 `repetition.py` 后调用 `main()` → `top import sys: True`，正常抛 `SystemExit`（本次样例 rc=0，brief 样例 rc=2），**无 NameError**。调用方未预 `import sys` 亦可。反例路径（作为库调用失败）已消除。

### 3. 三项 P0 闭环（均实测/读码确认）

- P0-1：`run_eval.py:48-75` `task_mode` 落 `<out>/质检任务/eval_task.md`（`llm.py:22` TASK_SUBDIR="质检任务"），`:58-63` `has_spoiler` 横幅，保留 hidden 判题答案；`test_d18_p0_fixes.py:47-81` 断言顶层零任务包、零 hidden 原文。
- P0-2：`wordcount.py:27-38` 计数、`:41-89` 预算解析、`:98-160` fail-closed；`config.json:373-380` `quality_rules.wordcount`（enabled=true, han_min_ratio=0.6, fail_closed=true，不在 `rules_loader.OVERRIDABLE`）；`run_pipeline.py:191-218` 接线，`:205-207` 无章卡仅 stdout 提示不进报告，`:213-218` 异常 fail-closed critical。实测 demo 8 发现基线不变（`_d12_results.json` D12-1 findings=8）。
- P0-3：`test_d18_p0_fixes.py:34-126` 共 10 条，覆盖隔离/横幅/判题答案/顶层零 hidden/计数口径/预算/fail-closed/边界/标点凑数/开关；run_eval 已纳入 QA。

### 4. 实测复算（本域独立执行）

- `python -m pytest .workbuddy/qa -q`：**245 passed + 165 subtests**，Python 3.13.14（本次 81.55s，brief 记载 43.50s，时长差异但通过数一致）。
- `python -m unittest discover -s .workbuddy/qa -p "test_*.py"`：**Ran 245 tests ... OK**（本次 62.573s，brief 39.792s）。
- `python config_check.py`：**配置键 78 ｜ 已引用 78 ｜ 疑似死参数 0**。
- 只读 AST 解析 `engine/*.py` + `.workbuddy/qa/test_*.py`：**49 文件 / 0 语法错误**；pyc 写入被沙箱拦截，本轮不宣称 compileall 通过（与 brief 一致）。

---

## 阻断 / 条件 / 待核实

### 阻断（1）

- **B1 报告文案与 quality_gate 直接冲突**：`engine/FROZEN.md:374` 第 38 条闭环列写「覆盖补测至 90.1%；…Python 3.8.10 真机 227 条…终评门禁通过」。90.1% 是 cherry-pick 六模块加权、按 `quality_gate.json:20-26` 仅作参考、不作放行依据；227 是历史 Python 3.8 基线，`_final_metrics.json:16` 明示本轮未重跑 3.8、不得当作本轮通过数。该行把两者写成「达标/通过」，与质量指标统一口径和裁决规则 4 冲突。指标口径修复在文档侧未闭环。

### 条件（2）

- **C1 变更登记未覆盖本轮全部改动**：`engine/变更登记表.md:8-9` 仅 C001（auto_boundary）与 C002（三项 P0）。未登记：P5 指标口径修复（`quality_gate.json A/1.0` 新建、`_final_metrics.json`/`_gate_result.json` 重写、≥75% 废止）、P7 `repetition.py:24` 顶部 `import sys`（NameError 修复）。本轮改动链「变更→验证→登记→版本」未完全恢复。
- **C2 退出码碎片化（P6）未修复**：`report.py` 无 `exit_code(findings)` 单一函数（grep 确认）。0/1/2 仍分散在 `preflight.py:39` 与 `:327`（同文件两套）、`run_pipeline.py:40/85/88/92/110/120/125/316`、`graph_plan.py:180`、`repetition.py:193`、`id_registry.py:196/200`、`planner.py:180`、`config_check.py:156`、`version_tool.py:141` 等 5+ 处独立实现。初评 P6 承诺的「抽单一函数 + 参数化三态表」未落地，契约漂移与「该拦没拦」风险仍在。

### 待核实（3）

- **U1 llm 吞异常仅部分修复**：`llm.py:236-237` `chat()` 仍 `except Exception: return None`，无 stderr/日志；缓解在 `:251-270` `enhance()` 将无响应/非法 JSON 转为 `warning` finding「专家执行异常」，使 `report.merge` 检测完整性生效、不再静默放行。但 API 模式直接调用 `chat()` 的路径仍静默失败，与初评 P7「失败可诊断、stderr 日志」的闭环要求有落差。
- **U2 字数标点凑数仅 warning 不拦截**：`wordcount.py:152-159` `han_min_ratio` 命中只产出 `warning`，`:148-151` 超标亦为 `warning`；`report.merge` 仅 critical 拦截。故纯标点凑数章可能带着 warning 放行。FROZEN.md:378 称「识别标点凑数」，但「识别≠拦截」是否属预期设计需产品口径确认（注水主判据仍由 repetition/E1 承担）。
- **U3 文档旧路径残留**：`FROZEN.md:38,259` 与 `方法论/04_人物塑造工程化与补充技巧.md:172` 仍写 `output/task_C0xx_Exx.md`，与 `:385-394` 的新隔离契约 `<out>/质检任务/` 不一致（初评 P8 曾要求「全库 output/task_ 零命中」）。属文档域，本域记录供 D? 兼容域交叉确认。

---

## 反例排查

1. **hidden 是否从别的入口泄漏**：`run_eval.task_mode` 隔离 + 横幅已确认（`test_d18:47-81`）；`llm.workbuddy_task` 落 TASK_SUBDIR 且 `has_spoiler` 横幅（`llm.py:154-198`）。未发现新泄漏入口；但 U3 旧路径文档可能误导执行者写回顶层，属间接风险。
2. **字数门禁是否仍可被标点凑数绕过**：存在 U2 所述 warning-only 落差；全角占位符被 `wordcount.py:22` 剔除，`test_09` 实测可报「字数虚高」，但无法阻断。
3. **无章卡是否误伤基线**：`run_pipeline.py:205-207` 只 stdout 提示不进报告，实测 demo 8 发现不变，未误伤。
4. **quality_gate 是否与报告文案冲突**：是，B1（FROZEN.md:374）为实证冲突。
5. **repetition main 是否还有作为库调用失败的路径**：隔离实测无 NameError；`check_text`/`check_corpus` 等库函数不依赖 `sys`，未发现失败路径。
6. **是否把历史 227/235/90.1/18/18 当本轮依据**：本域结论未采用；数值均按 A/1.0 口径；全库 grep 未见 `≥75%`/`18/18` 字面残留。

---

**最终**：本域判 **不通过**。放行前至少须修 B1（FROZEN.md:374 改为三口径并列、227 标注历史未重跑），并补登 C1、明确 C2/U1 的处置口径。
