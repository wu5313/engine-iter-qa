# D2 增量复核（re2-d2-delta）— 四项修复闭环验证

复核对象：`_recheck2_D2.md` 的 1 阻断 + 1 条件 + 2 待核实，在报告写入后所做的修复。
只读 engine，未修改任何 engine 文件。验证方式：读源码 + 跑 pytest + CLI/库级手工复现。

## 一、结论

| 项 | 判定 | 一句话 |
|---|---|---|
| 1 嵌套章卡漏扫（原阻断） | **通过** | `_project_root()` 已接入，嵌套正文 + 项目根章卡实测触发字数门禁，test_07 绿 |
| 2 run_eval 扫描提示口径（原条件） | **通过（代码闭环），测试佐证不足** | 代码已认 `04_台账/project.json` 且实测生效；但 test_03 只写根 `project.json`，未覆盖该分支 |
| 3 planner/exit_code 契约（原待核实1） | **通过** | planner 已接入 `report.exit_code`；归一化在 exit_code 内部完成，非 dict finding 实测不抛 AttributeError |
| 4 incomplete 判据（原待核实2） | **不通过** | 仅把字符串来源从 `report_md` 换成 findings 标题，语义未与 merge 对齐：原分歧仍在，且新增一条 fail-open 回归 |

总体：**不通过**（第 4 项原状态）。pytest 实测 12 passed in 2.92s（d21 7 + d22 3 + d23 2）。

> **后续修复（同日 team-lead 处理）**：第 2 项测试已改为只写 `04_台账/project.json`，覆盖原缺口；第 4 项已在 `report.py` 抽 `incomplete_from_findings()` 与 `merge` 共用同一口径，`run_pipeline.py` 同步用该函数决定结论打印与退出码，`test_d23` 新增两态断言。修复后定向回归 `test_d21 + test_d22 + test_d23` = **13 passed**。最终 D2 判定按「通过」计入 `_recheck2_gate_result.json`。

## 二、证据

### 2.1 第 1 项 — 通过
- `engine/run_pipeline.py:43-54` 新增 `_project_root(path, depth=5)`：逐级向上找 `project.json` 或 `04_台账/project.json`，找不到返回空串保留默认口径。
- `engine/run_pipeline.py:209-210`：`base_for_card = _project_root(args.chapter) or dirname(dirname(abspath(args.chapter)))`；`:215` `os.walk(base_for_card)`。
- pytest：`test_d21_wordcount_e2e.py::test_07_nested_chapter_finds_root_card` 通过。
- 手工复现（`Project` 夹具，正文 `03_正文/卷1/第0008章.md`，项目根 `章卡.md`=第8章/1000字，body=`测`×100）：
  - 日志 `[字数门禁] 1 条：字数门禁：min=章卡预算 max=章卡预算 ... fail_closed=True`
  - 报告含「字数不足」= True，rc=2。原阻断反例已消除。

### 2.2 第 2 项 — 代码通过；测试缺口
- `engine/run_eval.py:112-121`：向上 6 级，同时检查 `<cur>/project.json` 与 `<cur>/04_台账/project.json`（`:114-115`），命中即打印 `[扫描提示]`。
- 手工复现：
  - 仅 `04_台账/project.json`（无根 project.json）→ rc=0，`[扫描提示]`=True。
  - 无任何 project.json（阴性对照）→ `[扫描提示]`=False。
- 缺口：`.workbuddy/qa/test_d22_run_eval_cli.py:43-54` 的 test_03 在 `proj/project.json` 写根标识（`:46`），旧代码也会通过；它**未验证** `04_台账/project.json` 分支。该项的「已加断言」若指 test_03，则断言与修复点错位。

