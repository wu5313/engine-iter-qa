# engine_iter 全栈测试与全项目代码审查报告

- 审查对象：`D:\MoE-AI\engine_iter`（中文超长篇小说流程化生产引擎，长河 v4.0 落地底座）
- 审查日期：2026-12-05
- 执行档：execute 档（用户显式授权联网安装 pytest/coverage/bandit）
- 方案范围：全 20 类测试覆盖（无障碍经判定不适用，方案排除）
- 门禁结论：**不通过**
- 主理人：软件测试专家团 陆谨

---

## 一、历史审查记录

- **会话摘要 0 条** → 本专家团对 `engine_iter` 为**首次审查**，无历史结论可沿用；本次全部重新取证，不复用任何历史判定。
- **教训库命中 5 条**（均 `tooling` 类、已验证），已作为额外检查项注入各域：
  - LES-001/002：描述性文件名与短词子串会造成覆盖矩阵假阳性 → 我推翻工具机械判定（工具仅识别 1 个测试文件、把 3 类标 present 全靠文件名关键词），要求所有「已发现」附具体文件:行号或用例名；八位专家均执行了此约束。
  - LES-005：静态扫描把密钥检测正则/空串误判为硬编码密钥 → 关屿据此逐条甄别 bandit 73 项，39 项 B105 全部判定为空串/占位误报，0 真密钥。
  - LES-003/004：生成器分支截断/语义反转、报告数值刷新文案未同步 → 何序抽查冻结脚本、发现 demo 基线数字三套冲突（README 内部自相矛盾），命中 LES-004 型。
- 说明：项目自身记录 C063 曾做过「八域专家团代码审查」，但那是项目内 **等价重建**，非本专家团结论，仅作对照，不作本次依据。
- 历史结论只作对照，**本次结论以实际证据为准**。

## 二、项目画像

| 项 | 内容 |
|---|---|
| 业务定位 | 中文超长篇小说流程化生产引擎（长河 v4.0 落地底座），目标是把章节正文经质量门禁产出可发布稿 |
| 技术栈 | Python 3.13.14，零第三方依赖，151 个源文件，纯 CLI + Markdown/JSON 工件，无 GUI/Web |
| 模块结构 | `run_pipeline.py` 主链 → `release_gate.py`(R1—R15) → `config.json` → 门禁裁决；MoE 控制面（moe_scheduler/model_router/route_exec_closure）；30+ 隔离实验模块（C067—C100） |
| 关键路径 | 正文/台账输入 → Gate 门控 → 专家路由与执行 → 门禁裁决 → 报告 → exit code（0/1/2，另有非法第 4 码 3） |
| 测试现状 | 31 个 `qa_*.py`（216 个 unittest 用例）+ 1 个实验脚本；全量回归 216/216 全绿；无 CI 指向本目录、无独立冒烟、无契约/集成套件 |
| 质量目标 | 有代码与回归证据可追溯、判据运行前冻结不事后翻案、fail-closed、改动前后可比对 |
| 风险点 | 保障体系（冒烟/CI/探索/性能基线）普遍指向父目录冻结版 `engine` 而非 `engine_iter`；多处 fail-open 与自证闭环 |
| 待核实 | 项目类型信号不足（无依赖清单/pytest 配置）；UAT、变异、真实 HTTP 行为未实测 |

## 三、测试覆盖矩阵（20 类，已按真实证据修正工具假阳性）

