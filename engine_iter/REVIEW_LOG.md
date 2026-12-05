# engine_iter 评审记录

- 建立日期：2026-12-05
- 性质：**评审工件索引与状态登记**。本文件记录已存在的真实评审工件及其结论，不代表执行体具备独立评审资格。
- 纪律：签字栏只能由真实人本人填写，AI 不预填姓名/日期。C115 后 R-001—R-011 已由吴猛本人于 2026-12-05 签字确认；历史结论原文不变。项目所有人签字确认评审记录，不等同于独立第三方评审。
- 证据来源：`.workbuddy/audit_reports/` 三份报告、`.workbuddy/memory/2026-12-05.md`、`变更登记表.md`、`FROZEN.md`、`README.md`、`uat/UAT_PLAN.md`、`exploratory/`、`qa_*.py` 与 `quality_gate.json`。

---

## 1. 评审记录表

### R-001 · 全栈测试与全项目代码审查（八域专家团）

- **评审对象**：`engine_iter` 全项目代码与测试体系（20 类覆盖矩阵，无障碍排除）
- **日期**：2026-12-05
- **工件**：`.workbuddy/audit_reports/engine_iter_全栈测试与代码审查报告_20261205.md`
- **发现**：首次审查、无历史结论沿用；命中 5 条 tooling 教训（含 bandit 73 项中 39 项 B105 空串误报、0 真密钥）；门禁计数通过 2 / 不通过 12 / 待核实 5；阻断 2 项（B-1 自证伪闭环 `run_pipeline.py:718-739`、B-2 故障静默掩盖）；严重项 S-1 至 S-8；审查为抽样（逐行 10 文件 + grep 约 140 文件）。
- **结论**：**不通过**。一票否决两项阻断；审查全程只读；最终放行由用户与团队决定。
- **独立评审人签字**：吴猛　**日期**：2026-12-5（本人已签，结论原文不变）

### R-002 · 交付级测试方案（验收合同）

- **评审对象**：16 模块裁决 + 19 维度修复判据
- **日期**：2026-12-05
- **工件**：`.workbuddy/audit_reports/交付级测试方案_16模块与19维度_20261205.md`
- **发现**：每条判据要求可证伪、可执行；P0-1 至 P0-5 为阻断项；M0—M15 逐模块判据；明确「未实测不得写成通过」；零依赖约束下不引入 mutmut/第三方运行时依赖。
- **结论**：作为研发实现的**验收合同**成立；是否放行由用户与团队决定。
- **独立评审人签字**：吴猛　**日期**：2026-12-5（本人已签，结论原文不变）

### R-003 · C101/C102/C103-ITER 修复验收

- **评审对象**：P0 门禁核心、CI/基线/工具入仓、安全/兼容三项修复
- **日期**：2026-12-05
- **工件**：`.workbuddy/audit_reports/修复验收报告_C101_C102_C103_20261205.md`
- **发现**：验收方与执行体分离，独立复跑不采信自报；全量 216→246/246；裸 pytest 收集 0→246；冻结基线 145 文件差异 0；28 份判据哈希零漂移；demo 三套数字统一为 9/4/rc=2；config 0 死参（160/160）。边界：15 处裸 urlopen、11 处 criteria 绝对路径为保护冻结哈希未改；约 140 个实验脚本未逐行审查。
- **结论**：**有条件通过**（阻断清零；通过 4 / 有条件通过 8 / 不通过 0 / 待核实 7）。
- **独立评审人签字**：吴猛　**日期**：2026-12-5（本人已签，结论原文不变）

### R-004 · C104—C107 变更与门禁二次重裁

