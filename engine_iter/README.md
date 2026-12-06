# MoE-K8AI（engine）A/2.0 使用说明

> 零第三方依赖；仅 Windows 11 + Python 3.13.14 已实测，Python 3.8+ / POSIX 未做矩阵验证。不训练、不微调。规则专家确定性执行；语义检查以任务包交 WorkBuddy 会话大模型。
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
            ├─ experts.py       11 专家：基线 E1/E2/E4/E5 + 路由 E3/E6/E7/E8/E9/E10/E11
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
| 基线专家 | E1/E2/E4/E5 每章必跑，漏检即事故，永不路由化。E11 曾于 C059 进基线（FROZEN 第六十四节），**C100 依 30 章实测（E11 = 0/30 章产出 finding）降为按需路由**，保留其第 17 组场景路由规则、非删除；当前 `config.json:baseline_experts=[E1,E2,E4,E5]` 为唯一实况 |
| 路由专家 | 仅在关键词命中时激活，防止专家膨胀与 token 浪费 |
| 剧透锁 | 行级可见性 + 字段级 GENERATION_DROP，谜底与私藏字段永不进生成上下文 |
| 五层辐射 | L0 总案 → L1 圣经 → L2 总纲卷纲 → L3 章卡 → L4 正文；向下合法，向上需门禁 |
| T0—T3 | 变更分级：补充 / 细化 / 修正 / 重设；T3 默认禁止 |
| 生成契约 | 章卡 ⑨字数分解 ⑩不许清单 ⑪节点保护，堵住字数不足与超出章卡 |
| 场景卡 | 每场景填目标/冲突/结果/信息增量/字数预算/删掉损失什么，与⑨字数分解对应 |
| 规划质量检查 | 支线汇入点、卷末状态衔接——有声明才检查，未采用模板的项目零误报 |

## 配置说明（config.json）

**分层结构**：通用层（`engine/config.json`）只放跨作品成立的规则；本书专有语汇与题材绑定规则写入项目层 `<项目>/04_台账/project_rules.json`。`init_project.py` 会自动生成项目规则模板。

- `baseline_experts`：每章必跑的基线专家（项目层不可覆盖）。当前为 `[E1,E2,E4,E5]`；E11 于 C100 降为按需路由（详见 FROZEN 第一百零三节），如需恢复须另起变更号并附配套台账复测证据；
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
# 指纹缺失只在 stderr 提示，不进报告——保持 demo 9 发现 / 4 拦截基线（真相源：quality_gate.json demo_baseline）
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

检测项：套语超基线、句长节奏过于均匀、主题直说、模板连接词过密、梗概式写文、流水账、半句截断；语义任务包覆盖 StoryScope/WebNovelBench 8 维质量面板。**画像缺失只 stderr 提示，不进报告，不落任务包，保持 demo 9 发现 / 4 拦截基线（真相源：quality_gate.json demo_baseline）。**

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

长河 v4.0 B 档薄层融合（C067-ITER，仅 engine_iter）：新增 `quality_profile.py`（统一质量画像，只读聚合；无参考分布/100-Endings 时显式 not_measured）、`brief_freeze.py`（章卡哈希冻结与更正记录）、`platform_profile.py`（平台档案与可改编性单元字段，阈值未校准时硬门关闭）、`draft_state.py`（HOLD 草稿标记与检索命中过滤）；`temporal_kg.py` 增「获知方式」四元组；`scene_budget.py`/`card_v3.py` 增结构/火花分类；`ai_flavor_guard.py` AF 包增章末钩子三形态复核；`run_manifest.py`/`moe_scheduler.py`/`run_pipeline.py` 接线。config 160 键、基线专家、路由组数、R1—R15 判据零改动；demo 报告与冻结版一致。专项回归 `python qa_b_fusion.py` 8/8。详见 `FROZEN.md` 第七十节。

初始化闭环融合（C068-ITER，仅 engine_iter）：新增 `init_data.py` 与持久模板 `init_templates/04_台账/_init/` 5 份骨架（arc / economic_feedback / pack_registry / rhythm_template / slop_profile）。命令：`python init_data.py bootstrap --project <项目根>` 建骨架（只写 `_init/`，标 not_enabled）；`status` 看状态；`import --item slop_profile --source <真实数据> --confirm` 按运行前锁定的 rules_hash 与阈值校验，达标才写正式路径并记 `init_import_log.jsonl`；`isolation` 输出隔离证据。骨架默认不进生成上下文/台账/门禁/账本，`qa_init_closure.py` 7/7 证明主链结论不变。具体裁决见 `FROZEN.md` 第七十一节。

显式工具模式（C069-ITER，仅 engine_iter）：`run_pipeline.py` 新增两个默认关闭的开关。`--fix` 在主报告落盘后按 C042 四轮闭环执行句级→段级后处理，只写 `fix_C*.md` 与 `fix_report_C*.json`，不改原报告/findings/退出码，不收敛或画像缺失即 fail-closed；`--length-budget <TARGET>` 只回放已有正文，写 `length_budget_C*.json`，含逐段预算、观测与 A/B 锁定合同，`count_mode` 锁为 `char`，本地模型调用 0。示例：`python run_pipeline.py --chapter <正文> --ledger-dir <台账> --out <目录> --fix`；`python run_pipeline.py --chapter <正文> --ledger-dir <台账> --out <目录> --length-budget 1500`。`init_data.py` 增第 6 份骨架 `webnovel_reference`：锁定人类完本、章节文件已校验、AI 比例 0、无自我引用、语料≥30 章、预检 PASS，导入后只供质量画像代理百分位，不改 R13/R14/R15。`qa_c069.py` 4/4、`qa_init_closure.py` 8/8；详见 `FROZEN.md` 第七十二节。

Token 长度指引隔离实验（C070-ITER，仅 engine_iter）：新增 `token_length_guide_criteria.json`（冻结判据与产物结构，sha256 `b600bb58…`）与 `token_length_guide.py`。该模块只调用 Ollama OpenAI 兼容 `/v1/completions` 的静态 `logit_bias`，不是逐 token GLoBo 复刻；不接主链、不改门禁、不调用平台模型、不训练。命令：`python token_length_guide.py --dry-run` 只校验判据与输入；`python token_length_guide.py` 进入 32 对 A/B。产物固定为 `output/token_length_guide/token_length_guide_manifest_<stamp>.json`、`token_length_guide_rows_<stamp>.jsonl`、`token_length_guide_report_<stamp>.json`。本机实测因 Ollama 0.40.19 的 `/api/tokenize` 与 `/api/detokenize` 返回 404，EOS token 无法按冻结判据回环解析，运行裁决为 `NOT_RUN`、rows 0 行、未发送生成请求；详见 `FROZEN.md` 第七十三节。专项 `python qa_token_length_guide.py` 6/6。

llama.cpp + MiniCPM5-1B Token 长度指引实验（C071-ITER，仅 engine_iter）：新增 `c071_token_length_guide_criteria.json`（独立冻结判据，sha256 `120b3d50…`）与 `qa_c071.py`；`token_length_guide.py` 增 `--preflight-only` 与 llama.cpp tokenizer 请求字段适配。运行资产在 `_c071_runtime/`：llama.cpp b12974 CPU x64、MiniCPM5-1B-Q4_K_M.gguf（ModelScope 官方源，SHA256 `81b64d05…`）。命令：`python token_length_guide.py --criteria c071_token_length_guide_criteria.json --preflight-only` 先做 tokenizer 回环；通过后 `python token_length_guide.py --criteria c071_token_length_guide_criteria.json` 进入 32 对 A/B。产物目录 `output/token_length_guide_c071/`。本机实测 preflight `PASS`，完整 A/B 裁决 `ERROR`（API 错误率 0.5312；A 臂 30/32、B 臂 4/32 为空响应），不得判为采纳候选；详见 `FROZEN.md` 第七十四节。专项 `python qa_c071.py` 5/5，`python qa_token_length_guide.py` 6/6。

输出格式早停诊断（C072-ITER，仅 engine_iter）：新增 `c072_output_format_diagnosis_criteria.json`（sha256 `5fdb7d53…`）、`c072_output_format_diagnosis.py` 与 `qa_c072.py`。命令：`python c072_output_format_diagnosis.py --criteria c072_output_format_diagnosis_criteria.json --preflight-only`；`python c072_output_format_diagnosis.py --criteria c072_output_format_diagnosis_criteria.json`。8 探针 × 4 阶段（首 token、raw+stop、chat、chat+bias）产物在 `output/c072_output_format_diagnosis/`。本机实测 `stop_first_token_ratio=0.875`、raw/chat/chat_bias 空响应率均为 `1.0`，裁决 `FORMAT_MISMATCH_CONFIRMED`，chat template 未达改善门槛；上下文占用约 180–195 tokens，量化精度不是当前首要矛盾。专项 `python qa_c072.py` 6/6；详见 `FROZEN.md` 第七十五节。

no-think / 显式 chat template 诊断（C073-ITER，仅 engine_iter）：新增 `c073_nothink_diagnosis_criteria.json`（sha256 `98c2157a…`）、`c073_nothink_diagnosis.py` 与 `qa_c073.py`。命令：`python c073_nothink_diagnosis.py --criteria c073_nothink_diagnosis_criteria.json --preflight-only`；`python c073_nothink_diagnosis.py --criteria c073_nothink_diagnosis_criteria.json`。8 探针 × 7 阶段产物在 `output/c073_nothink_diagnosis/`。本机实测默认 chat 的 `message.content` 空响应率 `1.0`、reasoning 非空率 `1.0`；`chat_no_think`、`chat_reasoning_none`、`chat_no_think_bias` 空响应率均 `0.0`，裁决 `NO_THINK_PROMISING`。结论：早停主因是 MiniCPM5 混合推理默认开启占用输出预算，当前无需 F16；下一步应另起变更号做 no-think 下的 32 对静态 bias A/B。专项 `python qa_c073.py` 6/6；详见 `FROZEN.md` 第七十六节。

no-think 静态 bias A/B（C074-ITER，仅 engine_iter）：新增 `c074_nothink_length_guide_criteria.json`（sha256 `6f71e53f…`）、`c074_nothink_length_guide.py` 与 `qa_c074.py`。命令：`python c074_nothink_length_guide.py --criteria c074_nothink_length_guide_criteria.json --preflight-only`；`python c074_nothink_length_guide.py --criteria c074_nothink_length_guide_criteria.json`。运行前强制校验 C073 前置报告哈希、判据哈希、服务/模型哈希与 tokenizer preflight；产物在 `output/c074_nothink_length_guide/`。本机实测完成率 1.0、错误率 0、reasoning 非空率 A/B 均 0，但 `hit_rate_delta=-0.375`、`mean_abs_error_ratio=2.8621`，裁决 `INEFFECTIVE`：沿用自 C070/C071 的静态 bias 表在 MiniCPM5 no-think 路径上无收益。专项 `python qa_c074.py` 5/5；详见 `FROZEN.md` 第七十七节。

no-think 无 bias 自然长度基线（C075-ITER，仅 engine_iter）：新增 `c075_nothink_nobias_baseline_criteria.json`（sha256 `f0c2637b…`）、`c075_nothink_nobias_baseline.py` 与 `qa_c075.py`。命令：`python c075_nothink_nobias_baseline.py --criteria c075_nothink_nobias_baseline_criteria.json --preflight-only`；`python c075_nothink_nobias_baseline.py --criteria c075_nothink_nobias_baseline_criteria.json`。产物在 `output/c075_nothink_nobias_baseline/`。本机实测 32 样本裁决 `MEASURED`：完成率/完整率 1.0、错误率 0、reasoning 非空率 0；总体 hit_rate 0.5938、mean_abs_error 7.09。分桶显示短目标桶 `lt_p25` 与 `at_p25` 均 `too_long`，`at_p50` 与 `at_p75` 在容差内。下一步应另起变更号，依据该基线重冻 MiniCPM5 专用 bias 表。专项 `python qa_c075.py` 5/5；详见 `FROZEN.md` 第七十八节。

MiniCPM5 专用静态 bias A/B（C076-ITER，仅 engine_iter）：新增 `c076_minicpm5_bias_ab_criteria.json`（sha256 `7c9bdc5d…`，bias_schedule sha256 `cbd46ae5…`）、`c076_minicpm5_bias_ab.py` 与 `qa_c076.py`。命令：`python c076_minicpm5_bias_ab.py --criteria c076_minicpm5_bias_ab_criteria.json --preflight-only`；`python c076_minicpm5_bias_ab.py --criteria c076_minicpm5_bias_ab_criteria.json`。冻结表为短桶正 EOS/正标点、中桶零干预、长桶负 EOS/负标点；A 臂空 bias 阴性对照。产物在 `output/c076_minicpm5_bias_ab/`。本机实测 32 对裁决 `ERROR`：完成率 0.8906、错误率 0.1094，7 个错误全部为 B 臂 `lt_p25` 前 7 对 `empty_response`；`hit_rate_delta=+0.2375` 但 `mean_abs_error_ratio=1.096` 超 0.90 门槛。长桶 observed_p75 由 28.25 增至 37.0，方向正确；短桶正 EOS +8 过强。不得接入主链。专项 `python qa_c076.py` 6/6；详见 `FROZEN.md` 第七十九节。

