# D1 单元/组件测试复评（B1—B5 闭环后，2026-12-02）

## 结论

**有条件通过**（仅就单元/组件测试域）。初评本域两项阻断已消除：NameError 有了可杀死原缺陷的自动化回归断言，覆盖率证据文件已刷新并纳入 wordcount/auto_boundary。B1—B5 及附加条件均有可复跑用例，我独立复跑全量 261 passed + 170 subtests、smoke 3 passed。但 brief 的「18/18 变异、42% 覆盖」不能外推为本轮改动质量：变异仍只跑旧 52 用例、且不含任何本轮新增代码/用例的变异体；子进程 CLI 覆盖率仍为 0%。故按裁决规则「存在待核实/条件 ⇒ 最多有条件通过」，不盲信 brief。

## 证据

1. **独立复跑**：`python -m pytest .workbuddy/qa/test_d19_bdd.py ... test_d24_recovery.py -q` → 16 passed, 5 subtests（8.48s）；全量 `pytest .workbuddy/qa -q` → 261 passed + 170 subtests；`-m smoke` → 3 passed, 258 deselected。与 `_final3_pytest.log`/`_final3_smoke.log` 一致。`_recheck2_pytest.log` 的 259 是 01:04 旧快照（test_d24 01:11 才加入），不作依据。
2. **NameError 回归确证（非纸面）**：`test_d23_contract_fixes.py:17-29` 用 importlib 隔离加载 `repetition.py` 后调 `main()`，断言 SystemExit。我在临时副本模拟回退模块级 `import sys`（`repetition.py:24`）→ 实测抛 `NameError`，证明该断言能杀死原缺陷；engine 未改。
3. **run_eval CLI 用例**：`test_d22_run_eval_cli.py:25-40` 经 run_cli 子进程断言 `--out` 落 `<out>/质检任务/eval_task.md`、顶层零 .md、横幅与 `[剧透提示]`；`test_d19_bdd.py:102-107,124-132`、`test_d20_smoke.py:39-46` 同口径。实测任务包 3 个 needle 各出现 1 次。
4. **字数端到端**：`test_d21_wordcount_e2e.py:22-61` 五条全走 run_cli 子进程：无章卡未启用、字数不足、缺本章预算 fail-closed「检测不完整」、根目录章卡生效、标点凑数「字数虚高」critical+🔴拦截。`run_pipeline.py:197-204` 已改 `os.walk` 递归扫章卡（排除 质检任务/output/.git）。
5. **覆盖率可信度**：当前 `.coverage`（mtime 01:13:51，晚于代码 00:59）重跑 `coverage report` 与 `_cov_report3.txt` 完全一致：TOTAL 4425/2566/42%，wordcount 88%、report 100%、auto_boundary 71%。但 preflight/run_pipeline/run_eval 仍 0%；`quality_gate.json:13-17` 明确承认未 trace 子进程并把 key_modules target_min 设 0，靠 e2e 补偿——口径诚实，但不能把 42% 外推到 CLI 路径。
6. **变异证据口径**：`_mutation.json`/`_mutation_run2.log` 的 18/18 为单次全量、kill 数可复算；但 `_mutate.py:24-75` 只变异 experts/repetition/report/outline_slice/context_pack/ledger，`_run_one.py:43-44` 基线仅 `test_d02_rules` 52 用例。**无 wordcount / report.exit_code / run_eval --out / llm.stderr / run_pipeline 递归扫描的变异体，也不含 d17—d24 任何用例。**
7. **附加条件**：`test_d23:31-37` 锁 exit_code 六种映射；`test_d24:21-37` 锁 snapshot→破坏→rollback 字节恢复；`test_d24:39-52` 锁 API 失败写 stderr（`llm.py:238` 文案一致）。

## 阻断/条件/待核实

**阻断**：无。初评 B1（NameError 无回归断言）、B2（覆盖率证据陈旧）均已消除。

**条件（转「通过」需补）**
- C1（承接初评 C5）：变异基线纳入 d19—d24，并新增针对 wordcount / report.exit_code / run_eval --out / llm.stderr / run_pipeline 递归扫描的变异体，重跑单次全量。
- C2：为 preflight/run_pipeline/run_eval 开启子进程 coverage（COVERAGE_PROCESS_START），或书面接受 0% 并以 e2e 为唯一门禁证据，不得把 42% 当作 CLI 路径覆盖。

**待核实**
- T1：`quality_gate.json:3` 与 `_final_metrics.json:55,117` 仍写 A/1.0，而 brief:18 声称这些文件同步到 A/1.3；疑为门禁策略版本与引擎版本两套口径，需 team-lead 确认是否算 B5 文档未闭环（非本域阻断）。
- T2：`_final_metrics.json` core_weighted 90.2% vs `quality_gate.json` 90.1%（reference_only，不影响放行）。

## 反例排查

1. **回退验证（已做）**：模拟移除 `repetition.py:24` 的 `import sys` → NameError，d23 断言可捕获；不是纸面修复。
2. **`any` 弱化**：`test_d22:40` 用 `any(n in txt for n in NEEDLES)`，实测 3/3 needle 都在，但过滤掉 2/3 仍绿；与注释「判题 hidden 不得被过滤」的强语义不符，建议改 `all`。
3. **预算区间反转**：`wordcount.py:122-123` 对 hi<lo 静默 `hi=lo`，`parse_budget` 对「3000-2000」返回 min=3000/max=2000，无测试、无拒绝——初评反例 2 仍未闭环（低危，非本轮 B1—B5 范围）。
4. **BDD runner 自证**：d19 的 Gherkin 是文本→regex handler 自映射（`test_d19:134-156`），未实现步骤会 `self.fail`，非假绿；但 5 场景未覆盖 exit_code=1 错误路径。
5. **陈旧日志**：`_recheck2_*.log`(01:04) 早于 test_d24(01:11)，259 与最终 261 的差异已解释，日志未造假。
