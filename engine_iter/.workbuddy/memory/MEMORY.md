# engine_iter 项目长期约定

## 运行环境（用户给定，2026-12-04）

- Intel i7-1165G7 + 16GB 内存 + Intel Iris Xe 集成显卡；Windows 11 家庭中文版 64 位。
- 这是「本机跑得动」判断的唯一基准环境，须在此实测，不得引用其他机器或旧副本数据。

## 项目设计、优化与迭代基本要求（用户明确指令，强制）

1. 运行模式：WorkBuddy／豆包／千问等平台模型负责主生成；本地 3B／7B 仅协助简单任务，目的是提效与省 token。
2. 启用前提：本地模型只在**边际能力实测达标且本机环境满足**时承担任务；不满足则保持平台主链。
3. 训练边界：不训练、不微调，只做提示／规则／流程／参数／工程层优化。
4. 优化目标：边际能力、流程合理、规则详细、参数调优。
5. 推导纪律：第一性原理推导 + 对抗式审查；按合规性／逻辑性／适用性／广度／深度五维自检；不得臆造能力或数据。
6. 缺数据初始化闭环：先建初始化数据（骨架／空表／占位模板，显式标注待导入），注入须按**运行前写死的规则**、须显式动作并留痕；初始化数据默认隔离，不参与任何运行、门禁与账本。载体 `engine_iter/init_data.py`（bootstrap/status/import/isolation），骨架落 `<项目>/04_台账/_init/`，导入须 `--confirm` 并校验 `rules_hash`。

## 当前能力边界（本地模型）

- C062 终裁：本地语义回填备份通道 **FAIL 不接入**；WorkBuddy 是唯一语义通道，本地 7B 是工具模型而非生成专家。C031 核显 6/8 不可复现；C061 CPU 与 C062 GPU 均 100% 弃答。
- 解封条件：≥30 包同语料证据命中稳定 ≥80%、evidence_total>0、弃答率 ≤20%、不污染账单、engine 冻结口径零改动；须运行前锁定判据并做同变量 A/B。
- 参数实测：7B `num_ctx=8192`、keep_alive 走 Ollama 默认（C036 曾回退降参致命中率下降）；核显需 `OLLAMA_IGPU_ENABLE=1`；换更强模型未必改善（C027）。
- 口径诚实：字符数≠token 数；代理账本标 `proxy`，API 无 usage 标 `usage_not_reported` 且金额 0，不伪造账单。

## 主体性、证据与门禁口径（C111—C120）

- UAT 是作者主体性事实：签字／日期必须本人填写；AI 只准备证据与客观转录，不代签、不预填。工程侧代勾须显式留痕，不等于本人手填。
- UAT-5 走 A 路径（复核模块级注入证据），不倒签为本人实跑全链路；C120 补做用默认关闭的 opt-in 开关 `--uat5-fault-expert CODE`，签字表 `uat/UAT_CLI_RUNBOOK.md` 第 4 节须本人填写。
- 新增 opt-in 诊断开关纪律：默认关闭须零行为变化（对象／findings／退出码／报告／台账／门禁／账单全不变）；显式启用须 fail-closed（目标不在激活集即 exit=1）；审计工件标 `note_not_signature`。
- 冻结判据锁语义、不锁合法噪声（`uat_proxy_report.json` 的 `executed_at`／`stdout_excerpt` 每次 pytest 都会变；C112 失败由 C113 显式 supersede，历史不回改）。
- 门禁确认口径：性能限定「本机单用户 CLI 章节级流水线」，不外推高并发／跨机；兼容性限定 Windows 11 + Python 3.13.14；可靠性以真实 kill 演练为准；整体门禁在独立签字与 CI run_id 回填前只能「有条件通过」。
- 历史结论不回改：R-001 之类保留原文，另增复评条目并逐项记录处置与残余边界；项目所有人签字≠独立第三方评审；用户决策项与外部事实（冻结链重冻、独立评审、CI run_id）不得代判。
- C119 教训：原地全量重冻 verdict `INPLACE_REFREEZE_CHAIN_BLOCKED` 保留；确定性逆变换非字节级；**全盘无 C119 前 engine_iter 备份**，不得声称已恢复到 421 passed，要求「用备份逐个覆盖」时先确认真实存在。
- CI 事实：仓库根 `D:/MoE-AI`，remote `https://github.com/wu5313/engine-iter-qa.git`。run_id 只认真实 API 结果，有 run_id ≠ 通过。

## 判据、报告与实验纪律（C122／C123）

