# C135-ITER 四类闭环缺陷只读审计报告

- 判据：`c135_closure_criteria.json`
- `criteria_hash`：`8cbe674a70d5c3d80ed9a78e8daec9f7b5fc67a18723d19a2fc3a9cf8839348f`（运行前冻结，复算一致）
- 执行器：`c135_closure_audit.py`；产物：`audit_result.json`（留痕 `audit_result_v1.json`、`audit_result_v2.json`）
- 守卫：`qa_c135_closure.py`（13 测全过；与节奏探针守卫 `qa_c135.py` 互不覆盖）
- 裁决：**OPEN_DEFECT**（五门全过，审计有效；存在超出已登记边界的真缺陷）
- 本地模型测试线：**STOP_LOCAL_MODEL_PROBES**（本轮未调用任何模型、未联网、未产生账单）

## 一、结论摘要

| 缺陷类型 | 结论 | 读数 |
|---|---|---|
| 有键无实现（A 类） | 未发现 | config 键 160，已引用 160，死参数 0 |
| 有实现无键（B 类） | 未发现 | 候选 26 = 运行时注入 8 + 非配置对象 18 + 形参未决 0 + 疑似缺陷 0 |
| 规则空转（C 类） | **发现 3 组真缺陷** | 17 组结构合法；33 包语料零命中 8 组，其中元叙述词规则 3 组 |
| 参数无法传递（D 类） | **发现 1 个真缺陷 + 1 个冗余键** | CLI 13 项全消费；k8 输出 16 键，未传递 2 |

五门 V1—V5 全过，说明审计装置本身完整、每条发现带文件与行号；`OPEN_DEFECT` 来自真实发现，不是审计无效。判据 `PASS_CLOSED` 要求「零命中全属已登记边界」，本轮不满足。

## 二、A 类：有键无实现

复用 `config_check.audit()` 的 AST 口径，只认 `obj["k"]` / `obj.get("k")` / `setdefault` / `pop` 的键位置，注释与文档字符串不计引用。

- 展开后配置键 **160** 个，已引用 **160** 个，死参数 **0** 个。
- 证据：`audit_result.json` → `A_config_key_without_consumer.total/consumed/dead`。
- 口径边界：这是「键在代码里被读取」的结构判定，不构成业务语义正确的证明。

## 三、B 类：有实现无键

扫描 `run_pipeline` 生产传递闭包（60 个模块，排除 `qa_*`、`c0NN` 实验与下划线脚本），只取配置型接收器的字面键。候选键 26 项，互斥且完备（合计等于总数）：

| 分类 | 数量 | 性质 |
|---|---:|---|
| `runtime_injected` | 8 | `rules_loader` 跨模块写入的 `_project_rules` / `_genre_profile` / `_unconsumed_beat_categories`、`run_pipeline` 的 `params["count_mode"]`，不是配置键 |
| `non_config_object` | 18 | `sched` 的运行清单、`rep` 的判据报告、`token_length_guide` 的局部统计、`genre_profile.build()` 的题材档案，均非配置对象 |
| `param_unresolved` | 0 | 修正后归零（v2 曾把 `build()` 返回的 `style_targets`/`hook_signals` 误列此项） |
| `candidate_defect` | 0 | 无「接收器有配置来源、键未声明、且非运行时注入」的项 |

逐项文件与行号见 `audit_result.json` → `B_consumer_key_without_config.rows`。

## 四、C 类：规则空转

### 4.1 结构与语料

- 17 组路由规则结构检查全过：`when_contains` 或 `when_category` 非空；`activate` 全属 E1—E11；`gen_expert` 全属 G1—G4；`when_category` 全属 `BEAT_CATEGORIES`。
- 语料按判据 C.corpus 读满 **33/33** 包（`output/c130_route_ab/on/质检任务/task_*.md`），只取 `## 正文` 之后文本；33 包均有正文段，无缺样。辅助口径并列记录 C100/C130 同批 30 章主文本。
- 零命中 8 组，命中 9 组；判据列出的三项已登记边界（model_tiers 空配置、when_category 无消费、arc_profile/economic_feedback 无数据）均不覆盖这 8 组。

### 4.2 人工判定（第一性原理）

判别原则：`when_contains` 是正文/章纲上的字面子串匹配。词面若属**作者或分析者视角的元叙述术语**，故事文本本身不会自然使用，该规则在真实输入上近乎永久空转；词面若属**场景或实体术语**，零命中只说明当前样本未覆盖。

