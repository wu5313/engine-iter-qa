# T13 复评第二次统一口径（B1—B5 闭环后，2026-12-02）

## 修复范围
用户要求：其他几项也修复，门禁要怎么样才能通过，请尝试修复通过；原著 113—118 缺失不纠结，改用其他语料测试。

B1—B5 修复：
- B1 BDD：新增 `features/t13_core_journey.feature` 5 场景 + `test_d19_bdd.py` 零依赖 Gherkin runner。
- B2 冒烟/CI：`pytest.ini` 注册 `smoke`；`test_d20_smoke.py` 3 条；`.github/workflows/qa.yml` smoke/full 两 job。
- B3 字数端到端：`test_d21_wordcount_e2e.py` 5 条；`run_pipeline.py` 章卡扫描改递归全项目。
- B4 run_eval CLI：`run_eval.py` 增 `--out`；`test_d22_run_eval_cli.py` 验证 CLI 隔离/横幅/hidden/提示。
- B5 文档：FROZEN/方法论旧 `output/task_` 清零；README 版本 A/1.3、基线专家 E5、demo 8 发现、wordcount 用法；`run_pipeline.py` docstring 修正。

附加条件修复：
- `report.exit_code()` 单一退出码映射，接入 run_pipeline/preflight/graph_plan/repetition；`test_d23_contract_fixes.py` 锁定。
- `llm.chat()` 失败写 stderr；`test_d24_recovery.py` 锁定 API 降级与 snapshot→破坏→rollback 字节恢复。
- `wordcount.py` 字数虚高升 critical；`FROZEN.md`/README 同步。
- `run_eval.py` 横幅文案改为只声称 hidden（与 has_spoiler 实现一致）。
- `quality_gate.json`（阈值口径版本 A/1.0，新增 `product_version=A/1.3`）、`_final_metrics.json`、`FROZEN.md`、`变更登记表.md` C004 同步；产品版本 A/1.3。

## 本轮实测证据
- pytest：`261 passed + 170 subtests`，日志 `_final3_pytest.log`
- smoke：`3 passed, 258 deselected`，日志 `_final3_smoke.log`
- unittest：`Ran 261 tests ... OK`，日志 `_final3_unittest.log`
- coverage：`_cov_report3.txt`，全引擎 42.0%（4425 语句 / 2566 missing），wordcount 88%，report 100%
- mutation：`_mutation.json`，单次全量 18/18=100%（M04/M10/M11 变异点已随实现更新）
- perf：`_perf_gate_result.json` 8/8；`_concurrency_wide.json`/`_memory_longrun.json` 在最终代码重采
- recovery：`test_d24_recovery.py` 2 条通过
- config_check：78/78 键，0 死参数
- AST parse：55 文件，0 语法错误（pyc 写入仍被沙箱拦截，不宣称 compileall）

## 裁决规则（不变）
1. 任一「阻断」或任一维度「不通过」=> 总体不通过。
2. 存在「待核实」=> 最多有条件通过。
3. 只有八域齐备且无阻断/不通过/待核实才可「通过」。
4. 本轮按用户授权：原著 113—118 缺失不作为待核实/阻断；替代证据为 demo、临时章卡夹具、六章合成夹具。
5. 每个结论必须有 file:line 或命令输出证据；不得盲信 brief。
6. 本地环境没有真实用户 UAT；若仍认为 UAT 是硬性待核实，请明确写「最多有条件通过」，不得伪造通过。

## 输出约定
每个审查员只读审查，写自己的 `_recheck2_D#.md`，格式：结论、证据、阻断/条件/待核实、反例排查。不得修改 engine 代码。