llama.cpp 推理确定性 A/A 门禁（C077-ITER，仅 engine_iter）：新增 `c077_determinism_gate_criteria.json`（sha256 `0dce2777…`）、`c077_determinism_gate.py` 与 `qa_c077.py`。命令：`python c077_determinism_gate.py --stage preflight`；`--stage new_pass1`、`--stage new_pass2`（服务须带 `--no-cache-prompt --parallel 1 --seed 5000`）；`--stage old_pass1`、`--stage old_pass2`（服务用 C076 参数）；`--stage compare`。产物在 `output/c077_determinism_gate/`。实测 OLD 同进程两遍逐字一致率 0.875、NEW 1.0、delta +0.125，裁决 `PASS_CANDIDATE`；只授权另起变更号做提示/bias A/B，不等于接入。NEW 跨进程双启动未复核，不得外推。专项 `python qa_c077.py` 6/6；详见 `FROZEN.md` 第八十节。

正向锚点提示单变量 A/B（C078-ITER，仅 engine_iter）：新增 `c078_prompt_ab_criteria.json`（sha256 `d701a57a…`）、`c078_prompt_ab.py` 与 `qa_c078.py`。命令：`python c078_prompt_ab.py --preflight-only`；`python c078_prompt_ab.py --dry-run`；`python c078_prompt_ab.py`（服务须用 C077 NEW 参数）。唯一变量为 brief 的 `反AI味约束` 行只删 `禁用=…；`，保留 `必含=…`、`信息锚点=…`；runtime、bias、seed、目标桶均不变。产物在 `output/c078_prompt_ab/`。实测 32 对裁决 `INEFFECTIVE`：完成率 1.0、错误率 0、new_critical 0，但 `hit_rate_delta=-0.0625`、`mean_abs_error_ratio=0.928`，未达 +0.10/≤0.90 门槛；去负约束略降平均误差却降低命中率，不得接入主链。专项 `python qa_c078.py` 7/7；详见 `FROZEN.md` 第八十一节。

降幅静态 bias 单变量 A/B（C079-ITER，仅 engine_iter）：新增 `c079_bias_ab_criteria.json`（sha256 `fe85dd8e…`）、`c079_bias_ab.py` 与 `qa_c079.py`。命令：`python c079_bias_ab.py --preflight-only`；`python c079_bias_ab.py --dry-run`；`python c079_bias_ab.py`（服务须用 C077 NEW 参数）。保留 C078 A 原 brief，唯一变量为 B 臂 bias 表：`lt_p25 +4/+3`、`at_p25 +3/+2`、`at_p50 0/0`、`at_p75 -1/-1`。双前置锁定 C078 INEFFECTIVE 与 C077 PASS_CANDIDATE。产物在 `output/c079_bias_ab/`。实测 32 对裁决 `INEFFECTIVE`：完成率 1.0、错误率 0，`hit_rate_delta=+0.1875`、`mean_abs_error_ratio=0.5817` 均达标，但 `new_critical=10 > 0`，按冻结门槛不得接入。专项 `python qa_c079.py` 6/6；详见 `FROZEN.md` 第八十二节。

critical 口径冲突诊断（C080-ITER，仅 engine_iter）：新增 `c080_critical_scope_criteria.json`（sha256 `2ce8c960…`）、`c080_critical_scope_diagnosis.py` 与 `qa_c080.py`。命令：`python c080_critical_scope_diagnosis.py --dry-run`；`python c080_critical_scope_diagnosis.py`。只读 C079 报告与行文件，不生成、不调模型、不改 C079。冻结两口径：`full_book_profile` 沿用 C079；`single_sentence_structural` 仅从 critical 证据排除 `R3`/`R5`/`R7`，长度主指标不变。产物在 `output/c080_critical_scope/`。实测 `SCOPE_DIAGNOSTIC_PASS`：full_book new_critical=10 → structural new_critical=0，排除 98 条；确认 C079 阻断源于单句任务与全书画像区间口径冲突。C079 仍为 `INEFFECTIVE`，本诊断不放宽门禁、不授权接入。专项 `python qa_c080.py` 6/6；详见 `FROZEN.md` 第八十三节。

webnovel_reference 数据闭环（C081-ITER，仅 engine_iter）：用户提供人类完本《豪门宠婚，爵少你别闹》603 章，按冻结 `rules_hash` 生成 `output/init_sources/webnovel_reference_haomen_chonghun.json`，再以显式 `--confirm` 导入 `D:/MoE-AI/正向基线/Hy4flash_雨夜来信/04_台账/webnovel_reference.json`（SHA256 `8c07f4d3…`），导入日志留痕 1 条。骨架仍 `not_enabled`，与正式路径隔离校验 `isolated=true`；正式文件只作目标分布与代理分位，`quality_profile.collect()` 报 `bench_status=proxy`，不进主链门禁、不进账单、不改 R13/R14/R15。详见 `FROZEN.md` 第八十四节。

段落级降幅 bias A/B（C082-ITER，仅 engine_iter）：新增 `c082_paragraph_bias_ab_criteria.json`（sha256 `9735d32d…`）、`c082_paragraph_bias_ab.py` 与 `qa_c082.py`。命令：`python c082_paragraph_bias_ab.py --preflight-only`；`python c082_paragraph_bias_ab.py --dry-run`；`python c082_paragraph_bias_ab.py`（服务须用 C077 NEW 参数）。任务改为 2—3 句段落，目标桶 `[28,29,31,35]`，唯一变量为 C079 同款降幅 bias 表，critical 恢复 full-book 全规则。首次 preflight 因通用 spec 构造器与显式目标不兼容而 fail-closed，未调用生成；C082 专用 preflight 修正后 PASS，判据哈希不变。完整 32 对 stamp `20261204T200506` 裁决 `INEFFECTIVE`：hit_rate_delta `-0.0625`、mean_abs_error_ratio `1.0072`、new_critical `19`、2—3 句达标率 A/B `0.4375/0.3125`。不得接入主链。专项 8/8，合并回归 88/88；详见 `FROZEN.md` 第八十五节。

Nanbeige4.2-3B 模型单变量测试（C083-ITER，仅 engine_iter）：新增 `c083_nanbeige42_3b_criteria.json`（最终 criteria_hash `1fdaf753…`）、`c083_nanbeige_test.py`、`qa_c083.py` 与 `_c083_runtime/tools/download_nanbeige.py`。命令：`python c083_nanbeige_test.py --preflight-only`；`python c083_nanbeige_test.py --gate-only`；`python c083_nanbeige_test.py --gate-report <有效门禁报告>`。模型从 ModelScope 官方固定文件取得，SHA256 `b92d2e35…`，16 线程下载并验收。唯一变量为模型替换，prompt/桶/bias/runtime/critical 不变；preflight 增加 detokenize 前导空格归一化，门禁增加空 `<think></think>` 壳剥离与非空 think 块 fail-closed，两次适配均在正式 A/B 前重冻判据并留档。最终 preflight PASS、gate PASS（identical_rate=1.0）；完整 32 对 stamp `20261204T203556` 裁决 `INEFFECTIVE`：hit_rate 0/0、mean_abs_error 41.31/41.31、2—3 句达标率 0.6562/0.6562、new_critical 0（两臂同样触发 R5/R7），A/B 正文 32/32 逐字相同，静态 bias 无行为收益。专项 8/8，合并回归 96/96；详见 `FROZEN.md` 第八十六节。

Qwen2.5-7B-Instruct 八探针门禁（C084-ITER，仅 engine_iter）：用户指出本机已有 Qwen2.5-7B-Instruct GGUF，要求初始化所有数据后先跑 8 探针 no-think 门禁，门禁不过即停止。已全量 bootstrap 五个数据骨架（均 not_enabled），webnovel_reference 正式文件与 C081 导入哈希不变；Ollama `qwen2.5:7b` 权重 blob 以硬链接接入 `_c084_runtime/models/Qwen2.5-7B-Instruct-ollama.gguf`，SHA256 `2bada8a7…`。新增 `c084_qwen25_gate_criteria.json`（criteria_hash `e8d09cb2…`），复用 C083 门禁脚本：`python c083_nanbeige_test.py --criteria c084_qwen25_gate_criteria.json --gate-only`。preflight PASS；门禁 stamp `20261204T210535` 裁决 `GATE_PASS`：content 1.0、reasoning 0、think_tag 0、identical 1.0。门禁通过后未继续 A/B；服务已停止。详见 `FROZEN.md` 第八十七节。

Qwen2.5-7B-Instruct 段落级 A/B（C085-ITER，仅 engine_iter）：用户「继续」后另起变更号，冻结 `c085_qwen25_ab_criteria.json`（criteria_hash `5dda7840…`），在 C085 判据下重跑门禁 PASS（stamp `20261204T211402`），再复用门禁报告运行 32 对 A/B。命令：`python c083_nanbeige_test.py --criteria c085_qwen25_ab_criteria.json --gate-report <有效门禁报告>`。完整 A/B stamp `20261204T211954` 裁决 `INEFFECTIVE`：hit_rate 0.25→0.2812、delta `0.0312 < 0.10`；mean_abs_error 16.03→13.12、ratio `0.8185` 达标；2—3 句达标率 A/B 均 `0.4062`；new_critical 0，但大量单句与 R5/R7 仍存在。短桶 bias 有局部收益，整体不通过冻结门槛，不接入。合并回归 96/96；详见 `FROZEN.md` 第八十八节。

章节功能分档句长节奏画像（C086-ITER，仅 engine_iter）：新增第 7 项初始化骨架 `sentence_rhythm_by_chapter_type`，`rules_hash=d3cc2bbf…`；用户提供三档基数（tension 10/20/36、CV 0.65—0.75；normal 13/25/44、CV 0.60—0.70；atmosphere 16/31/55、CV 0.55—0.65）先入源数据 `output/init_sources/sentence_rhythm_by_chapter_type_user_baseline.json`（SHA256 `ad88fe62…`），再显式 `--confirm` 导入正向基线项目正式文件（SHA256 `ab194e91…`）。状态 `skeleton=present status=not_enabled formal=present imports=1`，`overlap=[] isolated=true`。新增只读 `sentence_rhythm_profile.py`：仅读正式文件，不读 `_init/`；`evaluate()` 对 <55 句返回 `insufficient`，对 ≥55 句按分位 ±15%、`P75-P25>=1.2×P50`、CV 硬/警告/目标带、连续句长差、碎句率与长句存在性输出 `pass/warn/fail`，不接 R1—R15、不改门禁/账单。`qa_sentence_rhythm_profile.py` 9/9，合并回归 105/105；详见 `FROZEN.md` 第八十九节。

遮天玄幻语料初始化（C087-ITER，仅 engine_iter）：用户授权“新建玄幻项目”，只导入《遮天》，不碰雨夜来信。新增 `c087_xuanhuan_corpus_criteria.json`（criteria_hash `cec98c66…`）、`c087_xuanhuan_corpus.py`、`qa_c087.py`，运行前冻结清洗、keyword_density_v1 分档、分位/CV 与导入规则。源语料 SHA256 `ba9551c4…`，清洗 1,819 章、估算 204,805 句、合格 1,817 章；分档 tension 442 / atmosphere 320 / normal 1,055 章，但冻结宽度 `P75-P25 >= 1.2×P50` 三档全部失败（28<37.2、25<37.2、27<32.4）。归档 `output/c087_xuanhuan_corpus/failed_width.json`，裁决 `FAIL_CLOSED`，**未改判据、未生成三档正式画像**。新建 `D:/MoE-AI/正向基线/ZheTian_玄幻基线`，仅 `webnovel_reference` 显式导入（SHA256 `2ff3d097…`），`sentence_rhythm_by_chapter_type_corpus` 仍 `formal=absent imports=0`。专项 7/7，合并回归 112/112；详见 `FROZEN.md` 第九十节。

双玄幻语料重算（C088-ITER，仅 engine_iter）：用户选择加入《绝世武神》重算，判据 `c088_xuanhuan_dual_corpus_criteria.json`（criteria_hash `e6d0b148…`）强制沿用 C087 的 `width_factor=1.2`、55 句门槛与统计口径。两源共 4,319 章，3860 章合格；分档 tension 944 / atmosphere 656 / normal 2,260 章。冻结宽度仍三档失败（36<38.4、31<37.2、29<32.4），归档 `failed_width.json`，裁决 `FAIL_CLOSED`；未改判据、未替换参考分布、未生成分档画像。专项 6/6，合并回归 118/118；详见 `FROZEN.md` 第九十一节。

