# D3 复评第二次 · 系统 / E2E / UAT / BDD 域（2026-12-02）

> 审查员：re2-d3｜执行档：本地离线、engine 只读、产物落临时目录｜未修改任何 engine 代码
> 对照：初评本域「不通过」三条理由（①无字数统计 ②无核心旅程 ③BDD 零 .feature）；本轮逐条复核。

## 一、结论：有条件通过

- B1（BDD 零 `.feature`/零框架）**已闭环**：`.feature` + 零依赖 runner 落地，5 个场景本轮独立实测 **5 subtests passed**，确系逐场景真实执行而非仅声明。
- 系统/核心旅程/E2E **已闭环**：字数门禁接线、报告、质检任务目录全链路可复现，11 条 CLI/E2E/契约/恢复用例本轮独立全通过；CI 同款命令 smoke 3 passed / 全量 261 passed + 170 subtests。
- 角色语料替代规则**已核实**：替代语料源自真实 demo 台账，隐藏判题答案按隔离规矩保留，符合用户授权口径。
- 原著 113—118 缺失按 brief 规则 4 **不作待核实/阻断**（用户授权，FROZEN 已加免责注记）。
- 唯一剩余「待核实」为**真实 UAT 无用户证据**：本地环境无真实用户，判据（日产能≥2章、L3<10%）不可判定，且本轮无新增真实用户记录。按裁决规则 2 与 brief 规则 6，**最多有条件通过，不得伪造通过**。
- 本域无阻断、无不通过维度，故不判「不通过」；但不满足「八域齐备且无待核实」，故不判「通过」。

## 二、证据

**① BDD 5 场景真实执行（B1 闭环）**
- `features/t13_core_journey.feature:6-30` 定义 5 个 Scenario（无章卡不误伤 / 字数不足拦截 / 缺预算 fail-closed / 根目录章卡生效 / run_eval 任务隔离）。
- `test_d19_bdd.py:25-36` 解析 `.feature`；`:134-148` HANDLERS 把每个 Given/When/Then/And 映射到实现；`:156` 未实现步骤直接 `self.fail`；`:163-171` 逐场景 subTest 执行。
- 本轮独立实测 `python -m pytest test_d19_bdd.py -v` → **2 passed, 5 subtests passed in 3.38s**；`test_feature_exists` 断言场景数 ≥5（`:158-161`）。
- `_final3_unittest.log:119-131` 出现 `test_d19_bdd.py:100/107/112` 的 ResourceWarning（打开 `report_C008.md`×3、`eval_task.md`×1、demo 报告×1），与 5 场景各自跑过 CLI 并读取产物相互印证。

**② 系统 / 核心旅程 / E2E**
- `engine/run_pipeline.py:191-221` 字数门禁接线：有章卡→`check_chapter` 结果进 findings（`:212-215`）；无章卡→仅 stdout「未启用」不进报告（`:205-210`）；异常→critical「检测不完整」fail-closed（`:218-221`）；`:319` 经 `exit_code()` 统一退出。
- `test_d21_wordcount_e2e.py:33-61` 5 条端到端：无章卡不误伤 / 字数不足拦截 / 缺预算 fail-closed / 根目录章卡生效 / 标点凑数触发「字数虚高 🔴 拦截」。本轮独立实测 **5 passed**。
- 本轮独立实测 `pytest test_d21…d22…d23…d24 -v` → **11 passed in 4.09s**：含 `test_d22_run_eval_cli.py` 2 条（CLI `--out` 隔离、横幅与 hidden 保留）、`test_d23_contract_fixes.py` 2 条（库调用无 NameError、退出码契约）、`test_d24_recovery.py` 2 条（snapshot→破坏→rollback 字节恢复、LLM 失败写 stderr）。
- CI 同款命令（仓库根）`python -m pytest .workbuddy/qa -q -m smoke` → **3 passed, 258 deselected**；`-q`（full）→ **261 passed, 170 subtests passed**。与 `_final3_smoke.log`/`_final3_pytest.log` 一致。marker 注册于 `pytest.ini:5-6`，CI 两 job 见 `.github/workflows/qa.yml:8-27`。

