# engine_iter 项目长期约定

## 运行环境（用户给定，2026-12-04）

Intel i7-1165G7 + 16GB + Intel Iris Xe 核显，Windows 11 家庭中文版 64 位。这是「本机跑得动」判断的**唯一**基准环境，须在此实测，不得引用其他机器或旧副本数据。

## 项目基本要求（用户强制指令）

1. 平台模型（WorkBuddy／豆包／千问）负责主生成；本地 3B／7B 仅协助简单任务，提效省 token。
2. 本地模型只在**边际能力实测达标且本机环境满足**时承担任务，否则保持平台主链。
3. 不训练、不微调，只做提示／规则／流程／参数／工程层优化。
4. 推导纪律：第一性原理 + 对抗式审查；按合规性／逻辑性／适用性／广度／深度五维自检；不得臆造能力或数据。
5. 缺数据初始化闭环：`engine_iter/init_data.py`（bootstrap/status/import/isolation），骨架落 `<项目>/04_台账/_init/`，导入须 `--confirm` + 校验 `rules_hash`；初始化数据默认隔离，不参与运行／门禁／账本。

## 工程纪律

- 零第三方依赖、标准库可跑；`engine/` 与 `engine_PROD1_备份/` 是 PROD-1 冻结基线，迭代只在 `D:/MoE-AI/engine_iter`。
- 引擎行为／配置／阈值／路由／门禁判据改动须另起 `-ITER` 变更号，全量回归后同步 `FROZEN.md`、`README.md`、`变更登记表.md`；config 必须 0 死参。
- 正文定稿前不跑 `run_pipeline.py`（避免重复计费）；源文件保留可编辑文本，DOCX 用户手动转换；破坏性操作由用户执行，AI 仅记录。
- 含反引号／特殊字符的文档写入一律「先写脚本文件再执行」，禁用 `python -c` 内联（C125 曾写坏 README）。
- 收尾前 `git status --porcelain` 逐一核对，`_audit*.py`／`_c12*.py` 等临时脚本删净。
- 后台长跑必须用工具自带后台机制（`nohup &` 起的进程在会话回收后无法再创建子进程，表现为 rc=5、无输出，易误判为引擎故障）。
- 新增工具须过 bandit：CI 的 `engine_iter` job 跑 `bandit -r engine_iter -x 'qa_*,c0*,_*,tests/*' -ll`；`c1*.py` 不在排除列表必被扫。`hashlib.sha1` 必须 `usedforsecurity=False`（B324）；裸 `urllib.request.urlopen` 必须改 `safe_url.safe_urlopen`（B310，C119 约定）。
- CI 失败先定位到 `jobs[].steps[].conclusion` 再谈复现（C130 首轮真因是 bandit 步骤而非测试）。
- 含反引号文档的 pytest 断言：`c13*.py` 等新文件提交前按 CI 同参本机预跑 bandit。

## 本地模型能力边界

- **C062 终裁：本地语义回填备份通道 FAIL 不接入**；WorkBuddy 是唯一语义通道，本地 7B 是工具模型而非生成专家。C061（CPU）与 C062（GPU）均 100% 弃答；C031 核显 6/8 不可复现。
- 解封条件（四条缺一不可）：≥30 包同语料证据命中稳定 ≥80%、evidence_total>0、弃答率 ≤20%、不污染账单且 engine 冻结口径零改动；须运行前锁定判据并做同变量 A/B。
- 参数实测：7B `num_ctx=8192`、keep_alive 走 Ollama 默认（C036 曾回退降参致命中率下降）；核显需 `OLLAMA_IGPU_ENABLE=1`；换更强模型未必改善（C027）。
- 口径诚实：字符数≠token 数；代理账本标 `proxy`，API 无 usage 标 `usage_not_reported` 且金额 0，不伪造账单。

## 判据、证据与实验纪律

