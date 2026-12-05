# engine_iter 项目级测试计划

- 编制日期：2026-12-05
- 被测对象：`D:\MoE-AI\engine_iter`（中文超长篇小说流程化生产引擎，长河 v4.0 落地底座）
- 计划性质：项目级测试计划。本文件是测试执行与门禁判据的登记，**不是放行审批**；审批签字栏由本人填写，AI 不预填。
- 依据工件：`.workbuddy/audit_reports/engine_iter_全栈测试与代码审查报告_20261205.md`、`.workbuddy/audit_reports/交付级测试方案_16模块与19维度_20261205.md`、`.workbuddy/audit_reports/修复验收报告_C101_C102_C103_20261205.md`、`uat/UAT_PLAN.md`、`exploratory/charter_engine_iter.md`、`exploratory/findings_engine_iter.md`、`FROZEN.md`、`变更登记表.md`、`findings_v5/gate_result_v5`（见 `.workbuddy/memory/2026-12-05.md` 记录）。
- 当前门禁状态：`有条件通过`（findings_v6：通过 14 / 有条件通过 5 / 不通过 0 / 待核实 0 / 阻断 0）。C111—C113 完成 UAT 签字与证据一致性；C114 按用户确认收窄性能/兼容性口径、补做真实进程 kill 演练，并准备 QA 流程真实签字表。评审签字与 CI push 外部实跑尚未完成，故整体仍为有条件通过。

---

## 1. 范围

### 1.1 19 个测试维度（方案内，全部纳入裁决）

| #  | 维度        | 当前证据/状态（以 v5 门禁为准）                                                                                |
| -- | --------- | ------------------------------------------------------------------------------------------------- |
| 1  | 单元测试      | 通过；`qa_*.py` 全量回归，C110 后 skipTest 清零、skip=0                                                       |
| 2  | 集成测试      | 有条件通过；P0 伪闭环已修，真实 HTTP 集成打假 server                                                                |
| 3  | 契约测试      | 有条件通过；`contracts/engine_contract.json` + sidecar + `qa_contract.py`                               |
| 4  | 系统/端到端    | 通过；516 章回放、demo 实跑                                                                                |
| 5  | 验收 UAT    | 通过（限定口径）；作者已签字，C113 证据一致性成立；UAT-5 为作者复核模块级注入的 A 路径，非本人实跑 CLI 全链路                                  |
| 6  | 冒烟测试      | 通过；`qa_smoke.py`，`pytest.ini` 修复裸命令收集                                                             |
| 7  | 回归测试      | 通过；全量 376+，skip=0、stderr 0                                                                        |
| 8  | 接口 API 测试 | 有条件通过；`qa_api_contract.py` 用 `ThreadingHTTPServer` 真实 HTTP                                        |
| 9  | 探索性测试     | 有条件通过；`exploratory/charter_engine_iter.md` + `findings_engine_iter.md`                            |
| 10 | 性能测试      | 通过（限定本机单用户 CLI 章节级流水线）；`qa_perf_baseline.py` + `output/perf_baseline/perf_baseline.json`，不外推高并发服务 |
| 11 | 安全测试      | 有条件通过；`qa_security.py`、`safe_url.py`、本轮 bandit 接 CI 且 MEDIUM+ 清零（见 §6）                            |
| 12 | 兼容性测试     | 通过（限定 Windows 11 + Python 3.13.14）；`path_resolver.py`、`qa_naming_compat.py`，3.8+/POSIX 未验证        |
| 13 | 可用性测试     | 有条件通过；`qa_usability.py`、`CLI_CONTRACT.md`                                                         |
| 14 | 可靠性测试     | 通过（已验证真实进程中断恢复）；P0 故障静默掩盖已修，C114 真实 kill 演练无半截报告、台账不变、可重跑                                         |
| 15 | 测试覆盖率     | 通过；C110 生产口径 14%→84%，7 个核心模块均 ≥72%                                                                |
| 16 | 变异测试      | 有条件通过（开发者代理口径）；`c108_mutation_probe.py`，kill_rate=1.0（18/0）                                       |
| 17 | QA 流程     | 有条件通过；三份流程文档已补，C114 准备真实签字表；待评审签字与 CI push 外部实跑                                                   |
| 18 | 质量指标      | 通过；`quality_gate.json` 单一真相源                                                                      |
| 19 | 代码审查与整洁度  | 通过；C110 完成 128 脚本逐行审查，blocker/critical/major 0                                                    |

### 1.2 明确排除

- **无障碍测试**：不适用，方案排除。被测为纯 CLI + Markdown/JSON 工件，无 GUI/DOM；经审查团判定 `excluded_dimensions`，不参与裁决、不计缺失。
- **冻结基线**：`engine/` 与 `engine_PROD1_备份/` 为 PROD-1 回归基线，只读对照，不在本计划改动范围内；`qa.yml` 的 `smoke`/`full` 两个 job 保持冻结不动。
- **模型语义质量**：不训练、不微调、不调用外部模型 API；真实 LLM 语义回填不在可测范围内。

---

## 2. 测试策略