**③ 角色语料替代规则（用户授权口径）**
- `_common.py:17-20` 测试夹具一律取 `engine/demo/{chapter,outline,ledger}`，不写 engine、临时目录落盘——替代语料有真实来源。
- 隐藏角色语料确为 demo 台账真实数据：`demo/ledger/foreshadow.csv:2`（开天残片）、`:3`（叶孤鸿师门已投靠魔道，hidden）、`state.csv:4`（金丹一层，hidden）、`growth.csv:3`（hidden）。
- 本轮独立实测 `run_eval.py --mode task --out <tmp>` → rc=0、stdout 含 `[剧透提示]`、`质检任务/eval_task.md` 存在且含「本包含剧透」及上述三条 hidden 值、顶层 `.md` 为空。证明「判题 hidden 保留 + 物理隔离 + 横幅」规则成立（`run_eval.py:48-76,108-109`）。
- `engine/FROZEN.md:280` 已加注记：原语料移除、合成夹具仅验退出码契约（21/21）、不得冒充原 113—118 实测——替代证据边界已显式披露。

## 三、阻断 / 条件 / 待核实

- **阻断**：无。初评 B1 阻断已由 `.feature`+runner+5 subtests 消除；原著 113—118 缺失按 brief 规则 4 明令不作阻断。
- **待核实（唯一，决定"有条件"）**：真实 UAT 无用户参与证据。`_exploratory_charter.md:61` 明确标 UAT「不可测，转主理人列待核实」；`T13字数条款复评报告_20261202.md:79` 与初评 D3 均记判据不可判定。本轮未见新增真实用户记录。按 brief 规则 6 写「最多有条件通过」，不伪造通过。
- **条件（放行披露项）**：① 合成六章夹具仅验退出码契约，不得据其宣称原著需求符合性；② 核心旅程/字数门禁的替代证据为 demo + 临时章卡夹具 + 六章合成夹具（brief 规则 4），非原语料；③ 若后续取得真实 UAT 记录，须重判本域方可升「通过」。

## 四、反例排查

- **"5 场景只是文本、未真跑"反例**：已排除。`_run_step` 对未匹配步骤 `self.fail`（`test_d19_bdd.py:156`），若 `.feature` 含未实现步骤必然失败；5 subtests passed 证明 5 场景逐步执行通过，且 unittest 日志的 5 次产物读取佐证。
- **"demo 单章 = 完整核心旅程"混淆**：未混同。demo 仅证单章基线与"无章卡不误伤"；完整旅程以 `test_d21` 的章卡项目 + 5 场景独立实测佐证。
- **"字数门禁可被标点凑数绕过"反例**：已拦截——`test_d21:56-61` 实测「字数虚高 / 🔴 拦截」通过，非仅识别不拦截。
- **"无章卡误伤基线"反例**：未误伤——scenario 1 与 `test_d21:33-37` 均断言 rc=2、8 发现、`[字数门禁] 未启用` 仅在 stdout、报告无「字数不足」。
- **"角色语料替代=伪造判题数据"反例**：已排除——三条 hidden 值均来自真实 demo 台账（foreshadow/state/growth.csv），非临时编造；隔离与横幅实测成立。
- **"六章夹具时间倒挂作完整旅程证据"反例**：不采纳——`FROZEN.md:280` 已限定其仅验退出码契约；核心旅程改由 BDD/E2E 的章卡项目实测支撑，未用旧夹具冒充含字数门禁的全链路。
- **UAT 伪造通过反例**：主动规避——虽机器侧全绿，仍按规则保留 UAT 待核实并降为「有条件通过」，未写「通过」。