- **判据冻结**：`criteria_hash` 运行前冻结；一旦用于有效运行，其后发现的新风险**不得回填判据**（报告即与指纹脱钩），只能记报告与缺陷登记。
- 报告的 decision 是其所依据判据内容的密码学指纹：判据一变报告即脱钩，只有「还原判据」或「重新生成报告」两条路。下游 `verify_prerequisite` 校验的是「上游**报告内记录的** `criteria_hash`」而非判据文件 hash，修正指针即可自洽，不必重跑。
- 新变更号重设门槛时若实测满足旧门槛，须用旧阈值逐项复算，证明结论非放宽所得。
- 重跑**严禁复用历史 batch 名**（C119 覆盖了 C077 原始报告，不可恢复）。
- 不得把「判据不可满足」建立在错误执行的产物上（C077 真因是执行器不管理 server 生命周期、两组请求打同一进程 → 测量无效；C122 真实启停后 delta=0.125 → PASS_CANDIDATE）。参数对比必须真实切换并留证（启动命令、PID、就绪探测、终止方式、切换顺序、switch log）。
- UAT 是作者主体性事实：签字／日期必须本人填写，AI 只备证据与客观转录，不代签不预填。UAT-5 走 A 路径（复核模块级注入证据），不倒签为本人实跑全链路；C120 补做用默认关闭 opt-in `--uat5-fault-expert CODE`。
- 新增 opt-in 开关纪律：默认关闭须零行为变化（对象／findings／退出码／报告／台账／门禁／账单全不变）；显式启用须 fail-closed（目标不在激活集即 exit=1）；审计工件标 `note_not_signature`。
- 冻结判据锁语义、不锁合法噪声（`uat_proxy_report.json` 的 `executed_at`／`stdout_excerpt` 每次 pytest 都变；C112 由 C113 显式 supersede，历史不回改）。
- 门禁口径：性能限定「本机单用户 CLI 章节级流水线」，不外推高并发／跨机；兼容性限定 Windows 11 + Python 3.13.14；可靠性以真实 kill 演练为准；整体门禁在独立签字与 CI run_id 回填前只能「有条件通过」。项目所有人签字≠独立第三方评审；用户决策项与外部事实不得代判。
- 历史结论不回改：R-001 保留原文，另增复评条目。C119 教训：全量重冻 verdict `INPLACE_REFREEZE_CHAIN_BLOCKED` 保留；**全盘无 C119 前 engine_iter 备份**，不得声称已恢复到 421 passed。
- CI 事实：仓库根 `D:/MoE-AI`，remote `https://github.com/wu5313/engine-iter-qa.git`。run_id 只认真实 API 结果，有 run_id ≠ 通过。
- C123 结果：C077 真实重跑 + 修正 11 份下游指针 + qa_c087 路径后缀匹配 → 25 failed/399 passed 变为 0 failed/454 passed，config 160 键零死参。

## CI 与换行可移植性（C124／C128／C129）

- 三 job 失败均非引擎行为：Windows runner 默认 shell 不展开 `qa_*.py` 通配符（改 `shell: bash`）；`_common.py` 的 `ENGINE` 需用 `QA_ENGINE` 覆盖。
- `--deselect` 的 nodeid 以 rootdir 为基准：`.workbuddy/qa` 自带 `pytest.ini`，必须写短形式，带路径前缀会静默不生效。
- 处置：`conftest.py`（仅 `CI_PORTABLE_SUBSET=1` 生效）+ `c124_ci_portable_allowlist.json`（70 条登记、哈希冻结防扩充换绿灯）+ `.gitattributes`（`* text=auto eol=lf`）。本机权威 472 passed/0 skipped；CI 等价态 402 passed/70 skipped。
- **DEF-006 已关闭**（用户指令「DEF-006：关」，依据 `5599610`／`318824b` 的 qa #7/#8 与 CodeQL #6/#7 全 success）。边界不变：CI 绿只代表「可移植子集通过」，70 项本机断言在 CI 跳过；登记追加于 `DEFECT_LOG.md` 文末，快照不回改。
- **冻结哈希建在「工作区字节」上是设计缺陷**：仓库 blob 一律 LF，作者工作区 CRLF/LF 混合，git 单一 eol 策略无法同时匹配全部冻结哈希 → **权威工作区不得随意重新克隆**。
- **哈希归一化与全链重冻已被否决（C128）**：63 项换行绑定断言中 49 项属已终止链；重冻 20 份含字节哈希常量的判据会使 30—40 份报告脱钩且无法重生 → **逻辑不可执行，不是工作量问题**。替代 `eol_hash.py`（`sha256_raw`／`sha256_lf`／`frozen_match` 双口径）。自 C128 起新判据冻结文本哈希须用 `sha256_lf` 并声明 `eol_policy=lf_normalized`；比对仓库内文本一律 `sha256_lf`（C129 首轮又因冻 CRLF 而 CI 失败，属 C128 同型复发）。
- 回填 green run_id 不得写进判据（否则「回填→判据变→断言再变」死循环），只落 FROZEN 与变更登记表。
- **禁止把本机实测数量写成跨环境断言**（C128 首轮「本机 34 份报告」在纯净克隆是 33）；数量型断言只能取区间或取仓库内可复算量。
- GitHub 日志 403 时：`git -c core.autocrlf=false clone --depth 1` 建纯净 LF 克隆 + `CI_PORTABLE_SUBSET=1 PYTHONUTF8=1` 复现。