1. **零依赖运行时**：生产代码只用 Python 标准库；`pytest==9.2.0`、`coverage==7.18.0`、`bandit==1.9.4` 仅列于 `requirements-dev.txt`，仅 CI/本地验证安装，生产部署不安装。
2. **规格—验证—实现分离，独立 oracle**：断言来自运行前冻结的判据 JSON 与独立实现，不复用被测函数（如哈希校验不得与被测共用 `compute_criteria_hash`）。判据 `status=locked_before_running`，漂移即 fail-closed。
3. **fail-closed**：判据加载失败、专家执行异常、检测不完整必须产出 critical finding 与非 0 退出码；不得降级为 warning 后放行。第 4 个退出码（rc=3）视为契约外异常，不作为通过。
4. **盲测纪律**：裁判与运动员分离——执行体自报不采信为验收结论，评判方独立复跑命令、独立核对 stdout/stderr/exit/工件字节；未实测项一律写「待核实」，不写成通过；签字栏只由真实评审人填写，执行体不预填。
5. **状态隔离**：用例不依赖 `output/` 既有产物；缺产物应 fail 或用 `tempfile` 自建夹具；随机顺序执行结果稳定。  
   |  |  |  |  
   | --- | --- | --- |
6. **CI gaming 红线**：不改阈值迁就失败、不删测试、不新增 skip、不让门禁空转、不吞退出码（禁止 `|| true`）。`pytest.ini` 的 `addopts` 留空，`quarantine` marker 不默认过滤。
7. **变更纪律**：每个修复另起 C10x-ITER 变更号，先登记、再跑回归、再同步 `FROZEN.md`/`README.md`/`变更登记表.md`；demo 9/4/rc=2、config 0 死参、冻结基线 221 文件差异 0 三项不可漂移。

---

## 3. 执行档与命令

| 档位         | 命令/工件                                                                                                                                                                                                      | 观测点                                                                                                                           |
| ---------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| lint / 配置  | `python -m compileall -q .`；`python config_check.py --quiet`                                                                                                                                               | compile exit 0；config 160/160、死参 0                                                                                            |
| 单元测试       | `python -m pytest -q`（裸命令）；`python -m pytest qa_*.py -q`                                                                                                                                                   | 收集数与通过数一致（C109 基线 320/320，后续变更只增不减）；skip=0；stderr 0 字节                                                                        |
| 集成 / P0 专项 | `python -m pytest qa_route_exec_closure_failclosed.py qa_release_gate_failclosed.py qa_report_incomplete.py -q`                                                                                            | E-boom、空激活集、判据加载失败均拦截                                                                                                         |
| 契约         | `contracts/engine_contract.json` + `engine_contract.sha256` + `qa_contract.py`                                                                                                                             | 契约哈希匹配；退出码表与 `CLI_CONTRACT.md` 零差异                                                                                            |
| API        | `python -m pytest qa_api_contract.py -q`                                                                                                                                                                   | `ThreadingHTTPServer` 随机端口真实 HTTP；6 类响应×3 端点；stderr 0                                                                         |
| 性能         | `python -m pytest qa_perf_baseline.py -q`；`output/perf_baseline/perf_baseline.json`                                                                                                                        | 3 档×3 次中位数，带硬件归因；无压测目标环境时不外推                                                                                                  |
| 安全         | `python -m pytest qa_security.py -q`、`python -m pytest qa_local_adapter_url_guard.py -q`；CI：`python -m bandit -r engine_iter -x 'engine_iter/qa_*,engine_iter/c0*,engine_iter/_*,engine_iter/tests/*' -ll` | `file://`/`http://evil` 被拒；bandit MEDIUM+ = 0（C114 复核 High 0 / Medium 0 / Low 19，exit 0；既有 `llm.py:415` nosec B310 为历史资产，未新增） |
| 探索性        | `exploratory/charter_engine_iter.md`、`exploratory/findings_engine_iter.md`                                                                                                                                 | 8 条启发式、五要素发现；H8 无 `Traceback`                                                                                                 |
| UAT 代理     | `python -m pytest qa_uat_proxy.py -q`；`output/uat_proxy/uat_proxy_report.json`                                                                                                                             | 工件 `status=developer_proxy_not_user_uat`；签字栏空；**不得据此宣称 UAT 通过**                                                               |
| 覆盖率        | `python -m coverage run --source=. -m pytest qa_*.py` + `coverage report`（生产口径需 omit `qa_*.py`/`c0*_*.py`）                                                                                                 | 数值与 `quality_gate.json` source 命令可复算一致                                                                                        |
| 变异         | `python -m pytest qa_mutation_probe.py -q`；`c108_mutation_probe_criteria.json`                                                                                                                             | kill_rate ≥ 0.80；判据哈希零漂移；源码 SHA256 前后一致                                                                                       |

> bandit 步骤在 `qa.yml` 的 `engine_iter` job 中**不设 working-directory**：必须在 repo root 执行，否则 `-r engine_iter` 会扫到 0 文件而假绿。步骤不吞退出码、不排除生产模块。

---

## 4. 门禁判据（任一不满足即不得放行）

