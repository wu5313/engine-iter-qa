# MoE-K8AI（engine）A/2.0 使用说明

> 零第三方依赖，Python 3.8+ 标准库可跑。不训练、不微调。规则专家确定性执行；语义检查以任务包交 WorkBuddy 会话大模型。
> 固化基线见 `FROZEN.md`。A/1.3→A/2.0 融合见变更登记表 C008。

## A/2.0 前沿融合模块（零依赖等价实现）

建议书三项前沿技术依赖训练/图库，与本项目硬约束冲突。A/2.0 只融合其**架构思想**，
不照搬技术依赖：IS-CoT→反思编排（外部近似、非内生）；LongWriter-Zero→复合奖励判据；
NWM→类型化时序图 + 查询条件混合检索。向量检索**不引入向量库**——真正的代价在
embedding 生成与索引运维，而 `semantic_vector.py` 用字符 n-gram TF-IDF + 余弦（与
`voice.py` 同口径）提供候选召回，零经济投入。**明确边界：这不是语义 embedding，
同义改写召回不到；语义判定仍交会话大模型。**

```bash
# 零依赖语义向量 + 三路混合检索（BM25 / 向量 / 图谱），RRF 融合
python semantic_vector.py build --body-dir <正文目录> --out vec.json
python hybrid_retrieval.py build --body-dir <正文目录> --out bm25.json
python hybrid_retrieval.py query --index vec.json --bm25-index bm25.json \
    --query "剑光生死斗" --chapter 8 --intent action --kg <temporal_kg.json>
# 时序知识图谱：valid_at/invalid_at + chapter-safe 查询 + 角色知识边界
python temporal_kg.py init --out kg.json
python temporal_kg.py import --kg kg.json --ledger-dir <台账目录>
python temporal_kg.py query --kg kg.json --chapter 30 --subject CHR001
python temporal_kg.py boundary --kg kg.json --chapter 30 --subject CHR001
# 场景级过渡约束 / Override 合同
python transition.py demo
python transition.py check --scenes scenes.json --ledger-dir <台账>
python override_ledger.py add --ledger-dir <台账> --rule CFG-001 --new "新规则" \
    --chapter 120 --approver 主编 --evidence "卷纲第4章"
python override_ledger.py check --ledger-dir <台账> --chapter 130
python k8_config.py    # A/2.0 配置加载自检
# A/2.1 分布式语义诊断（Q1：能测语义相似度，不自动扩展）
python distributional_semantic.py build --body-dir <正文> --entity-names "沈渡,苏挽" --out dist.json
python distributional_semantic.py similarity --index dist.json --word-a "站起" --word-b "坐起"
```

### 三路检索自动生效（A/2.1）

`run_pipeline.py` 每次运行自动执行三路检索，不依赖 `--pack-out` 开关：
- 写第 N 章**只召回章号 < N 的内容**（chapter-safe，杜绝自动剧透）；
- 命中结果作为「相关前文定位」节注入上下文包，只给定位不给全文；
- 索引缓存在 `<out>/_k8_index/`，正文文件数变化自动重建；
- 检索失败或无正文目录时终端显式标注，**不静默跳过**。

**Q1 同义改写结论**：真神经网络 embedding 需模型/API，违反零投入；可零依赖做
**分布假说语义诊断**（`distributional_semantic.py`，实测 站起↔坐起=0.87），
但中文 2-gram 无分词会产生跨边界伪词（短炉/下炉），自动语义扩展被噪声污染，
故 `expand_query()` fail-closed 返回空。真正可行的同义改写靠会话大模型查询改写。

**Q2 图谱语义匹配结论**：图谱路支持字面重合 + 规则同义词（`auto_boundary.SYNONYM_GROUPS`）
双通道加权（字面 1.0 / 语义 0.7）。实测查"死"经同义词命中"殁"事件，禁用同义词表则零命中。
字面重合精确率高、语义匹配召回率高——**两者互补而非二选一**，故加权融合并标注 match_kind。

## 架构

```
事前控制  preflight.py / governance.py  → 五层契约 / 批次对齐 / 变更门禁
                    ↓
章生产    run_pipeline.py（调度器）
            ├─ gate.py          门控路由（规则引擎，确定性可审计）
            ├─ experts.py       11 专家：基线 E1/E2/E4/E5/E11 + 路由 E3/E6/E7/E8/E9/E10
            ├─ ledger.py        8 张台账总线（共享表征 + 剧透锁）
            ├─ llm.py           模型适配层（workbuddy 任务包 / api 兼容端点）
            ├─ report.py        报告合并 → 拦截判定（critical → 退出码 2）
            └─ context_pack.py  T13 上下文包（缓存友好排列 + 出场人物过滤）
辅助工具  naming_tool.py（专名补登 + 人物卡草稿）/ run_eval.py（两套回归题库）
```

## 快速开始

```bash
cd engine   # 在仓库根目录执行；README 位于 engine/
python run_pipeline.py --chapter demo/chapter.md --outline demo/outline.md --chapter-no 8 --ledger-dir demo/ledger --pack-out
# 退出码 0=通过；2=存在拦截项（demo 章预期为 2）
```

演示章预埋坑点全部命中：状态矛盾、时间算术、伏笔超期与到期、禁词超标、表外专名。

## 新书开书流程

```bash
# 0. 初始化（必做）：建骨架 + 8 张空台账 + 项目身份标识
python init_project.py --project "D:/作品/新书" --name "书名"

# 1. 写完 L0 总案 / L1 设定圣经 / L2 总纲卷纲后
python preflight.py --project <小说目录> --mode openbook   # 零拦截才拆章卡

# 2. 每张章卡落笔前（T6 十一项填满）
python preflight.py --project <小说目录> --mode batch

# 3. 正文生产
python run_pipeline.py --chapter 章.md --outline 章纲.md --chapter-no N --pack-out

# 4. 每批章完稿后
python naming_tool.py --body-dir <正文目录> --ledger-dir <台账目录> --chapters 起始-结束
python naming_tool.py --char-draft drafts.json
python naming_tool.py --apply-characters --draft-file drafts.json

# 5. 每周回归
python run_eval.py --mode check
python run_eval.py --mode check --set eval/eval_char_set.json
```

新书须显式指定 `--ledger-dir`，或改 `config.novel.ledger_dir`；**默认留空，不回落到任何旧项目台账**——防止把其他作品的人物卡/状态带进新书造成双向污染。

## 核心概念

| 概念 | 说明 |
|---|---|
| 基线专家 | E1/E2/E4/E5/E11 每章必跑，漏检即事故，永不路由化（E11 自 C059 进基线，见 FROZEN 第六十四节） |
| 路由专家 | 仅在关键词命中时激活，防止专家膨胀与 token 浪费 |
| 剧透锁 | 行级可见性 + 字段级 GENERATION_DROP，谜底与私藏字段永不进生成上下文 |
| 五层辐射 | L0 总案 → L1 圣经 → L2 总纲卷纲 → L3 章卡 → L4 正文；向下合法，向上需门禁 |
| T0—T3 | 变更分级：补充 / 细化 / 修正 / 重设；T3 默认禁止 |
| 生成契约 | 章卡 ⑨字数分解 ⑩不许清单 ⑪节点保护，堵住字数不足与超出章卡 |
| 场景卡 | 每场景填目标/冲突/结果/信息增量/字数预算/删掉损失什么，与⑨字数分解对应 |
| 规划质量检查 | 支线汇入点、卷末状态衔接——有声明才检查，未采用模板的项目零误报 |

## 配置说明（config.json）

**分层结构**：通用层（`engine/config.json`）只放跨作品成立的规则；本书专有语汇与题材绑定规则写入项目层 `<项目>/04_台账/project_rules.json`。`init_project.py` 会自动生成项目规则模板。

- `baseline_experts`：每章必跑的基线专家（项目层不可覆盖）；
- `routing_rules`：关键词 → 专家的确定性门控表（项目层追加）；
- `quality_rules`：禁词（硬禁绝对上限 + 风格词每万字密度，默认 shadow）/ 段落长度（220 告警、355 拦截）/ 伏笔与 CP 窗口 / 状态冲突对（项目层可覆盖白名单键）；其中 `wordcount` 为组织级字数门禁，**项目层不可覆盖**；
- `context.inject_mode`：`relevant`（默认，出场人物过滤）或 `full`（全量注入）；
- `governance`：五层定义与变更分级；
- `model_tiers`：模型档位，切换 `api` 模式时使用。

**字数门禁（T6 第⑨项）**：章卡中写 `- **字数分解**：2000 字`、`2500-2700 字` 或 `3 场景 × 1000 字`；流水线读取章卡并按本章预算断言。低于下限或纯汉字占比低于 `han_min_ratio` → critical 拦截；高于上限 → warning；无章卡 = 功能未启用（仅提示，不进报告）；有章卡但缺本章预算 → fail-closed「检测不完整」。注水判据仍由 `repetition.py`/E1 承担，字数门禁只判字数。

**叙事节拍词汇项目化**：章卡的「本场节拍」是题材相关字段。引擎只认 6 个功能位（情绪回报/铺垫/群像/成长/转折/日常），具体用词写在 `project_rules.json` 的 `beat_vocabulary`。非空即覆盖该功能的通用默认词（偏玄幻爽文），不填才用默认词——避免悬疑书被「打脸」误路由到爽文专家。

```json
"beat_vocabulary": {
  "情绪回报": ["反转", "揭晓", "真凶"],
  "铺垫": ["暗线", "线索"],
  "群像": ["嫌疑人", "证人"]
}
```