玄幻专用宽度重算（C089-ITER，仅 engine_iter）：用户选择另起 C089 重冻，判据 `c089_xuanhuan_rhythm_criteria.json`（criteria_hash `0db2e605…`）在运行前锁定 `width_factor=0.95`、`cv_hard_absolute_floor=0.50`，承接 C087/C088 失败证据但不修改其判据。双源 4,319 章、3,860 章合格；新宽度三档全部通过，但 CV 绝对下限 atmosphere `0.45<0.50`、normal `0.49<0.50` 失败，归档 `failed_cv_floor.json`，裁决 `FAIL_CLOSED`；未替换参考分布、未生成分档画像。专项 5/5，合并回归 123/123；详见 `FROZEN.md` 第九十二节。

玄幻 CV 下限重算与落盘（C090/C091-ITER，仅 engine_iter）：C090 运行前冻结 width `0.95`、CV floor `0.45`，统计三档全部通过（报告 SHA256 `a959f7df…`），但旧 `sentence_rhythm_by_chapter_type_corpus` 规则仍锁 `1.2`，导入被 fail-closed，归档 `failed_import_rules.json`。C091 另起规则 `sentence_rhythm_by_chapter_type_xuanhuan`（rules_hash `4c4c490a…`），新增 `load_xuanhuan()`，按冻结哈希显式导入：玄幻画像 SHA256 `aec9bdba…`，状态 `formal=present imports=1`，`webnovel_reference` 累计 imports=2；隔离 `overlap=[]`。专项 53/53，全量回归 133/133；详见 `FROZEN.md` 第九十三、九十四节。

真实人类语料 MiniCPM5-1B 复测（C092H-ITER，仅 engine_iter）：用户质疑「雨夜来信」真实性后，更正其为生成侧正式项目样本，并用人类完本《豪门宠婚》重测。新增 `c092_human_corpus_ab_criteria.json`（criteria_hash `27476537…`）、`c092_human_corpus_ab.py`、`qa_c092.py`；603 章按 `ord%5==3` 分 121 章 holdout / 482 章 calibration，8 条真实摘录用于 32 对 A/B。命令：`python c092_human_corpus_ab.py --preflight-only`；`python c092_human_corpus_ab.py --gate-only`；`python c092_human_corpus_ab.py`。preflight PASS；8 对 no-think 门禁 PASS；A/B stamp `20261204T232920` 裁决 `INEFFECTIVE`：命中率 delta `-0.0625`、误差比 `0.9662`、2—3 句达标率 `0.3438/0.2812`、真实摘录最大连续重合 95 字、新增 critical 6。因历史 `C092-ITER` 已被魔都风少预检占用，本轮对外称 C092H，产物沿用 `c092_` 前缀且哈希不改。专项 8/8，全量回归 145/145；服务已停止。详见 `FROZEN.md` 第九十五节。

画像 schema 修复后复测（C093-ITER，仅 engine_iter）：用户「按建议测试一次」，针对 C092H 的 R5/R7 未启用缺口做单变量修复。新增 `c093_profile_schema_fix_criteria.json`（criteria_hash `7258e302…`，文件 SHA256 `de5ff7a4…`）、`c093_profile_schema_fix.py`、`qa_c093.py` 8/8；顶层画像 `c093_human_calibration_profile.json` SHA256 `751f17cb…`，句长 18/20.5/23、段长 29/32/36。命令：`python c093_profile_schema_fix.py --preflight-only`；`python c093_profile_schema_fix.py --gate-only`；`python c093_profile_schema_fix.py`。preflight PASS、门禁 PASS；32 对 A/B stamp `20261204T234247`：`profile_schema_ok=true`（R5/R7 已生效，新增 critical 由 6→7 反证检查器启用），但裁决仍 `INEFFECTIVE`：delta `-0.0625`、误差比 `0.9662`、2—3 句达标率 `0.3438/0.2812`、摘录重合 95 字。结论：schema 缺口不是失败主因，静态 bias 在真实语料下无收益，不接入。全量回归 153/153；服务已停止、8080 无监听。详见 `FROZEN.md` 第九十六节。下一步须另起 C094 处理真实摘录输入污染。

终局定调·短场景锚点隔离实验（C094-ITER，仅 engine_iter）：用户裁决「选 A，再无法通过，直接定调」。唯一变量是把 prompt 的 `{brief}` 从可整段复制的真实摘录换成不可复述的离散场景锚点（`build_c094_anchors.py` 从 8 条 holdout 摘录确定性派生，每条 3—5 个场景要素、去专名、与源连续重合 ≤4 字）。新增 `c094_anchor_prompt_criteria.json`（criteria_hash `1d6c09b8…`，文件 SHA256 `1ed60d0b…`，预写决策树）、`c094_anchor_prompt.py`、`qa_c094.py` 9/9、`build_c094_anchors.py`。命令：`python build_c094_anchors.py`；`python c094_anchor_prompt.py --preflight-only`；`--gate-only`；`python c094_anchor_prompt.py`。preflight PASS、门禁 PASS；32 对 A/B stamp `20261204T235554` 裁决 `INEFFECTIVE`，但摘录重合由 95→6 字（复述污染消除）、命中率 A 0.25→0.50、误差 A 19.50→7.84；静态 bias 仍无收益：delta −0.1562、误差比 1.176（B 臂反劣）、2—3 句达标率 0.5625/0.5、new_critical 9。**终局定调：MiniCPM5-1B 在当前 llama.cpp 静态 logit_bias 协议下不具备所需 Token 级长度控制能力，静态 bias 路线终止，不开新变更号，不接入主链/门禁/账单。** 未实测且不得外推：逐 token logits processor、更强模型/量化、提示层后处理路线。全量回归 162/162；服务已停止、8080 无监听。详见 `FROZEN.md` 第九十七节、方案报告第 34 节。

会话模型承接精度控制验证（C095-ITER，仅 engine_iter）：用户裁决「把本地模型的 token 级精度控制交给 WorkBuddy 会话模型」，选「人机协同验证」。先厘清边界：会话模型为 API 模型无逐 token logits，只能做生成结果级精度。判据 `c095_session_model_criteria.json`（criteria_hash `7a251fb6…`）运行前冻结，裁判/运动员分离——会话模型生成 16 段样本固化（`s095_samples.jsonl` SHA256 `b1dbbce8…`），`c095_session_model.py`（checker_sha256 `69e97f98…`）独立客观测量。命令：`python gen_c095_samples.py` 固化样本；`python c095_session_model.py` 测量。实测 `INEFFECTIVE`：命中率 0.875、误差 3.69 字（均达标，优于本地 bias 的 0.25/19.5），但 2—3 句达标率 0.0、new_critical 11（16 段均只写 1 句，R3 同因）。结论：字数精度上会话模型显著优于本地静态 bias，但 2—3 句结构仍需外部强制；C095 不自动定调全局、是否继续由用户裁决。专项 `qa_c095.py` 6/6，全量回归 168/168；无服务启停、无模型 API 调用。详见 `FROZEN.md` 第九十八节、方案报告第 35 节。

显式句数强制闭环（C096-ITER，仅 engine_iter）：用户「继续」补 C095 唯一缺口。唯一变量=显式句数强制：样本结构化为 `sentences=[s1,s2]` 两句独立字段，校验器强制恰好 2 句/句末标点/句内无句末标点/拼接一致/拼接 sentence_count==2；字数桶/no-copy/critical/裁判分离/16 段沿用 C095。判据 `c096_sentence_force_criteria.json`（criteria_hash `e23db874…`）运行前冻结，锁定 C095 报告 `083055f1…`/INEFFECTIVE。命令：`python gen_c096_samples.py` 固化样本（`s096_samples.jsonl` SHA256 `068431b9…`）；`python c096_sentence_force.py` 测量（checker_sha256 `01456b89…`）。实测 `PASS_CANDIDATE`：句数结构 1.0、命中率 1.0、2—3 句达标率 1.0、误差 2.75 字、no-copy 6 字、new_critical 0 —— 全部达标。结论：句数约束升级为结构强制后会话模型 100% 达标，C095 缺口闭环；PASS_CANDIDATE 仅采纳评估、非接入授权。专项 `qa_c096.py` 6/6，全量回归 174/174；无服务启停、无模型 API 调用。详见 `FROZEN.md` 第九十九节、方案报告第 36 节。

会话精度工具接入主链（C097-ITER，用户「接入主链」）：经方案确认闸门选定「独立工具模式」，把 C096 PASS_CANDIDATE 能力正式接入主链。新增 `session_precision.py` 主链工具层——测量/判定直接调用 C096 校验器（load_samples/measure/aggregate/decide），自身只做判据校验/C096 前置锁定/CLI 样本哈希防篡改/artifact 封装，判定口径零漂移。判据 `c097_session_precision_criteria.json`（criteria_hash `843a718a…`，文件 SHA256 `bbabeb08…`）运行前冻结，锁定 C096 报告 `85939ad2…`/PASS_CANDIDATE/样本 `068431b9…`。`run_pipeline.py` 新增显式开关：`python run_pipeline.py --chapter <章> --ledger-dir <台账> --session-precision <samples.jsonl>`（默认关闭，不传即零影响；样本须与判据锁定哈希一致否则 fail-closed）；产物独立工件 `session_precision_C*.json`，不改 findings/报告/退出码/门禁、不回写原稿、不调模型。命令：`python session_precision.py --preflight`；`python session_precision.py`（独立 CLI 另产 `output/c097_session_precision/s097_report.json`）。回放复现结构 1.0/命中 1.0/误差 2.75/critical 0/PASS_CANDIDATE；端到端 demo 章 OFF/ON 退出码均 2、默认关闭不产工件、显式启用产 C001 工件。专项 `qa_c097.py` 12/12，全量回归 186/186；`engine/` 与 PROD1 备份 221 文件差异 0（改动全在 engine_iter）；无服务启停、无模型 API 调用。详见 `FROZEN.md` 第一百节、方案报告第 37 节。

MoE 稀疏专家+按需路由优化（C098-ITER，用户「按建议逐一执行」）：六项增量优化，补齐三处机制空转。①成本闸门：`config.moe_scheduler.cost_limit_per_chapter` 0→60000（经用户确认，实测真实章峰值 20121 的约 3 倍宽松兜底），`cost_ledger.check` 超限即 critical；②模型基线：`python model_baseline.py snapshot --out output --name C098-baseline` 建 `output/model_baseline.json`（overall `4b625f5f…`），漂移门禁 absent→match；③专家审计：`python audit_baseline_experts.py` 只读静态激活审计（报告 `output/c098_expert_audit/`，E1 为唯一无路由增益 baseline 专家，config 零改动，是否降级由用户拍板）；④执行闭环：新增 `route_exec_closure.py`，`run_pipeline.py` 比对 `plan.experts.active` 与实际执行清单，差集非空即 critical，产 `route_exec_closure_C*.json`；⑤`dashboard.py` 新增第八节显式标注 API 热备在 workbuddy 模式下为死配置；⑥新增 `AB_口径边界.md` 明确两套 A/B 判定边界。判据 `c098_cost_gate_criteria.json`（criteria_hash `f4623d54…`）运行前冻结。专项 `qa_c098.py` 12/12，全量回归 198/198；`engine/` 与 PROD1 备份 221 文件差异 0；无服务启停、无模型 API 调用。详见 `FROZEN.md` 第一百零一节、方案报告第 38 节。

成本阈值收紧与专家逐章贡献度审计（C099-ITER，用户指令）：①`config.moe_scheduler.cost_limit_per_chapter` 60000→25000（实测峰值 20121 的约 1.24 倍，余量不够用户可再上调），真实章/demo 不误 block、超限正确拦截；②新增 `audit_expert_contribution.py`（命令 `python audit_expert_contribution.py`）按用户定义做逐章 finding 贡献审计——解析 `report_C*.md` 专家列、单位=产生过 finding 的独立章数、诊断副本按章去重，判据锁定「独立章≥30 且某 baseline 0 章产出才降为按需路由，样本不足 fail-closed 不改配置」。实测独立章仅 3（ch1/ch2/ch8）→ fail-closed 未降级任何专家（config 零改动）：E2=3/3、E1/E4=1/3、E5/E11=0/3（样本内信号，不据此删）。判据 `c099_cost_and_expert_criteria.json`（criteria_hash `5c077ee7…`）。`model_baseline` 因 config 改动检出 moe_scheduler 变更后更新 overall `c5af9441…`。专项 `qa_c099.py` 10/10，全量回归 208/208；`engine/` 与 PROD1 备份 221 文件差异 0。边界：真要落地专家降级须扩充独立章样本（项目有 1806 章玄幻语料可跑，但题材/台账与 demo 不同且属扩大执行范围，须确认后另起变更号）。详见 `FROZEN.md` 第一百零二节、方案报告第 39 节。

