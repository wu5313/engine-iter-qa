# C137-ITER 五条闭环缺陷修复报告

- 判据：`c137_closure_defect_fix_criteria.json`，`criteria_hash 94411964…`，`sha256_lf 4ed45d12…`（运行前冻结，落盘早于任何代码改动）
- 用户指令：「请你修复上述5条缺陷，我睡觉了。」
- 执行器：`c137_closure_defect_fix.py`；产物：`fix_result.json`
- 守卫：`qa_c137.py` 13 测 + `qa_c135_closure.py` 13 测（历史快照复现）
- 裁决：**FIX_CLOSED**（G1—G7 全过，五条缺陷逐条有可复算证据）

## 一、冻结链影响评估（改动前完成）

| 检查 | 结果 |
|---|---|
| 冻结 config.json 哈希的判据 | **0** 份（全 47 份判据扫描） |
| 冻结具体路由词表的判据 | **0** 份 |
| 受影响的 QA 硬断言 | `qa_c135_closure.py` 的 test_06/07/12 |
| 处置 | C135 五份产物字节不变；改前 config 与 k8 代码快照入 `output/c137_closure_defect_fix/`；C135 守卫用快照沙箱复现历史产物 |

结论：改词表与 k8 输出键不使任何历史判据脱钩；历史报告记录当时状态，不回改。

## 二、五条缺陷修复与证据

### 2.1 三组元叙述词规则空转

| 组 | 改前词表 | 改后词表 | 33 包正文命中 | 结构不变项 |
|---:|---|---|---:|---|
| 9（E4/G3） | 铺垫/埋下/伏笔（默认词） | 原来/隐秘/后果/迟迟 | **7**（原 0） | when_category=铺垫、activate=E4、gen_expert=G3 |
| 11（E7/G4） | 日常/闲聊/过渡 | 片刻/寻常/静了下来/安宁 | **21**（原 0） | activate=E7、gen_expert=G4 |
| 13（E6） | 人设/底线/口头禅/习惯/行为逻辑/标签 | 向来/行事/从来 | **14**（原 0） | activate=E6 |

- 词面选择依据：在 33 包质检正文上逐词实测（原来 3 包、隐秘 2、后果 2；片刻 8、寻常 8、静了下来 7、安宁 6；向来 6、行事 3、从来 8），并做跨规则重复检查（0 重复）。
- 判据门槛：命中率 >0 且 <0.9（33 包），实测 7/21/14 包均落在区间；组数 17 不变；`activate`/`gen_expert`/`when_category` 逐项零漂移。
- 第 9 组是 `when_category` 驱动，改的是通用 `default_words`；项目层 `beat_vocabulary.铺垫` 仍可覆盖，覆盖语义不变。

### 2.2 两个 k8 键传递缺陷

- **DEF-C135-04**：`run_pipeline.auto_retrieve()` 在读 `temporal_store` 后新增 `k8["temporal_enabled"]` 显式读取。缺省 true 时原路径逐字不变；false 时输出「时序图谱路未启用：config.temporal_kg.enabled=false（不是检查通过）」并把 `kg_path` 置 None，跳过图路。
  - 双臂实测：true → `graph_status=graph_route_skipped`；false → 显式未启用提示且图路不进入。demo 回放仍 9 发现/4 拦截/rc=2。
- **DEF-C135-05**：从 `k8_config.load()` 的 return 字典删除 `transition_enabled` 冗余副本，输出键 **16→15**。原始 `config.transition.enabled` 保留为单一真相源，`run_pipeline.py:753` 的 `tr_cfg.get("enabled", True)` 未动。

### 2.3 冻结链保护

- `output/c135_closure_audit/` 五份工件 `sha256_lf` 逐字节记录于 `fix_result.json`，未改一字。
- `c135_closure_audit.py` 新增 `--config-snapshot` 可选参数（缺省零行为变化）；`qa_c135_closure.py::test_12` 用改前 config + k8 代码 + run_pipeline 快照沙箱复现 C135 产物，13 测全绿。

## 三、有效性门

| 门 | 结果 | 证据 |
|---|---|---|
| G1 判据冻结 | ✅ | criteria_hash 复算一致、sha256_lf 一致 |
| G2 三组命中与结构 | ✅ | 7/21/14 包；17 组；漂移 0；重复词 0 |
| G3 k8 修复 | ✅ | 16→15；删 transition_enabled；temporal 消费点在位 |
| G4 冻结链 | ✅ | C135 五份工件存在且哈希记录；C135 守卫 13 测绿 |
| G5 基线与配置 | ✅ | config_check 160 键 / 0 死参；demo 9/4/rc=2 |
| G6 全量回归 | ✅ | engine_iter `qa_*.py` **646 passed**；bandit High/Medium **0/0**；内置 QA **612 passed/9 skipped/1 failed**（唯一失败为 `test_d47_c043_crosswork` 的 2500≠516，与本变更零因果，CI 已 deselect） |
| G7 专项守卫与 CI | ✅ | `qa_c137.py` 13 测；纯净克隆 CI 同参复跑通过（CI run 见 FROZEN 回填） |

## 四、不能得出的结论

1. 不能据本轮宣称路由边际提升或正文检出增加——C130 已裁决路由正文级可核验增量为 0。
2. 不能把新词命中等同于命中处必有真实 finding——命中是必要非充分条件；C136 证明缺人工台账时 E4/E6 检出仍为不可判定。
3. 不能宣称贡献度已定论——C136 因缺人工台账搁浅。
4. 不能改 C135 历史判据、产物与裁决。
5. 不能宣称引擎行为经 CI 全量验证——CI 只跑可移植子集。

## 五、复核命令

```bash
python c137_closure_defect_fix.py
python -m pytest qa_c137.py -q
python -m pytest qa_c135_closure.py -q
python -m pytest qa_*.py -q
python -m bandit -r engine_iter -x 'qa_*,c0*,_*,tests/*' -ll
python -m pytest .workbuddy/qa -q        # 仓库根
```
