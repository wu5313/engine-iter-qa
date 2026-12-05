# engine_iter 项目长期约定

## 运行环境（用户给定，2026-12-04）

- 硬件：Intel i7-1165G7 + 16GB 内存 + Intel Iris Xe 集成显卡。
- 操作系统：Windows 11 家庭中文版 64 位。
- 该配置是本地模型可行性与参数调优的基准环境；任何"本机跑得动"的判断须在此环境实测，不得引用其他机器或旧副本数据。

## 项目设计、优化与迭代基本要求（用户明确指令，强制）

1. **运行模式**：WorkBuddy／豆包／千问等平台模型负责主生成；本地 3B／7B 模型仅协助处理简单任务。目的：提升效能、减少 token 消耗。
2. **启用前提**：本地模型只有在**边际能力实测达标且本机运行环境满足**时才可承担任务；不满足则保持平台主链，不得因"本地可用"就接入。
3. **训练边界**：不训练、不微调模型；只做提示、规则、流程、参数与工程层优化。
4. **优化目标**：在环境满足前提下，追求边际能力、流程合理、规则详细、参数调优。
5. **推导纪律**：所有方案须经第一性原理推导与对抗式审查；按合规性、逻辑性、适用性、广度、深度五维自检；不得臆造能力或数据。
6. **缺数据任务的初始化闭环**：凡须用户提供数据才能完成的任务，不得因缺数据而空转——必须先建**初始化数据**（结构骨架／空表／占位模板，显式标注为待导入，不得冒充真实事实），保持流程可执行；用户数据到位后按**运行前写死的规则**导入、校验并优化，不得事后改判据。初始化数据必须与真实规范数据隔离，**默认不参与任何全局或局部运行**（不进生成上下文、不写规范台账、不参与门禁判定、不计入账本），仅作待导入容器；启用或替换须显式动作并留痕。闭环判据：有初始化产物、有导入入口、有替换记录、有"未启用"显式提示。禁止用初始化数据伪造达标或账单。此条与"不臆造数据"不冲突：初始化数据只是占位结构，且被默认隔离。实现载体：`engine_iter/init_data.py`（bootstrap/status/import/isolation），骨架落 `<项目>/04_台账/_init/`，导入须显式 `--confirm` 并校验运行前锁定的 `rules_hash`。

## 当前能力边界（与上述要求并存，不可混淆）

- C062 终裁：本地语义回填备份通道 **FAIL 不接入**；WorkBuddy 仍为唯一语义通道，本地 7B 是工具模型而非生成专家。C031 核显 6/8=75% 不可复现，C061 CPU 与 C062 GPU100% 均 100% 弃答。
- 解封条件（C061/C062）：≥30 包同语料证据命中稳定 ≥80%、evidence_total>0、弃答率 ≤20%、不污染账单、engine 冻结口径零改动；须运行前锁定判据并做同变量 A/B。
- 参数实测：本地 7B `num_ctx=8192`、keep_alive 走 Ollama 默认（C036 回退降参，因命中率 4/4→2/3）；核显需 `OLLAMA_IGPU_ENABLE=1`。换更强模型未必改善（C027），档位不得迷信。
- 口径诚实：字符数≠token 数；代理账本标 `proxy`，API 无 usage 标 `usage_not_reported` 且金额 0，不伪造账单。

## UAT 与证据口径（C111—C113 后）

- UAT 是作者确认需求符合性的主体性事实：签字/日期必须由作者本人填写；AI 只能准备证据与客观转录 exit/报告结论，不得代签、不得预填姓名日期。
- 工程侧代勾形式标记（如用户反馈编辑器无法勾选）必须显式留痕，认领意思表示以本人签字为准；不得把代勾写成作者本人手填。
- UAT-5 当前为 A 路径：作者复核开发者模块级注入证据，不倒签为本人实跑 CLI 全链路。
- 冻结判据必须锁语义，不锁合法噪声：`uat_proxy_report.json` 的 `executed_at` 与 `stdout_excerpt` 幂等哈希每次 pytest 重写都会变化；C112 字节哈希判据失败后由 C113 显式 supersede，C112 历史判据/报告不回改（详见 `FROZEN.md` 第一百一十五节）。