换题材只改这个文件，不动引擎。运行时 `hit_log` 会标注命中来源是「本书词典」还是「通用默认」，可确认自己的词是否真生效。

合并逻辑见 `rules_loader.py`；运行时会打印「项目规则：已加载《书名》｜追加路由 N 组 ｜ 覆盖 N 项」。

## 模型选型框架

同标称 1M 窗口的不同模型在以下维度差异显著，按此矩阵实测后填入 `model_tiers`：

| 维度 | 测试方法 |
|---|---|
| 有效窗口 vs 标称 | 长文埋点检索测试 |
| 多跳推理 | 两跳事实链问答 |
| 指令跟随密度 | 20 条规则遵守率实测 |
| 中文 tokenizer 压缩率 | 同段文本 token 计数对比 |
| 成本 / 延迟 | 每章注入实测开销 |

## 文件清单

| 文件 | 职责 |
|---|---|
| config.json | 路由 / 专家 / 档位 / 质检 / 注入模式 / 治理参数 |
| gate.py | 门控路由（规则引擎） |
| experts.py | 11 个专家实现（含 E11 场景地图）+ 专名抽取共用口径 |
| ledger.py | 8 张台账读写 API + 剧透锁；`--table/--row/--strict` 单表追加 CLI |
| context_pack.py | 上下文包装配 + 出场人物过滤 |
| llm.py | WorkBuddy 任务包 / API 适配 |
| report.py | 报告合并 + 拦截判定 |
| run_pipeline.py | 章级 CLI 调度器 |
| governance.py | 五层契约 / 批次对齐 / 变更门禁 / 辐射同步 |
| preflight.py | 事前控制 CLI（openbook/batch/change/trace/graph/symbolic/voice） |
| naming_tool.py | 专名补登 + 人物卡草稿两步确认 |
| run_eval.py | 通用 8 题 + 人物 7 题回归题库 |
| id_registry.py | 统一 ID 体系（ID↔名称↔别名双向解析） |
| entity_linker.py | 实体链接：正文提及 → ID，修别名漏检 |
| alias_miner.py | 动态别名发现（设定声明/引出句式/姓称谓/共现，分级登记） |
| migrate_ids.py | 旧台账补 ID 列并同步 id_map |
| version_tool.py | 单章/单台账快照、diff、回退 |
| retrieval.py | 原文检索（伏笔回收找埋设章措辞） |
| repetition.py | 重复表达检测（章内重复句 critical + 跨章高频短语 warning） |
| symbolic.py | 神经符号主动推理（时空矛盾/能力越级/物品凭空出现） |
| graph_plan.py | 图结构叙事规划检查（孤儿节点/不可达结局/支线/铺垫） |
| planner.py | 行动序列前置审查（Planner→Critic→Writer） |
| voice.py | 对白声音指纹（动态提取，查腔调趋同） |
| ledger_sync.py | 台账自动回写（出场/记忆点/伏笔回收，未过审不写） |
| outline_slice.py | 整册章卡按章切片（路由与上下文只看本章） |
| generation.py | 生成指导 G1—G4（战斗/情绪回报/铺垫/过渡） |
| config_check.py | 配置键有效性审计（查死参数） |
| wordcount.py | T6 第⑨项字数门禁（码点/纯汉字计数、预算解析、fail-closed） |
| gate.plan() | 在 gate.route() 之上产出调度计划（顺序/依赖/预算/降级/幂等） |
| moe_scheduler.py | MoE 调度总线：幂等、预算、成本代理、工单、派生缓存状态 |
| run_manifest.py | 章级任务状态与 hash 幂等（new/resume/duplicate） |
| context_budget.py | 上下文字符预算报告与降级阶梯（硬保护段 fail-closed） |
| cost_ledger.py | 按章/模块记录 API 精确 token、WorkBuddy 估算积分与金额 |
| memory_sync.py | 派生缓存 fresh/stale，禁止覆盖规范事实 |
| review_queue.py | 审校工单流转（open→confirmed/rejected/synced/closed）+ 误报样本 |
| branch_scope.py | 分支 ID 写入项目 + 非 main 运行缓存隔离 |
| model_baseline.py | 模型/prompt/检索/治理参数快照与变更检测 |
| ab_log.py | A/B 配置哈希、指标与决策日志 |
| dashboard.py | 从台账与运行产物生成文本化质量看板（过滤剧透） |
| snapshot_policy.py | 快照热库保留 + 冷库归档（只归档不删除） |
| inspection.py | 每日/每周巡检清单自动生成（风险编号映射） |
| branch_merge.py | 分支合并清单与人工确认留痕（不写规范事实） |
| inspection_archive.py | 巡检清单按日期归档；auto 模式周一同时生成周报（P3-1） |
| snapshot_restore.py | 冷库版本恢复到热库：预览→人工确认→备份当前版本（P3-2） |
| merge_regression.py | 把分支合并确认结论转成下一轮语义回归任务包（P3-3） |
| model_router.py | API 模式多通道热备与失败降级计划 |

## 可选能力

```bash
# 以下命令须先 cd 到 engine 目录（裸 python -c 导入依赖当前工作目录）
cd engine
# ID 体系：从现有台账引导建立映射
python -c "from id_registry import bootstrap_from_ledger; bootstrap_from_ledger('ledger_dengxia')"
# 旧台账补 ID 列（会改写表头，唯一会改台账的迁移动作）
python migrate_ids.py --ledger-dir ledger_dengxia --dry-run
python migrate_ids.py --ledger-dir ledger_dengxia
# 实体链接：看正文提及解析到哪些 ID
python entity_linker.py "吴砚说铁要烧透了，翟清霜在旁" ledger_dengxia
# 示例台账 id_map.csv 的别名字段为空，只演示标准名命中；别名匹配需先在真实项目台账登记别名
# 输出目录结构：
#   <out>/report_C008.md      质检报告（作者可读）
#   <out>/guide_C008_G1.md    生成指导（写正文时参考）
#   <out>/质检任务/task_*.md  语义检查任务包（检查者专用，可能含剧透）

# 章卡为整册文件时，流水线自动按 --chapter-no 切片，无需手工拆分
python run_pipeline.py --chapter 第0001章.md --outline 03_章卡_第1-80章.md \
    --chapter-no 1 --ledger-dir 04_台账
# 路由可达性 + 配置死参数审计（防止规则永不触发）
python preflight.py --project <小说目录> --mode routing
python config_check.py --quiet
# 对白声音指纹（查群像腔调趋同）
python preflight.py --project <小说目录> --mode voice
# 动态别名发现：只看候选 → 确认后自动登记 → 可整体撤销
python alias_miner.py --body-dir <正文> --doc-dir <项目根> --ledger-dir <台账>
python alias_miner.py ... --apply --min-confidence 0.9
python alias_miner.py --ledger-dir <台账> --revoke

# 版本控制：快照 → 修改 → diff → 回退
python version_tool.py snapshot --file 第0040章.md --label 改前
python version_tool.py diff --file 第0040章.md --a 001_改前
python version_tool.py rollback --file 第0040章.md --to 001_改前

# 原文检索：索引正文 → 回收时按表层提示找埋设章
python retrieval.py build --body-dir <正文目录> --out index.json
python retrieval.py recall --index index.json --hint "灯油旧语" --chapter 118

# 重复表达：章内检测随 E1 自动跑；跨章检测按需
python repetition.py corpus --body-dir <正文目录> --out report.md
# 白名单在项目级 config.json 的 repetition 段配置
```

# 前沿整合：符号推理 / 图规划 / 行动前置
```bash
python preflight.py --project <小说目录> --mode symbolic
python preflight.py --project <小说目录> --mode graph
python planner.py plan --card <章卡> --ledger-dir <台账> --out actions.json
python planner.py critique --actions actions.json --ledger-dir <台账>
```

前三项按规模启用；重复检测的章内部分已接入 E1、跨章部分按需跑。符号推理、图规划、动态大纲建议、E6 迭代检索按自动化优先原则处理——规则自动生成结论但不自动改文件。边界见 `FROZEN.md` 第十三节与十三·五节。

## 回归基线

通用题库 8 题、人物题库 7 题均 0 不一致；demo 章 **C030 起 9 发现 4 拦截**（原 8/3，R3 单句独立成段全局强制新增 1 条；早期误记为 7 发现）；剧透锁零泄漏；字数门禁在无章卡项目上不误伤基线。
变更流程与已知边界见 `FROZEN.md`。

## 风格守卫（A/2.2 完本逆向校准）

```bash
# 项目初始化时把完本实测分布写入 04_台账/style_profile.json
python -c "import json; print(json.load(open('config.json',encoding='utf-8'))['quality_rules']['style_guard'])"
# run_pipeline 第 3.45 段自动调用；章卡声明悬念/危机/反转且章末无 ！/？/…… → warning
# 句长/小句长 p50 偏离项目指纹 > tolerance(默认 0.35) → warning
# 指纹缺失只在 stderr 提示，不进报告——保持 demo 8 发现 / 3 拦截基线
```

`repetition.whitelist` 现已同时作用于章内（E1）与跨章：诗词、口号等有意复现按去标点后的句子精确匹配，不再被误判为 critical。项目层在 `<项目>/04_台账/project_rules.json` 的 `repetition.whitelist` 登记。

完本逆向工程实证见 `FROZEN.md` 第十八节；产物在 `原著小说/绝世武神_逆向工程/`（`_tools/` 可复跑，`_report/` 为结论）。

## 四题材并行与 AI 味守卫（A/2.3，C012）

一个 engine 服务四题材，但**一个题材必须一个项目目录 + 一份台账**，禁止共用：

