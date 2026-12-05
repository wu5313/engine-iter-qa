# D1 单元/组件测试复评结论（2026-12-02）

## 结论

**不通过**（单元域不足以支撑「单元域通过」）

245 passed + 165 subtests 是全景数字，不能直接推导出本轮三项 P0 修复的单元闭环。实测三份目标测试文件共 `28 passed + 15 subtests`（14.53s，Python 3.13.14），且存在多处可复现的测试盲区与证据失真。实现代码在我抽查的路径上行为与断言一致，但**测试与证据层未闭环**：初评报告 P7 明确要求的「NameError 回归断言」至今零自动化用例，覆盖率门禁所依据的文件早于被审修复代码。

## 证据

1. **实测复跑**：`python -m pytest test_d18_p0_fixes.py test_d17_auto_boundary.py test_d11_compat.py -q` → `28 passed, 15 subtests passed in 14.53s`。三文件用例数 10+7+11=28，占 245 的 11.4%；其余 217 用例与本轮 P0 无直接对应。
2. **NameError 零回归**：全仓 `.workbuddy/qa/test_*.py` 无任何 `importlib` 隔离加载 `repetition.py` 后调用 `main()` 的用例。Grep `importlib|NameError|repetition|main\(\)` 仅命中 `test_d12_perf.py:252-253`（reload 别的模块）与 `test_d08_report.py:20`（只 import `check_text`，不触发 `main()` 的 `sys.exit`）。初评报告 `T13字数条款审查报告_20261201.md:130-135` 要求「`import repetition; repetition.main()` 抛 SystemExit 而非 NameError」的回归断言，未落地。`_final_metrics.json:116-119` 的验证是一次性命令实测，不是可重复执行的测试资产。
3. **run_eval CLI 未被覆盖**：`test_d18_p0_fixes.py:48,55,62,70` 全部直接调 `task_mode(cfg, led, cases, self.out)`；`run_eval.py:102` 的 `main()` 硬编码 `os.path.join(HERE,"output")`，无任何测试执行 `run_eval.py --mode task`。`test_04` 只遍历 `self.out` 临时目录且只看 `.md`（:71-81），不覆盖真实 CLI 落点。
4. **字数接线未端到端验证**：`run_pipeline.py:205-208` 在无章卡时 `wc_fs=[]` 仅 stdout 提示；`test_d18_p0_fixes.py:100-104` 直接调 `check_chapter(...,None,...,{})` 断言 fail-closed critical，二者行为不同。无任何测试构造「有章卡+缺本章预算」验证报告出现 critical 且 rc=2。
5. **断言强度不足**：`test_d18_p0_fixes.py:65` 用 `any(n in txt for n in HIDDEN_NEEDLES)`，5 个 needle 只需 1 个命中即通过；注释写「判题答案不得被过滤掉」，但过滤掉 4/5 仍绿。
6. **生产配置未锁定**：`test_d18_p0_fixes.py:107,117` 手写 cfg；`config.json:373-381` 的 `han_min_ratio=0.6` / `fail_closed=true` 无任何测试读取断言。配置被改成 0 时 `test_09` 仍绿。
7. **覆盖率证据失真**：`_cov_report.txt` mtime `2026-12-01 22:23:47`，早于 `wordcount.py`(12-02 00:18:47)、`auto_boundary.py`(00:01:41)、`run_eval.py`(00:16:42)；报告无 wordcount.py/auto_boundary.py 条目；`run_eval.py`/`run_pipeline.py`/`preflight.py` 显示 0% 但测试确实经 subprocess 调用（`_common.py:101-125`），说明 coverage 未 trace 子进程。`quality_gate.json:12,17` 仍以该陈旧文件为 source。因此全引擎 38.9% 与「关键模块最低 0%」不能支撑单元域放行。
8. **变异证据不覆盖新测试**：`_mutmut_workspace/qa/` 有 test_d00–d16，无 `test_d17_auto_boundary.py` / `test_d18_p0_fixes.py`。17/18 的单次全量杀伤率不能证明新增 P0 用例本身有效。
9. **实现与断言一致性抽查（一致部分）**：`wordcount.py:27-38` 的占位符/汉字计数与 test_05 一致；`:41-89` 预算解析与 test_06 一致；`:98-160` fail-closed/边界/字数虚高与 test_07-09 一致；`repetition.py:24` 顶部 `import sys` 与 `:193` 的 `sys.exit` 配对，main() 不再 NameError。未发现实现与断言直接矛盾。

