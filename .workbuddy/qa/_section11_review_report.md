# 第十一节未实测 / 待核实项补测报告

> **口径提示（2026-12-02 补记）**：本文为历史快照。文中 227 条、90.1%、18/18 等为当时口径，不得作为当前门禁依据；现行口径见 `quality_gate.json` A/1.0。

## 一、历史审查记录

- 2026-12-01 21:14 首次审查：范围 engine 边际能力，结论“不通过”，40 条问题、1 阻断；遗留缺口为回归未固化、契约/安全/性能/变异无既有资产。
- 命中教训 LES-001/LES-002：覆盖矩阵不能把“路径外资产”或短词误判为“未发现”；本次先用项目根 `D:\Workbuddy\写作库` 重扫，避免把 `.workbuddy/qa/` 下资产漏掉。
- 历史结论仅作对照；本次所有结论均来自 A–G 七项实际取证。

## 二、项目画像

- 项目：`engine`，零第三方依赖的网文质检引擎。
- 主链路：`preflight.py → run_pipeline.py → gate/experts/ledger/llm/report`。
- 测试资产：`.workbuddy/qa/`，共 227 条 pytest/unittest 用例，含覆盖率、变异、API mock、并发、Python 3.8、安全扫描与本报告。
- 质量目标：规则确定性、语义检查可审计、剧透不泄漏、CLI 契约稳定、零阻断发布。
- 历史审查记录与本次新证据的差别：首次审查的“无测试资产”等缺口已由本轮前半段补齐；本节仅复核第十一节仍列明的残余项。

## 三、测试覆盖矩阵（20 类）

| 类别 | 三态 | 证据 |
|---|---|---|
| 单元测试 | 已发现 | `test_d02_rules.py` 等 227 条用例；pytest 227 passed |
| 集成测试 | 已发现 | `_common.run_cli`、流水线子进程、台账与报告串联 |
| 契约测试 | 已发现 | `test_d01_contract.py`、退出码 0/1/2 契约 |
| 系统/端到端 | 已发现 | `test_d00_acceptance.py`、`run_pipeline` 全链路 |
| 验收 UAT | 未发现 | 无真实用户参与记录，标不可测 |
| 冒烟测试 | 待核实 | 有验收/回归用例，但无独立冒烟门禁定义 |
| 回归测试 | 已发现 | 全量 227 条 + `_all_final.txt`；无 CI 触发 |
| 接口 API 测试 | 已发现 | `test_d16_api_live.py` 本地 HTTP 5 路径 |
| 探索性测试 | 已发现 | `_exploratory_charter.md`、`_exploratory_findings.md` |
| 性能测试 | 已发现 | `test_d12_perf.py`、`_concurrency_wide.json`、`_memory_longrun.json` |
| 安全测试 | 已发现 | bandit/semgrep/pip-audit/trivy + `_spoiler_deep_nesting.json` |
| 兼容性测试 | 已发现 | Python 3.8.10 真机 227 条、GBK/GB18030 路径 |
| 可用性测试 | 待核实 | CLI 错误提示已测，但无用户研究/启发式评估材料 |
| 无障碍测试 | 未发现 | CLI + Markdown，无 GUI；标不适用/不可测 |
| 可靠性测试 | 已发现 | 幂等、并发追加、210 轮长稳、无竞态 |
| 测试覆盖率 | 已发现 | coverage.py：核心六模块加权 90.1% |
| 变异测试 | 已发现 | 自建 18/18 + mutmut 6/6 |
| QA 流程 | 未发现 | 无 CI 配置、无演练记录；标“未找到” |
| 质量指标 | 已发现 | `_final_metrics.json`、`_gate_result.json` |
| 代码审查与整洁度 | 已发现 | `测试审查报告.md`、FROZEN 39 类闭环 |

“未发现”仅表示扫描未命中，不等于项目没有做。

## 四、测试方案与执行档

- 方案：A–G 七项补测；A `pip check`、B 210 轮内存、C 深层剧透、D 替代六章退出码、E 合成语料削减比、F 扩大并发、G 探索性 charter。
- 执行档：**review**（用户已确认）。
- 授权边界：全部本地离线；不联网、不安装依赖、不调用外部模型、不修改 engine 源码。
- 排除项：外部端点/凭据、生产 SLO、UAT、WCAG、Linux/macOS、云外 SLO/演练/CI，均标不可测或未找到。

## 五、覆盖缺口清单

| 缺口类型 | 现状 | 风险 | 建议测试设计 | 优先级 | 闭环方式 |
|---|---|---|---|---|---|
| 外部模型端点 | 无凭据 | 真实计费/鉴权链路未验 | 提供端点与测试额度后做 5 路径实调 | 中 | 凭据到位后 execute 档 |
| 生产 SLO | 无目标 | 本地基线不能判达标 | 明确 QPS/P95/资源水位 | 高 | 目标确定后生产压测 |
| has_spoiler 深度 >6 | 当前路径不可达，深层会静默漏报 | 未来若传深层数据将剧透无警示 | 迭代遍历替代递归上限，或触顶显式警示 | 高 | 18 例重跑 + e2e depth=7 banner=True |
| semgrep pin 冲突 | 5 处元数据冲突，功能正常 | 上游升级破坏扫描 | 隔离 venv 固定依赖或等待兼容版本 | 中 | `pip check` 0 冲突且 semgrep 扫描通过 |
| 原六章语料 | 已删除 | 原基线不可复核 | 恢复语料后按合成夹具同法重跑 | 中 | 原六章 rc 全 0 |
| 生产 47% 语料 | 无生产语料 | 声明口径依赖出场比例 | 采集生产装配日志 | 中 | 生产语料 relevant/full 复算 |
| 性能 SLO/火焰图 | 无阈值、无追踪 | 容量不可测算 | 固化回归门禁 + cProfile | 中 | 超阈值告警、瓶颈定位 |
| 负数 chapter-no | 被接受产生 `report_C-01.md` | 非法入参产出误导性报告 | 增加 `<0` 校验并返回 rc=1 | 低 | 负数/0 被拒 |
| CI/演练 | 仓库未找到 | 自动化与灾备不可证 | 查外部 CI/运维系统 | 中 | 提供链接或记录 |