| # | 类型 | 三态 | 证据（具体路径/工件） |
|---|---|---|---|
| 1 | 单元测试 | 已发现 | 31 个 `qa_*.py` 共 216 个 `test_`（抽查 6 个为真实断言） |
| 2 | 集成测试 | 未发现→实为缺陷 | 0 集成用例；`run_pipeline.py:718-739` 伪闭环 |
| 3 | 契约测试 | 未发现→实为缺陷 | 0 契约文件；`model_baseline` 不含 `model_router` |
| 4 | 系统/端到端 | 已发现 | 516 章回放、demo 9/4、`test_d19_bdd.py:125-126` |
| 5 | 验收 UAT | 待核实 | 无用户验收证据，仅开发者 CLI 回放 |
| 6 | 冒烟测试 | 未发现→缺陷 | 本目录无冒烟入口；父目录 smoke 打旧 engine |
| 7 | 回归测试 | 已发现 | 216/216，但有假绿与自证循环 |
| 8 | 接口 API 测试 | 待核实 | 静态 fail-closed 到位，无真实 HTTP 断言 |
| 9 | 探索性测试 | 待核实 | charter/findings 存在但对 engine_iter 陈旧 |
| 10 | 性能测试 | 未发现 | engine_iter 无归因基线；D12 打旧 engine |
| 11 | 安全测试 | 未发现→已实测 | 本次 bandit 首次实测：High0/Med16/Low57 |
| 12 | 兼容性测试 | 未发现 | 无兼容矩阵；11 处硬编码绝对路径 |
| 13 | 可用性测试 | 待核实 | 216 用例零覆盖 CLI help/参数 |
| 14 | 无障碍测试 | 不适用（方案排除） | CLI + 文本工件，无 GUI/DOM；阮清明确判定不适用，非缺失 |
| 15 | 可靠性测试 | 待核实→实为缺陷 | C077 确定性≠可靠性；无故障注入/恢复演练 |
| 16 | 测试覆盖率 | 未发现→已实测 | 本次实测 41%（口径含 qa 自身） |
| 17 | 变异测试 | 未发现 | 无 mutmut/cosmic_ray、无配置 |
| 18 | QA 流程 | 已发现（文档） | ITER_WORKFLOW/FROZEN/变更登记表，但闭环可信度不足 |
| 19 | 质量指标 | 已发现（文档） | hit_rate/CV/new_critical 等，但 demo 数字三套冲突 |
| 20 | 代码审查与整洁度 | 待核实→已审查 | 何序抽样审查（逐行 10 文件），发现 2 个新 P1 fail-open |

汇总：已发现 5 / 待核实 5 / 未发现（含转缺陷）9 / 不适用 1。

## 四、测试方案

- 目标：建立 C101 改动前的质量基线 + 回归基线，改后可同口径比对；为是否放行提供审查意见。
- 范围：默认全 20 类；优先级 P0=已有资产 5 类（建基线）、P1=待核实 5 类（取证）、P2=未发现 9 类（测试设计 + 缺口诊断）。
- 验收标准：五要素问题清单齐备；未实测维度如实标注，不得写成通过；门禁按「从严」裁决。
- 排除项：无障碍测试（CLI 无 GUI，经阮清判定不适用，方案排除，不算缺失）。

## 五、执行档

- 申请档位：execute 档；用户已显式授权联网装工具（pytest 9.2.0 / coverage 7.18.0 / bandit 1.9.4 安装成功）。
- 实测命令与结果：
  - `python -m pytest qa_*.py -q` → **216 passed in 18.82s**（exit 0）
  - 白名单 `test_runner --command-key pytest`（`python -m pytest -q`）→ **0 tests collected, rc=5**（发现机制脱节）
  - `python -m coverage run --source=. -m pytest qa_*.py` + report → **TOTAL 41%**（21555 语句，12720 未覆盖）
  - `python -m bandit -r . -q` → 30929 行，**High 0 / Medium 16 / Low 57**（73 项）
- 未实测（如实标注）：semgrep、pip-audit、DAST（未装/需联网授权/靶环境）、变异测试（无工具）、性能压测（无目标环境）、分支覆盖率（无 branch 数据）、真实 UAT、真实 HTTP 端点行为。以上一律不记为通过。

## 六、覆盖缺口清单

