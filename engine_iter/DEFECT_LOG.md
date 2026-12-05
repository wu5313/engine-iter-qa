# engine_iter 缺陷记录

- 建立日期：2026-12-05
- 性质：真实已知遗留缺陷登记。每条含五要素：**ID / 严重度 / 复现 / 影响 / 状态**。
- 纪律：状态如实填写，未修复的一律不写「已关闭」；正在他人任务中处理的表述为「修复中/待复核」；无真实评审签字不升级状态。
- 依据：`修复验收报告_C101_C102_C103_20261205.md` 第五节、`engine_iter_全栈测试与代码审查报告_20261205.md` 第八节、`.workbuddy/memory/2026-12-05.md`、`变更登记表.md`、本轮本地 bandit 实跑输出。

---

### DEF-001 · 3 处 `skipTest` 假绿

- **ID**：DEF-001（对应审查报告 S-5 / P1-2）
- **严重度**：严重
- **复现**：`qa_c098.py:65` 依赖真实账本、`qa_c100.py:115` 依赖批量产物、`qa_c100.py:126` 依赖审计报告；清空 `output/` 后跑 `python -m pytest qa_*.py -q`，三项静默跳过而汇总仍为绿。
- **影响**：clean checkout 上回归假绿；缺产物不 fail-closed，发布依据被高估。
- **状态**：**已修复并复核通过（2026-12-05，C110）**——三处 `skipTest` 改为 `self.fail()`，全仓 `skipTest` 清零；C112 又修复 `qa_prepare_uat.py` 遗留的一处，最新全量 skip=0。已于 2026-12-05 经吴猛本人签字关闭（C115）。

### DEF-002 · 生产口径测试覆盖率偏低

- **ID**：DEF-002（对应审查报告 S-4 / P1-1）
- **严重度**：严重
- **复现**：历史 `coverage` 实测 41%，分母含 `qa_*.py` 自身；按本轮任务登记，omit `qa_*.py`/`c0*_*.py` 后生产口径约 14%（该值由任务登记提供，执行体未独立复算）。核心模块 `run_pipeline.py`/`moe_scheduler.py`/`llm.py`/`whitelist_apply.py` 长期低覆盖；R13—R15 曾有未覆盖区间。
- **影响**：改动落在主链/门禁时缺少回归保护；指标口径虚高，无法证明模块级质量。
- **状态**：**已修复并复核通过（2026-12-05，C110）**——新增 `qa_core_coverage.py` 29 条独立断言与 `.coveragerc`，7 个生产模块覆盖率 14%→84%（1416 stmts / 222 miss），各模块均 ≥72%；口径排除 `qa_*.py`。已于 2026-12-05 经吴猛本人签字关闭（C115）。

### DEF-003 · 15 处裸 `urlopen` 未统一 scheme 白名单

- **ID**：DEF-003（对应审查报告 S-8 / 验收报告第五节边界 6）
- **严重度**：中
- **复现**：`safe_url.py` 已提供 scheme/host 白名单并接入 `token_length_guide._post_json`，但另有 15 处实验/脚本仍直接 `urllib.request.urlopen`（如 `c072_output_format_diagnosis.py:55`）；注入 `file:///evil` 在这些调用点不被拒。
- **影响**：SSRF/本地文件读取面未完全收敛；安全维度只能记为有条件通过。
- **状态**：**有意保留，未修**——为保护冻结判据哈希链，改动会触发重冻；须另起重冻变更号后统一改造。不得写成已关闭。

### DEF-004 · 11 处判据文件硬编码绝对路径

- **ID**：DEF-004（对应审查报告 G-1 / 验收报告第五节边界 6）
- **严重度**：中
- **复现**：11 处 `*_criteria.json` 含 Windows 盘符绝对路径（如 `D:\MoE-AI\...`）；换机/换盘符或 POSIX 环境运行相关校验即路径失配。
- **影响**：跨机/跨 OS 不可移植；README 宣称的 3.8+ 兼容性无矩阵支撑；POSIX 锁分支零测试。
- **状态**：**有意保留，未修**——同 DEF-003，为冻结哈希零漂移不动判据文件；须另起重冻变更号。不得写成已关闭。

### DEF-005 · 无真实 UAT 签字

- **ID**：DEF-005（对应审查报告 G-3 / P1-3）
- **严重度**：严重
- **复现**：`uat/UAT_PLAN.md` 5 场景签字栏全空；`output/uat_proxy/uat_proxy_report.json` 的 `status=developer_proxy_not_user_uat`；UAT-4 因仓库无作者真实 `style_profile.json` 有据跳过；全仓无作者签名、日期、实际 exit 与报告结论原文。
- **影响**：需求符合性未经真实作者确认；门禁 UAT 维度只能维持「有条件通过（开发者代理口径）」，不得升级为通过。
- **状态**：**作者已签字，证据一致性成立（C111—C113）**——`uat/UAT_PLAN.md` 5 场景签字/日期与总体结论已由吴猛本人填写；候选 B 画像认领已签字；C113 `EVIDENCE_CONSISTENT_V2` 37/37。UAT-5 为作者选择的 A 路径（复核模块级注入证据），非本人实跑 CLI 全链路；已于 2026-12-05 经吴猛本人签字关闭（C115）。