```bash
python init_project.py --project "D:/书/都市" --name "都市书" --genre 都市
python init_project.py --project "D:/书/武侠" --name "武侠书" --genre 武侠
python init_project.py --project "D:/书/东方玄幻" --name "玄幻书" --genre 东方玄幻
python init_project.py --project "D:/书/言情" --name "言情书" --genre 言情
python genre_profile.py check --ledger-dir "D:/书/武侠/04_台账"
```

题材层位于通用层与项目层之间：通用 `config.json` → `04_台账/genre_profile.json` → `04_台账/project_rules.json`；项目显式词优先，题材预设兜底，路由只追加不替换。

AI 味治理用 Antislop 降级画像 + 番茄官方低质口径：

```bash
# 用真实已过审/人类基线稿 vs 被退回稿建画像
python slop_profile.py build --human <人类基线目录> --ai <被退回稿目录> \
  --genre 东方玄幻 --out <项目>/04_台账
# run_pipeline 第 3.46 段自动检测；存在 slop_profile.json 时才启用并落 AF 任务包
python ai_flavor_guard.py --chapter <正文> --ledger-dir <项目>/04_台账 --chapter-no 8 --out <输出目录>
```

检测项：套语超基线、句长节奏过于均匀、主题直说、模板连接词过密、梗概式写文、流水账、半句截断；语义任务包覆盖 StoryScope/WebNovelBench 8 维质量面板。**画像缺失只 stderr 提示，不进报告，不落任务包，保持 demo 8 发现 / 3 拦截基线。**

边界：只降风险，不判定作者身份，不保证平台过审；AF 任务包未回填不算已检查。官方规则与完整方案见 `原著小说/绝世武神_逆向工程/_report/四题材并行与AI味治理融合方案_20261202.md`。

## 生成闭环、状态、预算与评测面板（C013）

```bash
# 1) finding → 补丁任务（WorkBuddy 模式：会话模型按任务改稿）
python generation_loop.py analyze --draft <草稿> --card <章卡> \
  --chapter-no N --ledger-dir <台账> --out <输出目录>

# 2) 低风险句合并候选
python sentence_merge.py --draft <草稿> --ledger-dir <台账> --out candidates.json
python sentence_merge.py --draft <草稿> --ledger-dir <台账> --apply --select 0,2 --output <新草稿>

# 3) NstAgent 三栏叙事状态（chapter-safe）
python narrative_state.py init --ledger-dir <台账> --genre 武侠 --book 书名
python narrative_state.py add --ledger-dir <台账> --kind characters --json '{"姓名":"甲","created_at":1,"当前状态":"在场"}'
python narrative_state.py query --ledger-dir <台账> --chapter 8
# 状态文件存在时 run_pipeline 的 context_pack 自动注入「叙事状态（NstAgent 三栏，chapter-safe）」

# 4) Plan-and-Write 场景预算 v3 / 钩子前置
python scene_budget.py template --chapter-no 8 --chars 2500 --scenes 4 --hook 悬念 --sentence-p50 29
python scene_budget.py check --card <章卡> --chapter-no 8 --ledger-dir <台账>

# 5) WebNovelBench 式项目内百分位面板（确定性代理）
python webnovel_panel.py build --corpus <同类正文目录> --out reference.json --genre 都市
python webnovel_panel.py score --chapter <草稿> --reference reference.json --chapter-no N
```

`generation_loop.run_rounds(patcher=...)` 支持程序化 3 轮闭环；不满足即判失败，不机械追加固定收束句。`webnovel_panel` 是确定性代理面板，语义维度仍由 AF 任务包回填。

## 章卡六要素与 v3 控制要素（C014）

章卡核心六要素：目标 / 冲突 / 信息增量 / 情绪曲线 / 章末钩子 / 字数与场景。  
v3 增加三项有真实消费者的控制要素：场景预算v3 / 未结义务 / 反AI味约束。出场人物、不许清单、节点保护、本场节拍仍由系统兜底。

```bash
python card_v3.py template --chapter-no 8 --chars 2500 --hook 悬念 --sentence-p50 29
python card_v3.py check --card <章卡> --chapter-no 8 --ledger-dir <台账>
python card_v3.py check --card <章卡> --chapter-no 8 --ledger-dir <台账> --strict
python narrative_state.py import-card --card <章卡> --chapter 8 --ledger-dir <台账>
```

默认 `check` 只查六要素，保既有 preflight 基线；`--strict` 才要求三项控制要素。  
详细裁决见 `原著小说/绝世武神_逆向工程/_report/章卡要素审计与v3规范_20261202.md`。

## MoE 调度总线与 P0 资源层（C015）

`run_pipeline.py` 每次章级运行自动调用 `moe_scheduler`：相同输入重复运行判 duplicate，不重复生成；输入变化会覆盖旧任务记录并留痕。调度只管资源与状态，不执行专家、不改正文、不自动调用模型。

```bash
# 只看调度计划
python moe_scheduler.py plan --chapter <正文> --outline <章纲> --chapter-no 8 --ledger-dir <台账>
# 登记运行（幂等/预算/成本账本）
python moe_scheduler.py start --chapter <正文> --chapter-no 8 --ledger-dir <台账> --out <输出目录>
# 查看状态与工单
python moe_scheduler.py status --out <输出目录> --chapter-no 8
python review_queue.py summary --out <输出目录> --chapter-no 8
```

调度产物均在 `<out>/`：`run_manifest.json`、`cost_ledger.csv`、`memory_sync.csv`、`review_queue.csv`。成本是字符代理口径，不是 token 账单；硬保护段超限会生成 SCHED critical finding 并 HOLD。详细边界见 `FROZEN.md` 第二十二节。

## P1 治理闭环（C016）

P1 把 P0 的状态登记升级为可执行闭环：派生缓存可刷新、误报可沉淀、分支可隔离、模型配置可锁定、质量可文本化巡检。

```bash
# 派生缓存：查看刷新清单 → 真实重建 BM25/向量/时序 KG
python memory_sync.py plan --out <输出目录> --chapter-no 8
python memory_sync.py apply --out <输出目录> --body-dir <正文目录> --ledger-dir <台账> --derived-dir <输出目录>/_derived

# 误报样本：驳回必须写理由，样本自动落 false_positive_samples.csv
python review_queue.py transition --out <输出目录> --issue-id <ID> --status rejected --decision "这是合理反转"
python review_queue.py whitelist --out <输出目录>

# 分支隔离
python branch_scope.py create --project <项目根> --branch trial --chapter 8
python branch_scope.py scope --project <项目根> --out <输出目录>

# 模型基线与 A/B
python model_baseline.py snapshot --config config.json --out <输出目录> --name base
python model_baseline.py check --config config.json --out <输出目录>
python ab_log.py summary --out <输出目录>

# 文本看板（自动过滤 hidden/meta）
python dashboard.py --ledger-dir <台账> --out <输出目录> --chapter-no 8
```

非 main 分支的运行缓存自动落到 `<out>/branches/<branch_id>/`；main 分支路径不变。模型基线变更后调度会阻断并列出变更配置段。详细边界见 `FROZEN.md` 第二十三节。

## P2 运维闭环（C017）

```bash
# 快照冷热归档：先预览，再显式执行；只归档不删除
python snapshot_policy.py plan --root <项目根> --keep-recent 3
python snapshot_policy.py archive --root <项目根> --apply
python snapshot_policy.py stats --root <项目根>

# 每日/每周巡检清单
python inspection.py --out <输出目录> --ledger-dir <台账> --period daily --project-root <项目根>
python inspection.py --out <输出目录> --ledger-dir <台账> --period weekly --project-root <项目根>

# 分支合并清单（只生成，不写台账）
python branch_merge.py plan --project <项目根> --branch trial --out <输出目录>
python branch_merge.py confirm --project <项目根> --branch trial --out <输出目录> --decisions <确认JSON>

# 多模型热备与精确 token 账本（仅 API 模式）
python model_router.py plan --tier standard
python ab_log.py summary --out <输出目录>
```

`cost_ledger.csv` 在 API 返回 usage 时记录 `prompt_tokens` / `completion_tokens` / `total_tokens` / `cost_estimate`；价格未配置时金额为 0，不伪造账单。可视化后台与 epub 导出未启动，原因是 P2 要求数据质量稳定且有明确需求后再做。详细边界见 `FROZEN.md` 第二十四节。

## WorkBuddy + API 合并账单（C018）

运行产物目录下统一生成 `cost_ledger.csv` 与 `cost_report.md`。API 有 usage 记精确 token；无 usage 标 `usage_not_reported`、金额 0。WorkBuddy 按积分扣费，但无真实 token/积分回传：按 chars/token 估代理 token，再按 `credits_per_1k_tokens` 估积分，乘 `cny_per_credit` 折金额，标 `status=proxy`，不冒充平台账单。

```bash
# 运行后自动生成报告（章级流水线已自动记账；也可手动重生成）
python cost_ledger.py report --out <输出目录>
python cost_ledger.py summary --out <输出目录> --chapter-no 8

# WorkBuddy 回填结论记账：结论命名 task_C008_E3.result.md，与任务包同目录
python llm.py billing-results --out <输出目录>
# 按章过滤
python llm.py billing-results --out <输出目录> --chapter-no 8
```

配置 `engine/config.json` 的 `workbuddy_billing`：

```json
{
  "enabled": true,
  "currency": "CNY",
  "cny_per_credit": 0.05,
  "credits_per_1k_tokens": 1.0,
  "prompt_chars_per_token": 1.5,
  "completion_chars_per_token": 1.5,
  "result_suffix": ".result.md"
}
```