| 组 | 词表摘要 | 判定 | 依据 |
|---:|---|---|---|
| 9 | 铺垫 / 埋下 / 伏笔 | **真规则空转（DEF-C135-01）** | 三个词全是作者视角术语；E4 的伏笔检出实际依赖 `foreshadow` 台账，不依赖这些词面（`config.json:183`） |
| 11 | 日常 / 闲聊 / 过渡 | **真规则空转（DEF-C135-02）** | 三个词全是章节结构标签，不是故事文本用字（`config.json:208`） |
| 13 | 人设 / 底线 / 口头禅 / 习惯 / 行为逻辑 / 标签 | **真规则空转（DEF-C135-03）** | 全为分析术语；E6 的实际判定依赖 `character` 台账与 LLM 提示（`config.json:237`） |
| 3 | 新人物 / 新势力 / 新增 / 首次登场 / 新门派 / 初到 | 样本未覆盖 | 「新势力/新门派/初到」是故事文本可用词；「新增」偏元叙述，词表需收敛但非永久空转（`config.json:110`） |
| 6 | 拍卖会 / 坊市 / 交易 / 购得 | 样本未覆盖 | 明确的商业场景词；30 章玄幻样本无对应场景（`config.json:144`） |
| 12 | 填过往 / 童年 / 小时候 / 过往 / 幼年 / 少年时 / 回忆起 / 旧伤疤 | 词面覆盖不足 | 同语义的第 2 组「回忆/当年/往事」在 3 章命中，说明场景存在、词面未覆盖（`config.json:224`） |
| 14 | 群像 / 主角团 / 配角 / 支线 / 席位 / 小徒弟 | 样本未覆盖 | 「配角/支线」偏元叙述，「小徒弟/席位」为叙述词；当前样本无对应场景（`config.json:251`） |
| 17 | 场景转换 / 场景切换 / 进入秘境 / 环顾四周 / 四下张望 / 此地地形 等 | 词表过宽 + 样本未覆盖 | 前半为元叙述标签、后半为叙述词；C053/C054 已登记同类「词表过宽致规则空转」失效模式（`config.json:305`） |

对抗式审查补充：不能断言「小说正文永不出现『伏笔』」这类绝对命题；可证伪的陈述是——在本项目 33 包真实语料与当前词表下，这三组规则零命中，且其词面不属于故事叙述语域，因此**当前配置下空转**。若换题材或出现元叙述文体，结论需按新证据重判。

5 组「样本未覆盖／词面不足」不计真缺陷：`PASS_CLOSED` 的门槛针对已知边界，而判据未授权把样本边界直接判为缺陷；如实登记，不伪造绿灯。

## 五、D 类：参数无法传递

### 5.1 CLI

`run_pipeline.main` 声明 13 个参数，全部存在真实消费（含 `getattr(args, "route_off", False)` 形式）；未消费 0。`--route-off` 是实验 opt-in，缺省 False 零行为变化，不得当生产降级开关。

### 5.2 k8_config.load() 输出键

判定收紧为：变量必须由 `k8_config.load()` 赋值，且以 `k8["key"]` / `k8.get("key")`，或直读 `k8_config.load()["key"]` 的形式访问；带文件行号。

| 键 | 定义 | 消费点 | 判定 |
|---|---|---|---|
| `semantic_enabled` 等 4 键 | `k8_config.py:29—32` | `semantic_vector.py:174—184` | 已传递 |
| `hybrid_*` 等 4 键 | `k8_config.py:33—55` | `hybrid_retrieval.py:289—294`、`run_pipeline.py:520,571,572` | 已传递 |
| `temporal_store` | `k8_config.py:58` | `run_pipeline.py:561` | 已传递（v2 曾误判） |
| `temporal_max_hop` | `k8_config.py:59` | `temporal_kg.py:308` | 已传递 |
| `transition_block_on_forbidden` | `k8_config.py:61` | `transition.py:124` | 已传递（v2 曾误判） |
| `product` / `version` | `k8_config.py:27—28` | 仅 `k8_config.py` 自检展示 | 元信息，不计缺陷 |
| `temporal_enabled` | `k8_config.py:57` | 无 | **DEF-C135-04：开关无实现** |
| `transition_enabled` | `k8_config.py:60` | 无 | **DEF-C135-05：冗余键** |

- **DEF-C135-04**：对应原始配置 `temporal_kg.enabled=true`。生产闭包内没有任何模块读取该开关；`temporal_kg.py:308` 只读 `temporal_max_hop`，`run_pipeline.py:561` 只读 `temporal_store`。把该项设为 `false` 不会改变任何行为，符合「设了不生效比没有更危险」的失效模态。
- **DEF-C135-05**：k8 输出副本 `transition_enabled` 无人消费，但原始配置 `transition.enabled` 在 `run_pipeline.py:753` 被真实读取（`tr_cfg.get("enabled", True)`）。能力本身已实现，缺陷限于 k8 抽象层的冗余键，严重度低于 DEF-C135-04。

### 5.3 注册表

`output/gate_confirmation/c125_diagnostic_wiring_status.json` 4 条记录仍由 `qa_c125.py` 守护；本轮不重复实现，也不把「已登记」当成新证据。

## 六、装置修正留痕（判据零改动）

判据冻结后未改一字，`criteria_hash` 三版产物一致。三版差异全在实现层：