| 缺口类型 | 现状 | 风险 | 建议测试设计 | 优先级 | 闭环方式 |
|---|---|---|---|---|---|
| 冒烟/CI 打错对象 | 冒烟/CI/探索/性能基线多指向父目录冻结版 `engine` | 改动后 CI 不测 engine_iter，发布门禁落空 | 建 engine_iter 独立冒烟入口 + CI job（cwd=engine_iter，Python 3.13.14） | P0 | CI 报告引用 engine_iter 路径且 qa_c* 全绿 |
| 集成测试缺失 | 0 用例、0 契约文件 | 模块拼接缺陷与自证闭环漏检 | 用标准库 `ThreadingHTTPServer` 起假 Ollama server，覆盖主链/接口 fail-closed/数据隔离三链路 | P0 | 三链路真实 HTTP 交互各 ≥1 例、临时目录零残留 |
| fail-open 门禁 | `release_gate` fail_closed 空转、`incomplete` 阈值不稳 | 门禁显示通过但判据没加载/专家挂了 | 故障注入：判据加载失败、单专家异常、零发现专家 | P0 | 两种配置行为可区分、单专家异常必拦截 |
| 覆盖率口径虚高 | 41% 含 qa 自身，核心模块 0—19% | 改动落主链/门禁时无保护 | coverage omit qa_*；为 R13-R15/whitelist_apply 补真实断言 | P1 | 生产口径下目标模块分支覆盖 ≥80% |
| 假绿与自证循环 | 3 处 skipTest 依赖产物；checker/被测共用哈希函数 | clean checkout 静默跳过、判据篡改检不出 | tempfile 造夹具替代产物；checker 用独立哈希实现 | P1 | 清空 output 后 216 全执行 0 skip；篡改判据必失败 |
| 无 UAT | 全仓无用户验收证据 | 需求符合性无真实确认 | 最小可行 UAT（5 场景，exit+报告结论+签字） | P1 | 作者按 5 场景执行并签字 |
| 性能/可靠性无基线 | engine_iter 未实测、无故障注入、无恢复演练 | 容量不可规划、故障不可恢复验证 | D12 五项在 engine_iter 重落 + 4 类故障注入 + 恢复演练 | P1 | 带归因基线 JSON + 演练报告 + restore_log |
| 安全无体系 | SAST 未接 CI、无安全用例 | 漏洞不可见、密钥泄露无回归 | bandit 接 pre-commit/CI + 4 类离线安全用例 | P1 | CI bandit MEDIUM+ 为 0 或有登记豁免 |
| 兼容矩阵缺失 | 宣称 3.8+ 但仅 3.13.14 实测；硬编码路径 | 跨机/跨 OS 阻断、编码崩溃 | pairwise 矩阵 OS×Python×编码×终端 + 路径参数化 | P1 | 每格 compileall 与 216 全绿、盘符硬编码计数 0 |
| 基线数字冲突 | demo 8/3、7/6工单、9/4 三套 | 自动化拿旧数字误判漂移 | 单一真相源 quality_gate.json + must_not_change 读取侧断言 | P1 | 三处数字机械对齐、三份判据断言 PASS |
| 变异测试缺失 | 无工具无配置 | 无法评估断言杀伤率 | 低覆盖核心模块小范围变异试点 | P2 | 试点模块杀伤率 ≥80% |

## 七、域结论表

| 审查维度 | 负责专家 | 结论 | 门禁维度归并 | 关键证据 |
|---|---|---|---|---|
| 单元·组件级 | 苏雅 | 不通过 | 单元测试=通过；覆盖率/变异=不通过/待核实 | 断言质量达标；3 处 skipTest；自证哈希；核心模块低覆盖 |
| 集成·接口级 | 柯砚 | 不通过（含阻断） | 集成/契约=不通过；接口API=待核实 | `run_pipeline.py:718-739` 自证伪闭环；热备死配置；窄异常捕获 |
| 系统·验收级 | 白樾 | 有条件通过 | 端到端=通过；UAT=待核实 | 主链可用；无 UAT；demo 三套数字；BDD 纠正矩阵 |
| 测试保障级 | 闻朔 | 不通过 | 冒烟/回归=不通过；探索=待核实 | CI/冒烟打旧 engine；假绿+自证；无变更范围选择 |
| 性能·可靠性 | 骆骋 | 不通过（含阻断） | 性能/可靠性=不通过 | 性能未实测；确定性≠可靠性；无恢复演练 |
| 安全 | 关屿 | 不通过 | 安全=不通过 | bandit 73 项 0 真漏洞但无体系；SAST 未接 CI |
| 兼容·体验 | 阮清 | 不通过 | 兼容=不通过；可用性=待核实；无障碍=不适用 | 无矩阵；硬编码路径；编码崩溃；退出码第 4 码 |
| 流程·度量·代码 | 何序 | 不通过 | QA流程/质量指标/代码审查=不通过 | 2 个新 P1 fail-open；基线数字冲突；真相源在父目录 |

