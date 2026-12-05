# 探索性测试发现记录 · engine_iter（C105-ITER 刷新轮）

- **依据章程**：`exploratory/charter_engine_iter.md`（本目录）
- **执行环境**：Windows / Python 3.13 / 离线 / `PYTHONIOENCODING=utf-8`；被测根目录 `D:\MoE-AI\engine_iter`；产物全部落 `tempfile` 临时目录。
- **证据口径**：下文 stdout/stderr/报告均为本轮实际执行原文摘录；行号为本轮执行时 `engine_iter` 当前文件行号（有并行改动时以函数名与行号双重定位）。
- **H8 traceback 嗅探**：全部探查输出未出现 `Traceback`。
- **结论（探索域）**：正常行为为主；1 个一般级可用性观察（提示前缀混用）、1 个需知悉的章卡格式边界；不下门禁最终裁决。

---

## 一、发现清单（每条五要素齐备）

### CLI-1 · 五个核心 CLI 的 --help 均 exit 0，必填参数在 usage 中列出（正常，示例缺失为缺口）
1. **问题描述**：`run_pipeline.py`、`config_check.py`、`dashboard.py`、`quality_profile.py`、`wordcount.py` 的 `--help` 全部 rc=0；有 argparse 的四个入口 usage 列出必填项；五个入口均无「可复制命令示例」。`wordcount.py` 无 argparse，`--help` 静默 rc=0 且无 usage。
2. **出处 / 复现路径**：`run_pipeline.py:553-556`（`--chapter required=True`）、`config_check.py:140-143`、`dashboard.py:168-174`、`quality_profile.py:109-117`、`wordcount.py:166-174`（无 `main()`）。命令：`python <cli> --help`。
3. **判定**：正常（缺口记入 `output/usability/help_audit.json`，不判 critical）。
4. **证据**（实际 stdout 原文）：
   ```text
   usage: run_pipeline.py [-h] --chapter CHAPTER [--outline OUTLINE]
                          [--chapter-no CHAPTER_NO] [--ledger-dir LEDGER_DIR]
                          [--out OUT] [--pack-out] [--scenes SCENES]
                          [--sync-ledger] [--fix] [--length-budget TARGET]
                          [--session-precision SAMPLES_JSONL]

   options:
     -h, --help            show this help message and exit
     --chapter CHAPTER     本章正文 md 路径
   ```
   ```text
   usage: dashboard.py [-h] --ledger-dir LEDGER_DIR --out OUT
                       [--chapter-no CHAPTER_NO] [--branch BRANCH]
   ```
   ```text
   [wordcount.py --help] rc=0，stdout 为空（无 usage，非 argparse CLI）
   ```
5. **闭环建议**：能闭环。复测：`python -m pytest qa_usability.py -q`；通过标准=四个 CLI usage 含全部 AST 提取的必填项、五个 rc=0、缺口 JSON 中保留 `no_copyable_example_in_help` 与 `no_argparse_cli`。本轮不擅自给 `wordcount.py` 造 CLI。

### CLI-2 · 缺必填参数时 stderr 同时给「缺什么」和「怎么补」（正常）
1. **问题描述**：不传必填参数时三个入口均 rc=2，stderr 先给 usage（怎么补），再给 `the following arguments are required: ...`（缺什么）。
2. **出处 / 复现路径**：`run_pipeline.py:553-575`、`dashboard.py:168-174`、`quality_profile.py:109-117`；命令：`python run_pipeline.py`、`python dashboard.py`、`python quality_profile.py`。
3. **判定**：正常。
4. **证据**（实际 stderr 原文）：
   ```text
   run_pipeline.py: error: the following arguments are required: --chapter
   dashboard.py: error: the following arguments are required: --ledger-dir, --out
   quality_profile.py: error: the following arguments are required: action, --chapter, --out
   ```
   伴随 stdout 为空、rc=2；`config_check.py` 无必填参数，不适用本条。