`cny_per_credit=0.05` 来自购买口径 10 元 200 积分。`credits_per_1k_tokens` 是「每千代理 token 估多少积分」的校准系数，默认 1.0；若平台实际扣积分比例不同，改这个值即可。设为 0 时只记 token 用量、金额显示 0。回填结论按文件名+内容 hash 幂等，重复扫描不会重复计费。当前唯一接入目录为 `D:\MoE-AI\engine`；旧副本 `D:\Workbuddy\写作库\engine` 不再维护。详细边界见 `FROZEN.md` 第二十五节。

## P3 本地闭环（C019）

```bash
# P3-1：巡检日报/周报归档。auto 每天生成 daily，周一同时生成 weekly
python inspection_archive.py auto --out <运行目录> \
  --archive-root <归档目录> --project-root <项目根> [--ledger-dir <台账>]
# 只生成某一周期
python inspection_archive.py run --period weekly --out <运行目录> --archive-root <归档目录>

# P3-2：冷库恢复。先 plan，再显式 --apply；恢复前自动备份当前热库文件
python snapshot_restore.py plan --cold-root <冷库目录> --name 001_manual.txt
python snapshot_restore.py restore --cold-root <冷库目录> \
  --name 001_manual.txt --apply --backup-dir <备份目录>

# P3-3：分支合并后语义回归包（需先 branch_merge confirm）
python merge_regression.py --project <项目根> --branch trial \
  --out <运行目录> --chapter-no 8
```

已创建定时自动化「P3 巡检日报与周报归档」：每天 09:00 执行 `auto`，周一自动追加周报。恢复工具只复制不删除冷库副本，且必须 `--apply` 才写；合并回归包落 `<out>/质检任务/`，不自动执行模型、不写八表事实。P3-4 真实 API 回归需先配置端点；P3-5 可视化/epub 需用户明确需求。详细边界见 `FROZEN.md` 第二十六节。

## 豪门言情跨题材复测与项目层校准（C020）

独立项目：`D:/MoE-AI/原著小说/豪门宠婚_逆向工程/`。源语料只读，输出分为 `_tools/`（脚本）、`_data/`（逆向数据、回放运行、重写样本）、`_report/`（勘探与对照报告）。

```text
_tools/explore_corpus.py   只读勘探：编码、章节行、水印段、重复正文
_tools/reverse_parse.py    去标题 hash 去重，分配规范章号，生成实体/卷/风格指纹
_tools/build_project.py    初始化言情项目、516 份正文、52 份章卡、6 个分析卷与八表台账
_tools/replay_all.py       516 章全量确定性回放（每次独立时间戳目录）
_tools/sample_rewrite.py   生成 5 章分层重写输入，只给章卡与风格指纹
_tools/compare_rewrite.py  量化对照并生成抽样重写对照报告
```

跨题材规则不要写回通用 `config.json`。题材语汇与密度阈值写在项目 `04_台账/project_rules.json`；本项目的言情校准为：

```json
{
  "quality_rules": {
    "ban_words": {},
    "ban_words_density": {
      "仿佛": { "warn": 15.24, "critical": 20.77 },
      "似乎": { "warn": 14.66, "critical": 20.0 },
      "瞬间": { "warn": 30.38, "critical": 41.43 },
      "一丝": { "warn": 14.17, "critical": 19.32 },
      "显然": { "warn": 10.33, "critical": 14.09 },
      "刹那": { "warn": 5.03, "critical": 6.86 }
    },
    "density_enforce": false,
    "density_note": "warn/critical 由本书语料 p99×1.1/p99×1.5 实测校准，非通用玄幻阈值"
  }
}
```

引擎侧只改通用契约：`rules_loader.OVERRIDABLE` 允许项目覆盖密度配置；`experts` 报告使用项目 `density_note`；`scene_budget` 默认信号补 `"收束": "。"`；`sentence_merge` 允许同一段引号内部短句合并。语料重复按去标题正文 hash 处理，原始章号保留在元数据，正文文件只用规范章号命名。详细实测与边界见 `FROZEN.md` 第二十七节。

实测：516 章回放 0 critical、字数门禁 516/516、语义任务包 2170 个；5 章重写长度比均值 0.999、钩子一致率 100%，但句长比仍为 0.515（句合并后 0.547）、字数门禁 0/5。回归：pytest 382 passed + 170 subtests；unittest 346 OK；config 138 键 0 死参；demo 8 发现 / 3 拦截不变。

## 未关闭边界的三项本地闭环（C021）

```bash
# 1) 章长预算区间化已写入章卡；重建项目时由 build_project.py 自动按 ±8.9% 生成
# 2) 构建 AI 味画像：人类侧只取 516 个规范章文件，AI 侧排除 *.merged.md
python slop_profile.py build --human <项目>/03_正文 --ai <项目>/_data/rewrite_outputs \
  --genre 言情 --out <项目>/04_台账
# 3) 句长补丁回路：analyze 落任务，改稿后再 analyze 复测
python generation_loop.py analyze --draft <草稿> --card <章卡> \
  --chapter-no 1 --ledger-dir <项目>/04_台账 --out <输出目录>
```

`slop_profile.py` 的目录读取会递归收 `.md`，所以本项目构建时必须只传规范章正文目录并排除旧标题副本，否则人类基线会双倍计入。画像加载后 AI 味守卫输出 warning（shadow），不新增 critical。句合并已修复右引号被切开的问题；`generation_loop` 跳过 Markdown 标题。

C021 实测：字数门禁 5/5；slop 画像短语 60/句首 30/句尾 30，句长 CV 0.799→0.932；516 章回放 0 critical、warning 706；5 章句长比 0.515→0.559，仍未完全达标。回归：pytest 383 passed + 170 subtests；unittest 347 OK；config 138 键 0 死参；demo 8 发现 / HOLD / exit=2。详细边界见 `FROZEN.md` 第二十八节。

### 本地 3B 语义回填（C022，实验脚本，非引擎能力）

只在项目 `_tools/` 下，engine 零改动。前置：Ollama 已安装并 `ollama pull qwen2.5:3b`（本机 CPU 推理）。

```bash
# 1) 小样验证（2 包，约 2 分钟）
python "D:/MoE-AI/原著小说/豪门宠婚_逆向工程/_tools/semantic_ab_run.py" --limit 2
# 2) 完整 20 包（约 25 分钟）
python "D:/MoE-AI/原著小说/豪门宠婚_逆向工程/_tools/semantic_ab_run.py"
# 3) 只重跑 invalid_json/空响应，原结果备份为 .fail.md
python ".../semantic_ab_run.py" --retry-failed
# 4) A/B 汇总（证据命中率 + 四门禁 + 双时延口径）
python ".../semantic_ab_report.py"
```

关键设计：输入净化（剔除章卡切片，只留正文）→ JSON mode 解码层约束 → evidence 正反例 prompt → 空响应 fail-closed → `--retry-failed`。**最终裁决 `backup_only`**：20/20 JSON 合法，但证据来自正文仅 28.3%（<80% 门禁），68.76s/包（批处理达标、实时不达标）。本地 3B 可作离线格式验证与备份，**不能替代 WorkBuddy 会话回填**；本地模型不消耗积分，机会成本折算只作对照。禁止对本地结果调用 `llm.py billing-results`（会把本地模型错记为 WorkBuddy 积分账）。详见 `FROZEN.md` 第二十九节。

### 核显与 anchor 检索（C023）

```bash
# 核显加速：Ollama 默认丢弃核显，必须显式开启
export OLLAMA_IGPU_ENABLE=1
ollama serve
ollama ps                      # PROCESSOR 应为 100% GPU

# anchor 检索实验（失败，仅作记录，不推荐用于生产）
python ".../semantic_ab_run.py" --evidence-mode ref --out-suffix .ref
python ".../semantic_ref_report.py"
```

核显实测仅比 CPU 快 1.118×（17.39→19.45 tok/s），不是质变。anchor 模式让模型输出关键词、代码定位证据，但 3B 稳定输出维度标签而非正文原词，全量命中率仅 6.45%（比旧模式 28.3% 更差），且出现"同一人名 anchor 被 8 项复用"的虚假命中。**结论：anchor 模式否决，本地 3B 维持 `backup_only`**；fail-closed 正确拒绝伪造引文。路由专家包无正文段时脚本显式跳过（其证据应引用台账行）。详见 `FROZEN.md` 第三十节。

### 三模型边际能力与正向测试（C024）

```bash
# 每轮只加载一个模型，跑前卸载旧模型
export OLLAMA_HOST=127.0.0.1:11434
for m in $(ollama ps | tail -n +2 | awk '{print $1}'); do ollama stop "$m"; done

# 控制变量：严格 JSON / 原生 JSON / 无干预 / 温度 0
python ".../semantic_ab_run.py" --model qwen2.5:3b --constraint strict --api openai
python ".../semantic_ab_run.py" --model qwen2.5:3b --constraint strict --api native
python ".../semantic_ab_run.py" --model qwen2.5:3b --constraint natural
python ".../semantic_ab_run.py" --model qwen2.5:3b --temperature 0

# 正向测试：章卡 → 生成稿 → 引擎任务包 → 本地回填
python ".../forward_test.py"
python ".../semantic_ab_run.py" \
  --manifest <项目>/_data/forward_test/af_manifest.json \
  --model qwen2.5:7b --constraint strict \
  --out-dir <项目>/_data/forward_test/results_7b
python ".../semantic_model_compare.py" --runs-json <...>/model_compare_runs_control.json
```