## 门禁确认口径（C114 后）

- 性能按用户确认限定为「本机单用户 CLI 章节级流水线」通过，不外推高并发服务或跨机复现。
- 兼容性限定为 Windows 11 + Python 3.13.14；README 不得再宣称 Python 3.8+/POSIX 已验证。
- 可靠性以真实 `run_pipeline.py` 子进程中途 kill 演练为准：临时目录、无半截报告、台账不变、无锁残留、可重跑恢复。
- CI push 实跑必须有真实 Git remote 与 run_id；`D:/MoE-AI` 非 Git 仓库时只能标 `pending_external_ci`，不得伪造。
- QA 流程在真实评审签字与 CI run_id 回填前只能「有条件通过」，整体门禁不得升级为完全通过。
- 项目所有人（作者）签字确认评审记录不等同于独立第三方评审；若要独立评审结论须另由独立人签字。C115 只更新签字后的状态标记，不改历史结论或用户签字原文。
- 历史评审结论（如 R-001「不通过」）不得因后续修复而回改；正确做法是保留原文并新增当前状态复评条目（R-012），由机器可读索引逐项记录 B-1/B-2/S-1—S-8 的当前处置与残余边界。
- 当前状态复评条目由本人签字后，只更新「待本人填写」之类的状态标记（C117），不改姓名/日期原文、不改历史结论、不把项目所有人签字写成独立第三方评审；签字前快照（C116 判据/索引）保留，整体门禁仍受 CI run_id 约束。
- 历史验收报告中的遗留风险清单是时点快照（如 C101—C103 第五节）；后续复核只能追加章节（C118），不回改原文。闭环判定按当前可复算证据分 CLOSED/PARTIAL/OPEN，用户决策项与外部事实（真实端点、冻结链重冻、独立评审、CI run_id）不得代判或伪造。

## Git/CI 外部事实与 UAT 主体性（C119 归档 / C120 后）

- CI run_id 只认真实 API 结果：仓库根 `D:/MoE-AI`，remote `https://github.com/wu5313/engine-iter-qa.git`，commit `916e983` push 成功；真实 run `47481267774`（#1，push）结论 `failure`（非通过）。push 的是 C119 阻断态 HEAD，故 DEF-006 维持 `pending_external_ci` 不得关闭；不得以「已有 run_id」为由宣称 CI 通过。
- C119 原地全量重冻 verdict `INPLACE_REFREEZE_CHAIN_BLOCKED` 保留不回改；确定性逆变换非字节级，且全盘无 C119 前 engine_iter 备份，不得声称已恢复到 421 passed。要求「用备份逐文件覆盖恢复」时须先确认备份真实存在，缺备份如实告知、不臆造。
- UAT-5 补做本人实跑 CLI 全链路（C120）用默认关闭的 opt-in 开关 `--uat5-fault-expert CODE`，只在真实 CLI 进程注入单专家异常验证 `exit=2/检测不完整`；不改 UAT_PLAN 既有 A 路径签字原文、不倒签。新签字表 `uat/UAT_CLI_RUNBOOK.md` 第 4 节必须由作者本人填写姓名/日期/打勾/结论，AI 不代跑、不代填。
- 新增 opt-in 诊断开关的纪律：默认关闭须做到零行为变化（同一对象/原 findings/退出码/报告/台账/门禁/账单不变）；显式启用须 fail-closed（目标不在激活集即 exit=1，不静默跳过）；审计工件标注 `note_not_signature`，与 UAT 签字分离。

## C077 门禁测量缺陷纠正与参数对比实验纪律（C122 后，强制）