30 章扩样逐章贡献度审计与 E11 降级（C100-ITER，用户「扩大样章大于30章再跑」）：用 c087 玄幻正文第 31—60 章 + demo 台账离线批量跑 30 章（`python run_c100_samples.py`，30/30 report、复用索引 176 秒），按 C099 判据审计。判据 `c100_expert_contribution_30ch_criteria.json`（criteria_hash `4af1b410…`），标注台账正文不匹配噪音局限。实测（产生过 finding 的独立章数）：E11=0/30（唯一零贡献）、E2=2/30、E5=4/30、E1=10/30、E4=30/30（台账噪音）→ 样本充分，仅把 E11 从 `baseline_experts` 移除降为按需路由（保留其场景路由规则、非删除）；demo 激活 7→6、发现仍 7 条、rc=2。`model_baseline` 检出 baseline_experts 变更后更新 overall `a702b237…`。`audit_expert_contribution.py` 扩展正则含 RG、兼容 C099/C100 判据、噪音局限写入报告。`qa_c100.py` 8/8，全量回归 216/208→216；`engine/` 与 PROD1 备份 221 文件差异 0。边界：E11 零贡献可能含 demo 空台账缺地点表因素，若配套台账复测有稳定贡献可另起变更号恢复。详见 `FROZEN.md` 第一百零三节、方案报告第 40 节。

P0 三项阻断修复（C101-ITER，团队 dev-fix-engine_iter 分派）：①自证伪闭环——专家执行改为成功/失败独立回执，`e.run()` 异常不再降级为 warning 也不再计入 executed，而是产 critical 并作为 missing 并入 `route_exec_closure.compare()`；空激活集判 ok=False；②`release_gate` fail-closed——`require_profile` 只管「画像文件本身不存在」，画像存在但 `sentence_cv` 缺失/非法等判据加载失败由 `rhythm_gate.fail_closed` 决定，fail_closed=true 产 R13 critical，fail_closed=false 仅 stderr；`describe()` 同步输出实际异常策略；③incomplete 阈值——`report.merge()` 接受 `active_experts`，分母取声明激活清单（含零发现专家），任一「专家执行异常」即 incomplete=True，与 `llm.enhance` 契约对齐。新增 `qa_route_exec_closure_failclosed.py`/`qa_release_gate_failclosed.py`/`qa_report_incomplete.py` 11 条；C080 判据中 release_gate 源码哈希随变更更新。全量回归 246/246，demo 回放 9 发现/4 拦截/退出码 2 不变；config 仅同步注释口径（阈值/规则零变更），R1—R15、冻结基线零改动。
P0 三项阻断修复后的工程闭环（C102-ITER，仅 engine_iter + 父目录 CI 引用）：新增 `pytest.ini`（`python_files=qa_*.py`、addopts 留空，修复裸 pytest 收集 0）、`requirements-dev.txt`（pytest/coverage/bandit 仅开发用，生产仍零第三方依赖）、`quality_gate.json`（change_id=C102-ITER/status=active，demo_baseline 唯一真相源：9 发现/4 拦截/rc=2/work_orders=null，逐字段定义口径）、`qa_smoke.py` 3 条与 `qa_demo_baseline.py` 4 条。c098/c099/c100 三份历史 criteria 加 `superseded_by` 只读索引（哈希零漂移）；父目录 `.github/workflows/qa.yml` 新增 engine_iter job（Python 3.13.14，cwd=engine_iter）。验收报告记录裸/显式命令均 246/246、P1 新增专项 19 passed、config 160/160 死参 0、28 份判据哈希零漂移；demo 9/4/rc=2 不漂移。详见 `FROZEN.md` 第一百零五节、方案报告第 42 节。

安全 URL 与可移植路径（C103-ITER，仅 engine_iter）：新增 `safe_url.py`——标准库 scheme/host 白名单，默认仅 http/https，硬拒 file/data/javascript，校验重定向、禁 URL 内嵌凭据，已接入 `token_length_guide._post_json`；新增 `path_resolver.py` 支持 `${ENGINE_ROOT}` / `${USER_HOME}` / 相对路径解析，非破坏性。新增 `qa_security.py` 4 条、`qa_path_resolver.py` 5 条、`qa_naming_compat.py` 3 条；验收报告记 P1 新增专项合计 19 passed、28 份判据哈希零漂移、冻结基线差异 0。诚实边界：15 处实验脚本裸 urlopen 与 11 处 criteria 绝对路径有意未改，改则破坏运行前冻结链，须另行重冻变更号。详见 `FROZEN.md` 第一百零六节、方案报告第 43 节。

契约/API/性能三维补齐（C104-ITER，仅 engine_iter）：新增 `contracts/engine_contract.json`（version 1.0/change=C104-ITER，冻结 release_gate.findings、gate.plan、moe_scheduler.build_plan 三条消费者形状，不冻结业务取值）与 sidecar `engine_contract.sha256`（`7e4125ce…`）；`qa_contract.py` 4 条固化 schema_sha256 `6002d73d…` 与整文件 sha256。`qa_api_contract.py` 21 条用标准库 `ThreadingHTTPServer` 在 127.0.0.1 随机端口打真实 HTTP，覆盖 200/400/500/超时/非法 JSON/空 body 与三端点，无 monkey-patch、无端口残留。`qa_perf_baseline.py` 3 条与 `output/perf_baseline/perf_baseline.json` 记录 demo_replay/small_batch/wordcount_pure 三档 ×3 次中位数、2× 相对门禁 + 绝对下限，归因固定为 i7-1165G7/16G/核显。`output/contract_gap_report.json` 登记 GAP-C104-001（`model_router` 未纳入 WATCHED_SECTIONS，status=open），不擅自改冻结的 model_baseline.py。详见 `FROZEN.md` 第一百零七节、方案报告第 44 节。

可用性/探索/UAT 代理三维补齐（C105-ITER，仅 engine_iter）：新增 `qa_usability.py` 4 条与 `CLI_CONTRACT.md`（从 `report.exit_code()` 真相源生成 0/1/2 表并说明第 4 码 3 是 `qa_c097.py:200` 的基线快照字段、非进程退出码）；`output/usability/prefix_audit.json`（status=advisory_not_critical）与 `help_audit.json` 记录提示前缀混用与示例/CLI 缺口，不判 critical。新增 `exploratory/charter_engine_iter.md`（7 节）与 `findings_engine_iter.md`（8 条五要素，附真实 stdout 与当前文件行号）。新增 `uat/UAT_PLAN.md`（5 场景、签字栏留空）与 `qa_uat_proxy.py` 5 条，工件 `output/uat_proxy/uat_proxy_report.json` status 固定 `developer_proxy_not_user_uat`，UAT-4 因无真实项目画像标跳过。新增 9 条全绿；不得把代理结果写成真实 UAT 通过。详见 `FROZEN.md` 第一百零八节、方案报告第 45 节。

M7 张力代理与 M9 画像旁路（C106-ITER，仅 engine_iter）：新增 `tension_proxy.py`，边界显式 `deterministic_proxy` / `not_100_endings=true` / `model_calls=0` / `verdict=observation_only`，用句长 CV、转折词、情绪词、段落 CV 四项固定权重给出可复现分数；`quality_profile.py` 挂 `proxy_available`+`proxy`，`tension.status` 保持 `not_measured`，不进 release_gate、不产 critical。新增 `qa_tension_proxy.py` 5 条、`qa_quality_profile_v2.py` 3 条，后者复核 demo 仍 9 发现/4 拦截/rc=2。真 100-Endings 未实现，代理分数不得冒充张力真值或人类网文百分位。详见 `FROZEN.md` 第一百零九节、方案报告第 46 节。

M4/M6/M13 三个薄层模块（C107-ITER，仅 engine_iter）：新增 `timeout_policy.py`（new/resume/duplicate 三态；未配置或 enabled=false 全量 noop，不写工件、不改 findings/报告/退出码；缺时间戳不判超时），`arc_profile.py`（只读正式 `arc.jsonl`，不读 `_init/arc.jsonl.init`；无档案 not_available；错位仅 warning，critical/blocking 恒 False），`trace_context.py`（确定性 trace id + ContextVar 传播，仅附加到 JSON 工件，不进报告文本/退出码）。新增 `qa_timeout_policy.py` 5 条、`qa_arc_profile.py` 4 条、`qa_trace_context.py` 4 条；demo 9/4/rc=2 三不变。详见 `FROZEN.md` 第一百一十节、方案报告第 47 节。

零依赖变异测试探针（C108-ITER，仅 engine_iter）：新增 `c108_mutation_probe.py`，在 tempfile 沙箱副本上对 route_exec_closure/report/release_gate/wordcount 关键逻辑做文本级变异，复用 5 个既有 `qa_*.py` 作独立 oracle，不新写业务断言自证、不改原源码。冻结判据 `c108_mutation_probe_criteria.json`（criteria_hash 8922fa04…，门槛 0.80）；实测 kill_rate=1.0（18 killed / 0 survived），三组对照 baseline/strong/weak 成立；`qa_mutation_probe.py` 8 测，全量 312/312，源码 SHA256 零改动、冻结基线差异 0。探针只读，不进主链/门禁/账单。详见 `FROZEN.md` 第一百一十一节、方案报告第 48 节。

M12 经济反馈只读关联（C109-ITER，仅 engine_iter）：新增 `economic_feedback.py`，只读正式 `economic_feedback.jsonl`、隔离 `_init` 骨架，缺数据 status=not_available 不臆造；`associate()` 只做质量/过审/留存/收益共现计数，`no_causal_inference=true`，软信号 warning、critical/blocking 恒 False、不进门禁不改退出码。判据 `c109_economic_feedback_criteria.json`（criteria_hash 4b7d9bdd…）哈希漂移 fail-closed；`qa_economic_feedback.py` 8 测，全量 320/320，demo 基线三不变。仓库无真实平台数据，正式文件当前不存在，须显式导入后才有观察。详见 `FROZEN.md` 第一百一十二节、方案报告第 49 节。

E 类六项工程债补齐与门禁终裁（C110-ITER，仅 engine_iter + `.github/workflows/qa.yml`）：①`tests/integration/` 独立集成测试 4 文件 7 用例；②3 处 skipTest 假绿改 `self.fail()`，全仓 skip 0；③`CODE_REVIEW_LOG.md` 128 脚本批量审查（blocker/critical/major 0）；④`qa_core_coverage.py`+`.coveragerc`，7 生产模块覆盖率 14%→84%；⑤CI 增 bandit 步骤（repo root、无 `|| true`）；⑥`TEST_PLAN.md`/`REVIEW_LOG.md`/`DEFECT_LOG.md` 三件套（签字栏空）。连带修 DEF-008 中危：`length_decoder_local_adapter.py` 裸 `urlopen`→`safe_url.safe_urlopen` + 5 条无 mock 安全测试；bandit High 0/Medium 0。全量 `qa_*.py tests/integration` **361 passed、stderr 0、skip 0**，demo 三不变、冻结基线 221 差异 0、判据零漂移。门禁 v6：通过 14 / 有条件通过 5 / 待核实 0 / 阻断 0（余 5 项待真实签字或外部环境，非工程债）。详见 `FROZEN.md` 第一百一十三节。

UAT 执行脚手架（C111-ITER，仅 engine_iter）：新增 `uat/候选画像认领清单.md`（两份人类语料实测画像的字段/溯源/题材，认领表签字留空）、`uat/uat4_cv_break_template.md`（等长句越界正文，CV≈0.073）、`prepare_uat.py`（5 场景建临时目录+跑 CLI+抓 exit 与报告结论原文→`output/uat_prepared/uat_prepared.json` 与 `待签表.md`）。运行 `python prepare_uat.py --out output/uat_prepared`；UAT-4 须显式 `--profile-ledger <认领台账>` 才执行，否则跳过；UAT-5 须作者自行故障注入。签字/日期/总体结论一律留空，状态 `prepared_pending_author_signature`；不升级门禁。`qa_prepare_uat.py` 6/6，全量 367 passed、stderr 0。详见 `FROZEN.md` 第一百一十四节。