逆向 20 包：3B strict 55.5% 证据命中、7B 71.7%，均未过 80%；Qwen3-4B/8B 因思考开销与空响应不适合批量回填。控制变量证明：无干预 18.9%、原生 JSON 50.9%、温度 0 为 51.3%，均不突破；`strict2` 规则修正反而使 7B 退化为近乎全 info。**正向 5 包**：3B 20/40（50%），7B 18/18（100%）且耗时更低、token 仅 34%，7B 列为本地回填候选（小样，未外推）。`qwen2.5:7b` 即官方 Qwen2.5-7B-Instruct 量化版，不存在另需拉取的「小说对话专用」版本。详见 `FROZEN.md` 第三十一节与 `_data/forward_test/forward_report.md`。

### 在线模型质量达标边际能力基线（C025）

```bash
# 内置在线代理：环境变量由 WorkBuddy 运行时提供，缺任一即 fail-closed
python ".../online_ab_run.py" \
  --manifest <项目>/_data/forward_test/af_manifest.json \
  --run-tag online_forward5_base --constraint strict --out-suffix .array
python ".../online_ab_run.py" \
  --manifest <项目>/_data/semantic_ab/sample_manifest.json \
  --run-tag online_reverse20_priority --constraint strict \
  --system-variant priority --out-suffix .online

# 统一汇总：按 manifest 重算质量，不采信运行汇总自报
python ".../online_baseline_report.py"
```

实测：在线会话推理模型正向 5 包 5/5 合法、40/40 证据（100%）、8 发现/包；逆向困难 3 包 3/3 合法、24/24 证据（100%）。本地 7B 正向达标、逆向 71.7% 未达标；本地 3B 与内置在线代理均未达标。内置代理 30 次调用 `usage.credit` 全为 0，只代表端点未上报，不代表实际不消耗积分。已修复 `semantic_ab_run.py` 的 system 输出契约与任务包模板分叉（统一为 JSON 数组），并新增项目脚本 `online_ab_run.py`、`online_baseline_report.py`。结论、边界与新增失效模式见 `FROZEN.md` 第三十二节；完整数据表见 `<项目>/_data/semantic_ab/online_baseline_report.md`。

### Hy4 flash 纯正向隔离基线（C026）

```bash
# 项目目录：D:/MoE-AI/正向基线/Hy4flash_雨夜来信
python ".../_tools/forward_baseline.py" cards
python ".../_tools/forward_baseline.py" metrics --variant hy4_constrained
python ".../_tools/forward_baseline.py" run --variant hy4_constrained
python ".../_tools/write_hy4_results.py"
python ".../_tools/verify_hy4_results.py"
python ".../_tools/forward_baseline_report.py"
```

结果：同一 Hy4 flash 生成完整 8 章，8/8 通过 1400—1600 字预算，禁词章数 0；`run_pipeline.py` 8/8 `[OK] 通过`，28 任务包（AF 8 / 路由 20）；语义回填 JSON 100%、契约 100%、证据逐字命中 100%、发现/包 1.46、空包率 7.1%。本地模型默认通道门槛：JSON ≥98%、契约 ≥98%、证据 ≥95%、发现/包 ≥0.50、空包 ≤10%，生成侧 8/8 字数达标且禁词/非中文 0；**C030 起追加双口径**——`template_checker.py` R1—R12 与 `run_pipeline.py`（含 `release_gate`）须同时达标（默认 8/8、备用 ≥6/8），入口 `local_model_gate.py --variant <目录名>`。注意：本轮为同会话输出后机械复核，不是盲测人工标注；初测四个分布变体只作探索，不作提示强度因果结论。详见 `FROZEN.md` 第三十三节与 `<项目>/_data/forward_baseline_report.md`。

### flash → Hy4 裸生成对照裁决（C027）

```bash
# 协议与阈值运行前固定：_data/compare/naked_protocol.md
python ".../_tools/naked_compare.py"

# 引擎独立门禁复核（对 Hy4 裸稿单独跑）
python ".../engine/run_pipeline.py" --chapter <项目>/_data/generated/hy4_naked/第01章.md \
  --outline <项目>/_data/cards/第01章.md --chapter-no 1 \
  --ledger-dir <项目>/04_台账 --out <项目>/_data/compare/gate_ch01 --pack-out
```

同章卡（第 1、5 章）、不加人工修正：flash 1062/982 字、句长 p50 15.0/14.0；Hy4 874/869 字、p50 7.0/9.0。引擎独立门禁两章均 `[HOLD]`（WC 差 518/523 字，SG 偏差 73%/65%）。**裁决：换更强模型无显著收益，瓶颈在输出组织规则层，不建议全量切换**；建议切回 flash（成本 1/12），Hy4 保留为独立交叉验证通道或难章备用。反向差异不宜解读为「Hy4 更弱」——存在反向克制、上下文锚定、样本量 2 三处混淆；但「未观察到改善」的结论不敏感。新增失效模式：档位迷信、反向克制偏差。详见 `FROZEN.md` 第三十四节与 `<项目>/_data/compare/naked_compare.md`。

### 独立交叉回填与固化模板双验证（C028）

```bash
# A线：独立上下文 28 包回填结果机械复核（子代理产物，不读 C026 结果）
python ".../_tools/cross_check_compare.py"

# B线：固化模板 R1—R12 检查 + 重跑 8 章引擎门禁
python ".../_tools/template_checker.py"
python ".../_tools/forward_baseline.py" run --variant hy4_template
```

A 线：独立执行者 JSON/契约/证据均 100%，但发现数 23 vs C026 的 41（0.56×），空包率 42.9% vs 7.1%——**C026 的 100% 是机械门槛通过，不是质量达标**。B 线：初稿合规率最低 41.7%（读模板 ≠ 按模板执行），经机械补丁 + 定点修复 + R5 对白章例外后，模板 checker 8/8 全合规；引擎 `run_pipeline.py` 独立复核 8/8 `✅ 通过`、零拦截、27 任务包（AF 8 / 路由 19）。**裁决：可判定部分已脱离模型自觉稳定生效，但一次成型未获证明（无真盲测）**。路由从 28 包变 27 包（C1/C2 的 E10 消失、C3 新增 E6）是正文措辞变化所致，不作为门禁失败，但否定「任务包集合不变 = 规则稳定」。新增失效模式：文档规则悬空、自证充分性误判、路由数量崇拜。详见 `FROZEN.md` 第三十五节与 `<项目>/_data/compare/c028_verdict.md`。

### 一次成型真盲测（C029）

```bash
# 协议先行（阈值与输入范围执行前写死）：_data/compare/blind_protocol.md
# 独立子代理只读白名单输入生成 8 章到 _data/generated/hy4_blind/
python ".../_tools/template_checker.py" --variant hy4_blind --out-suffix _blind
python ".../_tools/forward_baseline.py" run --variant hy4_blind
python ".../_tools/blind_report.py"
```

独立子代理零干预一次生成 8 章（未读历史稿/检查脚本/C028 结论/画像数值；SHA256 复核 8/8 未变）：模板 R1—R12 全合规 **0/8**、平均合规率 80.2%；引擎门禁 **3/8**，另 5 章因字数不足拦截。R5 句长 p50 **0/8**（13.0—16.0 < 16.9），R1 字数 3/8（1291—1519），R3 5/8、R7 6/8、R4 7/8；R2/R6/R8—R12 均 8/8。**裁决：一次成型充分判据不成立**，C028 的 8/8 依赖补丁回路而非模板可迁移能力。建议把实测失败项 R1/R3/R4/R5/R7 提升为引擎发布前门禁，其余维持提示层；生产保留「模板 + checker + 补丁回路」。新增失效模式：规则文本化错觉。详见 `FROZEN.md` 第三十六节与 `<项目>/_data/compare/c029_verdict.md`。

### 五条量化规则并入引擎门禁（C030）

```bash
# 引擎自动执行：run_pipeline.py 3.47 调用 release_gate.check()
# 目标值取项目 04_台账/style_profile.json，画像缺失显式 stderr、不伪造 critical
python run_pipeline.py --chapter <稿> --outline <章卡> --chapter-no N \
  --ledger-dir <项目>/04_台账 --out <输出目录>

# 本地模型生成侧双口径准入（默认 8/8，备用 ≥6/8，任一低于 6/8 拒绝）
python ".../_tools/local_model_gate.py" --variant <生成稿目录名>
```

C029 实测失败项已提升为 critical 门禁：R1 由 `wordcount` 承担（不重复实现），R3/R4 全局强制，R5/R7 取项目画像；R2/R6/R8—R12 维持提示层。新增 `release_gate.py` 与 config 7 键（145 键 0 死参）。修复两处口径缺陷：Markdown 标题误判为短段、`or` 假值吞掉 `tolerance=0`。实测：C028 模板稿 8/8 通过、C029 盲测稿 8/8 拦截且拦截数与失败规则逐章对应；`local_model_gate` 分别判为默认通道与拒绝。

回归：pytest 397 passed + 170 subtests，unittest 361 OK，config 145/145 键，compileall 通过。**demo 基线由 8 发现/3 拦截改为 9 发现/4 拦截**（R3 全局强制新增 1 条），相关断言已同步；历史章节旧数字保留不回写。`style_guard` 句长 warning 与 R5 critical 两层并存，前者驱动改稿回路、后者拦截发布，不去重。详见 `FROZEN.md` 第三十七节。