门禁计数：通过 2 / 不通过 12 / 待核实 5；方案内 19 类维度齐备，无障碍排除；阻断 2 项。

## 八、五要素问题清单（合并去重，逐条五要素齐全）

> 合并规则：同一缺陷多域命中只计一次，保留最完整的证据与修复方案；证据冲突处按「从严 + 收敛」裁决并注明。

### 阻断级

**B-1｜自证伪闭环（柯砚主报，何序交叉确认）**
① 问题描述：`run_pipeline.py:718-739` 的 `executed_experts` 从 `active` 派生且在 `e.run()`（:728）之前 append，专家执行异常被 :729-731 降级为 warning 后仍计入「已执行」，越权执行恒检不出，`route_exec_closure.py:40 ok=not missing and not unexpected` 使空集 `compare([],[])` 误判通过。
② 测试 bug 点：`run_pipeline.py:718-722,727-739`；`route_exec_closure.py:40`；`qa_c098.py:138-148` 仅测纯函数手工列表，未触及真实接线。
③ 最优修改方案：`executed_experts` 改由专家执行的**独立回执**填充（非从 active 复制），append 移到 `e.run()` 成功之后并标记降级；`compare` 增 `len(planned)==0 → ok=False`；新建 `tests/integration/test_route_exec_closure.py` 注入 E-unknown（注册表缺失）+ E-boom（run 抛异常）两类故障。
④ 修改目的：拦截「路由说激活、专家实际没跑/跑挂」的 MoE 静默失效，保证发布依据可信。
⑤ 闭环：能。复测=集成用例连真实专家注册表跑 1 章注入两类故障，通过标准=两者均判 missing 且产 critical、空 active 时 ok=False、CI 连续 3 次全绿。

**B-2｜故障下可靠性失效（骆骋主报）**
① 问题描述：C077 仅测 A/A 逐字复现（确定性），全仓无故障注入、无恢复演练记录；`snapshot_restore.py`/`version_tool.py` 有恢复能力但无 `restore_log.jsonl` 产物；叠加 B-1 使故障被静默掩盖。
② 测试 bug 点：`c077_determinism_gate_criteria.json:98-99`；`snapshot_restore.py:41-99`；`version_tool.py:103`；`test_d24_recovery.py:16,21-39` 指向父目录 engine。
③ 最优修改方案：新增离线故障注入模块（mock `llm.chat` 抛 OSError/TimeoutError、mock `release_gate.check` 抛异常、台账 CSV 损坏、进程 kill），各断言确定 exit code 与 finding；在 engine_iter 做真实恢复演练并落 restore_log。
④ 修改目的：厘清确定性与可靠性口径，证明故障可恢复、不被静默掩盖。
⑤ 闭环：能。复测=注入脚本可复跑、每种故障有确定预期、演练报告+字节一致为通过标准。

### 严重级

**S-1｜release_gate fail_closed 空转（何序新发现）**
① 问题描述：rhythm_gate 同时 `enabled=true`/`fail_closed=true`/`require_profile=false`，判据加载异常时按 `require_profile` 分支只 stderr 提示并 return，R13/R14/R15 全跳过——名为 fail-closed 实为 fail-open。
② 测试 bug 点：`config.json:457-464`；`release_gate.py:90,91-105`（尤其 :98 条件与 :102-105）；`cv_criteria.py:37,48-62` 多种抛错路径。
③ 最优修改方案：加载失败处置改为 `if rhythm_fail_closed:` 直接产 R13「检测不完整：判据加载失败」critical，`require_profile` 仅控制画像本身不存在是否算异常；`describe()`（:249-267）输出实际异常策略。
④ 修改目的：恢复 R13—R15 的 fail-closed 语义，避免「门禁显示通过但判据根本没加载」。
⑤ 闭环：能。复测=构造缺 `sentence_cv` 台账 + `require_profile=false,fail_closed=true` 断言含 R13 critical，对照 `fail_closed=false` 仅 stderr，两行为可区分。

