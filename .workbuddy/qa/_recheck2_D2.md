# 集成/接口域独立复评（re2-d2）

审查对象：`engine/run_eval.py`、`engine/run_pipeline.py`、`engine/report.py` 及其接线点
（preflight/graph_plan/repetition/planner/wordcount/llm）。只读，未修改 engine。
复现脚手架：`.workbuddy/qa/_common.py` 的 `Project` / `run_cli`（只读、产物落临时目录）。

## 一、结论

**集成/接口域：不通过**。存在 1 项阻断（章卡递归扫描在嵌套章节布局下静默漏扫 → 字数门禁被绕过），
另有 1 项条件、2 项待核实。按 brief 裁决规则 #1（任一阻断或任一维度不通过 ⇒ 总体不通过），
本域不支持「通过」。

必须承认的正向面：`run_eval --out` 与 `report.exit_code()` 单一映射在**测试覆盖的标准布局内**
接线成立，9 条相关回归全绿（`test_d21`/`d22`/`d23`，`9 passed in 4.27s`）。

## 二、证据

### 2.1 已验证成立的部分

1. **`run_eval --out` 真正接管输出**。
   - `engine/run_eval.py:83-84` 定义 `--out`；`:71-74` 任务包固定写 `<out>/质检任务/eval_task.md`。
   - `test_d22_run_eval_cli.py:25-31` 实测 `--out` 生效且 out 根下无裸露 `.md`；
     `:33-40` 验证横幅 `[剧透提示]` 与 hidden 判题内容不丢。
   - `check` 模式不写盘，无旁路写回 `HERE/output`（`run_eval.py:93-102`）。

2. **`report.exit_code()` 单一映射已接入 4 个 CLI**（函数体 `engine/report.py:10-22`）：
   - `run_pipeline.py:23,319`；`preflight.py:37-39,327-328`；`graph_plan.py:180-181`；
     `repetition.py:193-194`。`test_d23_contract_fixes.py:31-37` 锁定 6 种映射值。
   - `repetition.main()` 库调用 NameError 已修（`repetition.py` 顶部 `import sys`），
     `test_d23:17-29` 通过。

3. **章卡递归扫描在标准布局下确实生效**（`run_pipeline.py:195-221`）：
   - `os.walk` 排除 `质检任务/output/.git`；`test_d21_wordcount_e2e.py:50-54` 验证项目根章卡
     也能触发字数门禁（此前只看 `02_大纲` 的绕过已消除）。

### 2.2 缺陷证据（可复现）

**阻断 — 章卡递归基取 `dirname(dirname(chapter))`，嵌套章节布局漏扫项目根章卡**
- `run_pipeline.py:195`：`base_for_card = os.path.dirname(os.path.dirname(os.path.abspath(args.chapter)))`
  + `:200` `os.walk(base_for_card)`。该式只在 `章节=<项目>/03_正文/<章>.md` 时等于项目根。
- 反例复现：项目根放 `章卡.md`（`### 第 8 章 / 字数分解：1000 字`），正文放
  `<项目>/03_正文/卷1/第0008章.md`，body=「测」×100（低于下限）。
  实测输出：`[字数门禁] 未启用（项目无章卡文件，非检查失败）`，报告中**无**「字数不足」。
  → 章卡明明存在，字数门禁静默禁用，正是 B3 要消灭的同型绕过。
- 口径漂移反证：`preflight.py:85` 用 `base = os.path.abspath(args.project)`，`:92`
  `_find(base, ["03_章卡_第1-30章.md","章卡.md"])` 从项目根递归，嵌套章节不影响其发现章卡。
  故 `run_pipeline.py:197-199` 注释所称「与 preflight 同口径／递归全项目」在嵌套布局下**不成立**。
- `FROZEN.md:382`（第 45 条）已把「递归全项目、与 preflight 同口径」写为既成事实，与实测不符。

**条件 — run_eval 扫描提示口径窄于 run_pipeline**
- `run_eval.py:112-120` 只逐级查 `<dir>/project.json`；而 `run_pipeline.py:47-48,308-309` 的
  `_project_of`/剧透段同时认 `<项目>/project.json` 与 `<项目>/04_台账/project.json`。
- 反例：仅保留 `04_台账/project.json`（删根 `project.json`），`--out` 指到该项目内，
  实测 `[扫描提示]` **未出现**，但同项目跑 run_pipeline 会被识别为项目内输出。
  → 同项目两种 CLI 给出不同提示，违背 brief「与 run_pipeline 同口径」。影响限于提示（非硬门禁），
  故列条件而非阻断。