- **不得把「某判据不可满足」的结论建立在错误执行的产物上。** 下结论前必须先验证测量方法是否真的施加了被比较的自变量。C077 的 `identical_rate_delta_min = 0.1` **不是死判据**：真因是 `c077_determinism_gate.py` 不管理 server 生命周期，`runtime_configs.old/new` 的 `server_args_locked` 只写入记录字段 `server_args_sha256`，实际请求全打同一个 8080 进程，故 old/new 必然同文本、delta 恒 0.0。这是测量无效，不是参数无效。（工程侧曾误判为死判据，已在 C122 中自我更正并留痕。）
- **C122 实测**：真实启停两组 server（old PID 1956 `--jinja`；new PID 15476 `--jinja --no-cache-prompt --parallel 1 --seed 5000`），64 对：old `identical_rate=0.875`、new `1.0`、`delta=0.125 ≥ 0.1`，`api_error_rate=0`、`new_critical=0`，裁决 `PASS_CANDIDATE`。不一致 4/32 全落在 `lt_p25`（`target_chars=11`、`max_tokens=32`）桶。
- **参数对比实验纪律**：凡"参数 A vs B"实验，必须真实切换被比较的参数并留证（启动命令、PID、就绪探测、终止方式、切换顺序，落 switch log）；只改记录字段不改实参的对比一律视为测量无效，其结论不得作为裁决依据。
- **C122 不替代 C077 解锁下游**：C122 为独立变更号（`66a126b3…`），下游 12 判据硬编码 C077 的 `criteria_hash=0bec0a20…` 与 `report_sha256=facf2d35…`，故 25 failed 不自动转绿。解锁须新开变更号修复 C077 执行器重跑或同次冻结更新下游 prerequisite，且不得为做绿而改。
- **判据冻结口径**：新变更号重设门槛时，若实测值满足旧门槛，必须在 QA 中用旧门槛逐项复算（`qa_c122.py` 第 6 测），以证明结论非放宽门槛所得；放宽项若在结果层面未被使用，须显式说明。

## 报告同名覆盖与 prerequisite 校验对象（C123 后，强制）

- **C119 犯过两个错，第二个更致命**：①原地重冻 36 判据不同步下游；②**复用同名 batch_id 重跑 C077，覆盖了原始报告** `ef373aa3…`（不可恢复）。全链仅此一处覆盖，C078—C094 产物完好。任何重跑**严禁复用历史 batch 名**，`--batch` 必须给新值。
- **下游 `verify_prerequisite` 校验的是「上游报告内记录的 `criteria_hash`」，不是上游判据文件的 hash。** 因此 C119 把 `required_criteria_hash` 改成「新判据 hash」导致 12 项全部错配；反过来，**修正指针即可恢复自洽，无需重跑实验**。判断"要不要重跑"前先确认校验对象。
- **时间台账可在 `D:/test` 找到**：方案报告 43 个版本快照（v3 12-04 09:17 → v123 12-05 14:15）按时间记录了各变更号当时的 `criteria_hash` 与文件字节 SHA256，可作为"原始状态"的校验基准；用字节 SHA256 在 `file-history` 精确匹配可判定哪些判据原件仍可恢复。
- **C123 结果**：C077 真实切换重跑得 `PASS_CANDIDATE`（delta 0.125 ≥ 0.1，历史报告保留）；修正 11 份下游指针（`pass_conditions` 零改动）+ qa_c087 路径后缀匹配 → **25 failed/399 passed 变为 0 failed/454 passed**，skip 0，config 160 键零死参。
- **报告 decision 是过去判据内容的密码学指纹**：任何判据内容变更都使报告与判据脱钩；只有「还原判据」或「重新生成报告」两条路，没有第三条。恢复判据原件只能解决判据侧，不能解决报告侧。

## CI 门禁与环境可移植性（C124 后，强制）