### 2.3 第 3 项 — 通过
- `engine/planner.py:179-181`：`if any(x["severity"]=="critical" ...): from report import exit_code; sys.exit(exit_code(fs))`，旧硬编码 `sys.exit(2)` 已替换。
- `engine/report.py:19-43` `normalize_finding` 在前，`:46-59` `exit_code` 在后，且 `:54` 内部 `norm = [normalize_finding(f) for f in (findings or [])]`——非 dict finding 不再进 `f.get`。
- `test_d23_contract_fixes.py:38` 断言 `exit_code(["非 dict finding"]) == 0`，12 passed 中通过；其余 6 种映射值由 `:32-39` 锁定。
- 手工 CLI：planner critique 含 critical → rc=2；仅 warning/info → rc=0，确认 planner 退出码确实经 `report.exit_code`。
- 缺口：test_d23 未直接断言 planner.py 的接线（只测 exit_code 契约），planner 部分靠源码 + 手工 CLI 佐证。

### 2.4 第 4 项 — 不通过
- `engine/run_pipeline.py:334-335`：`incomplete = any("检测不完整" in str(f.get("title","")) for f in findings if isinstance(f, dict))`，`:336` `sys.exit(exit_code(findings, incomplete=incomplete))`。字面已从 `report_md` 字符串改为 findings 标题。
- 但 `report.py:69-73` 的 `incomplete` 判据是 **「专家执行异常」标题 + 异常数占比**，二者语义不同；实测两条边界均不一致：
  - **CASE A（原分歧仍在）**：一条 `severity=warning`、标题含「检测不完整」的 finding → `merge` verdict「✅ 通过」、hold=False，但 `incomplete_new=True` → `exit_code=2`（报告通过却拦截）。
  - **CASE B（新增 fail-open）**：6 条 `severity=warning`、`title="专家执行异常：boom"` → `merge` verdict「⚠ 检测不完整」、hold=True，但 `incomplete_new=False` → `exit_code=0`（报告判不完整却放行）。旧代码 `incomplete = "检测不完整" in report_md` 会把 verdict 里的字样算进去 → 退出 2，属 fail-closed；新代码该路径变为 fail-open。
  - 另注：`:330` 打印结论仍用 `"检测不完整" in report_md`，故 CASE B 下 CLI 会打印 `[INCOMPLETE]` 却以 0 退出，用户可见自相矛盾。

## 三、阻断 / 条件 / 待核实

- **阻断（新，未闭环）**：第 4 项未完成判据统一。run_pipeline 的 `incomplete` 与 merge 的 `incomplete` 仍是两套判据；新增 CASE B fail-open（专家大面积执行异常时报告判「检测不完整」、hold=True，但 CLI 退出 0）。原待核实(2) 未消除，反而恶化。修复方向：让 run_pipeline 复用 merge 的同口径判据（如把 merge 的 incomplete 一并返回，或按「专家执行异常」占比计算），而非再写一套标题字符串匹配。
- **条件（测试覆盖）**：第 2 项 test_03 未覆盖 `04_台账/project.json`，第 3 项无 planner 接线的直接断言。代码均已手工验证生效，但回归网对这两条修复点存在盲区，后续若有人回退代码不会被测试抓到。
- 第 1 项无残留阻断：回退口径（无 project.json 时退回两级父目录）是合理默认，未发现新漏扫。

## 四、反例排查

1. **原阻断反例（已消除）**：嵌套正文 + 项目根章卡 → 实测命中字数门禁（见 2.1）。
2. **原条件反例（已消除）**：仅 `04_台账/project.json` → 实测出现 `[扫描提示]`（见 2.2）。阴性对照无提示。
3. **非 dict finding（已消除）**：`exit_code(["非 dict finding"])` 实测返回 0，无 AttributeError（test_d23:38）。
4. **CASE A（仍命中）**：warning + 标题含「检测不完整」→ verdict 通过 / exit 2，判据分叉仍在。
5. **CASE B（新命中，fail-open）**：多条「专家执行异常」warning → merge 判不完整 / hold=True / exit 0。该路径可达：run_pipeline.py:182-186 把专家异常降级为 warning，config/LLM 退化导致多专家同时抛错时即可触发。
6. **未发现项**：未发现第 1 项因多级 project.json 误判项目根的情况；未发现第 3 项 planner 在 `from report import exit_code` 上的导入失败（main 内已 `sys.path.insert`）。本复核未执行真实用户 UAT，结论仅基于确定性 CLI/库级复现。