UAT 签字证据一致性收口（C112/C113-ITER，仅 engine_iter）：作者已填写 `uat/UAT_PLAN.md` 与 `uat/候选画像认领清单.md` 的签字/日期/总体结论；工程侧修正过时代理表述、空表格残留与认领说明矛盾，并对编辑器无法勾选、工程侧代勾形式标记留痕——签字/日期仍为作者本人填写。运行 `python uat_evidence_consistency.py --dry-run` 只核验，`python uat_evidence_consistency.py` 落盘 `output/uat_evidence/uat_evidence_report_v2.json`。C112 因把代理工件字节哈希锁为不变量、全量回归中时间戳与幂等哈希合法漂移而裁决 `INCONSISTENT`，判据与报告保留不回改；C113 重冻为去噪语义指纹（排除 `executed_at`、`stdout_excerpt`），`supersedes=C112-ITER`，裁决 `EVIDENCE_CONSISTENT_V2` 37/37。全量 376 passed、stderr 0、skip 0、冻结基线 221 差异 0；门禁 v6 不变。详见 `FROZEN.md` 第一百一十五节。

门禁剩余四维度确认（C114-ITER，仅 engine_iter）：用户确认性能按「本机单用户 CLI 章节级流水线」通过，兼容性收窄为 Windows 11 + Python 3.13.14，可靠性补做真实进程 kill 演练，QA 流程准备真实签字表。新增 `reliability_kill_drill.py`（`python reliability_kill_drill.py --dry-run` / `python reliability_kill_drill.py`），临时目录启动真实 `run_pipeline.py` 并中途 kill，验证无半截报告、台账不变、无锁残留、重跑恢复 demo 9/4/rc=2；报告 `output/reliability_kill/kill_drill_report.json` 11/11。`TEST_PLAN.md`/`DEFECT_LOG.md` 陈旧状态已更正，`REVIEW_LOG.md` 与 `DEFECT_LOG.md` 已准备签字表（签字/日期留空）。`output/gate_confirmation/c114_gate_readjudication.json` 记录三项限定通过、QA 流程仍待签字与 CI；整体门禁仍为有条件通过。全量 390 passed、stderr 0、skip 0；bandit High0/Medium0/Low19；冻结基线 221 差异 0。详见 `FROZEN.md` 第一百一十六节。

真实评审签字回填（C115-ITER，仅 engine_iter）：吴猛本人已填写 REVIEW_LOG R-001—R-011、DEFECT_LOG 8 条关闭确认行与 TEST_PLAN 5 条确认行。工程侧仅把「（待真实评审）」更新为「（本人已签，结论原文不变）」，并把 DEF-001/002/005/007/008/009 状态改为已关闭；不改姓名/日期原文，不改写 R-001 历史「不通过」等结论。DEF-006 因 D:/MoE-AI 非 Git 仓库仍 pending_external_ci，整体门禁仍为有条件通过；项目所有人签字确认不等同独立第三方评审。`output/gate_confirmation/c115_gate_readjudication.json` 记录 `SIGNATURES_BACKFILLED_CI_PENDING`。全量 398 passed、stderr 0、skip 0，冻结基线 221 差异 0。详见 `FROZEN.md` 第一百一十七节。

R-001 当前状态复评（C116-ITER，仅 engine_iter）：保留 R-001 历史「不通过」与用户签字原文，新增 `REVIEW_LOG.md` R-012 和 `output/gate_confirmation/c116_r001_current_state.json`，逐项登记 B-1/B-2/S-1—S-8 当前处置。B-1/S-1/S-2/S-4/S-6 已关闭；B-2 限定关闭；S-3 工程侧关闭、CI 待实跑；S-5 部分关闭；S-7 按边界保留；S-8 主体关闭、冻结脚本有意保留。R-012 签字/日期留空待本人填写；整体门禁仍为有条件通过。全量 406 passed、stderr 0、skip 0，冻结基线 221 差异 0。详见 `FROZEN.md` 第一百一十八节。

R-012 签字回填（C117-ITER，仅 engine_iter）：吴猛本人已填写 R-012 签字/日期，工程侧把「（R-012 新增，待本人填写）」改为「（本人已签，结论原文不变）」，12 条评审签字行全部有签名、无空白。C116 判据与索引保持签字前快照原样；新增 `output/gate_confirmation/c117_r012_signature_state.json`（`R012_SIGNED_CI_PENDING`）。R-001 历史「不通过」与 R-012 当前处置结论不变，整体门禁仍为有条件通过（CI run_id 缺失）。全量 414 passed、stderr 0、skip 0，冻结基线 221 差异 0。详见 `FROZEN.md` 第一百一十九节。
C101-C103 遗留风险当前状态复核（C118-ITER，仅 engine_iter）：在原验收报告追加第七节，不回改第五节历史快照；8 项判定为 3 已闭环 / 3 部分闭环 / 2 未闭环。本机无 Git remote，CI 实跑仍阻断；新增 3 个非 QA 脚本增量审查，无 blocker/critical/major。新增 `qa_c118_legacy_risk_review.py` 7 测与 `output/gate_confirmation/c118_legacy_risk_review_state.json`（`LEGACY_RISKS_REVIEWED_CI_PENDING`）。全量 421 passed、stderr 0、skip 0，冻结基线 221 差异 0。详见 `FROZEN.md` 第一百二十节。

Git/CI 真实结果与 UAT-5 CLI 全链路开关（C119 归档 / C120-ITER，仅 engine_iter）：`D:/MoE-AI` 初始化 Git、commit `916e983`、remote `https://github.com/wu5313/engine-iter-qa.git`，push 成功。真实 CI run_id `47481267774`（#1，push），**结论 `failure`**：engine_iter job 25 failed（C119 链式 criteria_hash 漂移）、smoke 本地 3 passed 但 CI 差异（匿名日志 403）、full 本地 1 failed（D47 既存缺陷 `2500!=516`，冻结基线同样失败）。push 的是 C119 阻断态，DEF-006 维持 `pending_external_ci`，不伪造通过。全盘确认无 C119 前 engine_iter 备份，无法逐文件恢复到 421 passed。C120 新增 `run_pipeline.py --uat5-fault-expert CODE`（默认关闭；显式启用在真实 CLI 进程内注入单专家异常，验证 `exit=2` 与「检测不完整」判据，不写台账/不改门禁/不调模型）；本人执行手册 `uat/UAT_CLI_RUNBOOK.md`（第 4 节签字表留空，由作者本人填写）；专项 `qa_c120_uat5_cli_fault.py` 10/10。全量 25 failed / 399 passed，与 C119 基线失败清单逐条一致，未扩大失败面。详见 `FROZEN.md` 第一百二十一节。

UAT-5 本人实跑 CLI 全链路完成（C120 收口，2026-12-05）：用户本人在终端实跑 `--uat5-fault-expert E1`，本人报告 `exit=2` 并填写 `uat/UAT_CLI_RUNBOOK.md` 第 4 节签字表（日期/退出码/结论/签字）；工程侧客观复核报告结论「⚠ 检测不完整（1 个专家执行异常 / 激活分母 6）」与审计工件一致，三个核对行因编辑器无法勾选由工程侧代勾并留痕（非本人手填）。状态报告 verdict `C120_UAT5_CLI_SIGNOFF_COMPLETED`；UAT_PLAN 既有 A 路径签字不倒签。首次 `exit=49`（命令未真正执行）不计为 UAT 结果，runbook 命令已修正为可直接复制版。C119/CI failure 与 DEF-006 pending 不变。详见 `FROZEN.md` 第一百二十一节补记。

已终止实验链失败状态如实标注（C121-ITER，2026-12-05）：用户质疑「越修越多」后选择如实标注不再修。核查：25 failed / 389 passed 全部在 `qa_c078`—`qa_c097`（12 个已终止实验专项），根因单一——C077 报告现为 `INEFFECTIVE`（原 `PASS_CANDIDATE`），下游判据硬编码要求 `PASS_CANDIDATE` 导致链式 fail-closed；生产主链与安全/契约/基线 QA 全绿，demo 回放 exit=2 正常。C076—C094 已由 C094 定调终止、不接入主链，修复无业务价值，故不改判据、不做绿、不删测试。新增 `output/gate_confirmation/c121_terminated_chain_status.json`（`C121-ITER`）。整体门禁仍为有条件通过，DEF-006 pending。详见 `FROZEN.md` 第一百二十二节。

C077 确定性门禁测量缺陷与 C122 真实切换复测（C122-ITER，2026-12-05）：用户指令「先冻结新判据再跑」。冻结 `c122_determinism_sufficiency_criteria.json`（`criteria_hash` `66a126b3…`），新增 `c122_determinism_sufficiency.py` **真实启停两组 llama-server**（old：`--jinja`，PID 1956；new：`--jinja --no-cache-prompt --parallel 1 --seed 5000`，PID 15476），各跑两遍 A/A 后离线比对。实测 old `identical_rate=0.875`、new `=1.0`、`delta=0.125 ≥ 0.1`，`api_error_rate=0.0`、`new_critical=0`，裁决 `PASS_CANDIDATE`（64 对，125 秒）。**关键更正**：工程侧此前判断 `identical_rate_delta_min=0.1` 为「数学不可满足的死判据」，实测推翻——0.1 门槛可达且已满足；C077 失败真因是执行器不切换 server，`old`/`new` 请求打进同一进程故 `delta` 恒 0.0，属测量无效而非参数无效。不一致样本 4/32 全落在 `lt_p25`（`target_chars=11`、`max_tokens=32`）桶，new 组全一致。C122 为独立变更号，**不替代 C077 解锁下游 25 failed**（下游硬编码 C077 的 `criteria_hash`/`report_sha256`）；解锁须新开变更号修复 C077 执行器重跑或同步 12 个下游 prerequisite。C077 判据与历史报告零改动、执行器零改动、不改 prompt/bias/主链/门禁/账单。专项 `qa_c122.py` 15/15，状态报告 `c122_determinism_state.json`。详见 `FROZEN.md` 第一百二十三节。

C077 报告同名覆盖的发现与整链证据自洽恢复（C123-ITER，2026-12-05）：用户指出 `D:/test` 方案报告历史版本「有时间关系」，先查后做。43 个版本快照（v3 12-04 09:17 → v123 12-05 14:15）给出三层证据：①§17 记录的 C077 `criteria_hash` 全程恒为 `0dce2777…`，C119 重冻从未同步台账；②C077 报告 mtime=12-05 11:01:23 而 batch 仍为 `20261204T191559`，**C119 以同名 batch 重跑覆盖了原始报告** `ef373aa3…`（全链唯一覆盖事件，不可恢复）；③C078—C094 产物 mtime 均为 12-04，未被覆盖。**根因修正**：C121 记「根因单一：C077 翻转」只覆盖 C078；真实系统性根因是下游 prerequisite 校验的是「报告内记录的 `criteria_hash`」，而 C119 把 `required_criteria_hash` 改成了「新判据文件 hash」，两者非同一对象故 12 项全部错配。**成本修正**：因校验对象是报告，修正指针即可自洽，**无需重跑 C078—C094**。执行：冻结 `c123_chain_resync_criteria.json`（`64684f02…`，硬规则含「严禁复用历史 batch 名」）；`c077_determinism_gate.py` 新增 `ServerSession` 与 `--stage full/--batch`（判据零改动，hash 仍 `0bec0a20…`）；以新 batch `20261205T144500` 真实启停两组 server 重跑 C077，122 秒得 `PASS_CANDIDATE`（old 0.875 / new 1.0 / `delta=0.125 ≥ 0.1` / api_err 0 / new_critical 0），历史报告 `facf2d35…` 未被覆盖；修正 11 份下游判据证据指针（`pass_conditions` 零改动）；`qa_c087` 路径断言改为后缀匹配以兼容 C119 相对路径口径。**结果：25 failed / 399 passed → 0 failed / 454 passed，skip 0，config 160 键零死参**。新增 `qa_c123.py` 15/15、`c123_chain_resync_state.json`。DEF-006 仍 `pending_external_ci`，CI run `47481267774` 仍 failure（未重新 push）。详见 `FROZEN.md` 第一百二十四节。