### DEF-006 · CI job 待 push 实跑

- **ID**：DEF-006（对应验收报告第五节第 5 条、S-3 闭环条件）
- **严重度**：中
- **复现**：`qa.yml` 的 `engine_iter` job（Py3.13.14）已配置 pytest 与 config_check，本轮新增 bandit step；本地验证不能替代 GitHub runner 上的 `ubuntu-latest` + Py3.13.14 实跑，尚无 CI run_id 回填 `变更登记表.md`。
- **影响**：CI 覆盖是否真正指向 engine_iter、依赖安装与步骤顺序是否成立，尚无远端证据；发布门禁的 CI 环节不可信。
- **状态**：**已关闭（C124 收口，2026-12-05 16:16，用户本人指令「DEF-006：关」）**
  - **关闭前状态原文（保留，不回改）**：待 push 实跑——本地 PY 解析与命令已验证，远端未验证，不得写成已关闭。
  - **关闭依据（真实 CI 事实，非推断）**：commit `5599610` / `318824b` 的 `qa #7` run `47497419394` 与 `qa #8` run `47497802752` 均 `success`，`CodeQL Advanced #6` run `47497419330` 与 `#7` run `47497802656` 均 `success`；三 job 全部 success：engine_iter `402 passed / 70 skipped`（`config_check` 与 `bandit` 首次真正执行并通过）、smoke `3 passed`、full `603 passed / 9 skipped / 10 deselected`。
  - **run_id 回填**：`变更登记表.md`（C124-ITER 行）、`output/gate_confirmation/c124_ci_portable_subset_state.json`（`ci_run` 字段）。
  - **边界（必须与「已关闭」同时呈现）**：CI 转绿只代表「可移植子集」通过——70 项本机绑定断言在 CI 显式跳过并逐条登记于 `c124_ci_portable_allowlist.json`，不代表引擎行为经 CI 验证；本机单用户 CLI 仍是唯一权威门禁口径。
  - **记录性质**：本条为状态更新与用户指令的客观转录，不代签；如需正式签字行，仍由作者本人填写签字与日期。

### DEF-007 · 约 140 个实验脚本未逐行审查

- **ID**：DEF-007（对应审查报告第九节边界声明、验收报告第五节第 7 条）
- **严重度**：中
- **复现**：全项目审查为抽样（逐行 10 文件 + grep 约 140 文件）；`c0*_*.py` 实验脚本未逐行审查，审查报告已声明不外推为全量审查。
- **影响**：实验脚本中的 fail-open、路径/编码问题可能漏检；代码审查维度只能记为有条件通过。
- **状态**：**已修复并复核通过（2026-12-05，C110）**——`CODE_REVIEW_LOG.md` 327 行，审查 128 个非 `qa_*` 顶层脚本，R-01～R-11 逐条文件:行号证据；blocker/critical/major 0。已于 2026-12-05 经吴猛本人签字关闭（C115）。

### DEF-008 · bandit MEDIUM：生产模块 `urlopen` 允许非常规 scheme（本轮新发现）

- **ID**：DEF-008（本轮 E5 本地实跑发现）
- **严重度**：中
- **复现**：在 repo root 执行 `python -m bandit -r engine_iter -x 'engine_iter/qa_*,engine_iter/c0*,engine_iter/_*,engine_iter/tests/*' -ll`，扫描 19068 行，报 1 项 `[B310:blacklist]`：`engine_iter/length_decoder_local_adapter.py:57` 的 `urllib.request.urlopen(req, timeout=timeout)`，`endpoint` 由 `call_ollama()` 调用方传入且未做 scheme 白名单，默认 `http://127.0.0.1:11434/api/generate` 可被替换为 `file://` 等。实测汇总 Low 14 / Medium 1 / High 0，退出码 1。
- **影响**：该模块为 P3 生产适配器（非实验脚本）；若调用方端点被外部输入污染，可读取本地文件内容并按 JSON 解析后返回。CI 新增 bandit step 不吞退出码、不排除该模块，因此该 step 当前会失败，阻断门禁安全条件（MEDIUM+ = 0）。  
  |  |  |  |  
  | --- | --- | --- |
- **状态**：**已修复，复核通过（2026-12-05）**——不为过 CI 排除生产模块、不加 `# nosec`、不加 `|| true`。修复：`length_decoder_local_adapter.py` 增加 `import safe_url`，第 58 行改为 `with safe_url.safe_urlopen(req, timeout=timeout) as r:`；第 60 行原有 `except Exception` 把 `UnsafeURLError` 转 `LengthControlError`，保持 fail-closed 未动。新增 `qa_local_adapter_url_guard.py` 5 条**无 mock** 回归（file:// / 自定义 scheme / 内嵌凭据被拒；不可达 http 走原 fail-closed；真实本地 HTTP 桩往返成功）。复核证据：bandit High 0 / **Medium 0** / Low 14、exit 0（扫描 19069 行）；全量 `python -m pytest qa_*.py -q` **325 passed**（320+5，stderr 0）；demo 基线 4/4、实跑 rc=2 / 9 发现 / 4 拦截；冻结基线 common 221 差异 0；config 160/160 死参 0；31 份判据 hash_match=31、mismatch=0。已于 2026-12-05 经吴猛本人签字关闭（C115）；工程侧未改签字原文。