- 不得把「判据不可满足」的结论建立在错误执行的产物上：C077 的 `identical_rate_delta_min=0.1` 不是死判据，真因是执行器不管理 server 生命周期、两组请求打同一进程（测量无效）。C122 真实启停两组后 delta=0.125 → `PASS_CANDIDATE`。
- 参数对比实验必须真实切换参数并留证（启动命令、PID、就绪探测、终止方式、切换顺序、switch log）；只改记录字段的对比视为测量无效。
- 新变更号重设门槛时若实测满足旧门槛，须用旧门槛逐项复算，证明结论非放宽所得。
- 重跑**严禁复用历史 batch 名**：C119 覆盖了 C077 原始报告 `ef373aa3…`（不可恢复），全链仅此一处。
- 下游 `verify_prerequisite` 校验的是「上游**报告内记录的** `criteria_hash`」，不是上游判据文件 hash；修正指针即可自洽，不必重跑实验。
- 报告 decision 是其所依据判据内容的密码学指纹：判据一变报告即脱钩，只有「还原判据」与「重新生成报告」两条路。
- 时间台账在 `D:/test`（43 个版本快照 v3—v123），可按字节 SHA256 判定判据原件是否可恢复。
- C123 结果：C077 真实重跑 + 修正 11 份下游指针 + qa_c087 路径后缀匹配 → 25 failed/399 passed 变为 0 failed/454 passed，config 160 键零死参。

## CI 与环境可移植性（C124）

- 三个 job 的失败均非引擎行为：Windows runner 默认 shell 不展开 `qa_*.py` 通配符（改 `shell: bash`）；`.workbuddy/qa/_common.py` 的 `ENGINE` 缺省 `D:\MoE-AI\engine` 需用 `QA_ENGINE` 覆盖。
- `--deselect` 的 nodeid 以 rootdir 为基准：`.workbuddy/qa` 自带 `pytest.ini`，必须写短形式，带路径前缀会静默不生效。
- 处置：`conftest.py`（仅 `CI_PORTABLE_SUBSET=1` 生效）+ `c124_ci_portable_allowlist.json`（70 条逐条登记、哈希冻结防扩充换绿灯）+ `.gitattributes`（`* text=auto eol=lf`）。本机权威 472 passed/0 skipped；CI 等价态 402 passed/70 skipped。
- 冻结哈希建在「工作区字节」上是设计缺陷：仓库 blob 一律 LF，作者工作区是 CRLF/LF 混合态，git 单一 eol 策略无法同时匹配全部冻结哈希 → **权威工作区不得随意重新克隆**。
- **DEF-006 已关闭（2026-12-05 16:16，用户指令「DEF-006：关」）**：依据 `5599610`／`318824b` 的 qa #7／#8 与 CodeQL #6／#7 全 success。边界不变：CI 绿只代表「可移植子集通过」，70 项本机绑定断言在 CI 跳过；本机单用户 CLI 仍是唯一权威门禁口径。关闭登记追加于 `DEFECT_LOG.md` 文末，汇总表与签字行保留快照、不回改。

## 工程纪律

- 零第三方依赖、标准库可跑；`engine/` 与 `engine_PROD1_备份/` 是 PROD-1 冻结基线，迭代只在 `D:/MoE-AI/engine_iter`。
- 引擎行为／配置／阈值／路由／门禁判据改动须另起 `-ITER` 变更号，全量回归后同步 `FROZEN.md`、`README.md`、`变更登记表.md`；config 必须 0 死参。
- 正文定稿前不跑 `run_pipeline.py`（避免重复计费）；源文件保留可编辑文本，DOCX 由用户手动转换；破坏性操作由用户执行，AI 仅记录。
- 含反引号／特殊字符的文档写入一律「先写脚本文件再执行」，禁用 `python -c` 内联（C125 曾因反引号被 bash 展开写坏 README）。
- 收尾前 `git status --porcelain` 逐一核对，`_audit*.py`／`_c12*.py` 等临时脚本一律删净。

## MoE 路由与诊断接线的真实边界（C122—C129，强制）