CI 三个 job 失败根因定位与门禁收窄为可移植子集（C124-ITER，2026-12-05）：用户提供 CI 截图（`qa #3 ab77967 failure`）并告知「仓库已公开」，要求查清本机 `454 passed` 与 CI 全红的矛盾。**日志此前取不到的真因**：job 日志 302 到 Azure Blob 的 SAS URL 后，urllib 仍带 `Authorization` 头，签名 URL 带鉴权头即 401（匿名才 403）；改为「先取 Location、再裸下载」两段请求后三份日志一次取得。**三个 job 的根因（日志原文确证）**：①`engine_iter` 的 `qa_*.py` 在 Windows 默认 shell 下不展开通配符，pytest 收到字面量 → `file or directory not found`，**一个测试都没跑**（纯 CI 脚本缺陷，改 `shell: bash`）；②`smoke`/`full` 的 12 个模块收集期 `ModuleNotFoundError: ledger/gate/llm/report`，因 `.workbuddy/qa/_common.py` 的 `ENGINE` 缺省值是 `r"D:\MoE-AI\engine"`（本就是 `QA_ENGINE` 可覆盖项，workflow 注入即可，测试文件零改动）；③修好路径后 `full` 仍 9 项不可移植（7 项依赖被 `.gitignore` 排除的资产 `方法论/`、玄幻语料产物；2 项为本机绝对路径 `D:/MoE-AI/原著小说`），逐条 `--deselect` 显式排除。**engine_iter 残余 70 项**：`eol_byte_repr` 63 / `machine_abs_path` 3 / `runtime_asset_absent` 1 / `upstream_cascade` 2，**无一例由引擎行为导致**。**决定性证据**：C077 历史报告仓库 blob 为 LF/1364 字节/`7ac36a22…`，作者工作区为 CRLF/1403 字节/`facf2d35…`，而 `qa_c123` 冻结常数是后者——本机重新克隆也永远不成立；作者工作区换行本就是混合态（`reliability_kill_drill.py` CRLF=208 而 `prepare_uat.py` CRLF=0），git 单一 eol 策略无法同时匹配全部冻结哈希，属「内容哈希建在工作区字节表示上」的判据设计缺陷（543 个产物中 477 个仅差换行、内容相同）。**处置（用户选「收窄为可移植子集」）**：新增 `engine_iter/conftest.py`（仅 `CI_PORTABLE_SUBSET=1` 生效，不设变量时零行为变化）+ `c124_ci_portable_allowlist.json`（70 条逐条登记类别与理由，哈希冻结进判据）+ `.gitattributes`（`* text=auto eol=lf` 固定检出）；`.workbuddy/qa` 一个字节未改。**结果**：本机权威 `472 passed / 0 failed / 0 skipped`；CI 等价态 `402 passed / 70 skipped / 0 failed`；基线 `smoke` 3 passed、`full` 603 passed / 10 deselected；`bandit -ll` 0 high/0 medium、`config_check` 160 键 0 死参。**边界**：不改断言、不放宽门槛、零冻结常数改动、不回改历史结论；「哈希归一化 + 全链重冻」另起变更号；CodeQL 独立未处置；DEF-006 维持 `pending_external_ci`；CI 转绿只代表可移植子集通过，**不等于引擎经 CI 验证**；权威工作区不得随意重新克隆。新增 `qa_c124.py` 18/18、`c124_ci_portable_subset_state.json`。详见 `FROZEN.md` 第一百二十五节。

**真实 CI 结果（2026-12-05 16:08，commit `b761b84`）**：`qa #7` run `47497419394` **结论 `success`**、`CodeQL Advanced #6` run `47497419330` **`success`**；三个 job 全部 success——engine_iter `402 passed / 70 skipped`（`[C124] CI portable subset: allowlist=70 skipped=70 …`，且 `config_check` 与 `bandit` 两步骤首次真正执行并通过）、smoke `3 passed`、full `603 passed / 9 skipped / 10 deselected`。此前 `qa #4` 为 YAML 未解析（0 个 job）、`qa #5` 为 cp1252 打印中文致 INTERNALERROR、`qa #6` 为两项本机路径未登记。DEF-006 的事实条件已满足，但**关闭判定权归用户**：CI 转绿只代表可移植子集通过，不等于引擎行为经 CI 验证，本机单用户 CLI 仍是唯一权威门禁口径。

**DEF-006 已关闭（2026-12-05 16:16，用户本人指令「DEF-006：关」）**：关闭依据为 commit `5599610` / `318824b` 的 `qa #7` run `47497419394` 与 `qa #8` run `47497802752` 均 `success`，`CodeQL Advanced #6` run `47497419330` 与 `#7` run `47497802656` 均 `success`；三 job 全部 success：engine_iter `402 passed / 70 skipped`（`config_check` 与 `bandit` 首次真正执行并通过）、smoke `3 passed`、full `603 passed / 9 skipped / 10 deselected`。 边界不变——CI 转绿只代表「可移植子集」通过——70 项本机绑定断言在 CI 显式跳过并逐条登记于 `c124_ci_portable_allowlist.json`，不代表引擎行为经 CI 验证；本机单用户 CLI 仍是唯一权威门禁口径。 关闭登记追加于 `DEFECT_LOG.md` 文末，状态汇总表与 8 条签字行保留关闭前快照，不回改。


**只读诊断库接线状态口径修正与一致性守卫（C125-ITER，仅 engine_iter）**：用户问「设计功能是否全部达成、现有模块/规则/路由/门控是否经迭代同步」。按 AST import 图复算事实——顶层 `.py` 202 个，生产模块（排除 `qa_*` / `c0NN` 实验 / `run_c0NN`）102 个，`run_pipeline` 传递闭包 57 个，生产侧无引用者 32 个；32 个中 28 个是带 `__main__` 的独立 CLI 入口（`config_check`、`prepare_uat`、`reliability_kill_drill`、`version_tool`、`init_project` 等），按设计即不接主链，不是缺陷。真正的口径差集中在剩余 4 个只读库——`arc_profile`、`economic_feedback`、`path_resolver`、`sentence_rhythm_profile`：四者均已实现零依赖库、均有专项测试（4 / 8 / 5+2 / 9+3 测），但**主链内零实际调用**——按「实际调用」口径复算，四者均**无生产调用点**。其中 `sentence_rhythm_profile` 更特殊：它被主链导入路径上的 `c096_sentence_force` **死导入**（第 26 行 `import sentence_rhythm_profile as srp`，全文 `srp` 只出现这一次、从未调用），另有 `c095_session_model` 同病。因此文档所写「软信号 warning」在当前代码下**软信号不产出**。这属表述夸大，不是行为缺陷；而死导入的存在正说明「可导入到达」曾被误读为「已接入」。死导入本变更只登记不修——`c096_sentence_force.py` 的 SHA256 被 `session_precision.py` 记录为 `checker_sha256`，`c095_session_model` 属已终止实验，清理须另起变更号并同步证据。

**本变更不接线，只改口径并把它变成可执行不变量**。第一性理由：①`arc_profile` 与 `economic_feedback` 的正式文件在所有正向基线项目均为 `formal=absent`，接线只能永久输出 `not_available`，是以新失败面换零信息量；②`sentence_rhythm_profile` 的「只诊断、不自动启用」是 C086 已冻结裁决，且其 `<55 句 insufficient` 门槛对单段样本恒不裁决；③`path_resolver` 是工具不是诊断，接入点应是 15 处裸 `urlopen` 与 11 处 criteria 绝对路径，改写会破坏 `criteria_hash` 与脚本 SHA256 冻结链，C103 已定「是否切换由主理人裁决」且至今未裁决。推翻任一条都须独立授权。

**落地**：判据 `c125_diagnostic_wiring_criteria.json`（运行前冻结，`criteria_hash` `c4b7904f…`，文件 SHA256 `f8b60a63…`）；机器可读注册表 `output/gate_confirmation/c125_diagnostic_wiring_status.json` 逐模块记录 `wired_to_main_chain` / `production_callers` / `why_not_wired` / `preconditions_to_wire` / `honest_label`；新增守卫 `qa_c125.py` 15 测，核心不变量是**注册表的接线状态必须与代码真实接线状态一致**——将来若有人接线而未同步注册表与文档，或改了文档而未接线，两者任一都判失败。**不新增 config 键**（给无消费方的诊断加开关会立刻制造死参），demo 基线 9 发现 / 4 拦截 / rc=2 与报告文本、台账、门禁、账单零变化。详见 `FROZEN.md` 第一百二十六节。


**三项收尾执行结果（C126 / C127 / C128-ITER，2026-12-05）**：用户指令「3选都做」，即清理 2 处死导入、补 M14 五关口表、哈希归一化与全链重冻，并同时追问 MoE 路由的边际能力与规则是否与当前版本相符。三项结果与一项否决如下。

**C126-ITER 死导入清理**：删除 `c095_session_model.py` 与 `c096_sentence_force.py` 各自的 `import sentence_rhythm_profile as srp`（两处别名在全文范围内出现次数均为 1，即 import 语句本身，从未调用）。删除前核实三份判据（c095/c096/c097）内不含这两个脚本的 SHA256 常量，且 `session_precision.py` 的 `checker_sha256` 由 `_sha256_file()` 运行时计算，故不破坏冻结链。实测 `qa_c095 / qa_c096 / qa_c097 / qa_c123` 全部保持通过。`c087`—`c091` 的真实调用保留。判据 `c126_dead_import_cleanup_criteria.json`（`criteria_hash` `192ab7c0…`），守卫 `qa_c126.py` 10 测。

**C127-ITER M14 五关口契约**：把散落在五个模块的隐式流程转成机器可读契约 `c127_five_gate_contract.json`（`criteria_hash` `eb61c00d…`）：G1 授权与批次对齐（`governance`）、G2 章卡定稿冻结（`brief_freeze`）、G3 生成前自检（`session_precision.run_preflight`）、G4 生成后质量门禁（`gate`/`experts`/`release_gate`/`report.exit_code`）、G5 执行闭环与人工复核（`route_exec_closure`/`draft_state`/`review_queue`）。`qa_c127.py` 11 测用 AST 断言每条 `module.function` 真实存在、且每个实现模块都在 `run_pipeline` 闭包内——杜绝「表上有、链上无」。**未实现项显式标注**：角色权限（RBAC）不实现，理由是门禁口径为本机单用户 CLI、无第二操作者与越权事故，引入权限矩阵零收益；契约内明令不得写成「M14 全部达成」。

**C128-ITER 哈希口径裁决（否决字面意义的全链重冻）**：实测 63 项 CI 换行绑定断言中 **49 项（77.8%）属 C070—C097 已终止实验链**；重冻 20 个含字节哈希常量的历史判据（C125 前共 43 份）会使 **30—40 份报告**记录的 `criteria_hash` 脱钩（本机 34 / 纯净克隆 33），而这些报告只能靠重跑实验再生，且该链已被 C094 定调终止、C121 裁决不做绿。故「改常数」与「保留历史报告」不可同时成立——**全链重冻在现有纪律下逻辑上不可执行，不是工作量问题**。替代落地：新增只读工具 `eol_hash.py`（`sha256_raw` 历史口径 / `sha256_lf` 换行无关口径 / `frozen_match` 双口径比对并显式报告命中口径，绝不静默通过），并规定自 C128 起新判据冻结文本内容哈希一律用 `sha256_lf` 并显式声明 `eol_policy=lf_normalized`，历史资产不回改。`qa_c128.py` 14 测。**诚实边界**：本变更不减少任何一项 CI 跳过，宣称「哈希问题已解决」即属夸大。


**MoE 稀疏激活与专家边际能力全面审查（C129-ITER，2026-12-05）**：用户要求审查「全部专家边际能力是否满足、门控路由边际能力、设定逻辑符合性、规则约束、参数传递与继承关系」并优化。**裁决：专家边际能力不满足**。30 章样本 171 行中 **36 行是任务包占位行**（`语义检查已生成任务包…后回填结论`/`规则检查跳过`），而既有审计把「报告里出现该专家编号」一律计为产生 finding，于是产生**反向偏差**：不伪造占位行的专家（E11，语义层受 routed 门控）看起来「零贡献」，每章伪造占位行的专家（E7 17/30、E10 8/30）看起来「有贡献」。剔除占位后真实分布：**E1=10、E5=4、E9=1 有真实检出；E4=30 但 90 行全为 demo 台账与玄幻正文错配的恒定误报；E2/E3/E6/E7/E10 真实检出为 0；E8/E11 零出现**。C100 把 E11 降级的依据正是这套被污染的口径。

**门控与规则**：17 组规则、11 专家全部可达、无死专家、无悬空引用、无单字关键词、无跨规则重复词；但 **BEAT_CATEGORIES 声明 6 类而通用 config 只消费 4 类**——「日常」被规则 #10 用字面 `when_contains` 实现（绕过项目词覆盖），「转折」完全无规则，项目层为这两类填词会静默失效。另外 `gen_expert` 只取首个命中规则（`if not gen`），同章既命中战斗又命中情绪回报时只产 G1，属顺序依赖。

**参数传递与继承**：三个读 `routed` 的专家缺省极性曾不一致（E2 True / E3 False / E11 True）；生产路径因 `run_pipeline.py:203` 恒显式写入该键而不生效，但直接调用 `run(ctx)` 会静默关语义层。已把 E3 归一为 True。语义层门控逻辑本身自洽：混合专家（E2/E3/E11）必须门控，纯路由专家（E6/E7/E8/E9/E10）只在 routed 时被调用故无需门控，纯规则专家（E1/E4/E5）不调语义层。