### DEF-009 · 测试计划/评审记录/缺陷记录曾缺失（QA流程维度）

- **ID**：DEF-009（对应审查报告 G-4 / P2-3、findings_v5「QA流程」有条件通过理由）
- **严重度**：一般
- **复现**：findings_v5 将「QA流程」判为有条件通过，理由含测试计划、评审记录、缺陷记录未补；原仓库仅有 `uat/UAT_PLAN.md`、探索 charter/findings 与若干 audit_reports，无项目级测试计划/评审/缺陷台账。
- **影响**：QA 闭环证据链不完整，门禁无法从「有条件通过」升级为「通过」。
- **状态**：**已签字确认并关闭文档闭环（C115）**——`TEST_PLAN.md`、`REVIEW_LOG.md`、`DEFECT_LOG.md` 由执行体起草，吴猛本人已于 2026-12-05 填写关闭确认签字；项目所有人签字确认不等同于独立第三方评审。QA 流程维度仍受 DEF-006 的 CI push 外部实跑约束，未升级为完全通过。

---

## 状态汇总（截至 2026-12-05）

| 状态                       | ID                              |
| ------------------------ | ------------------------------- |
| 修复中/处理中，待复核              | 无                               |
| 已关闭（经吴猛本人签字确认）          | DEF-001、DEF-002、DEF-005、DEF-007、DEF-008、DEF-009 |
| 待 push 实跑（本人已签知悉，未关闭）     | DEF-006                         |
| 有意保留（本人已签知悉，未关闭）        | DEF-003、DEF-004                 |
| 已关闭                      | DEF-001、DEF-002、DEF-005、DEF-007、DEF-008、DEF-009 |

> 签字与日期由吴猛本人填写，工程侧仅更新状态汇总，不改签字原文。项目所有人签字确认不等同于独立第三方评审；DEF-006 无真实 CI run_id 前不得关闭。

## 缺陷关闭确认签字表（C114 准备，C115 已由吴猛本人填写）

| 缺陷                              | 当前状态                            | 关闭确认签字 | 日期        |
| ------------------------------- | ------------------------------- | ------ | --------- |
| DEF-001 · 3 处 `skipTest` 假绿     | 已修复并复核通过，skip=0                 | 吴猛     | 2026-12-5 |
| DEF-002 · 生产口径覆盖率偏低             | 已修复并复核通过，84%                    | 吴猛     | 2026-12-5 |
| DEF-005 · 无真实 UAT 签字            | 作者已签字，C113 证据一致性成立；UAT-5 为 A 路径 | 吴猛     | 2026-12-5 |
| DEF-007 · 约 140 脚本未逐行审查         | 已修复并复核通过，128 脚本逐行审查             | 吴猛     | 2026-12-5 |
| DEF-008 · bandit MEDIUM urlopen | 已修复并复核通过，High0/Medium0          | 吴猛     | 2026-12-5 |
| DEF-009 · QA 流程三件套              | 文档已补建并更正状态，待签字与 CI              | 吴猛     | 2026-12-5 |
| DEF-006 · CI job 待 push 实跑      | 保持待push实跑                       | 吴猛     | 2026-12-5 |
| DEF-003 / DEF-004 · 冻结链有意保留     | 知悉保留                            | 吴猛     | 2026-12-5 |

### C124 关闭登记（DEF-006，2026-12-05 16:16）

| 项 | 内容 |
|---|---|
| 决定 | 关闭 DEF-006（用户本人指令原文：「DEF-006：关」） |
| 决定时间 | 2026-12-05 16:16:54 +08:00 |
| 关闭前状态 | pending_external_ci（待 push 实跑，未关闭） |
| 真实 CI 事实 | commit `5599610` / `318824b` 的 `qa #7` run `47497419394` 与 `qa #8` run `47497802752` 均 `success`，`CodeQL Advanced #6` run `47497419330` 与 `#7` run `47497802656` 均 `success`；三 job 全部 success：engine_iter `402 passed / 70 skipped`（`config_check` 与 `bandit` 首次真正执行并通过）、smoke `3 passed`、full `603 passed / 9 skipped / 10 deselected`。 |
| 口径边界 | CI 转绿只代表「可移植子集」通过——70 项本机绑定断言在 CI 显式跳过并逐条登记于 `c124_ci_portable_allowlist.json`，不代表引擎行为经 CI 验证；本机单用户 CLI 仍是唯一权威门禁口径。 |
| 关闭登记提交复验 | commit `31ddb24` 的 `qa #9` run `47498714517` 与 `CodeQL #8` run `47498714510` 均为 `success` |
| 签字 | 未代签。本行为用户指令的客观转录；若需本人手填签字行，由作者本人补填 |

> 上表状态汇总与缺陷关闭确认签字表保留关闭前快照（2026-12-05 之前的登记），本登记为**追加**，不回改历史行。