## MoE 路由与诊断接线的真实边界（C125—C130）

- **路由边际能力已做 ON/OFF 单变量对照（C130）**：30 章同章、同 demo 台账、同 config，仅 `--route-off` 不同；有效性七门全过。实测发现 **171 vs 136（+35）、critical 110 vs 110（增量 0）**、耗时 +4.4s（+2.4%）、报告体积 +28.5%、指导包 34 vs 0。35 条增量中 34 条是语义层 info 占位包，1 条是 E9 第 56 章 `CP001` 台账 warning → **正文级可核验增量 0**。裁决 `ROUTING_MARGINAL_RULE_LAYER_ONLY`；**性质说明不构成改判，分类规则不得事后调整**。
- **`--route-off` 是实验 opt-in 开关**：`store_true`、缺省 False、零行为变化；不得当生产降级手段，不得写进 config。
- **「路由命中章数」≠「路由新增专家章数」**：C130 实测 22 章命中、21 章新增专家；第 45 章是「命中规则但只激活基线」的空转个例。
- **模型层 MoE 是空配置**：`model_tiers` 三项全空、`model_router.py` 未接主链；workbuddy 模式下「MoE」指专家任务包而非模型。任何「多模型热备已生效」不成立。
- **路由规则结构闭合**：17 组规则覆盖 E1—E11 + G1—G4，无死专家无悬空；E1 是唯一无路由增益的基线专家但有 finding 故保留。字面关键词匹配存在「词表过宽致规则空转」失效模式（C053／C054）。
- **基线实况唯一以 config 为准**：`baseline_experts=[E1,E2,E4,E5]`（C100 把 E11 降为按需路由，保留第 17 组场景规则）。README／FROZEN 曾长期写 5 个含 E11，C125 已修正并追加后续注，原文不回改。
- **「已实现」≠「已接入」**：`wired_to_main_chain` 只在主链存在**实际调用**时为真；仅 import 属死导入。`qa_c125` 做成不变量，`qa_c126` 守护死导入归零。
- **不为无数据的诊断接线**：`arc_profile`／`economic_feedback` 全项目 absent，接线只永久 `not_available`；`sentence_rhythm_profile`「只诊断不自动启用」是 C086 冻结裁决；`path_resolver` 切换会破坏 `criteria_hash` 链。
- **M14 五关口已契约化（C127）**：G1 governance／G2 brief_freeze／G3 run_preflight／G4 gate+release_gate+report／G5 route_exec_closure+draft_state+review_queue。**RBAC 明确不实现**（本机单用户 CLI），不得宣称 M14 全达成。
- **专家边际审计口径有反向偏差（C129）**：`audit_expert_contribution.py` 把「报告出现该专家编号」计为贡献，而语义层每章写一条 info 占位。30 章 171 行中 36 行占位；剔后真实检出 E1=10／E5=4／E9=1，E4=30 全为夹具噪音，E2／E3／E6／E7／E10 为 0，E8／E11 零出现。**不得用该口径做降级或删除决策**（C100 的 E11 降级即来自此口径）。新工具 `expert_marginal_audit.py` + `output/c129_expert_marginal/`，c099／c100 工件不动。
- **「未回填」≠「无能力」**：语义层真实检出 0 因 workbuddy 模式只产任务包；在未回填样本上降级专家等于奖励噪声、惩罚诚实。
- **节拍类别声明须与消费一致**：`BEAT_CATEGORIES` 6 类而通用 config 只给 4 类；「转折」无规则消费。C129 起 `rules_loader.unconsumed_beat_categories()` 输出 stderr 告警。
- **`routed` 缺省极性必须一致**：读者仅 E2／E3／E11；生产 `run_pipeline.py:203` 恒显式写入，但直接 `run(ctx)` 会静默关语义层。C129 已把 E3 缺省归一到 True，`qa_c129` 第 5 测锁定。
- **`gen_expert` 只取首个命中规则**（`gate.py:74 if not gen`），同章多命中时结果依赖规则排列，属已登记顺序依赖边界。

