# engine_iter 项目长期约定

## 环境与铁律
- 基准环境（唯一）：i7-1165G7/16GB/Iris Xe，Win11 家庭中文版 64；「本机跑得动」只在此实测。
- 平台模型主生成；本地 3B/7B 仅协助简单任务、只在边际能力实测达标且本机满足时承担，否则保持平台主链。不训练、不微调，只做提示/规则/流程/参数/工程优化。
- 推导纪律：第一性原理+对抗式审查，合规/逻辑/适用/广度/深度五维自检，不得臆造能力或数据。
- 零第三方依赖、标准库可跑；`engine/`、`engine_PROD1_备份/` 为 PROD-1 冻结基线，迭代只在 `D:/MoE-AI/engine_iter`。行为/配置/阈值/路由/门禁改动须另起 `-ITER` 号，全量回归后同步 FROZEN/README/变更登记表；config 0 死参。
- 正文定稿前不跑 `run_pipeline.py`（避免重复计费）；源文件留可编辑文本，DOCX 用户手动转；破坏性操作用户执行、AI 仅记录。
- 含反引号文档写入一律「先写脚本再执行」，禁 `python -c` 内联；收尾 `git status --porcelain` 逐一核对，`_audit*.py`/`_c12*.py` 临时脚本删净。后台长跑用工具后台机制（`nohup &` 会 rc=5 无输出）。
- 新增工具过 bandit（`bandit -r engine_iter -x 'qa_*,c0*,_*,tests/*' -ll`；c1*.py 必被扫）：`hashlib.sha1` 须 `usedforsecurity=False`（B324），裸 `urlopen` 改用 `safe_url.safe_urlopen`（B310）。CI 失败先定位 `jobs[].steps[].conclusion`。
- 缺数据初始化闭环 `init_data.py`（bootstrap/status/import/isolation），骨架落 `<项目>/04_台账/_init/`，导入须 `--confirm`+校验 `rules_hash`；初始化数据默认隔离，不参与运行/门禁/账本。

## 本地模型能力边界
- **C062 终裁：本地语义回填备份通道 FAIL 不接入**；WorkBuddy 唯一语义通道，本地 7B 是工具模型非生成专家。C061(CPU)/C062(GPU) 100% 弃答；C031 核显 6/8 不可复现。
- 解封四条件（缺一不可）：≥30 包同语料证据命中稳定≥80%、evidence_total>0、弃答率≤20%、不污染账单且 engine 冻结零改动；运行前锁判据+同变量 A/B。
- 参数：7B `num_ctx=8192`、keep_alive 走 Ollama 默认（C036 降参致命中下降）；核显需 `OLLAMA_IGPU_ENABLE=1`；换更强模型未必改善（C027）。
- 口径诚实：字符数≠token；代理账本标 `proxy`，API 无 usage 标 `usage_not_reported` 且金额 0，不伪造账单。

## 判据/证据/实验纪律
- `criteria_hash` 运行前冻结；一旦用于有效运行，其后新风险不得回填判据，只记报告+缺陷登记。decision 是判据内容指纹，判据一变报告即脱钩；下游 `verify_prerequisite` 校验上游**报告内记录的** hash，修正指针即可自洽无需重跑。
- 新变更号重设门槛若实测满足旧门槛须用旧阈值逐项复算证明非放宽；重跑严禁复用历史 batch 名（C119 覆盖 C077 不可恢复，全盘无 C119 前备份，不得声称恢复 421 passed）。
- 不得把「判据不可满足」建立在错误执行产物上（C077 真因执行器不管 server 生命周期；C122 真实启停 delta=0.125→PASS_CANDIDATE）；参数对比须真实切换留证（命令/PID/就绪探测/终止/顺序/switch log）。
- UAT 签字/日期本人填，AI 只备客观证据不代签；UAT-5 走 A 路径（复核模块级注入），补做用默认关闭 opt-in `--uat5-fault-expert CODE`。
- opt-in 开关纪律：默认关闭须零行为变化（对象/findings/退出码/报告/台账/门禁/账单全不变），显式启用须 fail-closed，审计工件标 `note_not_signature`。
- 门禁口径：性能限「本机单用户 CLI 章节级流水线」，兼容性限 Win11+Python3.13.14，可靠性以真实 kill 演练为准；整体门禁在独立签字与 CI run_id 回填前只能「有条件通过」。项目所有人签字≠独立第三方评审。
- 历史结论不回改（R-001、C119 `INPLACE_REFREEZE_CHAIN_BLOCKED` 保留，新结论另增条目）。CI 事实：仓库根 `D:/MoE-AI`，remote `https://github.com/wu5313/engine-iter-qa.git`，run_id 只认真实 API 结果。

