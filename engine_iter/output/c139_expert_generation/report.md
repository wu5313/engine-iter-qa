# C139-ITER 一致性与采样修复报告

- 裁决：**EXPERT_GEN_CONSISTENCY_CLOSED**
- 判据 `criteria_hash 5c7c2063` / 文件 `sha256_lf 5d8a8eca`

## 门禁

- G1 OK：E7 tier=llm 对齐 LLMOnlyExpert 实现
- G2 OK：11 专家 tier/实现类/规则层/语义层三对一致
- G3 OK：G1-G4 新 rubric 候选总分不再全等
- G4 OK：example_source 真接项目池；缺省回退 builtin
- G5 OK：config_check 160 键/0 死参由 qa_c139 断言
- G6 OK：C135/C137/C138 判据与产物字节不变由 qa_c139 断言

## E1-E11 三对一致性

| 专家 | tier | 实现类 | 规则 | 语义 | 契约 | 运行时语义 |
|---|---|---|---|---|---|---|
| E1 | rule | E1Hard | 1 | 0 | OK | rule_findings_only |
| E2 | rule+llm | E2State | 1 | 1 | OK | info_task_pack |
| E3 | rule+llm | E3Timeline | 1 | 1 | OK | info_task_pack |
| E4 | rule | E4Foreshadow | 1 | 0 | OK | rule_findings_only |
| E5 | rule | E5Naming | 1 | 0 | OK | rule_findings_only |
| E6 | rule+llm | E6Persona | 1 | 1 | OK | info_task_pack |
| E7 | llm | LLMOnlyExpert | 0 | 1 | OK | info_task_pack |
| E8 | rule+llm | E8Ensemble | 1 | 1 | OK | info_task_pack |
| E9 | rule+llm | E9CP | 1 | 1 | OK | info_task_pack |
| E10 | rule+llm | E10Growth | 1 | 1 | OK | info_task_pack |
| E11 | rule+llm | E11SceneMap | 1 | 1 | OK | info_task_pack |

## G1-G4 rubric 可区分

| 组 | 候选总分 | 示例贴合 | 策略匹配 |
|---|---|---|---|
| G1 | [0.25, 0.274, 0.25] | [0.107, 0.107, 0.107] | [0.143, 0.167, 0.143] |
| G2 | [0.207, 0.037, 0.04] | [0.04, 0.037, 0.04] | [0.167, 0.0, 0.0] |
| G3 | [0.166, 0.026, 0.19] | [0.023, 0.026, 0.023] | [0.143, 0.0, 0.167] |
| G4 | [0.21, 0.382, 0.21] | [0.043, 0.049, 0.043] | [0.167, 0.333, 0.167] |

## 边界

- 不宣称专家能力增强；语义层在 workbuddy 模式只产 task pack（C136 未回填≠无能力）。
- 不宣称指导包质量提升或正文改善（C130 路由正文增量 0）。
- 不调用模型、不产正文、不改门禁、不改历史判据与产物。

## 回归读数（本机实测）

- `engine_iter` 侧 `python -m pytest qa_*.py -q`：**668 passed**（178.94s）。
- bandit（`python -m bandit -r engine_iter -x 'qa_*,c0*,_*,tests/*' -ll`）：High/Medium **0/0**。
- 内置 QA（仓库根）：**612 passed / 9 skipped / 1 failed**，唯一失败为 `test_d47_c043_crosswork` 的 2500≠516 外部语料基线漂移，与本变更零因果。
- `qa_c139.py` 10 测；C135/C137/C138 四套历史守卫在 qa_c139 test_07 中复跑全绿。
- `config_check.audit()` 160 键 / 0 死参；demo 回放 9 发现 / 4 拦截 / rc=2 不变。