- **路由边际能力已做 ON/OFF 单变量对照（C130，2026-12-05）**：30 章同章、同 demo 台账、同 config，仅 `--route-off` 不同；有效性七门全过（OFF 臂 active 恒为基线 4 人、`would_route` 与 ON 臂一致、OFF 独有行 0、台账九文件哈希不变、两臂 dry-run）。实测 **发现 171 vs 136（+35）、critical 110 vs 110（增量 0）**、耗时 +4.4s（+2.4%）、报告体积 +28.5%、生成指导包 34 vs 0。35 条增量中 34 条是语义层 info 任务包占位，1 条是 E9 第 56 章 `CP001` 台账 warning（证据 `cp.csv` 与正文错配）→ **正文级可核验增量 0**。裁决标签 `ROUTING_MARGINAL_RULE_LAYER_ONLY`（按预写树），实质读数等同 `ZERO_OBSERVABLE`；**性质说明不构成改判，分类规则不得事后调整**。
- **`--route-off` 是实验专用 opt-in 开关**：`store_true`、缺省 False、缺省路径零行为变化、启用时落 `route_off_C*.json`；不得当生产降级手段，也不得写进 config。
- **「路由命中章数」≠「路由新增专家章数」**：C130 实测 22 章命中规则、21 章新增路由专家；第 45 章是「命中规则但只激活基线」的空转个例（命中专家本就在 baseline）。
- **本机后台长跑必须用工具自带后台机制**：`nohup &` 起的进程在 shell 会话回收后无法再创建子进程（表现为 rc=5、无任何输出），易被误判为引擎故障。
- **新增工具须过 bandit 关卡**：CI 的 `engine_iter` job 在 pytest 之后跑 `bandit -r engine_iter -x 'qa_*,c0*,_*,tests/*' -ll`，新文件若不以 `c0`/`_` 开头就会被扫（`c130_*.py` 属此类）；`hashlib.sha1` 一律写 `usedforsecurity=False` 并注明仅作指纹，否则 `B324` 直接判失败。
- **CI 失败先定位到 step，再谈复现**：读 `jobs[].steps[].conclusion` 才知道是哪一步；C130 首轮若直接怀疑测试，会在「纯净克隆 480 passed 全绿」的事实上空转——真因是 bandit 步骤。
- **ON/OFF 早期证据缺口（已补）**：`ab_log.csv` 24 条无一条是路由开关，按 `AB_口径边界.md` 规则 3 不得当作「优化有效」证据；C130 之前只有覆盖率审计（C098）、逐章贡献度（C099／C100）、闭环差集（`route_exec_closure.compare`）三类「激活了什么」的证据。
- **模型层 MoE 是空配置**：`model_tiers` 三项全空、`model_router.py` 未接主链；workbuddy 模式下「MoE」指专家任务包而非模型，`dashboard.py` 第八节已标注该热备为死配置。任何「多模型热备已生效」不成立。
- **路由规则结构闭合**：17 组规则覆盖 E1—E11 + G1—G4，无死专家、无悬空引用；E1 是唯一无路由增益的基线专家，但实测 10/30 章有 finding 故保留。规则为字面关键词匹配，存在「词表过宽致规则空转」失效模式（C053／C054）。
- **基线实况唯一以 config 为准**：`baseline_experts=[E1,E2,E4,E5]`（C100 依实测把 E11 降为按需路由，保留第 17 组场景规则、非删除）；README／FROZEN 第 59 行曾长期写 5 个含 E11，C125 已修正并追加后续注，原文不回改。
- **「已实现」≠「已接入」**：`wired_to_main_chain` 只在主链内存在**实际调用**时为真；仅 import 而从未调用属死导入。`qa_c125.py` 把「注册表 == 代码实际调用状态」做成不变量，`qa_c126.py` 守护死导入归零（已清 `c095`／`c096` 的 `srp` 死导入）。
- **不为无数据的诊断接线**：`arc_profile`／`economic_feedback` 全项目 absent，接线只永久 `not_available`；`sentence_rhythm_profile` 的「只诊断不自动启用」是 C086 冻结裁决；`path_resolver` 切换会破坏 `criteria_hash` 链。接入须新变更号 + 用户显式授权 + 同步注册表与文档。
- **M14 五关口已契约化**（C127）：G1 governance／G2 brief_freeze／G3 run_preflight／G4 gate+release_gate+report／G5 route_exec_closure+draft_state+review_queue。**RBAC 明确不实现**（本机单用户 CLI，无第二操作者），不得宣称 M14 全达成。
- **哈希归一化与全链重冻已被否决（C128）**：63 项 CI 换行绑定断言中 49 项属 C070—C097 已终止链；重冻 20 份含字节哈希常量的判据会使 30—40 份报告脱钩且无法重生。「改常数」与「历史报告不回改」互斥，属**逻辑不可执行，不是工作量问题**。替代：`eol_hash.py`（`sha256_raw` 历史口径／`sha256_lf` 换行无关／`frozen_match` 双口径并显式报命中口径）；自 C128 起新判据冻结文本哈希须用 `sha256_lf` 并声明 `eol_policy=lf_normalized`，历史资产不回改。
- **专家边际审计的既有口径有反向偏差（C129）**：`audit_expert_contribution.py` 把「报告出现该专家编号」计为贡献，而语义层每章写一条 info 级任务包占位行。30 章 171 行中 36 行是占位；剔除后真实检出仅 E1=10／E5=4／E9=1，E4=30 全为夹具噪音，E2／E3／E6／E7／E10 为 0，E8／E11 零出现。**不得用该口径做降级或删除决策**（C100 的 E11 降级依据即来自此口径）。新工具 `expert_marginal_audit.py` + `output/c129_expert_marginal/`，c099／c100 工件不动。
- **「未回填」≠「无能力」**：语义层真实检出为 0，因 workbuddy 模式只产任务包、需外部模型回填；在未回填样本上降级专家等于奖励噪声、惩罚诚实（伪造占位的 E7 反而显示有贡献）。
- **节拍类别声明须与消费一致**：`BEAT_CATEGORIES` 6 类而通用 config 只给 4 类写 `when_category`；「日常」靠字面 `when_contains` 绕过项目词覆盖，「转折」无规则消费。自 C129 起 `rules_loader.unconsumed_beat_categories()` 输出 stderr 告警。
- **`routed` 缺省极性必须一致**：读者仅 E2／E3／E11；生产路径 `run_pipeline.py:203` 恒显式写入故缺省不生效，但直接 `run(ctx)` 会静默关语义层。C129 已把 E3 缺省由 False 归一到 True，`qa_c129` 第 5 测锁定三者一致。
- **`gen_expert` 只取首个命中规则**（`gate.py:74 if not gen`），同章多命中时结果取决于规则排列顺序，属已登记顺序依赖边界。
- **禁止把本机实测数量写成跨环境断言**：C128 首轮 CI 即因「本机 34 份报告」写成断言而失败（纯净克隆 33）；数量型断言只能取区间或取仓库内可复算量。
- **比对仓库内文本文件的判据一律用 `sha256_lf`**：C129 首轮 CI 又因把作者工作区 CRLF 字节哈希冻成断言而失败（`c099` `b1544ab5…` vs 克隆 `4aad4e36…`），属 C128 同型复发。新判据须以对象形式声明 `eol_policy=lf_normalized`、原始字节值只作追溯不参与断言；回填 green run_id 不得写进判据（否则「回填→判据变→断言再变」死循环），只落 FROZEN 与变更登记表。
- **GitHub job 日志匿名访问 403 时**：用 `git -c core.autocrlf=false clone --depth 1` 建纯净 LF 克隆 + `CI_PORTABLE_SUBSET=1 PYTHONUTF8=1` 复现，比抓日志更可靠（两段请求法在部分轮次已失效）。