5. **闭环建议**：已闭环；纳入 `qa_usability.py::test_02_missing_required_args_are_actionable` 防退化。通过标准=缺参 rc≠0 且 stderr 同时含 usage/参数名。

### CLI-3 · 提示前缀混用（一般级观察，开发者工具口径不判 critical）
1. **问题描述**：同一语义的错误提示存在 `错误：`、`[ERROR]`、`❌`、`[fail-closed]` 四种前缀；`run_pipeline.py` 中 `错误：`（路径错误）与 `[ERROR]`（缺台账）并存，脚本编排需按多前缀匹配。
2. **出处 / 复现路径**：`run_pipeline.py:577-592`（`错误：` 于路径预检、`[ERROR]` 于 :590）；审计产物 `output/usability/prefix_audit.json`。
3. **判定**：一般级可用性观察，非阻断；本轮按开发者工具口径只记录。
4. **证据**（实际 stdout 与审计原文）：
   ```text
   [ERROR] 未指定台账目录。新书请先用 init_project.py 初始化，再用 --ledger-dir <项目>/04_台账 指定；演示用 --ledger-dir demo/ledger。
   ```
   ```text
   prefix_audit status=advisory_not_critical
   counts={'[ERROR]': 8, '[fail-closed]': 8, '❌': 9, '错误：': 33}
   files_with_multiple_prefixes=['naming_tool.py', 'qa_usability.py', 'run_pipeline.py']
   ```
5. **闭环建议**：能闭环。复测=重跑前缀审计，观察 `mixed_prefix_files` 是否收敛；通过标准=核心五个 CLI 只保留一种错误前缀。是否统一由主理人裁决，本轮不改生产代码。

### ENC-1 · 中文/空格输出路径可落盘；章卡标题格式不对时字数门禁 fail-closed（正常但需知悉）
1. **问题描述**：`--out` 指向含中文与空格的目录，报告正常落盘；但章卡写成 `# 第 1 章` 时 `parse_budget` 的 `^###\s*第\s*(\d+)\s*章` 切块取不到预算，字数门禁产出「检测不完整：无字数预算」critical，rc=2。
2. **出处 / 复现路径**：`wordcount.py:54-61`（切块正则）、`wordcount.py:130-135`（无预算 fail-closed）、`run_pipeline.py:817-848`（字数门禁接线）；命令：临时项目 `项目 一/第1章.md` + `章卡.md`（`# 第 1 章`）+ `--out ".../out 中文"`。
3. **判定**：正常（fail-closed 生效）；记录为「章卡标题必须写 `### 第 N 章`」的可知悉边界。
4. **证据**（实际 stdout / 报告原文）：
   ```text
   [字数门禁] 1 条：字数门禁：min=章卡预算 max=章卡预算 tolerance=0 han_ratio>=0.8 fail_closed=True
   [报告] C:\Users\wumeng\AppData\Local\Temp\explore_probe_67n8i2zn\out 中文\report_C001.md
   [结论] [HOLD] 暂缓发布（存在拦截项）
   ```
   ```text
   | 🔴 拦截 | WC | 检测不完整：无字数预算；章卡缺『⑨ 字数分解』且 config.quality_rules.wordcount 未设 min_chars/max_chars。字数无法判定，不得静默放行；请补章卡预算或配置全局门槛。 | 正文/章卡 |
   ```
5. **闭环建议**：能闭环。复测=把章卡标题改为 `### 第 1 章` 后同路径重跑；通过标准=`[字数门禁] 已执行：本章字数合规（0 条违规）`、rc=0（见 `uat/UAT_PLAN.md` UAT-1 已实测）。