1. 全量回归 **≥320 全绿**，裸命令与显式命令收集数一致，`skip=0`，**stderr 0 字节**。
2. demo 实跑基线：**9 发现 / 4 拦截 / rc=2**，`quality_gate.json` 的 `demo_baseline` 单一真相源断言 4/4。
3. 冻结基线 `engine/` 与 `engine_PROD1_备份/`：common **221** 文件，差异 **0**。
4. 判据零漂移：所有 `locked_before_running` 判据独立重算 `hash_match`、`mismatch=0`；`must_not_change` 有读取侧断言。
5. config 死参 **0**；`compileall` exit 0。
6. 19 维度重裁无「不通过」、无阻断项；待核实项不得视为通过。
7. 安全：bandit MEDIUM+ = 0 或有**经真实评审登记的豁免**；C114 复核 High 0 / Medium 0 / Low 19、exit 0，满足本条（本轮无新增豁免、无新增 nosec、未排除生产模块；既有 `llm.py:415` nosec B310 为历史资产）。
8. UAT：作者已在 5 场景签字并认领 UAT-4 画像，C113 证据一致性成立；UAT-5 按作者选择的 A 路径复核模块级注入证据，不得倒签为本人实跑 CLI 全链路。

---

## 5. 环境

| 项      | 本地实测环境                         | CI 环境                                |
| ------ | ------------------------------ | ------------------------------------ |
| OS     | Windows 11                     | `ubuntu-latest`                      |
| Python | 3.13.14                        | 3.13.14（`qa.yml` engine_iter job，不改） |
| 硬件     | i7-1165G7 / 16 GB / 核显（性能基线归因） | GitHub runner（无硬件归因，性能维度不据 CI 外推）    |
| 编码     | 子进程统一 `PYTHONIOENCODING=utf-8` | UTF-8                                |
| 网络     | 测试全程离线；假 server 仅监听随机本地端口      | 仅安装 `requirements-dev.txt`           |

---

## 6. 未测项与风险（如实标注，不写成通过）

- **真实用户验收边界**：作者已签字并完成 UAT-4 画像认领，C113 证据一致性成立；UAT-5 是 A 路径（复核模块级注入证据），非本人实跑 CLI 全链路，不得外推。
- **真实模型 HTTP 端点行为**：仅本地假 server 覆盖协议矩阵；未接真实 Ollama/平台端点；`retries=0` 未改。
- **性能压测边界**：用户已确认按「本机单用户 CLI 章节级流水线」验收，证据为 i7-1165G7/16G/核显本地小基线（3 档×3 次）；不承诺高并发服务、目标环境压测或跨机复现。
- **semgrep / pip-audit / DAST**：未安装/未授权/无靶环境，未实测。
- **跨平台矩阵边界**：用户已确认收窄为 Windows 11 + Python 3.13.14；README 已改为「3.8+/POSIX 未做矩阵验证」，不外推其他环境。
- **实验脚本审查**：C110 已完成 128 个非 `qa_*` 顶层脚本逐行审查，报告 `CODE_REVIEW_LOG.md`，blocker/critical/major 0；该结论不覆盖未来新增脚本。
- **生产口径覆盖率**：C110 后 7 个核心模块覆盖率 84%（1416 stmts / 222 miss），各模块均 ≥72%；口径仅统计生产模块，不含 `qa_*.py`。
- **bandit MEDIUM 已清零**：原 `length_decoder_local_adapter.py:57` B310（`urlopen` 允许非常规 scheme）已通过接入 `safe_url.safe_urlopen` 修复，CI 未排除该生产模块、未吞退出码、未新增 nosec；C114 复核 High 0 / Medium 0 / Low 19、exit 0（新增 `reliability_kill_drill.py` 的 subprocess 调用带来 Low 项）；既有 `llm.py:415` nosec B310 为历史资产，不动。详见 `DEFECT_LOG.md` DEF-008（已修复，复核通过；C115 已由吴猛本人签字关闭）。
- **CI 实跑**：新 bandit step 与 engine_iter job 需 push 后在 CI 环境实跑确认，本地通过不等于 CI 通过。

---

## 7. 评审与签字（C115 已由本人回填）

| 项                  | 状态                     | 评审人签字 | 评审日期      |
| ------------------ | ---------------------- | ----- | --------- |
| 本计划独立评审            | 吴猛本人已确认；项目所有人确认，不等同独立第三方评审 | 吴猛    | 2026-12-5 |
| C114 性能收窄验收确认      | 用户已选「本机单用户通过」；C115 签字确认 | 吴猛    | 2026-12-5 |
| C114 兼容性收窄验收确认     | 用户已选「收窄范围通过」；C115 签字确认 | 吴猛    | 2026-12-5 |
| C114 可靠性 kill 演练确认 | 演练已通过；C115 签字确认 | 吴猛    | 2026-12-5 |
| C114 QA 流程确认       | 签字已完成；CI push 外部实跑仍待补 | 吴猛    | 2026-12-5 |

> 签字与日期由吴猛本人填写；工程侧仅更新状态，不修改签字原文。执行体起草本计划不构成独立第三方评审；QA 流程在 CI run_id 回填前仍为有条件通过。