## 阻断/条件/待核实

**阻断（本域判不通过的直接原因）**
- B1：P7「NameError 修复」无自动化回归断言，违反初评报告 `:135` 闭环条件。
- B2：覆盖率门禁的证据文件早于被审修复代码，且未 trace 子进程、缺新增模块，不能作为单元域放行依据。

**条件（若需转「有条件通过」必须补）**
- C1：补 `importlib` 隔离加载 repetition.py + `main()` 的回归用例，断言 SystemExit 而非 NameError。
- C2：补 `run_eval.py --mode task` CLI 端到端用例，断言落点 `<out>/质检任务/eval_task.md`、顶层零 hidden、判题答案完整（用 `all` 而非 `any`）。
- C3：补「有章卡+缺本章预算」的 run_pipeline 用例，断言报告 critical + rc=2；并锁定无章卡时 demo 8 发现基线不变量。
- C4：重跑覆盖率，source 纳入 wordcount.py/auto_boundary.py，对 subprocess 启用 `COVERAGE_PROCESS_START`，用新报告更新 quality_gate.json。
- C5：对新增 d17/d18 用例重跑变异，给出含新用例的单次全量杀伤率。

**待核实**
- T1：Python 3.8 真机未跑（brief 已列待核实）；`test_d11_01` 只做 AST 语法检查（`:105-150`），不覆盖 3.9+ API（如 `str.removeprefix`），不能据此宣称 3.8 兼容。
- T2：生产 `config.json` 字数阈值与 test 手写 cfg 的一致性无自动校验。

## 反例排查

1. **hidden 从别处泄漏**：测试只扫 `self.out` 的 `.md`（`test_04 :71-81`），未扫真实 CLI 落点 `engine/output/`，未扫 `.json`/`.txt`。`run_eval.py:102` 的 main() 路径完全未被自动化断言覆盖 → 存在「helper 绿、CLI 泄漏」的盲区。
2. **标点凑数绕过**：hand-built cfg 下 `test_09` 能报「字数虚高」；但若生产 `han_min_ratio` 被改 0，或正文恰好 60% 汉字+40% 标点（ratio=0.6 不满足 `< 0.6`），均不触发。另：预算写「3000-2000」时 `parse_budget` 返回 min=3000/max=2000（`wordcount.py:78-82`），`check_chapter:122-123` 静默把 hi 提升为 lo，不报错、不 fail-closed，与初评报告 `:152`「上限≥下限、非法拒绝」要求不符，无测试。
3. **无章卡误伤基线**：`run_pipeline.py:205-208` 确认无章卡只 stdout、不进报告，demo 8 发现基线不会被字数门禁误伤；但 fail-closed 语义只存在于 `check_chapter` 直调层，测试未验证真实接线。
4. **repetition main 库调用失败路径**：顶部 import sys 已消除 NameError；但 `main()` 调 `ap.parse_args()`（`repetition.py:178`）会读库调用方的 `sys.argv`，作为库调用仍可能抛 `SystemExit(2)`（argparse 拒绝非预期参数）。初评闭环只要求「SystemExit 而非 NameError」，故不算失败，但说明「库调用安全」并未真正建立。
5. **绿灯但无意义**：`test_d18` 的 10 个用例中 8 个直接调 helper、0 个走 CLI；245 的规模优势不能替代对 3 个 P0 入口的针对性覆盖。