## CI 与换行可移植性（C124/128/129）
- 三 job 失败均非引擎行为：Windows runner 不展开 `qa_*.py`（改 `shell: bash`）；`_common.py` 的 ENGINE 用 `QA_ENGINE` 覆盖；`--deselect` nodeid 以 rootdir 为基准用短形式。
- 处置：`conftest.py`（仅 `CI_PORTABLE_SUBSET=1` 生效）+ `c124_ci_portable_allowlist.json`（70 条哈希冻结防扩充换绿灯）+ `.gitattributes`。DEF-006 已关（用户指令，依据 5599610/318824b）。CI 绿仅代表「可移植子集通过」，70 项本机断言在 CI 跳过。
- 冻结哈希建在工作区字节是设计缺陷：仓库 blob 一律 LF、工作区 CRLF/LF 混合 → 权威工作区不得随意重克隆。哈希归一化与全链重冻被否决（C128，会使 30—40 份报告脱钩，逻辑不可执行）。替代 `eol_hash.py`（sha256_raw/sha256_lf/frozen_match）；自 C128 新判据冻结须 `sha256_lf`+`eol_policy=lf_normalized`，比对仓库文本一律 sha256_lf。
- 回填 green run_id 不写进判据（死循环），只落 FROZEN/变更登记表。禁止本机实测数量写成跨环境断言（C128 本机 34 vs 纯净克隆 33）。403 时用 `git -c core.autocrlf=false clone --depth 1`+`CI_PORTABLE_SUBSET=1 PYTHONUTF8=1` 复现。

## MoE 路由与接线真实边界（C125—C130）
- **C130 ON/OFF 单变量对照**（30 章同章/台账/config，仅 `--route-off`）：171 vs 136(+35)、critical 110 vs 110(增量0)、耗时+4.4s(+2.4%)、报告+28.5%、指导包 34 vs 0。35 增量中 34 条语义层 info 占位+1 条 E9 第56章 CP001 warning → 正文级可核验增量 0。裁决 `ROUTING_MARGINAL_RULE_LAYER_ONLY`；性质说明不改判、分类规则不得事后调整。
- `--route-off` 是实验 opt-in（store_true、缺省 False、零行为变化），不得当生产降级或写进 config。「路由命中章数」≠「新增专家章数」（C130 22 命中/21 新增，第45章空转）。
- 模型层 MoE 是空配置：`model_tiers` 三项全空、`model_router.py` 未接主链；workbuddy 模式「MoE」指专家任务包非模型。「多模型热备已生效」不成立。
- 路由 17 组覆盖 E1—E11+G1—G4，无死专家无悬空；E1 唯一无路由增益但有 finding 故保留。字面关键词匹配有「词表过宽致规则空转」失效模式（C053/054）。
- 基线以 config 为准：`baseline_experts=[E1,E2,E4,E5]`（C100 把 E11 降为按需路由，保留第17组场景）。「已实现」≠「已接入」：`wired_to_main_chain` 需主链实际调用，仅 import 属死导入（qa_c125/c126 守护）。
- 不为无数据诊断接线：`arc_profile`/`economic_feedback` 全项目 absent 只永久 not_available；`sentence_rhythm_profile` 只诊断不自动启用（C086）；`path_resolver` 切换会破坏 criteria_hash 链。
- M14 五关口已契约化（C127）：G1 governance/G2 brief_freeze/G3 run_preflight/G4 gate+release_gate+report/G5 route_exec_closure+draft_state+review_queue；**RBAC 不实现**（本机单用户 CLI），不得宣称 M14 全达成。
- 专家边际审计口径有反向偏差（C129）：`audit_expert_contribution.py` 把「出现编号」计贡献（30 章 171 行中 36 行占位，剔后 E1=10/E5=4/E9=1，E4=30 夹具噪音，E2/E3/E6/E7/E10=0），不得用于降级/删除决策；用 `expert_marginal_audit.py`+`output/c129_expert_marginal/`。「未回填」≠「无能力」。
- `BEAT_CATEGORIES` 6 类而通用 config 只 4 类，「转折」无消费，C129 起 `unconsumed_beat_categories()` stderr 告警。`routed` 缺省极性：读者仅 E2/E3/E11，生产 `run_pipeline.py:203` 恒显式写入，C129 归一 E3 缺省 True（qa_c129 第5测）。`gen_expert` 只取首个命中规则（`gate.py:74`），同章多命中依赖规则排列（顺序依赖边界）。

