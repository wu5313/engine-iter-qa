# C138-ITER 路由词表语义层级纠偏报告

- 裁决：**ROUTE_SEMANTICS_CORRECTED**（G1—G6 全过）
- 判据 `c138_route_semantics_criteria.json`：`criteria_hash 2a63a77f`

## 一、根因与纠偏

词表是路由调度触发器（`gate.py:58-92`），命中只决定激活专家与生成专家，不产生 finding。C135 判据只量 `## 正文` 单通道，C130 运行章纲为空，双重排除词表设计输入通道；C137 把证据不足的零命中判为真缺陷，用高频字提高命中率，使词表退化为『碰巧出现的字』。C138 恢复三组语义正确的标签词面，保留与词表无关的 k8 修复。

## 二、门禁

- G1 OK：三组回退逐字一致：[True, True, True]
- G2 OK：k8 修复保留：{'temporal_consumed': True, 'transition_key_removed_from_return': True, 'transition_single_source': True, 'config_transition_enabled': True, 'config_temporal_enabled': True}
- G3 OK：17 组分类全覆盖：{'narrative_event': 6, 'meta_narrative': 2, 'mixed': 3, 'beat_label': 4, 'analysis_term': 2}
- G4 OK：组数 17 不变；历史判据哈希不变
- G5 OK：双通道口径登记；正文 33 包，章纲 199 字
- G6 OK：C138 判据哈希自洽

## 三、17 组举一反三分类

| 组 | 层级 | 词表 | 理由 |
|---|---|---|---|
| 1 | narrative_event | 闭关/三年后/时过境迁/突破至/出关/两月之后/半年后/百年之后/寿元 | 闭关/出关/突破至/寿元等时间跳跃与境界事件词，正文自然语域 |
| 2 | meta_narrative | 回忆/当年/来历/旧事重提/往事/秘境旧事 | 回忆/当年/来历/旧事重提属作者叙述标记，E4 伏笔真能力在 foreshadow.csv |
| 3 | mixed | 新人物/新势力/新增/首次登场/新门派/初到 | 新势力/新门派/初到是叙述词，新增偏元叙述；C135 判样本未覆盖 |
| 4 | narrative_event | 破境/突破/晋升/进阶 | 破境/突破/晋升/进阶为正文事件词，E2 规则专家 |
| 5 | narrative_event | 陨落/身亡/重伤/断臂/身死 | 陨落/身亡/重伤/断臂/身死为正文事件词，E2 状态追踪 |
| 6 | narrative_event | 拍卖会/坊市/交易/购得 | 拍卖会/坊市/交易/购得为场景实体词 |
| 7 | narrative_event | 战斗/对决/生死斗/大比/斩杀 | 战斗/对决/生死斗/斩杀为正文事件词，E7 节奏 |
| 8 | beat_label | 爽/打脸/扬眉吐气/震惊 | when_category=情绪回报，走 beat_vocabulary 项目覆盖，机制正确 |
| 9 | beat_label | 铺垫/埋下/伏笔 | when_category=铺垫，走 beat_vocabulary 项目覆盖；C138 恢复节拍标签 |
| 10 | narrative_event | 感情/情义/舍不得/牵挂/放心不下 | 感情/情义/舍不得/牵挂为正文可出现的情感态度词 |
| 11 | meta_narrative | 日常/闲聊/过渡 | 日常/闲聊/过渡是章节结构标签，属章纲层；C129 已登记写成字面 when_contains 的结构缺陷 |
| 12 | mixed | 填过往/童年/小时候/过往/幼年/少年时/回忆起/旧伤疤 | 童年/小时候/幼年/旧伤疤为叙述词，填过往偏元叙述；E6 依 character.csv |
| 13 | analysis_term | 人设/底线/口头禅/习惯/行为逻辑/标签 | 人设/底线/行为逻辑/标签是分析术语，E6 真能力在台账与 LLM 提示 |
| 14 | beat_label | 群像/主角团/配角/支线/席位/小徒弟 | when_category=群像，走 beat_vocabulary 项目覆盖；词表混有配角/支线等分析词 |
| 15 | analysis_term | CP/心动/柔情/偏爱/暧昧/暗恋/道侣/情侣 | CP 是分析术语，心动/柔情/偏爱等为叙述词；E9 真能力在 cp.csv |
| 16 | beat_label | 成长/蜕变/顿悟/醒悟/黑化/弧光/反向成长/心魔 | when_category=成长，走 beat_vocabulary 项目覆盖；弧光/反向成长偏分析术语 |
| 17 | mixed | 场景转换/场景切换/进入秘境/离开秘境/初到秘境/回到秘境/秘境地图/新地图/地图变化/地点变化/空间转换/环顾四周/四下张望/此地地形 | 场景转换/场景切换偏元叙述，环顾四周/四下张望/此地地形为叙述词；C053/C054 已登记词表过宽 |

层级分布：{'narrative_event': 6, 'meta_narrative': 2, 'mixed': 3, 'beat_label': 4, 'analysis_term': 2}

## 四、回归读数（本机实测）

- `engine_iter` 侧 `python -m pytest qa_*.py -q`：**658 passed**（153.75s）。
- bandit（`python -m bandit -r engine_iter -x 'qa_*,c0*,_*,tests/*' -ll`）：High/Medium **0/0**（Low 607 为既有口径）。
- 内置 QA（仓库根 `python -m pytest .workbuddy/qa -q`）：**612 passed / 9 skipped / 1 failed**；唯一失败 `test_d47_c043_crosswork::test_01_c041_baseline_reproduced`（2500≠516，外部语料基线漂移，与本变更零因果，CI 已 deselect）。
- 专项守卫：`qa_c138.py` 12 测、`qa_c137.py` 13 测、`qa_c135_closure.py` 13 测、`qa_c135.py` 12 测，联合 **50 passed**。
- `config_check.audit()` 160 键 / 0 死参；demo 回放 9 发现 / 4 拦截 / rc=2 不变。

## 五、复核命令

```bash
python c138_route_semantics.py
python -m pytest qa_c138.py -q
```