## L1 语义回填探针（C131／C132，2026-12-05）

- **1B 直出被否，不建 L0—L3**（C131，`INVALID`）：V5 截断 0.4545>0.20；格式 18/33 vs 12/33（grammar +18.2pp）；**自洽 0/33**（`findings` 一次未出现，`no_finding`/`insufficient` 每条都带 1 个 finding）；**证据严格命中 0/18**（复述指令 8、空/过短 3、占位符 2、真引用被包装 2、转述 3）。两项病因与 token 预算无关，放宽预算不能救；7B 不得由此外推。
- **格式合法 ≠ 语义合法**：跨字段约束（`status=findings ⇒ minItems>=1`，其余 `maxItems=0`）必须显式写进 schema。
- **证据命中必须设最小长度**：1 字的「无」在 4000 字正文中必然出现。C131 用 ≥8 字 + 台账编号正则（CP001/CHR-0002）。**占位符判定必须先于长度门槛**（`【正文原文】` 仅 6 字，否则被归成 vacuous，丢掉最危险形态）。
- **台账 JSON 内嵌在指令段内**：须按「冒号紧跟 `{`」切 span（31 包 `…：{}`、2 包 E2 `状态表：{}`），否则真引用被误记为指令污染。
- **抽样一致性门不可替代全量比对**：C131 抽 5 包 5/5 一致，全量 63/66。确定性结论须全量比对（无额外调用）。
- **33 包章纲段全空**是生产输入实况；依赖章纲的 E2/E3 弃答属正确行为。
- **剔除日志字段＝毁掉可审计性**：C131 `r.pop("findings")` 使 18 条证据无法复核（R22）。
- **C132 三处装置缺陷，其一自伤**：`repeat_penalty` 由 ollama 默认 1.1 设为 1.0 以求「纯贪心确定性」——确定性来自 `temperature=0`/`top_k=1`，等于关掉循环抑制器。另两处：schema 无跨字段约束、V4 只抽 5 包。
- **ollama schema 硬边界（实测）**：`const`+`minItems`/`maxItems` 被**真正强制执行**；`anyOf` 生效；**`allOf` 被接受却静默不执行**。跨字段约束只能用 anyOf，**禁用 allOf/if-then**——静默不生效比报错危险。
- **预算不是病因**：C131 已完成输出 eval 最大 239、截断者 eval 全部恰好 512 → 512 已 2.1 倍余量。任何「预算不足」判断必须先算已完成输出的 eval 分布。
- **跨字段约束的反直觉后果**：弃答 0.303→0、no_finding 7→0、findings 0→24，26 个变化包**全部单向**迁到 findings（模型恒定输出 1 条 finding，只有该分支容得下）。**约束把「自相矛盾」改写成「永远报警」，格式自洽以语义失真为代价**；须同查弃答/无问题通道是否被挤没。另诱发 `evidence="[]}]}"`（3 包）。
- **消融（15 包 × {512,1024}×{rp1.0,1.1}）**：rp1.0→1.1 截断 15→7、token −34%、耗时 −31%（rp1.0 是纯自伤）；预算 512→1024 只降 4 个却 token +76%。**最优格仍剩 33%，参数清不到零**，长包非单调。
- **自洽率的分母陷阱（R27）**：取全部包会把「无法解析」与「自洽失败」混计（C132 得 0.7273，真值可解析内 24/24=1.0）。凡合规率须写明分母，C133 起双口径并报。
- **C132 结论**：装置修好后 1B 仍不达标（格式 0.7273<0.90、证据 0/32、截断 0.2727>0.20）。**不再调参**——参数天花板 33%、语义层与参数无关。下一步只有「换模型基线（另立变更号）」或「改任务形态（L0 预筛位置、模型只判定不定位）」。