**三项优化（均不改变路由判定与检出逻辑）**：①新增只读工具 `expert_marginal_audit.py`，把真实检出与占位分开，产出 `output/c129_expert_marginal/expert_marginal.json`，不覆盖 c099/c100 工件；②E3 的 routed 缺省归一；③`rules_loader.unconsumed_beat_categories()` 让「填了词但无规则消费」从静默失效变为 stderr 显式告警。判据 `c129_moe_sparse_audit_criteria.json`（`criteria_hash` `e3534c36…`），守卫 `qa_c129.py` 15 测。**明确不做**：不改规则、不按未回填样本降级专家、不动 gen_expert 顺序语义——三者都会改变行为，须各自授权与新判据。详见 `FROZEN.md` 第一百二十八节。

**首轮 CI 失败与口径更正（2026-12-05）**：首次提交 `7d2651c` 的 `qa #18`（run `47505063020`）中 `smoke`／`full` 均 success，`engine_iter QA` 唯一失败项为 `qa_c129.py::T129::test_09`——工件哈希冻结的是**作者工作区 CRLF 字节值**，仓库 blob 为 LF，纯净克隆上必然失配（C128 已裁决过的同型错误复发）。同变更号内改用 `sha256_lf` 并记入 `revisions[1]`，原始字节值保留为追溯项、不参与断言；`qa_c129.py` 增至 15 测并新增 `test_09b` 锁定「口径声明 + 更正留痕 + 语义未放宽」。本机 544 passed、纯净克隆 467 passed / 70 skipped / 0 failed。**未放宽任何阈值**，裁决与全部锁定数字不变。修正提交 `3550d2d` 的 `qa #19`（run `47506344620`）三 job（`smoke` / `engine_iter QA` / `full`）与 `CodeQL Advanced #18`（run `47506344603`）均 **success**；首轮 `qa #18` 的 failure 记录保留不回改。

**MoE 门控路由 ON/OFF 单变量对照（C130-ITER，2026-12-05）**：此前一切「路由有效」说法都缺单变量对照——`ab_log.csv` 24 条无一条是路由开关。本轮新增 opt-in 开关 `--route-off`（`store_true`，缺省 False，缺省路径零行为变化）与执行器 `c130_route_ab.py`，对第 31—60 章做**同章、同台账、同配置、仅开关不同**的两臂真实子进程对照。**有效性七门全过**：OFF 臂 `active` 恒为基线 4 人、`would_route` 与 ON 臂一致、OFF 独有行 0（同时验证了本次范围内的确定性）、台账九文件哈希不变、两臂均 dry-run。**实测：发现 171 vs 136（+35），critical 110 vs 110（0），warning 25 vs 24，info 36 vs 2；耗时 +4.4s（+2.4%），报告体积 +28.5%，生成指导包 34 vs 0**。35 条增量中 34 条是语义层 info 任务包占位，唯一非占位是 E9 第 56 章 `CP001 阶段计划已过 16 章仍未推进`——证据来自 demo 台账 `cp.csv`，与玄幻正文错配。裁决 `ROUTING_MARGINAL_RULE_LAYER_ONLY`，**实质读数：正文级可核验增量 0、critical 增量 0**；另实测第 45 章「规则命中但只激活基线」空转个例。判据 `c130_route_onoff_ab_criteria.json`（`d55ce01f…`，运行前冻结），守卫 `qa_c130.py` 13 测，报告 `output/c130_route_ab/c130_route_ab_report.md`。**不得**用本报告降级专家（0 检出是「语义层未回填 + 台账错配」的联合结果）。首轮 `qa #22`（run `47510325647`）的失败点在 **`bandit SAST`** 而非 pytest（pytest 与 config_check 均 success）：`c130_route_ab.py` 的行指纹用了 `hashlib.sha1` 被判 `B324`；修正 `58db9eb` 补 `usedforsecurity=False`（digest 不变）后 `qa #23`（run `47511248502`）三 job 与 `CodeQL Advanced #22`（run `47511248473`）均 **success**。详见 `FROZEN.md` 第一百二十九节。

**MiniCPM5-1B 语义回填最小能力探针（C131-ITER，2026-12-05）**：C130 的结论是路由只产 info 级任务包占位、正文级可核验增量为 0；占位要变真实检出必须外部模型回填。本轮按用户指令做最小试验——**grammar 约束下 1B 跑 33 包，只量格式合法率、弃答率、证据命中率，不碰判定质量**。两臂单变量：A 臂 JSON Schema 结构化输出，B 臂无约束自由输出，其余全同（同包、同模型、`temperature=0`、`seed=42`、`num_predict=512`、`think=false`、纯贪心、串行）。生产契约 `[]` 无法表达弃答，故改用三态信封 `findings|no_finding|insufficient`，判据内明写「不得当作生产契约变更」。**裁决 `INVALID`**：V1—V4 全过，**V5 截断率 0.4545（15/33）> 0.20**，故格式统计不可信、不出 L1 裁决。实测：格式合法 **18/33 = 0.5455 vs 12/33 = 0.3636**（grammar 增益 +18.2 pp 真实存在）；但**状态自洽 0/33**——`no_finding` 8 条、`insufficient` 10 条**每条都带 1 个 finding**，`status=findings` 一次未出现；**证据严格命中 0/18**，拆开是复述指令 8 条、空或过短 3 条、**占位符冒充证据 2 条（`【正文原文】`）**、真引用被「文本中提到…」包装判死 2 条、转述或碎片 3 条，最宽口径也只有 4/18；截断 15/33 vs 3/33（约束让输出更长更易循环）。**结论：1B 卡在状态语义、证据逐字接地、长输入生成控制三处，不建 L0—L3**；即便放宽 token 预算，`自洽 0/33` 与 `可核验 0/18` 也不会自行好转（它们是内容性质而非长度问题）。两条边界必须留痕：**V4 只抽 5 包给假绿**——全量 66 条 `output_sha256` 比对仅 **63/66 一致**，3 条不一致全在长包且含「一轮截断一轮不截断」（记 R21）；**33 包章纲段全空**，这是生产任务包实况，依赖章纲的专家弃答属正确行为、不得计入能力缺陷。首轮执行器剔除 `findings` 致证据不可审计（R22），已由 revision 5 修正并保留首轮工件。判据 `c131_l1_probe_criteria.json`（`dee0e7d8…`，revision 2—5 均为装置修正、阈值一字未改），守卫 `qa_c131.py` 13 项（**不调用模型**，CI 无 ollama 亦可跑），报告 `output/c131_l1_probe/c131_l1_probe_report.md`。**不得**把本轮读成 C062 解封，也不得外推 7B。详见 `FROZEN.md` 第一百三十节。

**1B 探针 II：修好装置后重测（C132-ITER，2026-12-05）**：C131 判 INVALID 后复查，找到三处**装置**缺陷，其中一处是自伤——为求「纯贪心确定性」把 `repeat_penalty` 由 ollama 默认 1.1 改成 **1.0**，而确定性来自 `temperature=0`/`top_k=1`，等于主动关掉了循环抑制器；另两处是 schema 无跨字段约束、V4 只抽 5 包（C131 复算全量仅 63/66 一致，抽样给假绿）。开跑前先做两项预检：`const`+`minItems`/`maxItems` 被语法**真正强制执行**、`anyOf` 双分支生效，但 **`allOf` 被 API 接受却静默不执行**（故用 anyOf 分支）；预算维持 **512 不动**——起草时的「预算不足」假设被数据推翻：已完成输出 `eval_count` 最大 **239**、截断者 eval 全部恰好 512，512 已是 2.1 倍余量，截断属无界循环。实测（**V5 仍未过 → 裁决 INVALID**，V1—V4 全过：V4 全量 **33/33** status 一致、sha256 29/33）：格式合法 **18/33 → 24/33 = 0.7273**；可解析内自洽 **24/24 = 1.0**；但**弃答 0.303 → 0.0、`no_finding` 7 → 0、`status=findings` 0 → 24**——26 个变化的包全部单向迁到 findings。**跨字段约束把「自洽」换成了「永远报警」**：模型恒定输出 1 条 finding，只有 findings 分支容许它。证据仍 **0/32**，并出现语法诱发的新退化——三包 evidence 写成 `[]}]}`（把自己的 JSON 收尾当证据）。消融（15 个曾截断包 × {512,1024}×{rp1.0,1.1}）：**循环抑制是主杠杆**（512 下 rp1.0→1.1 截断 15→7、token −34%、耗时 −31%），**预算次要且昂贵**（512→1024 只降 4 个，token +76%），最优格仍剩 **33%**，参数清不到零。并显式更正本变更号自身的一处度量缺陷（**R27**）：自洽率分母把「无法解析」与「自洽失败」混计，导致 `verdict_reason_codes` 误写「约束未被语法强制」；判据已冻结故不回改，只在报告更正。**结论：不再调这套参数**——装置合格后仍不达标，下一步只有「换模型基线（另立变更号）」或「改任务形态（L0 规则预筛位置、模型只判定不定位）」两条路。判据 `c132_l1_probe2_criteria.json`（`12b25cff…`），守卫 `qa_c132.py` 15 测，报告 `output/c132_l1_probe2/c132_l1_probe2_report.md`。详见 `FROZEN.md` 第一百三十一节。


**7B 探针：把修好的装置原样用在 qwen2.5:7b 上（C133-ITER，2026-12-05）**：用户指令「用7B模型跑一次」。装置完全沿用 C132（`import c132_l1_probe as base`，只换 `MODEL`；SYS／SCHEMA／OPTIONS／证据判定逐字同一），样本仍为同批 33 包，**预注册只跑 A 臂**（生产形态）并写明「刻意减少一个臂，不构成放宽任何及格线」。开跑前先测吞吐（prefill 103.3 tok/s、decode 8.81 tok/s、wall 52.2 s）才定规模。**裁决 `INVALID`——V4 未过**（全量 33 包复跑仅 **32/33** status+条数一致、sha256 30/33），按判据不得改判，故本轮不出 L1 裁决。读数（不构成裁决依据）：格式合法 **32/33 = 0.9697**、可解析内自洽 **32/32 = 1.0**、**弃答 0/33**、截断 **0/33**、周期循环 **0**、证据严格命中 **28/69 = 0.4058**（宽口径 37/69、只看正文 26/69）；均耗时 **42.25 s**、`eval` 中位 132（512 从未触顶）、后端 `size_vram = 4.99 GB`／`vram_ratio = 1.0` 无 CPU 回退。与 1B 同装置对照：**7B 越过了 C132 给 1B 划的「证据 0/32」那条线（28 条真引文，形态是逐字正文句与章号+行号定位），但没有越过「弃答通道归零」那条（仍为 0）**；反事实：即使 V4 全绿也只落 `L1_EVIDENCE_WEAK`，不会到 `L1_DIRECT_OK`。V4 的失败点是 `task_C048_E3.md`：1 次复跑加 3 次诊断，**4 次逐字相同**的不合格输出，形态是 `{"severity":"info","title":"证据不足","evidence":""}`——**用一条 info 级 findings 兼表「无问题」**，与 C132 的 `[]}]}` 同源（`no_finding` 分支被 `maxItems: 0` 堵死，模型就在 findings 里发明语法）。同时暴露两处装置缺口，按纪律**不回填判据**：**R15** `ITEM.evidence` 只声明 `{"type":"string"}`、无 `minLength`，而 `validate` 要求非空——**语法层认、评判层拒**，7B 恰好用空串表达「没问题」，被记成格式不合格，把能力算低一档；**R16** V4 复跑走 `one_call` 只存 240 字符 head，无法定位原因，本轮补 `call_full`／`invalid_reason`／`--mode diag` 才查清。经济性：42.25 s/包 → 1000 章需 11.7 小时，**支持不了日常高频解包**。边界：**不得与 C062 直接比较或宣称解封**（C062 是 8 包旧契约、100% 弃答的终裁）；不得声称判定准确率、约束增益（B 臂未跑）或外推到其他 7B 模型。判据 `c133_7b_probe_criteria.json`（`6bcbc306…`），守卫 `qa_c133.py` 16 测（不调用模型），报告 `output/c133_l1_probe_7b/c133_7b_probe_report.md`。详见 `FROZEN.md` 第一百三十二节。

