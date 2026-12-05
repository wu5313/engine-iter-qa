# 复评 D8 · QA流程 / 指标 / 代码审查域独立复评（2026-12-02）

审查员：re2-d4 ｜ 重点：quality_gate 与日志/指标一致、变更登记 C004、退出码统一、llm 日志、标点凑数 critical、文档口径 ｜ 方式：只读审查 + 实时复跑

## 一、结论

**通过（带一般级观察项）**。六项重点均有 file:line 或实测证据支撑，无阻断、无维度不通过、无本域待核实：

| 重点 | 结论 | 依据 |
|---|---|---|
| quality_gate 与日志/指标一致 | 基本通过 | 阈值与 `_final3_*` 实测一致；版本/覆盖率有 2 处表述差异（附后） |
| 变更登记 C004 | 通过 | `变更登记表.md:11` 五类阻断及修复逐项列明，证据与实测吻合 |
| 退出码统一 | 通过 | `report.exit_code()` 接入 5 处 CLI；`test_d23` 2 条锁定 |
| llm 日志 | 通过 | `llm.py:236-239` 失败写 stderr；`test_d24:39-52` 锁定 |
| 标点凑数 critical | 通过 | `wordcount.py:152-159` 返回 critical；`test_d21:56-61` 锁定 |
| 文档口径 | 通过 | FROZEN/README/config 版本 A/1.3；旧 `output/task_` 零命中 |

## 二、证据

### 1. quality_gate 与指标一致性
- `quality_gate.json:4-35`：`pytest_min_passed=261 / smoke_min_passed=3 / bdd_scenarios_min=5 / config_dead_keys_max=0 / compile_errors_max=0`，与 `_final3_pytest.log`（261）、`_final3_smoke.log`（3）、`config_check.py --quiet`（78 键/78 引用/0 死参）逐项一致。
- `quality_gate.json:11-18` 全引擎 42.0%（source `_cov_report3.txt`）；实测 `_cov_report3.txt` 的 `TOTAL 4425 2566 → 42%`；(4425-2566)/4425=42.0%，自洽。
- `quality_gate.json:24-31` 变异单次全量 18/18，与 `_mutation.json` / `_final_metrics.json` 一致。
- 实时复跑：`pytest .workbuddy/qa -q` → `261 passed, 170 subtests passed`；`-m smoke` → `3 passed, 258 deselected`；两者 EXIT=0。

### 2. 变更登记 C004
- `engine/变更登记表.md:11` C004 行完整记录 B1—B5 + 附加条件（退出码碎片/API 静默/标点 warning）的问题、措施、原因、文件清单、验证口径（261/261/3、config 78/78、覆盖 42%、变异 18/18、性能 8/8），与本轮实测一致。
- C002（:9）、C003（:10）历史条目保留，C003 明确记载「quality_gate.json A/1.0」为新阈值源——即 A/1.0 是门禁文件版本号，与产品版本 A/1.3 属不同维度。

### 3. 退出码统一
- `report.py:10-22` `exit_code(findings, incomplete=False, error=False, warning_as_error=False)`：error→1；incomplete 或 critical→2；warning_as_error 且 warning→1；否则 0。
- 实接入 5 处：`run_pipeline.py:336`、`preflight.py:39,328`、`graph_plan.py:181`、`repetition.py:194`、`planner.py:179-181`（函数内 import）。
- `test_d23_contract_fixes.py:31-37` 6 个断言锁定映射表；`:17-29` 隔离加载 `repetition.main()` 不再抛 NameError。全量通过。

### 4. llm 日志与故障恢复
- `llm.py:201` `chat()`；`:236-239` `except Exception` 打印 `[API] 语义接口调用失败：%s` 到 stderr 并返回 None。
- `llm.py:94-100` prompt 缺 `%s` 占位符也写 stderr，避免静默不注入。
- `test_d24_recovery.py:21-37` snapshot→破坏→rollback 字节一致；`:39-52` mock urlopen 抛 OSError 后断言 stderr 含 `[API] 语义接口调用失败：boom` 且返回 None。全量通过。

### 5. 标点凑数 critical
- `wordcount.py:152-159`：纯汉字占比低于 `ratio_min` 时 `append(_finding("critical", "字数虚高：..."))`。
- `test_d21_wordcount_e2e.py:56-61`：正文 `"，。！？"*40` + 预算 100 字 → 报告中同时出现「字数虚高」与「🔴 拦截」。全量通过。
- README:82 同步声明汉字占比低于 `han_min_ratio` 为 critical。