本地模型定位纠偏（C031）：本地模型是**工具模型**（语义回填、句长/长度控制），不是生成专家；生成由 WorkBuddy 会话模型承担。放弃 qwen3-4b，只测 qwen2.5:7b；核显由用户级 `OLLAMA_IGPU_ENABLE=1` 持久开启，`ollama ps` 实测 100% GPU。正向 8 包回填：JSON 8/8、证据 6/8（75%，低于 80% 阈值）、发现/包 1.00 → **不达标**；C005 为主语替换型幻觉（正文「沈知遥」被写成「她」）。核显使耗时降 40.7%，但不抵消保真下降。详见 `FROZEN.md` 第三十八节与项目 `_data/compare/local_model_benchmark_v2.md`。

LenVM 思想迁移（C032）：新增零依赖分段长度控制器 `length_decoder.py`（目标冻结、预算反馈、末段句末收束、fail-closed）与本地模型接口 `length_decoder_local_adapter.py`。会话作生成器实测目标 1200 字 → **1214 字命中**容差带，预算 200→84 动态收紧。**这是控制思想迁移，不是 LenVM 复刻**：token 级精确控制需 value model + 逐 token 解码干预，本机无编译器/torch/llama.cpp，Ollama API 只给事后 logprobs，故不声称 token 级。D38 19 条 + D39 6 条回归；详见 `FROZEN.md` 第三十九节、`LENVM_PLAN.md` 与项目 `lenvm_p2_report.md`。

P3 本地 7B（C033）：新增 `length_decoder_p3.py`，核显 100% GPU 下 qwen2.5:7b 目标 1200 字 **3/3 命中**（1199/1193/1173）；目标 1500（章卡真实预算）产出 1555 字，**引擎字数门禁 0 critical 通过**，英文/禁词/重复句全 0。关键发现：命中控制器目标≠过发布门禁——1200 组全被 1400 下限拦截，生产目标必须用章卡值 1500。契约拆分：`monotone` 一名两义已拆为 `remaining_monotone` 与 `budget_stable`。P4（并入工具链）未启动。详见 `FROZEN.md` 第四十节与项目 `lenvm_p3_report.md`。

qwen3:4b 替换评估（C034）：**不替换**。4B 长上下文（ctx 16384）驻留 5.1GB、系统占用 95%，反超 7B 的 5.0GB；单段 246.5s/3175 token（约 3000 为思考）vs 7B 34.7s/313 token；完整闭环 0/2 vs 7B 4/4。根因：thinking 训练固化，`think:false` 不关闭推理，放大预算与 ctx 反而更耗内存。详见 `FROZEN.md` 第四十一节与项目 `qwen3_4b_vs_qwen2.5_7b.md`。

P4 专家路由全量复核 + 内存降级（C035）：7B 的 `num_ctx` 8192→4096、`keep_alive`→2m，驻留 5.0→4.8GB；降参数 P3 复验严格容差带 **2/3 命中**、字数门禁 3/3 通过（部分通过，不宣称等价）。P4 对 4 份正文跑完整流水线：**专家与路由链路通过**（E1/E2/E4/E5 每章必跑、路由 5—8 组、任务包正常产出），但**发布门禁 4/4 HOLD**——根因统一为 R7 段长中位数越界（74.5—105 vs 上限 56.7）。**长度命中 ≠ 可发布**：控制器只管总字数不管段落分布。详见 `FROZEN.md` 第四十二节与项目 `p4_review_report.md`。

内存参数回退（C036）：用户裁决**不降参、恢复原值**，`num_ctx=8192`、`keep_alive=None`（默认 5m），理由为降参仅省约 0.2GB 却使命中率 4/4→2/3。回退后 P3 目标 1500 复验：1426 字落入 [1425,1575]，但**擦边命中**（仅超下限 1 字）、`budget_stable=false`；引擎字数门禁 0 critical，完整发布门禁仍 HOLD（R4 裸对白 + R7 段长 70.0 > 56.7，属 C035 已知的段长问题，非回退引入）。**认知：擦边命中 ≠ 稳健命中，单样本不足以宣称命中率恢复。** D39 test_07/08 锁定回退契约。详见 `FROZEN.md` 第四十三节与项目 `lenvm_p3_reverify_c036.json`。

R4/R7 段落分布联合修复（C037）：新增零依赖 `engine/paragraph_balance.py`，用「句块重打包」统一处理方向相反的 R4（合并对白）+ R7（拆分降中位数），只重排不改字、引号感知切口、复用 release_gate 口径、新增违规即 fail-closed。5 份 P3 正文 R4/R7 全清零、文字守恒、幂等；C036 稿修复后完整流水线 `[OK] 通过`（此前 HOLD）。D40 新增 10 条。**R1/R5 核查**：检查器均已落地（wordcount critical / release_gate 读画像 critical），但均无确定性自动修复回路，未授权不补。未接入 run_pipeline 全局自动调用以保护盲测纪律。**后续更新**：C038 已授权补齐确定性修复器，见下一段；本段保留当时裁决。详见 `FROZEN.md` 第四十四节与项目 `paragraph_balance_c037_report.md`。

R1/R5 句级确定性修复（C038）：新增零依赖 `engine/sentence_balance.py`。R5 短句合并/长句拆分（只改标点不改汉字）+ R3 预检 + 汉字比守卫 + 章末钩子保护；8 章盲测 s50 10—15→17—18、R5 清除 8/8、汉字守恒、零新增 critical。**R1 诚实分层**：超标只删可判定重复句；不足/虚高**不假修**，输出精确缺口交生成侧（强补即注水，实测 C6 汉字比约束）。举一反三补 C037 缺陷——R7 中位数偏低时新增合并路径，串联 C038→C037 后 C7 全清。D41 新增 12 条、全量 416 OK。未接入 run_pipeline 全局自动调用。详见 `FROZEN.md` 第四十五节与项目 `sentence_balance_c038_report.md`。

句长 P25/P75 节奏控制评估（C039）：**① 实测定标完成**——516 章 38023 句实测 P25/P50/P75=12/23/35，归一化写入 `style_profile`；**② 检测层**在同一 CV finding 附 IQR 证据，不新增 critical。**裁决不加 P25/P75 门禁**：IQR 与既有 CV 相关系数 0.702、判定一致率 85.1%，加门禁属共因失效且会误杀 9/34 章。**③ A/B 未证有效**：独立执行者单轮对照，IQR 15.5→17.0（+9.7%）但字数/规则混杂判 INVALID，执行者差异 > 指令差异。**测量口径缺陷**：ASCII 引号残留制造假短句，不清洗高估近 3 倍；43 份稿仅 2 份含该引号且判定零翻转，故不改引擎冻结口径、只在 A/B 脚本清洗。D42 新增 8 条、全量 424 OK。④ 修复器暂缓。详见 `FROZEN.md` 第四十六节与项目 `c039_rhythm_report.md`。

统一 metrics 与配对 A/B（C040）：新增零依赖 `engine/text_metrics.py`（诊断口径单一真相源，含 ASCII 引号归一化）；`ai_flavor_guard` 的 IQR 诊断走新层、判定仍用原 CV，冻结门禁不动。**配对 A/B 3 组 0/3 达标**（判据写死：IQR≥30%+字数达标+不新增违规，字数用引擎 `count_chars` 口径）→ **不上 ④ 修复器**。新失效模式：**字数口径分裂**——执行者数纯汉字、引擎数含标点码点数，差 180—202 字，同一句「1400—1600 字」两处不是同一个量。新发现：**CV 3/3 上升**，指令稳健生效但 P25 压到 6—7（人类目标 13.6）；IQR 不稳定（-2.9%~+198.7%）不宜作判据。修正建议：CV 作主判据、短句措辞改 12—16 字、字数机械门禁前置。D43 新增 8 条、全量 432 OK。详见 `FROZEN.md` 第四十七节与项目 `c040_paired_ab_report.md`。

CV 目标带与字数前置门禁（C041）：对抗式修正「CV 越高越好」——CV 是离散度，过高同样不像人类。516 章逐章实测 CV p05/p25/p50/p75/p95=0.55/0.61/0.66/0.70/0.78，写入 `style_profile.sentence_cv`（诊断用）；主判据改为「距 0.66 缩小≥0.02 且 CV∈[0.55,0.78]」，不用 IQR。新增 `c041_wordcount_gate.py` 机械前置门禁，12/12 稿字数 1431—1553，C040 字数口径分裂未再出现；含标点口径举一反三传播到 8 张正式章卡、30 章大纲源、初始化模板与创作总案。6 组同一执行者配对 **1/6 达标 → INEFFECTIVE**，不上 CV 修复器；P25 10—14 优于 C040 的 6—7 但仅 3/6 入带，新增违规 2/6。若继续，先用 C037/C038 清掉基线违规再重测。D44 新增 8 条、全量 440 OK、配置 145 键 0 死参。详见 `FROZEN.md` 第四十八节与项目 `c041_report.md`。

先清基线再重测（C042）：先决发现原 C037/C038 **清不干净** C041 实体稿——C038 只修 R5，C037 只修 R4/R7；R3、553 字超长单句、连续裸对白均残留。扩展 `paragraph_balance`：新增 R3 短单句段合并（跳过不可合并者）；新增超长单句在合法引号外逗号处切开的回退；R4 合并允许引号相邻插空白（不计字数）。C041 12 稿 12/12 全清、字数守恒、幂等。新增 `c042_clean_pipeline.py` 与同判据 A/B（先清干净再比 CV）。过程中修两个真缺陷：① `sentence_balance._p50()` 旧口径把右引号 `”` 独占片段计成长度 0 假句，将真实 s50=16.0 误读为 14.0，反向合并 24 次推到 46.5——已改为与冻结门禁逐字同口径；② C038 提 s50 与 C037 修 R7 经标点耦合互相破坏，单趟串联不收敛——流水线改为最多 4 轮联合闭环，pair5 实测 2 轮收敛。6 对 12 稿全部清洗成功，**3/6 达标 → INEFFECTIVE**（pair1 +0.106、pair5 +0.033、pair6 +0.165），未达 4/6，不更新节奏指令、不上 CV 修复器。对抗式审查：清洗器对 gain 扰动中位 0.004、最大 0.028 且方向为削弱，按原始稿算达标组仍远超阈值，结论不被反转。D45 9 条 + D46 5 条、全量 454 OK、配置 145 键 0 死参。详见 `FROZEN.md` 第四十九节与项目 `c042_report.md`。