- **CI 三个 job 的失败从未由引擎行为导致**：①`qa_*.py` 在 Windows runner 默认 shell 下不展开通配符，pytest 收到字面量 → `file or directory not found`，**0 个测试被执行**（改 `shell: bash` 即可）；②`.workbuddy/qa/_common.py` 的 `ENGINE` 缺省值为 `r"D:\MoE-AI\engine"`，异地机器收集期 `ModuleNotFoundError: ledger/gate/llm/report`，该值**本就支持 `QA_ENGINE` 覆盖**，workflow 注入即可、测试文件零改动。
- **job 日志 401/403 不等于权限不足**：`actions/jobs/<id>/logs` 302 到 Azure Blob 的 SAS URL，urllib 跟随重定向时仍带 `Authorization` 头，签名 URL 带鉴权头即 **401**（匿名才 403）。改为**两段请求**（先取 `Location`、再不带任何头下载）即可取得。此前把 401/403 当权限问题并放弃取日志是误判。
- **冻结哈希建在「工作区字节」上是判据设计缺陷**：仓库 blob 一律 LF，但作者工作区是 **CRLF/LF 混合态**（`reliability_kill_drill.py` CRLF=208 而 `prepare_uat.py` CRLF=0），git 只有单一 eol 策略，**无法同时匹配全部冻结哈希**。实证：C077 历史报告 blob 为 LF/1364 字节/`7ac36a22…`，工作区为 CRLF/1403 字节/`facf2d35…`，冻结常数是后者 → **本机重新克隆也永远不成立**。故：**权威工作区不得随意重新克隆**；结构性整改（哈希归一化 + 全链重冻）须另起变更号，零冻结常数改动。
- **C124 的处置与结果**：新增 `engine_iter/conftest.py`（仅 `CI_PORTABLE_SUBSET=1` 生效，不设变量时零行为变化）+ `c124_ci_portable_allowlist.json`（70 条逐条登记类别与理由，**哈希冻结进判据**防扩充换绿灯）+ `.gitattributes`（`* text=auto eol=lf` 固定检出）；`.workbuddy/qa` 一字节未改，其 10 项用**短 nodeid** `--deselect`。本机权威 **472 passed / 0 skipped**；CI 等价态 **402 passed / 70 skipped / 0 failed**；基线 smoke 3 passed、full 603 passed / 10 deselected。
- **`--deselect` 的 nodeid 以 rootdir 为基准**：`.workbuddy/qa` 自带 `pytest.ini` → rootdir 即该目录，必须写 `test_xxx.py::Class::test`；带 `.workbuddy/qa/` 前缀会**静默不生效**（已实测踩到）。
- **真实 CI 结果（C124 收口）**：commit `b761b84` 的 `qa #7` run `47497419394` 与 `CodeQL #6` run `47497419330` 均 **success**；engine_iter `402 passed / 70 skipped`、smoke `3 passed`、full `603 passed / 10 deselected`；`config_check` 与 `bandit` 首次真正执行并通过。迭代过程：qa #4 YAML 未解析(0 job) → #5 cp1252 打印中文 INTERNALERROR → #6 两项本机路径未登记 → #7 绿。DEF-006 事实条件满足，但关闭判定权归用户（CI 绿 ≠ 引擎经 CI 验证）。
- **口径诚实**：CI 转绿只代表「可移植子集通过」，**不等于引擎行为经 CI 验证**；本机单用户 CLI 仍是唯一权威门禁；DEF-006 维持 `pending_external_ci`，不因 CI 转绿关闭；CodeQL 两个 Analyze job 失败独立于 QA，未处置。

**DEF-006 已关闭（2026-12-05 16:16，用户本人指令「DEF-006：关」）**：关闭依据为 commit `5599610` / `318824b` 的 `qa #7` run `47497419394` 与 `qa #8` run `47497802752` 均 `success`，`CodeQL Advanced #6` run `47497419330` 与 `#7` run `47497802656` 均 `success`；三 job 全部 success：engine_iter `402 passed / 70 skipped`（`config_check` 与 `bandit` 首次真正执行并通过）、smoke `3 passed`、full `603 passed / 9 skipped / 10 deselected`。 边界不变——CI 转绿只代表「可移植子集」通过——70 项本机绑定断言在 CI 显式跳过并逐条登记于 `c124_ci_portable_allowlist.json`，不代表引擎行为经 CI 验证；本机单用户 CLI 仍是唯一权威门禁口径。 关闭登记追加于 `DEFECT_LOG.md` 文末，状态汇总表与 8 条签字行保留关闭前快照，不回改。

## 工程纪律（保持不变）

- 零第三方依赖、Python 标准库可跑；`engine/` 与 `engine_PROD1_备份/` 为 PROD-1 冻结基线，所有迭代只在 `D:/MoE-AI/engine_iter`。
- 任何引擎行为、配置、阈值、路由或门禁判据改动须另起 `-ITER` 变更号，全量回归后同步 `FROZEN.md`、`README.md`、`变更登记表.md`；config 必须 0 死参。
- 正文定稿前不跑 `run_pipeline.py`，避免重复计费；源文件保留可编辑文本，DOCX 由用户手动转换；破坏性操作由用户执行，AI 仅记录。