### ENC-2 · GBK 台账被显式拒绝，不静默按 GBK 读取（正常）
1. **问题描述**：把临时台账 `character.csv` 写为 GBK 后，主链 rc=1 并打印中文提示，未产生报告，无 traceback。
2. **出处 / 复现路径**：`run_pipeline.py:619-628`（`bad_ledger = led.encoding_problem()` 后拒绝运行，提示在 :626）；命令：`python run_pipeline.py --chapter <临时第1章.md> --chapter-no 1 --ledger-dir <GBK台账> --out <临时目录>`。
3. **判定**：正常（fail-closed 符合预期）。
4. **证据**（实际 stdout 原文）：
   ```text
   [编码] 台账文件非 UTF-8：C:\Users\wumeng\AppData\Local\Temp\explore_probe_67n8i2zn\gbk_ledger\character.csv。已拒绝运行；请转码为 UTF-8 后重试（禁止静默按 GBK 读取）。
   ```
   rc=1。
5. **闭环建议**：已闭环；纳入回归防退化。通过标准=任何非 UTF-8 台账均 rc=1 且 stdout 含转码建议、报告目录不落盘。

### LED-1 · 看板重复执行计数一致、Markdown 字节一致（正常）
1. **问题描述**：同一临时台账连续两次跑 `dashboard.py --ledger-dir ... --out ...`，stdout 的八表计数完全相同，`dashboard.md` 字节完全一致；仅 `file` 字段随输出目录变化。
2. **出处 / 复现路径**：`dashboard.py:72-103`（读台账与派生统计）、`dashboard.py:168-176`（CLI 输出 JSON）；命令：`python dashboard.py --ledger-dir <临时台账> --out <dash1|dash2>`。
3. **判定**：正常。
4. **证据**（实际 stdout 原文，两次仅 `file` 不同）：
   ```text
   {
     "file": "...\\dash1\\dashboard.md",
     "branch": "main",
     "counts": {
       "foreshadow": 0, "state": 0, "naming": 0, "timeline": 0,
       "character": 0, "growth": 0, "ensemble": 0, "cp": 0
     },
     "unresolved": 0,
     "overdue": 0
   }
   ```
   ```text
   [字节比对] dashboard.md dash1 == dash2 : True
   ```
5. **闭环建议**：已闭环；通过标准=同台账重放 JSON 计数与 Markdown 字节恒等，差异仅允许输出路径字段。

### GATE-1 · 裸对白 + 单句段同时触发 R3/R4 critical（正常）
1. **问题描述**：临时正文含一段 `“你终于来了。”` 与一段 `夜色沉沉。` 时，报告同时出现 `[R3]`、`[R4]` 两条 critical，rc=2。
2. **出处 / 复现路径**：`release_gate.py:193-220`（R3 单句独立成段、R4 裸对白段）；命令：`python run_pipeline.py --chapter <临时第1章.md> --chapter-no 1 --ledger-dir <临时台账> --out <临时目录>`。
3. **判定**：正常（门禁边界生效）。
4. **证据**（实际 stdout / 报告原文）：
   ```text
   [发布门禁] 2 条：发布前强制门禁：R1=wordcount | R3<25字 | R4>=10字 | R5/R7容差=0.35 | 对白例外>1.0且容差=0.42 | fail_closed=True ...
   [结论] [HOLD] 暂缓发布（存在拦截项）
   ```
   ```text
   | 🔴 拦截 | RG | [R3] 单句独立成段 1 处；段落仅 1 句且去标点后不足 25 字；示例：夜色沉沉 | 第1章正文 |
   | 🔴 拦截 | RG | [R4] 裸对白段 1 处；对白未附着叙述，非对白部分不足 10 字；示例：“你终于来了。” | 第1章正文 |
   ```
5. **闭环建议**：已闭环；由 `qa_uat_proxy.py` UAT-3 复跑。通过标准=exit=2 且报告同时含 `[R3]` 与 `[R4]` critical。