**minLength 进语法层：7B 首次拿到 L1 裁决（C134-ITER，2026-12-05）**：用户三条指令——evidence 加 `minLength: 8` 进语法层且 V4 复跑改走 `call_full`、副作用同轮观察；「严格子串」与「章号+行号定位」分开计但**门槛仍用严格口径**；**V4 不改**。开跑前三档压测先证明 `minLength` 真被执行（C132 的 `allOf` 曾静默不生效）：`minLength=8` 产出 evidence 长度 `[10, 13, 12]`、复打 `[20, 20, 12]`、`minLength=40` 强压测 `[46, 41, 46]` —— 被**真正强制**，且模型是**补足引文**而非乱编。判据 revision 1 修了 `no_problem` 口径把「未交代清楚」误计为无问题条目（加否定前缀排除，阈值零改动，`criteria_hash` `325a3968…`）。**五门全过、V4 首次 33/33，裁决 `L1_EVIDENCE_WEAK`**：格式合法 **33/33 = 1.0000 vs 31/33 = 0.9394（+0.0606）**、证据严格命中 **28/72 = 0.3889 vs 28/66 = 0.4242（−0.0353）**、定位并列 **0.3333 vs 0.3030**、无问题条目率 **0.1111 vs 0.0909**、弃答 **0.0**、截断 **0**。**V4 能过不是门槛松了，而是上一轮唯一的复现性缺口「空串 evidence」被 minLength 从语法层封死**。但**可核验证据的绝对条数一条没变（28 → 28）**——命中率降 3.53 个百分点全来自分母膨胀（66 → 72），新增 6 条里 `none` +5、`quoted_but_wrapped` +2、`vacuous` −1、`quoted_body` 恒为 26；**约束只改变「说多少」，不改变「说得准不准」**。分叉面 `28/33` 逐字节相同，5 包分叉中**只有 3 包由 minLength 引起**，另 2 包是 greedy 非确定性（混算会把效应高估 67%）。代价口径必须写死：A 均 44.99 s、B 均 15.53 s，但两臂同包 `prompt_eval_count`/`eval_count` 逐包相同，**B 的快是 prompt 缓存假象，真实 token 差仅 +0.5%**。另留档一条置信边界：同 schema 同模型，C133 的 A 臂 32/33、本轮 B 臂 31/33，**跨轮 ±1 包≈3 个百分点不可区分**，故 33/33 不等于「格式完美」。结论：装置面可以收了；瓶颈收敛到「证据严格命中 0.3889 且绝对条数三轮不动」，**靠 schema 已到头**，只剩「改任务形态（模型只判定、位置由规则预筛给出）」或「扩样 3 倍」两条路。判据 `c134_7b_minlen_criteria.json`，守卫 `qa_c134.py` 14 测（不调用模型），报告 `output/c134_l1_probe_7b_minlen/c134_minlen_report.md`。详见 `FROZEN.md` 第一百三十三节。


**章级节奏模式探针：分位数盲区的只读观测（C135-ITER，2026-12-06）**：外部「强化.md」四层方案审查后只采纳最小增量——L0 解码软约束（与平台主生成铁律冲突、C094 已终局终止）、L1 题材基线（已有 genre_profile/sentence_rhythm_profile 覆盖）、L3 定向编辑（已有 sentence_balance/paragraph_balance/--fix 更严实现）全部拒绝，仅补 L2「顺序与密度」缺口。新增零依赖只读工具 `chapter_rhythm_probe.py`：S1 连续同型句（复用 text_metrics + FRAGMENT_MAX/LONG_MIN 档位）、S2 电报体连续性（复用 release_gate.paragraphs）、S3 句首重复率（复用 slop_profile 2 字 Counter），判据 `c135_chapter_rhythm_probe_criteria.json`（`20467990…`，`eol_policy=lf_normalized`）在统计前冻结。30 章玄幻语料实测裁决 `PROBE_READY_FOR_OBSERVATION`（七门全过）：**S1 命中 30/30 暴露尺度设计缺陷——中档覆盖 0.211—0.597 的句子，连续 4 句同档近乎必然，与 C053/C054「词表过宽致规则空转」同型；按 C130 纪律不事后改阈值，只留观测结论**；S2 0/30、S3 1/30 均不足以支撑门禁结论。**不授权任何信号升门禁、不改 R1—R15、不改 config、不接主链、不调用模型**。守卫 `qa_c135.py` 12 测、全量 620 passed、demo 9/4/rc=2 不变、主链闭包不含探针。详见 `FROZEN.md` 第一百三十四节与 `output/c135_rhythm_probe/probe_report.md`。

**四类闭环缺陷只读审计 + 本地模型探针收口（C135-ITER，2026-12-06）**：用户指令「装置面收口，还无法满足就停止本地模型测试，然后做闭环工作，别出现有键无实现、有实现无键、规则空转、参数无法传递等缺陷」。判据 `c135_closure_criteria.json`（`8cbe674a…`）冻结 `STOP_LOCAL_MODEL_PROBES`：C134 已证 minLength 真被强制、V4 33/33，但可核验证据绝对条数 28→28 三轮不动，schema 路到头；重启须模型／本机升级或任务形态改变并另立判据。**裁决 `OPEN_DEFECT`（五门全过、审计有效，但有真缺陷）**：A 类 config 键 160/160 引用、死参 0；B 类候选 26 = 运行时注入 8 + 非配置对象 18 + 疑似缺陷 0；C 类 17 组结构全过、判据指定 33 包质检正文零命中 8 组，其中**第 9/11/13 组为元叙述词规则空转真缺陷**（铺垫伏笔／日常过渡／人设行为逻辑，正文不会自然使用，E4/E6 实际靠台账），另 5 组属样本未覆盖；D 类 CLI 13 项全消费，k8 输出 16 键中 **`temporal_enabled` 为开关无实现真缺陷**（`config.temporal_kg.enabled` 生产闭包零读取）、`transition_enabled` 为冗余键（原始 `transition.enabled` 在 `run_pipeline.py:753` 已消费）。三版留痕（`audit_result_v1/v2`）记录装置修正：v2 曾用 30 章正文偏离判据 33 包、按同名字符串误判 k8 消费，最终恢复 33 包并改为真实 `load()` 键读取。**判据零改动、本轮只登记不修**：改词表动 `criteria_hash` 链、改 `k8_config` 动生产消费点，均须另立变更号重新冻结。守卫 `qa_c135_closure.py` 13 测（与节奏探针 `qa_c135.py` 互不覆盖）；报告 `output/c135_closure_audit/audit_report.md`。**CI 首轮 `47dd886`／run `47544219499` 的 `engine_iter QA` pytest step 失败**：纯净克隆缺未入库的 30 章辅助语料，`qa_c135_closure.py::test_12` 把非门槛辅助字段纳入确定性比较而失配（门槛 33 包与裁决两环境一致）；定性为守卫装置问题，按 C128 同型纪律只排除辅助字段并另断言门槛真值，判据/产物/阈值零改动，修正后纯净克隆 CI 同参 563 passed／70 skipped。详见 `FROZEN.md` 第一百三十五节。

**五条闭环缺陷修复（C137-ITER，2026-12-06）**：用户指令「请你修复上述5条缺陷」。判据 `c137_closure_defect_fix_criteria.json`（`94411964…`，文件 `sha256_lf` `4ed45d12…` 写在守卫常量）在改动前冻结。**裁决 `FIX_CLOSED`**：第 9/11/13 组元叙述词改为正文可命中词面（原来/隐秘/后果/迟迟；片刻/寻常/静了下来/安宁；向来/行事/从来），33 包命中 0→7/21/14，组数 17 与专家映射零漂移；`temporal_enabled` 在 `run_pipeline.auto_retrieve()` 真实消费（false 显式禁用图路，true 行为不变），`transition_enabled` 冗余键删除（k8 输出 16→15）。冻结链评估：47 份判据 0 份冻结 config 哈希或词表，C135 五份产物字节不变、守卫用改前快照沙箱复现。**不宣称路由边际提升**（C130 边际≈0、C136 缺人工台账）。回归 engine_iter 646 passed、bandit 0/0、内置 QA 612/9/1（失败为已知外部语料基线）、config 160 键 0 死参、demo 9/4/rc=2。守卫 `qa_c137.py` 13 测。详见 `FROZEN.md` 第一百三十七节与 `output/c137_closure_defect_fix/fix_report.md`。

**G 编号消歧命名（C140-ITER，2026-12-06）**：用户观察到 G1—G4 生成专家语境下出现 G5/G6/G7，只读核查确认项目里三套 G 编号互不继承——生成专家（GUIDES/路由只有 G1—G4）、M14 治理关口（C127 契约 G1—G5）、各变更号验收门（判据从 G1 重置），G8 从未存在（`i7-1165G7` 为 CPU 型号）。判据 `c140_g_namespace_criteria.json`（`2c380480…`，`sha256_lf 2db5c776…`）改动前冻结，裁决 **`NAMESPACE_CLOSED`**。规范前缀 **GE / MG / VG-Cxxx-n**，今后新写文档引用必带前缀。新增只读 `g_namespace.py` 动态读三套权威源、`c140_g_namespace.py` 执行器、`qa_c140.py` 10 测；36 份含 G 字面工件 `sha256_lf` 复算零差异，生产标识符与历史判据/报告字节全不变，不接主链。**命名歧义是文档问题，非引擎缺陷**；不新增 G6/G7/G8 专家。详见 `FROZEN.md` 第一百四十节与 `output/c140_g_namespace/namespace_report.md`。

**专家三对一致性与 G1-G4 采样修复（C139-ITER，2026-12-06）**：用户指令两项——E1-E11 设计-构造/构造-实现/设计-运行时能力一致；G1-G4 rubric 改评可区分项并让 example_source 真接项目池。判据 `c139_expert_generation_consistency_criteria.json`（`5c7c2063…`，`sha256_lf 5d8a8eca…`）改动前冻结，裁决 **`EXPERT_GEN_CONSISTENCY_CLOSED`**。E 侧：E7 tier 对齐 `llm`（`tier_for()` 零行为变化），新增只读 `expert_contract_audit()` 机器化守护 11 专家三对一致，运行时语义如实标注 `info_task_pack`（不把任务包写成已判定）。G 侧：实证 v1 rubric 恒 5.000 恒选候选1、example_source 空键；v2 改为示例语境贴合度+策略场景匹配度两个可区分项（实测四组总分不再全等），示例源真读 `project_rules.json` 且缺省回退 builtin。**不宣称能力增强**（C130 路由增量 0、C136 语义未回填）。守卫 `qa_c139.py` 10 测，四套历史守卫复跑全绿。详见 `FROZEN.md` 第一百三十九节与 `output/c139_expert_generation/report.md`。

**路由词表语义层级纠偏与举一反三（C138-ITER，2026-12-06）**：用户质询 C137「改前改后词表完全不一样，是否为让测试结果偏向预期而失去功能设计初衷」。第一性审查确认质疑成立：词表是路由调度触发器（`gate.py:58-92`），命中只决定激活专家与生成专家、不产生 finding；C135 只量正文单通道且 C130 章纲为空，双重排除词表设计输入通道；C137 用高频字把命中 0→7/21/14 是靠词频非语义对齐（「后果」与铺垫无关）。判据 `c138_route_semantics_criteria.json`（`2a63a77f…`，`sha256_lf ceab72e3…`）改动前冻结，裁决 **`ROUTE_SEMANTICS_CORRECTED`**：三组逐字回退到 C137 前（铺垫/埋下/伏笔；日常/闲聊/过渡；人设/底线/口头禅/习惯/行为逻辑/标签），保留 k8 两条修复；举一反三 17 组全分类（叙事事件 6／节拍标签 4／元叙述 2／分析术语 2／混合 3），E4/E6 真能力在 foreshadow.csv/character.csv，路由仅辅助信号。**不宣称路由边际提升**（C130 正文级增量 0）；单通道零命中不足以证明空转、命中亦不足以证明功能正确。历史 C135/C137 判据与产物字节不变，`qa_c137.py` 改读产物自身词面复现历史 13 测绿，`qa_c138.py` 12 测，联合 50 测绿。详见 `FROZEN.md` 第一百三十八节与 `output/c138_route_semantics/corrected_report.md`。

**人类完本《遮天》正文贡献度审计（C136-ITER，2026-12-06）**：用户确认五个候选项目（灯下无谱／九州剑台／魔都风少／雨夜来信／绝世武神逆向工程）均 AI 生成、不得用于无污染审计，台账亦找不到，故数据源改用人类完本《遮天》原文（C087 冻结 1819 章，`webnovel_reference._verification` 标 `human_authored=true`／`ai_generated_ratio=0`）。判据 `c136_xuanhuan_contribution_audit_criteria.json`（`a8894adf…`，`sha256_lf` `9b08e840…`，`lf_normalized`）运行前冻结；30 章（第 31—60 章，沿用 C100/C129/C135 同区间）全部产出报告，167 行。零外部模型调用，55 条 `status=proxy` 代理账目（非真实 API 支出）。**结论（方法验证，非终裁）：C100「E4=30/30」确为台账夹具噪音——同语料无伏笔台账时 E4 零出现。** 逐行重判后正文级真实检出仅 RG(30)／E1(10)／E5(4)；E2(30)／E8(21)／E10(13)／E6(3)／E9(1) 全为台账空表提示记不可判定；E7/E3 语义占位；E4 无出现。**禁止据此降级任何专家**；须等人工配套台账到位后另起变更号。守卫 `qa_c136.py` 12 测、bandit High/Medium 0。详见 `FROZEN.md` 第一百三十六节与 `output/c136_xuanhuan_contribution/audit_report.md`。
