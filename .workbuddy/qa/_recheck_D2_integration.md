# D2 集成/接口测试审查（T13 复评，2026-12-02）

审查范围：`run_eval.py ↔ llm.py` 任务包接口；`run_pipeline.py ↔ wordcount.py` 接线；`governance.py / preflight.py ↔ auto_boundary.py` 接口；输出目录契约、退出码、config 驱动一致性；对抗式找反例。未修改 engine 代码。

## 结论

有条件通过。

核心接口均真实接线且我独立端到端复跑通过；但存在 4 项条件（契约未被回归测试锁定、横幅文案与检测口径不符、章卡发现位置不一致、覆盖率证据陈旧）与 1 项文案冲突，未达无保留通过。

## 证据

### 1. 任务包接口（run_eval ↔ llm）
- 单一目录常量：`llm.py:22` 定义 `TASK_SUBDIR = "质检任务"`；`run_eval.py:22` 直接 import 该常量，不另立字符串。写入点仅 `llm.py:157`（`self.out_dir/TASK_SUBDIR`）与 `run_eval.py:71-74`（`out_dir/TASK_SUBDIR`）。全仓 grep `质检任务`/`TASK_SUBDIR` 无第三处任务包写入，未发现“绕过质检任务目录”的入口。
- 隔离与判题：`run_eval.py:58-63` 加剧透横幅、`:66-70` 保留 hidden 参考答案，`:71-74` 落 `<out>/质检任务/eval_task.md`。D18 `test_01..04`（`test_d18_p0_fixes.py:47-81`）覆盖子目录落点、横幅、判题答案保留、顶层零 hidden。
- 产出侧防泄漏为真实依赖接线：`experts.py:449` 与 `ledger.py:369` 实际剥离 `GENERATION_DROP`（`ledger.py:45-51`）。`llm.py:27` 的 `DROP_FIELDS` 与之同集合但为**未被引用**的重复声明。

### 2. 字数门禁接线（run_pipeline ↔ wordcount ↔ config）
- `run_pipeline.py:193-218`：无章卡仅 stdout 提示（205-207），有章卡调 `check_chapter`（209），模块崩溃 fail-closed critical（213-218）；`wordcount.py:16-17,125-136` 的 fail-closed 与之一致。
- config 单一真相：`config.json:373-381` 定义 wordcount 段；`rules_loader.OVERRIDABLE`（`rules_loader.py:25-30`）不含 wordcount，项目层不可覆盖。`gate.py:37` 与 `run_pipeline.py:142` 用同一 `merge_config(cfg, ledger_dir)`，配置驱动一致。
- 我独立 E2E 探针（临时最小项目，直接跑 `run_pipeline.py`）：
  - 预算 100 / 正文 300 → 报告含“字数超标”，RC=0；
  - 预算 1000 / 正文“短”×5 → RC=2，[HOLD]；
  - 章卡只有第 2 章预算、检查第 1 章 → RC=2，报告含“检测不完整”（fail-closed 生效）；
  - 完全无章卡 → RC=0，“[字数门禁] 未启用”，demo 8 发现基线不被误伤。
  接线功能正确，`report.py:50` 的 `hold=critical` 与退出码 `run_pipeline.py:316` 一致。

### 3. governance / preflight ↔ auto_boundary
- `governance.py:376-396` 调 `derive_forbidden` / `forbidden_hint`，异常转 warning（不静默）；`preflight.py:268-278` 调 `expand_radiate_values`，失败仅提示不阻断精确匹配；`auto_boundary.py:298-304` 的 `residue_like` 委托 `governance.find_residue`。所有被调用函数均存在，签名匹配。
- 退出码契约：`preflight.py:35-39`（`_exit_by_findings`）与 `:323-327` 同源统计 0/1/2；`run_eval.py:98,100` 0/1；`run_pipeline.py:316` 0/2。文档头与实现一致。
- D17（`test_d17_auto_boundary.py:45-99`）覆盖三类来源推导、否定前缀剥离、复合节点拆分、同义候选、空值安全。

### 4. 契约锁定强度
- D17/D18 为**单元级**：直接 import 函数调用，不经过 CLI。`run_eval.py` CLI 的 check 模式与退出码无 D18 用例。
- 全仓无“章卡预算 → run_pipeline → 门禁 finding / 退出码”端到端回归（grep 仅 `test_d07_preflight.py:69,478` 的存在性/警告检查）。我的 E2E 通过属本次人工探针，未固化为测试。
- `_cov_report.txt` 时间 12-01 22:23，早于 `test_d17`（12-02 00:06）与 `test_d18`（00:20）；其中 `run_eval.py 0% / run_pipeline.py 0% / preflight.py 0% / governance.py 10%` 是**陈旧快照**，`quality_gate.json:15-18` 仍以其为真相源。

## 阻断/条件/待核实

条件：
1. 补一条 E2E 回归（章卡预算 → run_pipeline → 字数不足 RC=2 / 超标 warning），否则接线未来被改坏无测试可发现。
2. 重跑覆盖率并更新 `quality_gate.json` 引用源；现有 38.9% / 关键模块 0% 不是最终测试集结果。
3. `run_eval.py:60-61` 横幅声称覆盖“作者私藏字段（成长线终点/伏笔谜底/反派真身）”，但 `has_spoiler`（`llm.py:58-62`）仅识别 `可见性=hidden`。我复跑确认：仅含字段级私藏、无 hidden 行的快照返回 False → 不加横幅。需收窄文案或扩展检测口径。
4. 章卡发现位置不一致：`run_pipeline.py:195-201` 只遍历 `<project>/02_大纲`；`preflight.py:42-63` 的 `_find` 递归整项目。章卡位于项目根（如 `03_章卡_第1-30章.md`）时 governance/preflight 能识别，字数门禁却静默报“未启用”。

待核实：
- 生产规模 UAT 未执行；我仅用临时最小台账验证接线。
- `llm.DROP_FIELDS` 与 `ledger.GENERATION_DROP` 当前同集合，但为重复声明且前者未被引用，后续变更存在漂移风险。

## 反例排查

1. **“某入口绕过质检任务目录”**：未发现。全部写入点强制 `TASK_SUBDIR`；`run_pipeline.py:288-310` 还在输出目录位于项目内时提示排除该目录。
2. **“字数门禁被绕过”**：发现两例。① 章卡缺失/改名即静默“未启用”（brief 明确设计豁免，但可轻易触发）；② 章卡置于 `02_大纲` 之外 → 门禁静默禁用而其他入口仍识别（条件 4）。另：超标仅 warning、RC=0，300 字/100 预算仍判“通过”，门禁强度偏弱。
3. **“hidden 从别处泄漏”**：任务包内保留 hidden 属判题设计；作者可读顶层零 hidden（`test_d18 test_04`）；产出侧 `GENERATION_DROP` 已接线。未发现新泄漏点。
4. **“报告文案冲突”**：确认一例。wordcount fail-closed 时控制台为 `[INCOMPLETE] 检测不完整，结论不可作为发布依据`（`run_pipeline.py:312`），报告结论行却是 `⛔ 暂缓发布（存在拦截项）`（`report.py:75-76`）；根因是 `report.py:56` 的 incomplete 判定仅认“专家执行异常”标题，不认“检测不完整”标题。两者都不放行，但措辞不一致。