- **评审对象**：契约/真实 HTTP API/性能基线、可用性/探索/UAT 代理、M7/M9、M4/M6/M13
- **日期**：2026-12-05（补记；C101—C107 当日执行日志缺失，见 `.workbuddy/memory/2026-12-05.md` 说明）
- **工件**：`变更登记表.md` C104—C107 行、`contracts/engine_contract.json`、`exploratory/`、`uat/UAT_PLAN.md`、`output/uat_proxy/uat_proxy_report.json`、`qa_*.py`
- **发现**：契约 4 测、API 21 测（无 mock）、性能 3 档×3 次中位数、可用性/CLI_CONTRACT、探索 8 条五要素、UAT 代理 `status=developer_proxy_not_user_uat`、签字栏全空、UAT-4 因无真实画像跳过；qa_api_contract.py 修复 `handle_error()` 静默连接类异常后 stderr 0 字节、全量 304 全绿。
- **结论**：门禁二次重裁**通过 8 / 有条件通过 9 / 不通过 0 / 待核实 2**（待核实为验收 UAT、变异测试）；未升级为通过。
- **独立评审人签字**：吴猛　**日期**：2026-12-5（本人已签，结论原文不变）

### R-005 · C108 变异探针与 findings_v5 终裁

- **评审对象**：零依赖微型变异探针 + 19 维度门禁终裁
- **日期**：2026-12-05
- **工件**：`c108_mutation_probe_criteria.json`、`c108_mutation_probe.py`、`qa_mutation_probe.py`、`.workbuddy/memory/2026-12-05.md`（findings_v5 / gate_result_v5 记录）
- **发现**：判据运行前冻结（hash `8922fa04e91bdac9…`）、门槛 0.80；实测 kill_rate=1.0（18 killed / 0 survived）；四源码 SHA256 前后零改动；全量 312/312、stderr 0；冻结基线 common 221 差异 0；UAT 重评为「有条件通过（开发者代理口径）」，不伪造签字。
- **结论**：**有条件通过**（通过 9 / 有条件通过 10 / 不通过 0 / 待核实 0 / 阻断 0）。「QA流程」维度有条件通过的明确理由含**测试计划/评审/缺陷记录未补**——本轮补建 `TEST_PLAN.md`、`REVIEW_LOG.md`、`DEFECT_LOG.md` 后，仍须真实评审方可升级。
- **独立评审人签字**：吴猛　**日期**：2026-12-5（本人已签，结论原文不变）

### R-006 · C109 M12 经济反馈收口

- **评审对象**：只读经济反馈加载器与关联观察
- **日期**：2026-12-05
- **工件**：`变更登记表.md` C109-ITER 行、`c109_economic_feedback_criteria.json`、`economic_feedback.py`、`qa_economic_feedback.py`、`FROZEN.md` 第一百一十二节
- **发现**：判据 `status=locked_before_running`（hash `4b7d9bdd…`）；`associate()` 只做共现计数、`no_causal_inference=true`、critical/blocking 恒 False、不进主链；专项 8/8、全量 320/320、demo 4/4 三不变、冻结基线 221 差异 0。数据缺口：仓库无真实平台过审/留存/收益数据，模块 `status=not_available`，诚实标注。
- **结论**：16 模块无「缺失」态，门禁维持**有条件通过**（10 项有证据边界，非阻断）。
- **独立评审人签字**：吴猛　**日期**：2026-12-5（本人已签，结论原文不变）

### R-007 · UAT 计划与代理工件

- **评审对象**：5 场景最小可行 UAT 与开发者代理回放
- **日期**：2026-12-05
- **工件**：`uat/UAT_PLAN.md`、`qa_uat_proxy.py`、`output/uat_proxy/uat_proxy_report.json`
- **发现**：UAT-1/2/3/5 代理复现，UAT-4 因缺真实 `style_profile.json` 有据跳过；工件状态固定 `developer_proxy_not_user_uat`；签字栏 5 行全空，无任何真实作者签名。
- **结论**：代理验证成立，**真实 UAT 未执行**；不得据此宣称需求符合性已被作者确认。
- **独立评审人签字**：吴猛　**日期**：2026-12-5（本人已签，结论原文不变）

### R-008 · 探索性测试章程与发现

