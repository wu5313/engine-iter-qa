# D6 安全 / 剧透锁域独立复评（T13 第二次复评，2026-12-02）

## 结论：有条件通过（就本轮 5 项重点而言，修复均已闭环；仍受待核实项约束）

B4/附加条件后，run_eval CLI 两层提示、任务包隔离子目录、横幅文案与 has_spoiler 实现一致、hidden 判题数据保留、无第二入口——五项均实测成立，上轮 C1/C3 已消除。残留 C2（has_spoiler 识别面为封闭集合，现行 schema 不产生）、C4（扫描证据表述仍有口径张力）与 U1/U2 两项待核实，按裁决规则 2/6 最多判「有条件通过」，不伪造通过。

## 证据

**1. run_eval CLI 两层提示（上轮 C1 已闭环）**
- 第一层：`engine/run_eval.py:108-110` 检测到横幅即打印 `[剧透提示] 本任务包含 hidden 判题答案…`；第二层：`engine/run_eval.py:111-120` 向上最多 6 级找 `project.json`，命中即打印 `[扫描提示] …扫描项目时请排除「质检任务」目录`。与 `FROZEN.md:403-405`「两层运行时提示」定义对齐。
- `test_d22_run_eval_cli.py:33-40` 断言 `[剧透提示]` 在 stdout、`本包含剧透` 在包内。本轮独立执行（临时目录 CLI）：项目外 `--out` → `rc=0, 提示=True, scan_hint=False`（符合预期）；项目内 `--out` → `[扫描提示]=True`。第二层提示机制成立，但**无 committed 用例直接断言**（`grep 扫描提示 test_*.py` 零命中，仅 `test_d05_taskpack.py:212/285/319`、`test_d13_security.py:179`、`test_d19_bdd.py:132` 断言第一层）——属覆盖缺口，非功能缺陷。

**2. 任务包隔离**
- `engine/run_eval.py:71-74`：`task_dir=<out>/质检任务/`，`TASK_SUBDIR="质检任务"`（`engine/llm.py:22`），CLI 增 `--out`（`run_eval.py:83-84`）。
- 独立复算：项目外临时目录 CLI 后 `<out>/质检任务/eval_task.md` 存在，`<out>` 顶层 `.md` 列表为空。`engine/output/` 实测顶层空（`ls` 无任何条目）。
- 全局仅两个任务包写盘点：`engine/llm.py:157,197`（workbuddy_task）与 `engine/run_eval.py:71,74`，均经 `TASK_SUBDIR`。

**3. 横幅文案与 has_spoiler 实现一致（上轮 C3 已闭环）**
- `engine/run_eval.py:58-63` 横幅仅声称「台账中 `可见性=hidden` 的记录，如成长线终点、伏笔谜底、反派真身」；`engine/llm.py:193-195` 同步去掉「与作者私藏字段」措辞，仅称 hidden。
- 实现面：`engine/llm.py:39-69` 的 `has_spoiler` 仅命中 `可见性/visibility`（规范化）+ 值 `hidden`（`llm.py:32,60-61`）；字段级私藏明确不判定（`llm.py:63-65`）。`test_d04a_spoiler.py:254-273` T10 断言全 known+私藏字段不触发横幅。本轮独立复算：字段级私藏+known → False，与文案一致。

**4. hidden 判题数据保留**
- `engine/run_eval.py:51-53` 用 `led.load()` 原始 8 表未过滤 hidden，`json.dumps` 整段落盘（`run_eval.py:64-67`）。`test_d22_run_eval_cli.py:40` 断言 hidden needle 在包内。
- 独立复算：needle「叶孤鸿师门已投靠魔道」(foreshadow F002 hidden)、「金丹一层」(state hidden 行) 均在包内命中；`eval/eval_set.json` FS002 答案即 `hidden`，`check_mode`(`run_eval.py:27-45`) 与 `task_mode` 共用同一台账快照。
- 文案残留（非阻断）：`run_eval.py:70` 仍写「参考答案：[hidden]，批对时与下方校验值比对」，但下方快照在上方、且无逐题校验值——文案误导，实质答案保留于快照。

**5. 无第二入口**
- `has_spoiler` 生产调用点仅 `engine/llm.py:193` 与 `engine/run_eval.py:58`（grep 全 engine 确认）；两处写盘均落 `TASK_SUBDIR`。
- 残留归档 `.workbuddy/qa/_engine_backup_20261201_211642/run_eval.py:59-60` 仍写顶层 `eval_task.md`、无 `has_spoiler`/`--out`，为旧版备份目录、非活跃入口（未被任何 import/CLI 引用）。
- `generate` 侧作者可读产物（报告/指导/上下文包）不含 hidden：D13 T11（`test_d13_security.py`）验证；字段级私藏在注入前由 `experts.py` 的 `GENERATION_DROP` 剥离（`test_d04a_spoiler.py:108-131` T04）。