**S-2｜incomplete 阈值不稳（何序新发现）**
① 问题描述：`llm.py:448-453 _err()` 注释承诺「一条『专家执行异常』即触发检测完整性保护」，但 `report.py:72` 要求异常数×2≥已见专家数，且「已见专家」仅从 findings 反推（跑了但零发现的专家不计入分母）。4 专家中 1 异常→2<4 不拦截，干净章节同一异常却触发——同一输入强度随无关 findings 数量翻转。
② 测试 bug 点：`llm.py:448-453`；`report.py:70-72`。
③ 最优修改方案：分母改取 `run_pipeline.py:707 active` 声明激活清单并在 :1089 传入；判定改为「任一专家执行异常即 incomplete=True」或显式定义比例阈值并同步改注释；把 `route_exec_closure` 的 missing/unexpected 纳入 incomplete 信号。
④ 修改目的：消除静默失效，让「检测不完整，结论不可作为发布依据」对单专家失败同样成立。
⑤ 闭环：能。复测=构造「4 专家各 1 正常+1 专家异常」断言 incomplete=True，再构造「激活但零发现专家」断言分母包含它。

**S-3｜CI/冒烟/探索/性能基线打错对象（闻朔主报，骆骋/阮清/何序交叉）**
① 问题描述：`_common.py:18` ENGINE 默认 `D:\MoE-AI\engine`，`qa.yml:27 cd engine`、`python-version:3.11`（目标 3.13.14），D12 基线 `_d12_baseline.json:3` 指向父目录 engine；探索 charter/findings（12-01）指向更旧路径。engine_iter 自身 0 pytest.ini/conftest/CI/smoke marker。
② 测试 bug 点：`_common.py:18,102-124`；`qa.yml:8-16,24-28`；`_d12_baseline.json:3`；`_exploratory_charter.md:6,10`。
③ 最优修改方案：qa.yml 增 engine_iter job（cwd=engine_iter、Python 3.13.14、跑 qa_c*.py+config_check.py）；`_common.py` 增 `QA_ENGINE_ITER` 覆盖；探索/性能基线刷新对象到 engine_iter 并重跑留证；变更登记表补「CI run_id/覆盖变更号」列。
④ 修改目的：让发布门禁实际覆盖被审对象，使变更闭环可追溯。
⑤ 闭环：能（需 CI 环境）。复测=CI 对一次 engine_iter 变更跑全 job，报告引用 engine_iter 路径且 qa_c* 全绿。

**S-4｜覆盖率口径虚高 + 真相源在父目录（苏雅主报，何序交叉）**
① 问题描述：41% 分母含 qa_*.py 自身；核心模块 run_pipeline 12%/moe_scheduler 19%/llm.py 14%/whitelist_apply 0%/release_gate.py:89-139(R13-R15) 未覆盖；唯一 `quality_gate.json` 在父目录，其 `all_engine_pct.current=41.9` source=`_cov_report5.txt`，`key_modules_min_pct.target=0` 使 0% 不阻断。
② 测试 bug 点：`.coverage` 口径；`.workbuddy/qa/quality_gate.json:11-20`；`FROZEN.md:377`；`变更登记表.md:96`。
③ 最优修改方案：coverage 加 `omit=qa_*.py,c0*_*.py` 重算生产口径；在 engine_iter 建自有 `quality_gate.json` 写清 source 命令与被测清单；把 key_modules target=0 改为「E2E 覆盖证明」字段；为 R13-R15/whitelist_apply 补真实断言。
④ 修改目的：指标口径可复算、可追溯，与目标挂钩而非为汇报采集。
⑤ 闭环：能。复测=用新文件 source 命令重跑 coverage，数值与记录一致且无跨目录引用。

**S-5｜假绿与自证哈希循环（苏雅/闻朔主报）**
① 问题描述：3 处 `skipTest` 依赖 output 产物（clean checkout 静默跳过仍报绿）；`qa_c091.py:38-39`/`qa_c098.py:42-43`/`qa_c100.py:45-46` 与被测共用 `compute_criteria_hash`，判据被篡改时 checker 同步通过。
② 测试 bug 点：`qa_c098.py:65`、`qa_c100.py:115,126`；上述哈希断言行。
③ 最优修改方案：skipTest 改 tempfile 最小夹具或缺产物即 fail；checker 用独立哈希实现或运行前冻结期望常量；新增独立实现测试比对哈希口径。
④ 修改目的：使回归可复现、判据冻结可被机器证伪。
⑤ 闭环：能。复测=清空 output 后 216 全执行 0 skip；篡改判据一字节后对应 qa 必须失败。