| 版本 | 问题 | 修正 |
|---|---|---|
| v1 | `start_run(config_path=...)` 返回值被误判为配置对象；`_genre_profile` 跨模块注入漏识别；语料用任务包全文导致检查指令假命中 | 收紧配置来源判定、跨模块收集注入 |
| v2 | 语料改用 30 章正文，**偏离判据指定的 33 包**；k8 按「任意同名字符串」判定产生假绿；`genre_profile.build()` 返回值误列 `param_unresolved`；硬编码豁免第 17 组零命中 | 恢复 33 包只取正文段、k8 改为 load() 返回值真实键读取、工厂返回值归 `non_config_object`、取消豁免、补证据行号 |
| 最终 | k8 直读 `load()["key"]` 形式一度漏判 | 补全 AST 分支，`transition_block_on_forbidden` 正确归为已传递 |

## 七、本轮不授权的处置

判据 `hard_rules` 明确 `no_engine_change` / `no_config_change` / `no_routing_rule_change` / `read_only`，因此本报告**只登记缺陷，不在本轮修复**。修复建议须另立变更号、运行前重新冻结判据并跑全量回归：

1. DEF-C135-04：在 `temporal_kg` 消费点显式读取 `temporal_kg.enabled`，或从 `k8_config.load()` 删除该键。两案行为不同，须先定语义再冻结。
2. DEF-C135-05：删除 k8 输出的 `transition_enabled` 冗余副本，或让场景约束改用 k8 值；改后须证明 `run_pipeline.py:753` 行为不变。
3. DEF-C135-01/02/03：收敛三组元叙述词表或改由 `when_category` / 台账驱动；任何词表改动都会改变 `criteria_hash` 链，禁止直接回填。
4. 5 组样本未覆盖规则：保持原样，仅在后续换题材语料时复测。

## 八、不能得出的结论

1. 不能据本轮宣称引擎行为经 CI 验证——CI 只跑可移植子集，本机 70 项断言在 CI 跳过。
2. 不能把「已登记边界」当作已实现能力（model_tiers 空配置、RBAC 不实现）。
3. 不能把本轮审计当作代码正确性证明——只覆盖四类结构缺陷。
4. 不能因 `candidate_defect=0` 就取消后续回归。
5. 不能重启本地模型探针——须满足三条重启条件并另立判据。
6. 不能把「B 类非配置对象」误读为隐藏缺陷；其接收器来自工厂函数或运行清单，不是 config 键。
7. 不能把 3 组真规则空转的判定外推到全部题材——判定基于当前 33 包玄幻语料，换语料须重测。

## 九、本机回归读数（2026-12-06）

| 套件 | 结果 | 归属 |
|---|---|---|
| `engine_iter` 侧 `pytest qa_*.py -q` | **633 passed / 0 failed**（含本守卫 13 测、节奏探针 12 测） | 本变更号全绿 |
| bandit（仓库根 `python -m bandit -r engine_iter -x 'qa_*,c0*,_*,tests/*' -ll`） | High **0** / Medium **0**，Low 598（非阻断） | 本变更号无新增告警 |
| 仓库根 `.workbuddy/qa` | **612 passed / 9 skipped / 1 failed / 174 subtests passed** | 唯一失败为 `test_d47_c043_crosswork.py::TestC043Crosswork::test_01_c041_baseline_reproduced`（`2500 != 516`）：外部语料 2500 章 vs 冻结的 516 基线，与本变更号零因果，CI 已由 C124 deselect，另立变更号处理 |

## 九之一、CI 首轮失败与同变更号修正（2026-12-06）

首轮提交 `47dd886` 的 `qa` run `47544219499`：`smoke`／`full` success，`engine_iter QA (C102-ITER)` 的 `pytest qa_*.py` step 失败。按纪律未猜原因，用纯净克隆 + `CI_PORTABLE_SUBSET=1 PYTHONUTF8=1` 复现，失败点为 `qa_c135_closure.py::T135Closure::test_12_deterministic_rerun`：纯净克隆不含未入库的 30 章辅助语料（`output/c087_xuanhuan_corpus/chapters`），`chapters_read` 为 0 而非本机 30，逐字比较整份 JSON 因此失配；**判据门槛字段（33 包）与裁决在两种环境都一致**。

定性与修正：这是守卫把「非门槛辅助口径」纳入确定性比较的装置问题，与 C128「工作区字节哈希绑到纯净克隆」同型，不是引擎行为缺陷、不是判据放宽。修正 `test_12` 只比较环境无关的门槛起见字段（排除 `generated_at`、`chapters_read`、`chapters_with_hit`、V3 detail 中的辅助章数），并在归一化后另行断言 `packs_read=33`、结构问题空、`verdict=OPEN_DEFECT`、五门全过——门槛真值不因归一化被掩盖。判据、审计产物、阈值、裁决零改动。修正后纯净克隆 CI 同参复跑 **563 passed / 70 skipped**；本机 `qa_c135_closure.py` + `qa_c135.py` **25 passed**，bandit High 0 / Medium 0。首轮 failure 记录保留不回改。

## 十、复核命令

```bash
python c135_closure_audit.py
python -m pytest qa_c135_closure.py -q
python -m pytest qa_c135.py -q
python -m bandit -r engine_iter -x 'qa_*,c0*,_*,tests/*' -ll
python -m pytest .workbuddy/qa -q        # 仓库根执行
```