## L1 语义回填探针（C131—C134，结论）
- 1B 直出否（C131 INVALID）：截断0.4545>0.20、自洽 0/33、证据严格 0/18；病因与预算无关。7B（C133 INVALID，V4 32/33）、加 minLength 后（C134 `L1_EVIDENCE_WEAK` 首个 L1 裁决、五门全过、V4 33/33）可核验证据绝对条数 28→28 不变，「约束只改变说多少、不改变说得准不准」，schema 路已到头。
- 可复用口径铁律：格式合法≠语义合法（跨字段约束须写 schema）；证据命中设≥8字+台账正则且占位符判定优先；抽样门不替代全量比对；剔除日志字段=毁可审计性；ollama `const`+minItems/maxItems、`anyOf` 真执行而 **`allOf` 静默不执行（禁用）**；自洽率须双口径并报分母；耗时因 prompt 缓存不可用于 A/B。C132 结论不再调参，下一步换模型基线或改任务形态。
- 本机口径漂移：`.workbuddy/qa` 现 622 收集→612 passed/9 skipped/1 failed（test_d47_c043_crosswork 冻结516章 vs 外部语料2500章，与本变更号零因果，CI 已 deselect）；旧「578 passed/0 failed」不再复现，此后一律报三段读数（.workbuddy/qa 在仓库根跑、engine_iter qa_*.py、python -m bandit）并注明失败归属。

## C135 闭环审计与本地探针收口（结论）
- **本地模型测试线 STOP**：C134 已证 minLength 真被强制、V4 33/33、格式 1.0，但可核验证据绝对条数 28→28 三轮不动，schema 路到头；重启须模型升级／本机升级／任务形态改变并另立判据，不得复用本轮读数背书。
- **C135 四类缺陷只读审计裁决 `OPEN_DEFECT`**（五门全过但有不属已登记边界的真缺陷，不伪造绿灯）：A config 键 160/160、死参 0；B 候选 26 全归类（运行时注入 8/非配置对象 18）、疑似缺陷 0；C 17 组规则结构全过、33 包质检正文零命中 8 组；D CLI 13 项全消费、k8 未传递 2 键。
- 真缺陷 5 条须另立变更号修：第 9/11/13 组规则用元叙述词（铺垫伏笔/日常过渡/人设行为逻辑）致正文零命中；`temporal_enabled` 开关全生产闭包零消费（设 false 无行为变化）；`transition_enabled` 为 k8 冗余副本（原始 `transition.enabled` 已在 run_pipeline.py:753 消费）。另 5 组零命中属样本未覆盖。
- **审计口径铁律**：规则命中量在判据指定语料上（C135 是 33 包质检任务包只取 `## 正文`，不是 30 章正文）；k8 消费只认 `k8_config.load()` 返回值真实键读取（含直读 `load()["key"]`），不得按「任意同名字符串」判假绿；`genre_profile.build()` 等工厂返回值归 non_config_object，不是 param_unresolved。装置三版留痕而判据 hash 一字未改。
- 同变更号两条独立线：`qa_c135.py` 守章级节奏探针、`qa_c135_closure.py` 守闭环审计，互不覆盖。