**待核实 — exit_code 仍非唯一出口**
- `planner.py:179-180` 仍硬编码 `sys.exit(2)` 且未 `from report import exit_code`，
  未纳入 `FROZEN.md:384` 第 47 条宣称的「接入」清单。若映射规则变更，planner 不跟随。
- `run_pipeline.py:319` / `preflight.py:328` / `graph_plan.py:181` / `repetition.py:194`
  均向 `exit_code` 传**原始** findings 而非 `normalize_finding` 结果（`preflight.py:37-39`
  的 `_exit_by_findings` 是例外，已规范化）。实测：非 dict finding 传入 `exit_code` 抛
  `AttributeError: 'str' object has no attribute 'get'`，而 `merge` 对同样输入安全降级。
  当前主路径 finding 均为 dict（已验证 graph_plan/governance 输出），故此风险为潜在而非在用。
- `run_pipeline.py:315-319` 用字符串 `"检测不完整" in report_md` 反推 `incomplete`，
  与 `report.py:69-73` 基于 finding 统计的 `incomplete` 是两套判据。实测构造一条
  `severity=warning`、标题含「检测不完整」的 finding：`merge` 判定 `hold=False`、报告写
  「✅ 通过」，但 `exit_code(incomplete=True)` 返回 **2**。当前代码库无「非 critical 且标题含
  检测不完整」的 finding（wordcount 的同类标题为 critical），故为潜在 report/exit 分歧。

## 三、阻断 / 条件 / 待核实

| 级别 | 项 | 依据 |
|---|---|---|
| **阻断** | 章卡递归扫描在嵌套章节布局静默漏扫，字数门禁绕过 | `run_pipeline.py:195,200`；复现见 2.2；`preflight.py:85,92` 口径反证；`FROZEN.md:382` 声明被证伪 |
| **条件** | run_eval 扫描提示只认根 `project.json`，与 run_pipeline 双路径口径不一致 | `run_eval.py:112-120` vs `run_pipeline.py:47-48,308-309`；复现见 2.2 |
| **待核实(1)** | `planner.py:179-180` 仍硬编码 `sys.exit(2)`，未纳入 exit_code 单一映射 | 源码实测 `sys.exit(2)=True`、`from report import exit_code=False` |
| **待核实(2)** | 4 个 CLI 传原始 findings 给 exit_code；字符串判据 `incomplete` 与 merge 判据可分叉 | `run_pipeline.py:319`；`report.py:18-22,69-73`；复现见 2.2 |

无真实用户 UAT 数据；本域结论仅基于确定性的 CLI/库级复现，不伪造 UAT 通过。

## 四、反例排查

1. **嵌套章节绕过（已命中，阻断）** — 见 2.2。修复方向：递归基改为向上查找项目身份
   （复用 `_project_of` 的 `project.json` / `04_台账/project.json` 双路径），而非假设两级固定深度。
2. **多章卡拼接取首个匹配块（数据质量脆弱点）** — 实测项目内同时放 `03_章卡_第1-30章.md`
   （1000 字）与 `03_章卡_第1-80章.md`（9000 字），`parse_budget`（`wordcount.py:54-89`）
   取拼接后首个 `### 第 8 章` 块，旧章卡 1000 字胜出。非本次改动引入（`os.walk` 拼接顺序依赖
   文件系统），但「递归全项目」放大了命中旧章卡的概率，建议按文件修改时间或章号范围排序去重。
3. **GB18030 章卡** — `run_pipeline.py:204` 固定 `utf-8-sig`，但 `UnicodeDecodeError` 属
   `ValueError`，被 `:216` 捕获并升级为 critical「检测不完整」，属 fail-closed，非绕过。
4. **质检任务目录回灌** — `:201` 排除 `质检任务`，与 `llm.TASK_SUBDIR`（`llm.py:22`）一致，
   未发现任务包被当作章卡扫描的旁路。
5. **check 模式 `--out` 绕过** — `run_eval.py:93-102` 不写盘，`--out` 在 check 模式被忽略属预期，
   未发现写回引擎目录的旁路。
6. **未发现项** — 未发现 `exit_code` 被 monkey-patch、finding severity 大小写漂移导致
   「该拦没拦」的在用例；第 2 节待核实(2)的两项均为潜在分叉，当前主路径不可触发。