## MoE 路由与诊断接线的真实边界（C122—C128 后，强制）

- **MoE 路由的边际能力从未做过 ON/OFF 对照**：`ab_log.csv` 24 条记录无一条是「路由开 vs 关」；按 `AB_口径边界.md` 规则 3，日常运行记录不得当作「某优化有效」的证据。现有证据只有三类：覆盖率/激活审计（C098，`output/c098_expert_audit/`）、逐章 finding 贡献度分布（C099/C100，`output/c100_expert_contribution/expert_contribution_30ch.json`，30 章：E11=0/30、E2=2/30、E5=4/30、E1=10/30、E4=30/30 且 E4 系台账噪音）、以及「计划激活 vs 实际执行」差集闭环（`route_exec_closure.compare`，差集非空即 critical）。
- **模型层 MoE 是空配置**：`model_tiers` 的 base_url/api_key/model 全为空、`model_router.py` 未接主链；workbuddy 模式下「MoE」选的是**专家任务包**不是模型，`dashboard.py` 第八节已显式标注该热备为死配置。任何「多模型热备已生效」的说法都不成立。
- **路由规则结构闭合**：17 组规则，E1—E11 + G1—G4 全覆盖，无死专家、无悬空引用；E1 是唯一无路由增益的基线专家（C098 标记），但 C100 实测其 10/30 章有 finding，故保留。规则是**字面关键词匹配**，存在已实证的「词表过宽致规则空转」失效模式（C053/C054）。
- **基线实况唯一以 config 为准**：`baseline_experts=[E1,E2,E4,E5]`（C100 依 30 章实测把 E11 降为按需路由，保留第 17 组场景规则、非删除）。README 架构图/专家表/FROZEN 第 59 行曾长期写 5 个含 E11，已于 C125 轮次修正，FROZEN 追加 C100 后续注而不回改原文。
- **「已实现」≠「已接入」的口径**：`wired_to_main_chain` 只在存在主链内**实际调用**时为真；仅 import 而从未以别名做属性调用属**死导入**，不得读作已接入。`qa_c125.py` 把「注册表 == 代码实际调用状态」做成了不变量，`qa_c126.py` 守护死导入归零。
- **不为无数据的诊断做接线**：`arc_profile`/`economic_feedback` 正式文件全项目 absent，接线只会永久 `not_available`；`sentence_rhythm_profile` 的「只诊断不自动启用」是 C086 冻结裁决；`path_resolver` 切换会破坏 `criteria_hash` 链。接入须新变更号 + 用户显式授权 + 同步注册表与文档。
- **M14 五关口已契约化**（C127，`c127_five_gate_contract.json` + `qa_c127.py`）：G1 governance 授权对齐 / G2 brief_freeze 章卡冻结 / G3 run_preflight 生成前 / G4 gate+release_gate+report 生成后 / G5 route_exec_closure+draft_state+review_queue。**角色权限 RBAC 明确不实现**（本机单用户 CLI，无第二操作者与越权事故），不得宣称 M14 全部达成。
- **哈希归一化与全链重冻已被否决（C128）**：63 项 CI 换行绑定断言中 49 项属 C070—C097 已终止链；重冻 20 份含字节哈希常量的历史判据会使 30—40 份报告脱钩且无法重生（报告只能重跑实验再生）。「改常数」与「历史报告不回改」互斥，故**逻辑不可执行，不是工作量问题**。替代：`eol_hash.py`（`sha256_raw` 历史口径 / `sha256_lf` 换行无关口径 / `frozen_match` 双口径比对并显式报命中口径，绝不静默通过）；前瞻规则「自 C128 起新判据冻结文本内容哈希须用 `sha256_lf` 并声明 `eol_policy=lf_normalized`」，历史资产不回改。
- **禁止把本机实测的数量写成跨环境断言**：C128 首轮 CI 即因把「本机 34 份报告」写成断言而失败（克隆为 33）。数量型断言只能取区间，或取仓库内可复算量。