### GATE-2 · 字数不足触发 WC critical（正常）
1. **问题描述**：章卡 `### 第 1 章` 写 `800-1000 字`，正文仅 71 字，字数门禁产出 critical，rc=2，提示差额与补齐方向。
2. **出处 / 复现路径**：`wordcount.py:146-150`（字数不足 critical）、`run_pipeline.py:817-848`（接线与 stdout）；命令同 GATE-1，仅正文与章卡预算不同。
3. **判定**：正常。
4. **证据**（实际 stdout / 报告原文）：
   ```text
   [字数门禁] 1 条：字数门禁：min=章卡预算 max=章卡预算 tolerance=0 han_ratio>=0.8 fail_closed=True
   [结论] [HOLD] 暂缓发布（存在拦截项）
   ```
   ```text
   | 🔴 拦截 | WC | 字数不足：71 字（下限 800，差 729）；按 T6 第⑨项预算补齐；优先展开场景与细节，勿用重复动作/心理活动注水（注水会由 E1/repetition 拦截） | 预算来源：C1:800-1000 字 |
   ```
5. **闭环建议**：已闭环；由 `qa_uat_proxy.py` UAT-2 复跑。通过标准=exit=2 且报告含 `字数不足` 与 `WC`。

### EXIT-1 · 退出码 0/1/2 实现一致；第 4 码 3 是测试夹具字段而非进程码（正常）
1. **问题描述**：`report.exit_code()` 只返回 0/1/2；CLI 观测到 `--help`=0、缺参=2（argparse）、缺台账=1、HOLD=2。数字 3 只出现在工具产物的 `gate.baseline_exit_code` 快照字段，来自测试夹具注入。
2. **出处 / 复现路径**：`report.py:46-59`（唯一真相源）、`qa_c097.py:200`（断言 `baseline_exit_code == 3`）、`run_pipeline.py:216-226`（`_gate_snapshot` 写入，字段在 :225）；命令：`python run_pipeline.py --help`、`python run_pipeline.py`、`python run_pipeline.py --chapter demo/chapter.md --ledger-dir "" --out <tmp>`。
3. **判定**：正常（语义需区分：argparse 的 2 与 report 的 2=HOLD 数值相同、语义不同）。
4. **证据**（实际输出与生成文档原文）：
   ```text
   [help] rc=0 | usage: run_pipeline.py [-h] --chapter CHAPTER ...
   [no-arg] rc=2 | run_pipeline.py: error: the following arguments are required: --chapter
   [no-ledger] rc=1 | [ERROR] 未指定台账目录。新书请先用 init_project.py 初始化...
   ```
   `CLI_CONTRACT.md`（由 `qa_usability.py` 现场生成）：
   ```text
   | 0 | 通过 | ... |
   | 1 | 错误 / 前置校验失败 / 警告按错误处理 | ... |
   | 2 | 拦截 / 检测不完整 | ... |
   - qa_c097.py:200 断言工具产物 gate.baseline_exit_code == 3；该值由 run_pipeline.py:225 写入，是测试夹具注入的基线快照字段，不是 sys.exit(3)
   ```
5. **闭环建议**：已闭环；通过标准=`qa_usability.py::test_04_exit_code_contract_generated_from_truth_source` 全绿且 `report.py` 中无 `return 3`。后续新增 CLI 不得引入 3 作为进程退出码。

---

## 二、回传主理人（供裁决，不自行下结论）
- In-scope 8 条启发式均实跑并留证；五要素齐备，证据均为 engine_iter 当前 CLI 输出。
- 一般级观察 1 条：CLI-3 提示前缀混用（只记录，不判 critical）。
- 需知悉边界 1 条：ENC-1 章卡标题必须 `### 第 N 章`，否则字数门禁 fail-closed。
- 不可测项见章程第 6 节：真实 UAT、真实 LLM 语义、真实项目 CV 画像、Linux/macOS、无障碍、模型端点。
- 与 `qa_usability.py`（4 passed）及 `qa_uat_proxy.py`（开发者代理，非真实 UAT）交叉核对完成。