### 6. 文档口径
- `FROZEN.md:3` / `README.md:1` / `config.json:4` 均为 A/1.3；`FROZEN.md:380-384` 第 43—47 条逐条对应 B1—B5 修复。
- README:13,62 基线专家 E1/E2/E4/E5；:198 demo 章 8 发现 3 拦截（注明早期误记 7）；:82 字数门禁用法。
- 旧 `output/task_` 在 `engine/FROZEN.md`、`engine/README.md`、`engine/*.py`、`engine/config.json`、`方法论/` 中零命中。

## 三、阻断 / 条件 / 待核实

- **阻断**：无。
- **条件**：无。
- **本域待核实**：无。
- **一般级观察项（已实证）**：
  1. **门禁文件版本与 brief 表述不符**：brief 第 18 行称 `quality_gate.json` 同步到 A/1.3；实测 `quality_gate.json:3` 为 `"A/1.0"`，`_final_metrics.json` 自述 `gate_source: quality_gate.json A/1.0`。由 C003 记载可知 A/1.0 是「阈值口径版本」、A/1.3 是「产品版本」，二者不同维度，属 brief 措辞不精确，非代码缺陷。
  2. **覆盖率参考口径 0.1pp 差异**：`_final_metrics.json:20` `core_weighted_pct=90.2`，`quality_gate.json:20-24` `current=90.1`（source 六模块 948/1052=90.11）。该口径标注 `reference_only`、不作放行依据，不影响门禁判定，但建议对齐。
  3. **「全引擎唯一」措辞略宽**：`report.py:11` 称全引擎唯一 findings→退出码映射，而 `id_registry.py:196,200` 仍以 `2 if bad/dup else 0` 手写映射。后者是独立辅助 CLI 的布尔计数检查、不在 brief 点名的 4 个 CLI 内，不阻断；若严格按「全引擎唯一」口径，属遗留未收口。
  4. **test_d23 断言偏宽**：`test_d23_contract_fixes.py:29` `assertIn(cm.exception.code, (0, 2))` 未钉死 `repetition.main()` 的具体退出码，能证明无 NameError 但不能证明退出码语义正确；属测试强度问题，非缺陷。

## 四、反例排查

1. **版本一致性反例**：尝试按 brief 期望在 `quality_gate.json` 找到 A/1.3 → 实际 A/1.0；转而核对 C003 与 `_final_metrics.json`，确认是「两套版本号」而非漏改，故不升级为阻断。
2. **覆盖率数值反例**：以 `quality_gate.json` 自述的 `948/1052` 重算得 90.11%，与该文件 90.1 一致、与 `_final_metrics.json` 90.2 不一致 → 定位为 0.1pp 口径差异，且该指标 reference_only，不构成放行风险。
3. **退出码残留反例**：全 `engine/*.py` grep `2 if ... else 0` / `sys.exit(2)` → 命中 `id_registry.py:196,200`（辅助 CLI 自查）与 `planner.py:180`（已改用 `exit_code`），未发现 `run_pipeline/preflight/graph_plan/repetition` 有手写映射残留，brief 点名范围闭环。
4. **stdout/stderr 泄漏反例**：`llm.chat()` 的 scheme 校验（`llm.py:222-224`）先于 urlopen，非 http(s) 直接返回 None 且不打印；异常路径统一 stderr，`test_d24` 实测捕获到字符串，未见静默吞错。
5. **标点凑数绕过反例**：`wordcount.py:152-159` 对 ratio<min 直接 critical，不因 `severity` 归一化被降级（report.merge 保留 critical）；`test_d21:56-61` 实测输出含「🔴 拦截」，无绕过。
6. **旧路径复活反例**：不仅查文档，也查 `engine/*.py` 与 `config.json`，`output/task_` 零命中；README 中残留的是「质检任务」新目录说明（:158），属预期。
7. **跨边界提示（供 team-lead 汇总）**：`_exploratory_findings.md:43-50` LED-2「脏台账是否需显式告警」明确列**待核实**，另有六项不可测（UAT/WCAG/Linux/macOS/LLM 语义/生产 47%）；按 brief 裁决规则第 2、6 条，这些若被纳入全局应使总体**最多有条件通过**，不得伪造通过。本域不重复计入，但提醒汇总时不要遗漏。