CV 目标带跨作品 / 跨题材审计（C043，只读）：对 C041/C042 判据基准做第一性原理复查，三部人类完本统一 `text_metrics` 口径（言情×2 + 用户指定玄幻《绝世武神》2500 章）。同题材跨作品 CV p50 差 0.02（与 `CV_GAIN_MIN=0.02` 同量级）；**跨题材差 0.09—0.11，为 4.5—5.5 倍**——玄幻 CV p50=0.77、IQR p50=40.0（言情 23.0/17.5），而 P25 稳定在 12—13。安全带 `[0.55,0.78]` 覆盖言情 86—90% 但**仅覆盖玄幻 53.8%**，88.4% 的人类玄幻章节 CV≥0.66，属判据层面题材错配。C039 混合样本 `corr(CV,IQR)=0.702` 在三部人类语料内部仅 0.355/0.342/0.231（Simpson 型组间效应）；因误杀理由独立成立，「不加 IQR 门禁」结论不变但共因证据降级。C041/C042 对言情的 INEFFECTIVE 结论不变但不可外推。本轮**未改任何门禁/判据/配置/专家**，只提交五项待裁决建议，最高优先级为「CV 目标项目化」：改为读取 `style_profile.sentence_cv`，不再写死 0.66。D47 新增 11 条。详见 `FROZEN.md` 第五十节与项目 `c043_cv_crosswork_report.md`。

执行 C043 五项建议（C044）：新增零依赖 `engine/cv_criteria.py` 作为后续节奏 A/B 的判据单一真相源——从 `style_profile.sentence_cv` 读 CV target/band/safe，快照写入 manifest、运行时漂移 fail-closed；`gain_min` 提至 0.04，P25 带 `[12,16]` 保留（三部 p50=12.00—13.00）；画像与 `ai_flavor_guard` 诊断文本标注言情单题材来源；FROZEN 第四十六节补注 0.702 为混合样本、三部内部 0.231—0.355，共因降级为辅助证据。**C041/C042 历史脚本与 manifest 一字未改**（守「运行前写死、不事后改判据」纪律）；言情项目读出数值与原硬编码逐值一致，仅来源改变，迁移安全。敏感性分析：C041 1/6→1/6，C042 3/6→2/6（pair5 gain=0.033 落入不可裁决区），裁决方向均不变。D48 新增 11 条。详见 `FROZEN.md` 第五十一节与项目 `c044_report.md`。

画像自动构建（C045）：新增零依赖 `engine/cv_profile_bootstrap.py`，从 C043 已审计 JSON 一键生成项目 `sentence_cv`，不再手工抄录。区分「本项目目标风格」（单部作品够用）与「题材通用画像」（单部不够），产物强制标注单作品警告与来源/章数。硬约束：不重算、防覆盖（须显式 `--force`）、生成后 `cv_criteria.load()` 闭环校验、缺数据 fail-closed。实测从《绝世武神》2500 章生成候选画像，读出 target=0.77、safe=[0.61,0.93]；言情画像未受影响。只生成 A/B 判据所需字段，`sentence_chars.p50`/`paragraph_chars.p50` 属 C030 冻结门禁不自动写。D49 新增 12 条。详见 `FROZEN.md` 第五十二节与项目 `c045_report.md`。

玄幻正向项目落地（C046）：以《大奉打更人》新建 `正向基线/大奉打更人_玄幻/`。该语料用中文数字章号，扩展 C043 正则兼容三类格式且前四部数据不变。对抗式发现：**两部玄幻 CV p50 相差 0.14**（绝世武神 0.77 / 大奉 0.63）大于玄幻-言情差异，CV 是作品级变量，项目化判据是必要条件。CV 判据自动生成为 target=0.63/safe=[0.55,0.75]；门禁字段按 release_gate 口径实测 sentence_chars.p50=19.5、paragraph_chars.p50=24.0，R5/R7 正常启用。6 组配对章卡单变量成立，短句门槛按本项目 p25=11 下调为 9—13 字。本轮只建前置条件未跑 A/B，不伪造结论。D50 新增 10 条。详见 `FROZEN.md` 第五十三节与新项目 `00_项目说明.md`。

第三部玄幻语料审计（C047）：纳入《斗破苍穹》1639 raw → 1583 参与，CV p50=0.76、IQR p50=45.75。三部玄幻 0.77/0.63/0.76，**CV 全距仍为 0.14 未扩大**；呈高低两组（绝世武神与斗破相差 0.01，大奉 0.63），组间差 0.135 大于题材间差 0.09—0.11。题材标签不足以预测 CV；「玄幻子类型」证据不足不命名。五部 corr(CV,IQR) 全部 ≤0.355（斗破 0.170），共因证据再弱化。纯审计不改判据，大奉画像未动，未新建斗破项目。D50 新增 3 条共 13 条、全量 501 OK。详见 `FROZEN.md` 第五十四节与项目 `c047_report.md`。

「爆款/知名度」假设核验（C048）：用户提出「绝世武神、斗破是爆款，大奉未知」。公开源核验显示大奉是起点最快十万均订、仙侠首本十万均订、高订纪录保持者，2021 阅文「年度最佳作品」，长期销售榜与月票榜前二——「大奉未知」在市场层面证伪；若指主观熟悉度则不可入模。且硬成绩最强的大奉 CV 最低（0.63）、可比硬数据最弱的绝世武神 CV 最高（0.77），「爆款→高 CV」方向同样证伪。重算发现五部**组间** corr(CV,IQR)=0.9170、**组内** 0.170—0.355，C039 混合样本 0.702 定位为组间效应。创作年代与叙事模式纠缠，仅登记待检验，不进判据。审计 JSON/画像/门禁/engine 零改动，D50 14/14 通过。详见 `FROZEN.md` 第五十五节与 `c047_report.md` 第 7 节。

玄幻项目真实节奏 A/B（C049）：会话模型按 6 对章卡亲自写 12 稿，每对只差一行节奏指令，按 manifest 交替顺序落笔；字数 1574—1599（count_chars 含标点）。新增 `_tools/c048_paired_ab.py`，判据从本项目画像读取并运行前漂移校验（target=0.63/band=[0.60,0.67]/safe=[0.55,0.75]/gain_min=0.04/P25=[12,16]），沿用 C042 联合闭环清洗。12 稿全部清洗成功、零 critical、零新增违规、字数与汉字守恒。**真实结论 0/6 达标 → INEFFECTIVE**：实验 CV 均值 0.802 越过目标带，4/6 越安全带，CV 距缩小均值 −0.0040；指令抬高方差但未靠近目标。运行前登记的「短句 9—13 字 vs P25 带 [12,16] vs 本项目 P25=11」冲突按锁定判据判 FAIL，不改带翻案。判据/画像/门禁/engine 零改动，D51 6 条锁定结论。详见 `FROZEN.md` 第五十六节与玄幻项目 `c048_report.md`。

MoE 方案全链路审查（C050）：对 `方法论/02_专家混合架构MoE工程方案.md` A/1.0 做全链路审查，裁决原则保留、事实层重写。现有基线为 E1/E2/E4/E5，路由 E3/E6/E7/E8/E9/E10，16 组确定性路由，G1—G4 是本地场景写作指导包而非少样本生成专家；典型成本改为「规则基线本地执行 + 语义任务中位 3/章 + 代理账本口径」，旧「3—4 次轻量调用/章」废弃。输出裁决加入 `release_gate` 机械 critical 最高优先级；失效边界新增规则文本化、静默失效、共因失效、契约破裂、口径漂移、串联非幂等、判据项目化等实测模式。建议新增 E11 场景/地图一致性专家，但不进基线，先接线 `transition.py`、积累真实事故后再评估。报告：`方法论/02_专家混合架构MoE工程方案_审查与合并裁决.md`；engine 规则/config/专家/门禁零改动。详见 `FROZEN.md` 第五十七节。

C051 授权实施（C050 五项改动）：① 原 MoE 方案升级为 A/2.0 对齐版；② 新增 `E11SceneMap` 场景/地图路由专家（不进基线），复用 `transition.py` 的前置/后置/禁止状态检查；③ `run_pipeline.py` 新增 `--scenes`，把场景约束显式接入主链，未提供时只提示未执行，不伪造通过；④ G1—G4 升级为采样型生成专家，含示例池、三策略、候选评分与 `guide_C*.samples.json` 审计记录，明确不调用外部模型；⑤ P25/CV/IQR 升级为项目化发布门禁 R13/R14/R15，须由完整 config 显式 `rhythm_gate.enabled=true` 才启用，画像缺失时 `require_profile=true` 即 critical、否则显式提示。回归：520 tests OK、config 160 键 0 死参、compileall 通过。详见 `FROZEN.md` 第五十八节。