## C139 专家一致性与 G 采样修复
- 判据 `c139_expert_generation_consistency_criteria.json`（`5c7c2063…`/`sha256_lf 5d8a8eca…`）冻结，裁决 `EXPERT_GEN_CONSISTENCY_CLOSED`。E7 tier `rule+llm`→`llm` 对齐 LLMOnlyExpert（`tier_for()` 对两者等价 standard，零行为）；新增只读 `expert_contract_audit()`（规则层认 `append(Finding(`，语义层认 `.enhance(`，排除 LLMOnlyExpert 占位 Finding），11 专家三对全一致。
- **一致性口径**：设计-运行时能力一致 ≠ 把 rule+llm 降级为 rule；workbuddy 模式语义层只产 `info_task_pack`，如实标注，不把任务包写成已判定（C136 未回填≠无能力，禁止据此降级专家）。
- **G1-G4 rubric v1 空传递**：四组三候选总分恒 5.000、恒选候选1、seed 无效、example_source 空键。v2 只评候选间可区分项（example_context_fit 2字片段命中 + strategy_scene_match 以 STRATEGY_SCENE 常量），cast/outline 仅展示不计 total；example_source 真读 ledger/project_rules.json 的 generation_examples[G*]，非空覆盖、空/缺失回退 builtin 记 source_used；CandidateList(list 子类) 保兼容。同分显式标注「非质量择优」。
- 回归 engine_iter 668 passed / bandit 0/0 / 内置 QA 612/9/1（已知 2500≠516 漂移）；qa_c139 10 测含四套历史守卫复跑。

## C138 路由词表语义纠偏（用户质询触发）
- **词表功能是路由调度触发器**（`gate.py:58-92`），输入章纲+正文开头，命中只决定激活专家与生成专家，**不产生 finding、不评价正文**；命中是必要非充分条件，零命中亦不必然是规则空转。
- C135 判据只量 `## 正文` 单通道 + C130 章纲为空 → 双重排除词表设计输入通道；C137 用高频字（原来/寻常/从来）提命中 0→7/21/14 是靠词频非语义，属错误归因。C138 已三组逐字回退、保留 k8 两条修复；裁决 `ROUTE_SEMANTICS_CORRECTED`，判据 `2a63a77f…`/`sha256_lf ceab72e3…`。
- **举一反三 17 组分类**：叙事事件 6／节拍标签 4／元叙述 2／分析术语 2／混合 3。E4 真能力在 foreshadow.csv、E6 在 character.csv、E9 在 cp.csv，路由词表仅辅助信号；`when_category` 组（8/9/14/16）走 `beat_vocabulary` 项目覆盖，机制正确。第 11 组「日常=字面 when_contains」是 C129 已登记结构缺陷，C138 只恢复语域不改结构，正解须另立变更号改 `when_category=日常`。
- **历史守卫纪律推广**：回退词面后 `qa_c137.py` test_03/04 改读 C137 产物自身 `words`/`before_words`，不读当前 config；历史产物/判据字节不变。禁止拿改后代码比历史产物（跨版本比较≠确定性失败）。

## C137 缺陷修复（5 条）
- 用户授权修复后另立 C137-ITER（判据改动前冻结，`sha256_lf` 写守卫常量避免自引用）。三组元叙述词（第 9/11/13 组）改为正文可观察词面，33 包命中 0→7/21/14；`temporal_enabled` 在 `auto_retrieve()` 真实消费（false 显式禁用图路）；`transition_enabled` 冗余键删除（k8 输出 16→15）。
- **冻结链纪律**：47 份判据 0 份冻结 config 哈希/词表，改规则词表不使历史判据脱钩；但 C135 历史产物必须字节不变，改前 config + k8_config + run_pipeline 快照入隔离目录，历史守卫用快照沙箱复现，禁止拿改后代码比历史产物（跨版本比较≠确定性失败）。
- **守门口径**：config「160 键」按 `config_check.audit()`（排除 `_note`），朴素展开计数会假失败；「旧键删除」只在 AST 层查 return Dict 键，注释提及不算残留。
- 只修结构与语域，不宣称路由边际提升（C130≈0）或贡献度结论（C136 搁浅）；命中是必要非充分条件。

## 数据源洁净度（用户终裁，2026-12-06）
- 灯下无谱、九州剑台、魔都风少、雨夜来信、绝世武神逆向工程**均为 AI 生成**，一律不得用于「无 AI 污染」贡献度审计；`ledger_dengxia/foreshadow.csv` 虽配套也不采用。
- **不得自行筛选/推断数据源来源**：需要人工数据必须由用户提供并声明来源（作者/创作时间/非 AI）。用户已选「提供现成人工台账」路径。
- 完本小说+机械切章只解决正文来源，不解决台账配套；「30噪音」根因是台账错配（demo 言情台账 vs 玄幻正文），非正文 AI。C087《遮天》本就是辰东人类完本，无需再换正文源。