**S-6｜demo 基线三套数字冲突 + must_not_change 无读取侧（白樾主报，何序交叉）**
① 问题描述：同一 demo 基线为 8/3（c098:38）、7/6工单（c099:76/c100:86）、9/4（FROZEN/README:267）三套，且 README:267 与 :277/:308 自相矛盾（LES-004 型）；三份判据 `must_not_change`（c098:40-45/c099:79-83/c100:90-93）全仓 grep 仅命中写入侧，无读取/断言侧。
② 测试 bug 点：上述 criteria 行；`README.md:267,277,308`；`FROZEN.md:278`。
③ 最优修改方案：`quality_gate.json` 增 `demo_baseline:{findings,blocks,work_orders,rc}` 单一真相源，历史值加 `superseded_by`；qa_c098/099/100 各增 `test_XX_demo_baseline_matches_frozen`；同步 README 到 9/4。
④ 修改目的：使「判据运行前冻结不事后翻案」从声明升级为可执行，消除数值/文案不一致。
⑤ 闭环：能。复测=三份判据基线断言 PASS、三处数字机械对齐（diff 为空）。

**S-7｜契约破裂：API 热备死配置 + 窄异常捕获（柯砚主报）**
① 问题描述：`chat_with_failover` 全仓无生产调用点、workbuddy 模式 usable 恒空、三档 base_url/api_key 全空串、`client.chat` 无 try/except、`max_retries` 从未使用；`run_pipeline.py:912` 只捕获 4 类异常，部分自定义异常可穿透。
② 测试 bug 点：`model_router.py:57-58,68,72,92-117`；`config.json` model_tiers 全空串；`run_pipeline.py:912,774`。
③ 最优修改方案：workbuddy 模式显式禁用热备并从 config 移除空配置，或给 `client.chat` 加 try/except 并在 failover 消费 max_retries；异常捕获统一为 `except Exception` 产 critical finding。
④ 修改目的：锁定「主模型失败→备用接管」契约与门禁异常上报契约，防止配置声明与实现脱节。
⑤ 闭环：能。复测=两档假 server 首档失败自动切档、异常注入不穿透；双 cfg 对拍 findings 哈希一致。
> 裁决说明：柯砚举例 `CriteriaError` 穿透到 :912 的路径经何序核查**不成立**——该异常已被 `release_gate.py:91-105` 内层 `except Exception` 吞掉；采用收敛表述「穿透风险存在但该具体路径不成立」，其余自定义异常（如 `check_against_node_protection`）仍可能穿透。

**S-8｜安全无体系保障（关屿）**
① 问题描述：bandit 实测 73 项（0 真漏洞/0 真密钥）但全仓无 CI、无 bandit/semgrep 配置、无安全测试用例，扫描靠临时执行；15 处裸 urlopen 无统一 scheme 白名单。
② 测试 bug 点：仓库根无 `.github/` 与扫描配置；`c072_output_format_diagnosis.py:55`/`token_length_guide.py:108` 等裸 urlopen；`llm.py:411,416` 无安全断言。
③ 最优修改方案：`bandit -r . -ll` 接 pre-commit+CI（HIGH 阻断/MEDIUM 告警+7 天 SLA）；抽 `_safe_urlopen` 统一 scheme∈{http,https}+host 白名单；新增 4 类离线安全用例（密钥正则、scheme 拒绝、subprocess 注入、畸形 JSON）。
④ 修改目的：漏洞可见、扫描常态化、SSRF 面收敛。
⑤ 闭环：能。复测=CI bandit MEDIUM+ 为 0 或有登记豁免、4 类安全用例全绿、注入 file:///evil 被拒。

### 一般级