## 7B 探针（C133，2026-12-05）

- **裁决 `INVALID`（V4 未过）**：全量复跑 status+条数 **32/33**、sha 30/33；按预写规则不得改判，故不出 L1 裁决。反事实：即使全绿也只落 `L1_EVIDENCE_WEAK`。
- **读数**：格式 **32/33=0.9697**、可解析内自洽 1.0、弃答 **0**、截断 **0**、循环 **0**、证据严格 **28/69=0.4058**（宽 37/69）；均 **42.25 s/包**、eval 中位 132、无 CPU 回退；预期「弃答率>0」被证伪。
- **两条线**：7B **越过**「证据 0/32」（真引文 26 条正文 + 2 台账，另有 10 条「章号+行号定位」严格判据不认）；**未越过**「弃答通道归零」（仍 0）。
- **V4 翻车是稳定形态不是噪声**：`task_C048_E3` 1 次复跑 + 3 次 diag，**4 次逐字相同**，`item2_empty_evidence:''`；形态 `{"title":"证据不足","evidence":""}`＝**用一条 info 级 findings 兼表「无问题」**，与 C132 的 `[]}]}` 同源（`maxItems:0` 堵死弃答分支，模型在 findings 里发明语法）。首跑是离群点，差异机制**不得臆断**。
- **R15**（不回填判据）：`ITEM.evidence` 无 `minLength`，语法层认而 `validate` 拒 → 把能力算低一档（C134 已修）。**R16**：V4 复跑只存 240 字符 head，本轮补 `call_full`／`invalid_reason`／`--mode diag` 才查清。
- **单臂是预注册删减**：判据明写「不构成放宽」，代价是约束增益不可测。
## minLength 进语法层（C134，2026-12-05）

- **`minLength` 被 llama.cpp 真正强制**（预检 8 档 `[10,13,12]`、复打 `[20,20,12]`、40 档 `[46,41,46]`），模型行为是**补足引文**而非乱编。加 `minLength` 前必须先证明构造被执行——`allOf` 前例不可忘。
- **裁决 `L1_EVIDENCE_WEAK`（四轮首个 L1 裁决），五门全过、V4 首次 33/33**：V4 能过不是门槛松了（用户明确「V4 不改」），而是 C133 唯一的复现性缺口「空串 evidence」被语法封死。
- **核心读数：可核验证据绝对条数 28 → 28 一条没变**。命中率 0.3889 vs 0.4242 的下降全来自分母膨胀（66→72）；新增 6 条是 none +5、wrapped +2、vacuous −1，`quoted_body` 恒 26。**约束只改变「说多少」，不改变「说得准不准」——schema 路已到头。**
- **两臂同包 prompt 缓存会让 B 臂假快**（44.99s vs 15.53s，而 `prompt_eval_count`/`eval_count` 逐包相同，token 差仅 +0.5%）→ **耗时绝不可用于 A/B 比较**；判定指标不受缓存影响。
- **分叉必须归因分离**：`arms_same_output 28/33`，5 包分叉中 3 包是 minLength binding、2 包是 greedy 非确定性；混算会把效应高估 67%。
- **跨轮 ±1 包不可区分**：同 schema 同模型，C133 A 臂 32/33、C134 B 臂 31/33 → 33/33 不等于「格式完美」，跨轮差值不能当提升。
- `no_problem_finding_rate` 是必备观测：空串/短串被封后，模型把「不确定」写成「带引文的无问题条目」（0.0909→0.1111）。其正则必须做否定前缀排除，否则「未交代清楚」「前后不一致」会被误计。

- **本机口径漂移（须记住）**：`.workbuddy/qa` 当前 622 收集 → 612 passed／9 skipped／**1 failed**（`test_d47_c043_crosswork::test_01` 冻结 516 章基线 vs 外部语料现 2500 章，与本变更号零因果，CI 已 deselect）。**旧的「578 passed / 0 failed」不再复现，不得沿用**；此后一律报三段读数（`.workbuddy/qa`、`engine_iter qa_*.py`、bandit）并注明失败归属。