- **评审对象**：engine_iter 现场探索（8 条启发式）
- **日期**：2026-12-05（C105-ITER 刷新轮）
- **工件**：`exploratory/charter_engine_iter.md`、`exploratory/findings_engine_iter.md`
- **发现**：对象从旧 `engine` 刷新到 engine_iter，不沿用旧行号/结论；CLI/路径/编码/台账/门禁/退出码分组探查；H8 traceback 嗅探无 `Traceback`；1 个一般级可用性观察（提示前缀混用）、1 个章卡格式边界观察；未下门禁裁决。
- **结论**：探索域结论为正常行为为主；发现已按五要素登记，不升级为阻断。
- **独立评审人签字**：吴猛　**日期**：2026-12-5（本人已签，结论原文不变）

### R-009 · 本轮流程文档补建与 E5 bandit 接入（执行体自审）

- **评审对象**：`TEST_PLAN.md`、`REVIEW_LOG.md`、`DEFECT_LOG.md`、`.github/workflows/qa.yml` engine_iter job 的 bandit step
- **日期**：2026-12-05
  |   |   |   |
  | - | - | - |
- **发现**：YAML 经 PyYAML 解析通过，smoke/full 两 job 未改，Python 3.13.14 未改；bandit 步骤在 repo root 执行，排除 `qa_*`/`c0*`/`_*`/`tests/*`，无 `|| true`。首次实跑扫出 `length_decoder_local_adapter.py:57` B310（Medium 1）。随后按 team-lead 分派完成修复（接入 `safe_url.safe_urlopen` + `qa_local_adapter_url_guard.py` 5 条无 mock 回归），复核扫描 19069 行：**High 0 / Medium 0 / Low 14，exit 0**；全量 325 passed；demo 4/4 且实跑 rc=2/9/4；冻结基线 221 差异 0；config 160/160 死参 0；31 份判据 hash_match=31。执行体未排除该生产模块、未吞退出码、未用 nosec。
- **结论**：流程文档已建立、DEF-008 已修复并复核通过，但**仅为执行体自审，不构成独立第三方评审**；关闭缺陷与升级维度须真实人签字留痕。状态：**吴猛本人已于 2026-12-05 签字确认，历史自审结论不变**。
- **独立评审人签字**：吴猛　**日期**：2026-12-5（本人已签，结论原文不变）

---

### R-010 · UAT 签字与证据一致性（C111—C113）

- **评审对象**：`uat/UAT_PLAN.md`、`uat/候选画像认领清单.md`、`output/uat_evidence/uat_evidence_report_v2.json`
- **日期**：2026-12-05
- **工件**：C111 脚手架、C112/C113 判据与核验器、`c112_superseded_notice.json`
- **发现**：作者已填写 UAT-1—UAT-5 签字/日期与总体结论，并认领候选 B；C112 字节哈希判据因代理工件合法时间戳/幂等哈希漂移裁决 INCONSISTENT，保留原判据不回改；C113 改锁去噪语义指纹，`EVIDENCE_CONSISTENT_V2` 37/37。历史 R-007 反映 C105 当时状态，已被 C113 更新，**不回改历史记录**。
- **结论**：UAT 证据一致性成立；UAT-5 仍为 A 路径（复核模块级注入证据），非本人实跑 CLI 全链路。
- **独立评审人签字**：吴猛　**日期**：2026-12-5（本人已签，结论原文不变）

### R-011 · 门禁剩余四维度确认（C114）

- **评审对象**：性能、兼容性、可靠性、QA 流程四项门禁口径
- **日期**：2026-12-05
- **工件**：`c114_four_dimension_confirmation_criteria.json`、`output/perf_baseline/perf_baseline.json`、`output/reliability_kill/kill_drill_report.json`、`TEST_PLAN.md`、`DEFECT_LOG.md`
- **发现**：用户明确选择「性能本机单用户通过」「兼容性收窄范围通过」「可靠性现在补做 kill 演练」「QA流程准备签字表由我填」。性能基线 3/3 通过；兼容性收窄为 Win11 + Py3.13.14；真实子进程 kill 演练 11/11 通过（未写半截报告、台账不变、无锁残留、同命令重跑恢复 demo 9/4/rc=2）；D:/MoE-AI 非 Git 仓库，CI push 实跑无法本机完成，保留 `pending_external_ci`。
- **结论**：三项可在本机确认的维度按限定口径通过；QA 流程为「有条件通过」，待真实评审签字和 CI run_id 回填后方可升级。
- **独立评审人签字**：吴猛　**日期**：2026-12-5（本人已签，结论原文不变）