**G-1｜兼容性矩阵缺失 + 硬编码绝对路径（阮清）**：① README 宣称 3.8+ 仅 3.13.14 实测、11 处硬编码 Windows 绝对路径（c087:15 等）、POSIX 锁分支零测试、GB18030/cp936 编码崩溃实证（9 处 emoji 输出）。② 见各证据行。③ 建 pairwise 矩阵 OS{Win11,Linux}×Python{3.8,3.10,3.13}×编码×终端，路径改相对或 `${ENGINE_ROOT}` 占位，emoji 加 ASCII 等价路径与 `try/except UnicodeEncodeError`。④ 覆盖真实用户环境。⑤ 复测每格 compileall+216 全绿、盘符硬编码计数 0、cp936 重定向不崩。

**G-2｜退出码语义不一致（白樾/阮清交叉）**：① `report.py:46-59` 定义 0/1/2，但 `run_pipeline.py:11` 漏写 1，多处入口同值异义，出现第 4 码 3（`qa_c097.py:200`）。② 见两专家证据行。③ 以 `report.exit_code()` 为唯一真相源写 CLI_CONTRACT.md 全入口码表，加 --help/合法/缺参/违规四场景契约用例。④ 开发者工具可预测、可编排。⑤ 复测逐入口四场景观测码与表 0 差异。

**G-3｜UAT 缺失（白樾）**：① 全仓无用户验收。② T13 二次复评报告第一节、`PRODUCTION_RELEASE.md:21-35`。③ 执行最小可行 UAT 5 场景（exit+报告结论+签字）。④ 需求符合性由真实作者确认。⑤ 作者按 5 场景执行并签字。

**G-4｜测试计划/评审/缺陷闭环记录未找到（何序）**：① 变更四步流程文档中，独立的测试计划、用例评审、缺陷关闭记录未找到（写明未找到，非不存在）。② 查找路径见何序报告。③ 每个 C0xx 补一页轻量记录，审批列细化指令原文位置+时间+授权范围。④ 补 QA 闭环证据链。⑤ 抽查 C098/C099/C100 三项记录齐全。

**G-5｜变异测试未实测**：① 无 mutmut/cosmic_ray、无配置。② 环境层。③ 低覆盖核心模块小范围变异试点。④ 用杀伤率校验断言强度。⑤ 试点模块杀伤率 ≥80%、存活变异体逐条确认。（需先补工具与授权）

## 九、门禁结论

- 裁决工具：`gate_evaluator.py`，按方案选定的 **19 类维度**（无障碍经判定不适用、列入 excluded_dimensions、不参与裁决、不计缺失）。
- 裁决输入：`findings.json`（19 条，字段 dimension/member/verdict/severity/evidence 齐备）；裁决输出：`gate_result.json`。

| 计数 | 值 |
|---|---|
| 通过 | 2（单元测试、系统/端到端） |
| 不通过 | 12 |
| 待核实 | 5 |
| 方案内维度 | 19 齐备 |
| 排除 | 1（无障碍测试，不适用） |
| 阻断项 | 2（集成测试伪闭环、可靠性故障静默掩盖） |

**总账：不通过。**
- 一票否决 1：集成测试存在阻断级自证伪闭环（B-1）。
- 一票否决 2：可靠性测试存在阻断级故障静默掩盖（B-2）。
- 另有 12 个维度不通过，远超「任一维度不通过则不通过」阈值。

### 复评放行条件（最低门槛）
1. 阻断 B-1、B-2 修复并通过故障注入集成测试（专家异常/越权/空集/单专家挂起四类场景全部拦截）。
2. 严重 S-1（fail_closed 空转）、S-2（incomplete 阈值）修复并有可区分的对照测试。
3. CI/冒烟目标改指 engine_iter 且 216/216 在正确对象上全绿（S-3）。
4. demo 基线数字统一、must_not_change 有读取侧断言（S-6）。
5. 补最小可行 UAT 并留签字记录（G-3）。
6. 未实测项（性能、semgrep/pip-audit/DAST、变异、真实 HTTP 行为）按 execute 档授权补测或明确书面接受风险。

### 边界声明
- 本报告为审查意见，最终是否放行由用户与其团队决定。
- 八域结论均基于本次实际证据；静态审查项已显式标注，未实测项未写成通过。
- 全项目代码审查为抽样（逐行 10 文件 + grep 约 140 文件），不外推为 151 文件全量审查。
- 审查全程只读，未修改、删除、提交或推送任何被审查代码；安装的测试工具在系统 Python 环境，未写入仓库。