## L1 语义回填能力实测与测量装置纪律（C131，2026-12-05，强制）

- **1B 直出被否，且不建 L0—L3**（C131 实测，裁决 `INVALID`）：V5 截断 0.4545>0.20；格式合法 18/33 vs 12/33（grammar 确实有效，+18.2pp）；**自洽 0/33**（`status=findings` 一次未出现，`no_finding`/`insufficient` 每条都带 1 个 finding）；**证据严格命中 0/18**（复述指令 8、空/过短 3、占位符【正文原文】2、真引用被包装 2、转述 3，最宽口径仅 4/18）。三项中两项与 token 预算无关，故放宽预算不能救。7B 不得由此外推。
- **格式合法 ≠ 语义合法**：JSON Schema 只保字段与枚举；跨字段约束（`status=findings ⇒ minItems>=1`，其余 ⇒ `maxItems=0`）必须显式写进 schema，否则自洽率恒为 0。
- **证据命中必须设最小长度**：1 字的「无」在 4000 字正文中必然出现，会被判成可核验 —— 偶然子串命中会让命中率变成噪声。C131 用 ≥8 字 + 台账编号正则（CP001/CHR-0002）。
- **台账 JSON 常内嵌在「检查指令」段内**：分源前必须先按「冒号紧跟 `{`」切出 JSON span（33 包中 31 包 `…（JSON，作为判定依据）：{}`、2 包 E2 `状态表：{}`），否则真台账引用会被误记为指令污染。
- **占位符判定必须先于长度门槛**：`【正文原文】` 只有 6 字，先过长度门槛就会被归成 vacuous，丢掉「拿占位符冒充证据」这一最危险形态。
- **抽样一致性门不可替代全量比对**：C131 的 V4 抽 5 包 5/5 一致，而全量 66 条 `output_sha256` 只有 **63/66**，3 条不一致全在长包（含「一轮循环截断、一轮正常收尾」）。凡确定性结论必须全量可比对，且该比对无额外模型调用。
- **33 包任务包的章纲段全空**：这是生产输入实况而非取错样本；依赖章纲的专家（E2/E3）弃答属正确行为，不得计入能力缺陷。
- **判据一旦用于有效运行，其后发现的新风险不得回填判据**（报告即与其指纹脱钩）：C131 的 R21/R22 只记报告与缺陷登记。
- **实验日志剔除字段＝毁掉可审计性**：C131 首轮 `r.pop("findings")` 使 18 条证据无法事后复核，只能靠重跑补救。
- **bandit B310**：裸 `urllib.request.urlopen` 是 medium，会让 QA job 失败；一律走仓库既定的 `safe_url.safe_urlopen`（C119 约定），与 `B324` 需 `usedforsecurity=False` 同级处理。