C050 P1 缺口收口（C052）：逐项核对后确认 P1.1/P1.2 与 P1.3 的代码、配置、回归已由 C051 落地，唯一缺口是 E11 书面实现规格。新增 `方法论/E11_场景地图专家实现规格.md`（输入/输出契约、失败语义、主链前置、回归映射、升基线条件）。写规格时发现「未提供场景序列」与「结构非法」混同会让 `[]` / 非对象场景被当成「已执行、0 发现」：`transition.py` 增加 `_structure_findings()` 入口 fail-closed（非法 critical、空数组 warning），`experts.py` 把空列表与 None 区分。D53 新增 11 条；全量 531 OK、160 键 0 死参、Demo 仍 9 发现/4 拦截；P2 与历史判据零改动。详见 `FROZEN.md` 第五十九节。

E11 升基线前置证据采集（C053）：只读扫描 4998 章真实语料 + 雨夜来信 1—8 章真实章卡/正文，三类证据分开统计。E11-2 在真实语料上 **0 命中**（切换标记≥2 共 3819 章，但感官计数为 0 仅 2 章且未同时满足合取条件）；真实项目承诺未兑现 0 章；全项目 `scenes.json` 数 0，状态机证据不可采集。发现新失效模式「**词表过宽致规则空转**」：E11 感官词表含高频单字，规则在真实文本上永不触发——本轮不修词表，避免采集后改判据。C050 升基线三条件全部不满足，**E11 不进基线**。产物 sha256 两次一致；D54 新增 6 条锁定快照；config/基线/判据零改动。详见 `FROZEN.md` 第六十节与 `方法论/E11_升基线前置证据采集与裁决报告.md`。

E11-2 词表修复与 P2-1 推进（C054/C055）：按用户授权调试专家词表并重启 Ollama（v0.40.19、qwen2.5:7b 在线，与 P2-1 无因果耦合）。`SENSORY` 由含单字通名的 19 词改为 12 个双字感官动词；4998 章前后对照 E11-2 旧 0 → 新 1148（22.97%），跨作品 30.5%/6.6%/20.5% 有区分度，判据 PASS。C053 用冻结词表，历史零命中 sha256 不变。选 A 感官动词组、排除体感属性（39.8%）与环境实体（54.1%，章章报警）。**P2-1 仍不进基线**：22.97% 是失败面非事故，最长连续命中 0，且无真实 scenes.json。新增 `c055_scenes_collector.py` 采集入口（fail-closed，当前 INSUFFICIENT），等待用户提供真实场景数据。D55 新增 5 条；config/基线/阈值/历史判据零改动。详见 `FROZEN.md` 第六十一节。

真实章卡场景接入与 P2-1 终审（C056/C057）：从项目已有的 8 章真实章卡 v3 机械投影 scenes.json——只搬真实字段（不许清单/节点保护→forbidden_states、信息增量→info_gain、场景预算→location），preconditions/postconditions 留空不编造。C055 采集 8 文件全量执行 → 0 finding（NO_INCIDENT）。**可证伪对照**：注入真实台账原子状态后检查器正常产出 1 critical + 1 warning → 证明零发现不是空转，而是「章卡自然语言禁令 vs 状态机原子状态」的契约不匹配。C050 三条件经完整证据链后仍全部不满足，**E11 终审不进基线**；下一步应先结构化章卡禁令为原子状态。D56 新增 4 条；零改动。详见 `FROZEN.md` 第六十二节。

章卡禁令原子化与状态机接入（C057/C058）：按用户指令把自然语言禁令投影为 `transition.check` 可消费的原子状态。3 条运行前锁定词表生成 `SECRET_WRITER_IDENTITY`（解禁章从原文第8章提取）、`FUTURE_NEWSPAPER_EXPLAINED`、`BELL_TOWER_RESTORED`（后两者无解禁章不编造）；16 处原文去重但全部可回指；reveal 仅第 8 章（信息增量「写信人是林屿的母亲」）。端到端三项验证 PASS：正向 0 critical、第3章提前揭示必现 1 critical、第8章真实 overrides 0 vs 空 overrides 1 critical（解禁真实生效）。证明能力可用但 E11 仍不进基线（真实 8 章 0 事故）。产物 `_data/atomic_states/` 独立目录，不碰真实台账。D57 新增 6 条；config/基线/阈值/章卡原文零改动。详见 `FROZEN.md` 第六十三节。

E11 进基线执行（C059 / P2-1）：重按 C050 条件裁决——条件②「每章可证伪失败面」由 C057/C058 的 V2/V3 满足（可证伪失败面 ≠ 实际命中），`baseline_experts` 改为 `[E1,E2,E4,E5,E11]`。**进基线实测暴露门控漏洞**：E11 的 `run()` 绕过基类 `routed` 检查、无条件调用语义层，demo 从 9/4 变 10/4；修复后（语义层前加门控）恢复 9/4、拦截仍 4，有/无场景词均不误生成任务包。其余 P2 项按证据裁决不执行（外部 API 未验、语义回写违反铁律；节奏门禁 C051 已完成）。D58 新增 5 条；D52/D54—D57 断言同步。详见 `FROZEN.md` 第六十四节与 `方法论/E11进基线裁决与执行报告.md`。

全项目悬空项审计（C060）：按「能力缺口 / 已裁决边界 / 需外部条件」三类口径盘点全部待裁决与未闭环项。真缺口是误报白名单只有候选提取与消费、缺人工落地工具——新增零依赖 `engine/whitelist_apply.py`：逐条 `--phrase` 显式点名、重验工单 `rejected`+理由、任一冲突工单未驳回即拒绝、锁内原子替换、最小文本补丁、写前后深度对比与 JSONL 审计；不提供全量自动落地。`review_queue.py` 配套增 `issues()` / `whitelist_candidates()` / `extract_phrases()`，修复「候选去重遮蔽冲突来源」与「误报文案标点 vs 去标点消费口径」两个真缺陷。同步修正 FROZEN/方法论 04 中「白名单未实现」「声音指纹/倒叙双轨/否定语境未支持」「R1/R5 无修复器」「每日巡检未纳入」等过时表述（历史裁决保留原文并加后续注）。大奉 P25 项目化按「运行前写死判据、不事后翻案」裁决维持通用带。回归：D59 13 条、全量 unittest 570 OK、config 160 键 0 死参、compileall OK、demo 9/4 不变。详见 `FROZEN.md` 第六十五节与 `方法论/全项目悬空项审计与闭环报告.md`。


本地语义回填备份通道裁决（C061）：用户问「执行第1条开销大吗，有能力就执行」。先纠正上一轮的三变量混淆——CPU 5 包 100%（《豪门宠婚》）与核显 8 包 75%（《雨夜来信》）语料/包/后端同时变化，不能归因后端。开销核算：控制变量实验约 8 分钟（值得），若落地则 2170 包约 25.7 小时。运行前锁定判据做同 8 包/同模型/只换 CPU 后端的实验，复核复用核显基线同一 `_parse_result`。结果 **FAIL，不接入**：CPU 8/8 JSON 合法、发现/包 1.00、60.8s/包，但 8 包全部 `info/未发现问题`、`evidence_total=0`——机械指标全绿而检查能力归零的「保守弃答」，比核显真相替换幻觉更隐蔽。WorkBuddy 继续为默认且唯一语义通道；解封须 ≥30 包同语料证据命中稳定 ≥80%、弃答率 ≤20%、不污染账单、engine 零改动。服务已恢复 100% GPU。D61 新增 5 条。详见 `FROZEN.md` 第六十六节与 `方法论/C061_本地语义回填备份通道开销核算与能力裁决.md`。

GPU100% 复测与能力终裁（C062）：用户要求用 GPU100% 再测一次，不满足就做项目交付审核。运行前锁定判据（`gpu_recheck_criteria.json`：证据≥80% 且 evidence_total>0、弃答≤25%），同 8 包/同 qwen2.5:7b/同脚本，只把后端换回 GPU100%。结果 JSON 8/8、24.7s/包，但 8 包全部 `info/未发现问题`、`evidence_total=0`、弃答率 100% → **FAIL**。关键发现：**C031 核显 6/8=75% 不可复现**——同后端同模型同包同脚本一次 75% 有真证据、一次 0/0 全弃答，波动跨「有证据/无证据」质变边界。三方对照（CPU 弃答 / GPU 弃答 / 核显 75% 不可复现）确认本地通道行为不确定，不具备生产可用性，WorkBuddy 仍为唯一语义通道，不再试探。按用户指令转入全流程交付审核。详见 `FROZEN.md` 第六十七节与 `方法论/C062_GPU100复测与项目交付审核裁决.md`。

全流程交付审核（C063）：建立八域专家团做顶层 54 条能力声明 / 15 处冲突 / 20 条不可证伪声明盘点（等价重建，非原始快照），底层 76 模块 16824 行代码审查，20 类测试矩阵 + G1—G5 门禁。裁决引擎具备生产条件（有条件通过）；本地语义通道 FAIL 不是生产阻断（设计外备份通道，已裁决不接入），语义包未回填是项目内容完结度问题。修复 15 处真缺陷（静默失效 / 契约破裂 / 并发竞态为主），最终回归 unittest 586 OK、pytest 622 passed + 174 subtests、D63 十轮零失败、demo 9/4、真实项目 7/1（R13 CV 真实拦截）。详见 `FROZEN.md` 第六十八节与交付审核报告。

生产版本固化（C064）：以 C063 最终态为唯一生产基线，新增 `engine/PRODUCTION_RELEASE.md` 作为发布清单——含版本号、冻结依据、可复现回归命令与实测结果、关键文件 SHA256、投产前置条件。固化为只登记不改动规则：config 基线名单、阈值、路由组数、R1—R15 口径、历史 A/B 判据全部保持冻结值。详见 `FROZEN.md` 第六十九节。