## 六、域结论表

| 审查维度 | 负责专家 | 结论 | 关键证据 |
|---|---|---|---|
| 流程·度量·代码审查 | 何序 | 有条件通过 | `_pip_check.txt`、`_tool_versions.json`、`_semgrep_functional_probe.txt` |
| 性能·可靠性 | 骆骋 | 有条件通过 | `_memory_longrun.json`、`_concurrency_wide.json` |
| 安全测试 | 关屿 | 待核实 | `_spoiler_deep_nesting.json` |
| 系统·验收级 | 白樾 | 有条件通过 | `_six_chapter_rc.json` 21/21 |
| 测试保障级 | 闻朔 | 有条件通过 | `_relevant_ratio_synthetic.json`、`_exploratory_findings.md` |

## 七、五要素问题清单

1. **has_spoiler 深层静默漏报**
   - 问题描述：嵌套深度 ≥7 时含 hidden 的任务包无警示横幅、spoiler_files 为空。
   - 测试 bug 点：`engine/llm.py:38-39`、`engine/llm.py:176-179`、`engine/run_pipeline.py:261`；证据 `_spoiler_deep_nesting.json` e2e depth=7。
   - 最优修改方案：改用显式栈迭代遍历，移除递归深度上限并设置合理规模上限；或触顶时返回显式“疑似剧透”信号。
   - 修改目的：确保“凡含 hidden 的任务包必带警示”在所有可达深度成立。
   - 闭环方式：18 例深度重跑全 True，2000 层无溢出，e2e depth=7 banner=True。

2. **semgrep 上游 pin 冲突**
   - 问题描述：mcp/otel-api/otel-sdk/otel-http/wcmatch 存在 5 处元数据冲突。
   - 测试 bug 点：`_pip_check.txt`、`_tool_versions.json`，semgrep 1.187.0 pin vs 实装版本。
   - 最优修改方案：隔离 venv 固定 semgrep 依赖，或等待兼容新版 semgrep；保留 pip-audit 0 漏洞。
   - 修改目的：依赖元数据干净且扫描功能可复现。
   - 闭环方式：`pip check` 退出码 0 且 semgrep 扫描 exit 0。

3. **生产 SLO 缺失**
   - 问题描述：只有本地基线，无 QPS/P95/资源水位阈值。
   - 测试 bug 点：`_concurrency_wide.json`，`engine/config.json` 无性能预算键。
   - 最优修改方案：固化本机回归门禁（@16 并发 P95≤2.6s、错误率 0、engine 后半程净增<32KB/105 轮），生产 SLO 另定。
   - 修改目的：容量可规划、回归可对照。
   - 闭环方式：目标确定后复跑并 diff 阈值。

4. **relevant 47% 声明口径未闭环**
   - 问题描述：合成语料在 50% 出场比例时削减 46.4%，但无生产语料。
   - 测试 bug 点：`_relevant_ratio_synthetic.json`，`FROZEN.md:190`。
   - 最优修改方案：采集生产装配日志，按相同字符口径复算；报告中标明出场比例假设。
   - 修改目的：让声明可复核、口径可追溯。
   - 闭环方式：生产语料复算达到声明区间或修订声明。

5. **原六章语料不可复核**
   - 问题描述：FROZEN:274 原语料已删除，合成夹具只能验机制。
   - 测试 bug 点：`FROZEN.md:274`、`_six_chapter_rc.json`。
   - 最优修改方案：恢复语料后按同夹具重跑；或在 FROZEN 加注记说明合成替代验证。
   - 修改目的：验收判据与可复现证据对齐。
   - 闭环方式：原六章 rc 全 0 且每份 report 拦截项 0；或文档注记落地。

6. **负数 chapter-no 被接受**
   - 问题描述：`--chapter-no -1` 产出 `report_C-01.md`。
   - 测试 bug 点：`engine/run_pipeline.py:72`，`_exploratory_findings.md` CLI-1。
   - 最优修改方案：增加 `chapter_no < 0` 校验，返回 rc=1 与中文错误提示。
   - 修改目的：非法入参不得产出误导性报告。
   - 闭环方式：负数/0 被拒，rc=1，无报告落盘。

## 八、门禁结论

- 裁决工具：`gate_evaluator.py`
- 输入：`_section11_findings.json`
- 结果文件：`_section11_gate_result.json`
- **结论：有条件通过**。5 个域中 4 个有条件通过、1 个待核实、0 个不通过，0 阻断项。
- 不可测项保持“不可测/未找到”，不计为通过。