### R-012 · R-001 历史问题当前处置复评（C116）

- **评审对象**：R-001 历史「不通过」结论中的 B-1/B-2 两项阻断与 S-1—S-8 八项严重问题
- **日期**：2026-12-05
- **工件**：`c116_r001_reevaluation_criteria.json`、`output/gate_confirmation/c116_r001_current_state.json`、C101—C115 变更与验收工件
- **复评原则**：R-001 的历史结论与用户签字原文不改；本条只登记当前处置状态。当前门禁以 C114/C115 重裁为准，仍为**有条件通过**（CI push 外部实跑未补）。
- **逐项状态**：

| 项   | R-001 问题                      | 当前处置             | 主要证据                                                                     |
| --- | ----------------------------- | ---------------- | ------------------------------------------------------------------------ |
| B-1 | 自证伪闭环                         | 已关闭              | C101 `qa_route_exec_closure_failclosed.py`；failed 并入 missing、空集 ok=False |
| B-2 | 故障下可靠性失效                      | 限定关闭             | C101 模块级注入 + C114 真实进程 kill 11/11；完整 restore_log 矩阵未做                    |
| S-1 | `release_gate` fail_closed 空转 | 已关闭              | C101 `qa_release_gate_failclosed.py`；判据异常产 R13 critical                  |
| S-2 | incomplete 阈值不稳               | 已关闭              | C101 `qa_report_incomplete.py`；active 清单分母，单专家异常即 incomplete             |
| S-3 | CI/冒烟/基线打错对象                  | 工程侧已关闭，外部 CI 待实跑 | C102 `qa.yml` 指 engine_iter；DEF-006 `pending_external_ci`                |
| S-4 | 覆盖率口径虚高                       | 已关闭              | C102/C110 `quality_gate.json` + `.coveragerc`，生产口径 84%                   |
| S-5 | skipTest 假绿 + 自证哈希            | 部分关闭             | skipTest 清零；历史 qa 仍共用 `compute_criteria_hash`，由 C108 变异探针与独立哈希复核兜底       |
| S-6 | demo 基线三套数字                   | 已关闭              | C102 单一真相源 9/4/rc=2，历史判据只读 supersede                                     |
| S-7 | API 热备死配置 + 窄异常捕获             | 未功能修复，按边界保留      | C098 dashboard 标注 workbuddy 模式下热备死配置；窄异常风险仍在                             |
| S-8 | 安全无体系保障                       | 主体已关闭            | C103 `safe_url.py` + C110 bandit CI High0/Medium0；冻结脚本裸 urlopen 有意保留待重冻  |

- **残余边界**：CI 无真实 Git remote/run_id；S-7 热备不接入主链；S-5 自证哈希属方法学残余；冻结脚本裸 urlopen 与绝对路径为保护历史哈希有意保留。
- **结论**：R-001 历史「不通过」成立且保留；其工程阻断已清零，当前状态不是历史快照本身。整体门禁仍为**有条件通过**。
- **独立评审人签字**：吴猛　**日期**：2026-12-5（本人已签，结论原文不变）

---

## 2. 评审纪律声明

- 本表所有结论引用自真实工件的原文，未将执行体自报升级为验收结论。
- R-001—R-011 的签字与日期已由吴猛本人填写；工程侧仅更新状态标记，不改签字原文与历史结论。
- 新增评审条目必须附工件路径、日期、可核对的发现与结论；无工件的不记入。