**回归**：本轮独立执行 `pytest test_d22_run_eval_cli.py test_d18_p0_fixes.py test_d13_security.py test_d04a_spoiler.py test_d05_taskpack.py -q` → **43 passed, 74 subtests passed in 12.59s**。

## 阻断/条件/待核实

**阻断：无。**

**条件：**
- **C2（has_spoiler 识别面封闭）**：仅认 `可见性/visibility` + 标量字符串 `hidden`。独立复算反例均 False：别名键 `可见度`/`可見性`/`is_hidden`、结构化值 `{"可见性":["hidden"]}`。现行台账 schema 固定 `可见性`+字符串（`ledger.py`），不影响数据路径；若未来引入任意注入源则不 robust。非阻断。
- **C4（扫描证据表述）**：`quality_gate.json:51` 已降级标注「trivy 空扫不作无漏洞证据、需单独授权」；`_final_metrics.json` trivy note 已写「checks bundle 回落内置，项目无配置文件」，较上轮透明。但仍将 `findings:0` 与 bandit/semgrep 并列于 `security_scan`；`FROZEN.md:375` 仍写「semgrep/trivy 0 findings」。建议统一为「空扫、含 nosec/nosemgrep 定向豁免」，不得表述为天然零问题。
- **C5（新，覆盖缺口）**：run_eval 第二层 `[扫描提示]` 无 committed 断言（仅本轮手工复算验证）。建议补一条 CLI 用例（项目内 `--out`）。

**待核实：**
- **U1**：trivy 联网依赖库/secret/misconfig 扫描未完成（checks bundle 回退 embedded、无配置文件识别），按 `quality_gate.json:51` 需单独授权方能出「无漏洞」结论，本轮不得标通过。
- **U2**：真实 UAT——会话模型读任务包后是否确实不把 hidden 内容带入写正文上下文——未实测，仅有目录隔离与提示的机制性约束（依赖人遵守），按裁决规则 4/6 标待核实。

## 反例排查

| 反例 | 结果 | 判定 |
|---|---|---|
| hidden 藏深层 dict/list（7 层） | `has_spoiler=True`，独立复算 + `test_d04a_spoiler.py:239-244`（6/7/10/2000 层） | 通过 |
| 键带空格/大小写 ` 可见性 `/`Visibility`/`VISIBILITY` | 规范化命中 True（`test_d04a_spoiler.py:189-221`） | 通过 |
| 值 `HIDDEN`/` hidden ` | strip+lower 命中 True | 通过 |
| 节点数超 100000 | fail-closed True（`llm.py:55-57`；`test_d04a_spoiler.py:246-250`） | 通过（误报代价） |
| 字段级私藏 + 全行 known | `has_spoiler=False`，横幅不触发，与文案「只声称 hidden」一致 | 已修复（C3 闭环） |
| 别名键 `可见度`/繁体`可見性`/`is_hidden`；结构化值 `["hidden"]` | False | C2，现行 schema 不产生 |
| CLI `--out` 落顶层 `.md` | 顶层 `.md` 列表为空，任务包仅在 `质检任务/` | 已修复（test_01 + 独立复算） |
| 无 `--out` 时硬编码写 engine/output | `--out` 已提供（`run_eval.py:83`）；默认 `engine/output` 顶层实测空 | 已修复（C1/FROZEN 第46条） |
| `[扫描提示]` 项目内未触发 | 独立复算项目内 `--out` → 命中；但无 committed 用例 | 机制通过 / C5 覆盖缺口 |
| hidden 判题答案被过滤 | snapshot 未过滤，needle 命中；FS002 答案为 hidden | 保留（答案实质在快照） |
| 「参考答案：[hidden]」文案与快照位置矛盾 | 仍存在（run_eval.py:70） | 非阻断，文案误导 |
| 第二入口写 hidden 到顶层 | 生产仅 2 处写盘点均经 TASK_SUBDIR；备份脚本非活跃 | 未发现 |
| trivy「0 findings」被当无漏洞证据 | quality_gate 已降级，_final_metrics/FROZEN 仍有正向并列 | C4 / U1 |
| 真实 UAT 带入 hidden 到正文 | 未实测 | U2（最多有条件通过） |
