# 交付审核 · 主理人受控执行证据底稿

- 时间：2026-12-03 16:15—16:22 GMT+8
- 执行档：execute（联网授权用于依赖扫描；本地语义通道不重测——已三方裁决不可用）
- 用途：#178 全链路端到端测试 + #179 符合度裁决的主理人一手证据；与八域专家报告互补

## 一、离线白名单命令结果

| 命令 | 结果 |
|---|---|
| `python -m compileall -q .`（engine） | Exit 0，通过 |
| `python engine/config_check.py --quiet` | 配置键 160 / 已引用 160 / 疑似死参数 0 |
| `python -m unittest discover -s .workbuddy/qa -p 'test_d*.py'` | Ran 575 tests in 74.839s，**OK** |
| `python -m pip_audit .` | 项目零依赖、无 requirements/pyproject → "couldn't find supported project file"，记**不适用**，不伪造无漏洞证明 |
| 安全工具 CLI 可用性 | bandit/semgrep/trivy/mutmut CLI 均未安装；`python -m pip_audit` 2.10.1 可用（关屿专家处理） |

## 二、Demo 主链（engine/demo，chapter-no 8）

命令：`python run_pipeline.py --chapter demo/chapter.md --outline demo/outline.md --chapter-no 8 --ledger-dir demo/ledger`

- 基线专家 `[E1,E2,E4,E5,E11]` + 路由 `['E3','E7']`；命中规则组 6 个；激活 7 个产生发现 8 条。
- 生成专家 G1 采样：enabled=True / sample_count=3 / seed=20261203 / selection=rubric（本地采样不调模型）。
- `--scenes` 未提供 → 显式输出"未执行：未提供 --scenes（不是检查通过）"。
- style_profile / slop_profile 缺失 → 显式提示"未启用"（不进报告、保基线）。
- 节奏门禁缺画像 → 显式提示"未声明 require_profile，不拦截"，判据加载失败原因完整打印。
- 三路检索：复用缓存索引（0 章），显式命中 0。
- 报告 `report_C008.md`：9 发现 / 4 拦截 / HOLD。历史基线一致。

## 三、真实项目主链（雨夜来信，chapter-no 1）

命令：`python engine/run_pipeline.py --chapter 正向基线/Hy4flash_雨夜来信/_data/compare/c038_第01章.md --outline 正向基线/Hy4flash_雨夜来信/02_大纲/03_章卡_第1-30章.md --chapter-no 1 --ledger-dir 正向基线/Hy4flash_雨夜来信/04_台账 [--pack-out]`

- 项目规则加载：言情 / 追加路由 7 组 / 覆盖 2 项。通用 17 + 项目 7 = 24 组（解释 preflight routing 编号到 24 与主链命中 5 组的差异：合并 vs 本命中的）。
- 基线 E1/E2/E4/E5/E11 + 路由 E8/E10 → 激活 7 个发现 4 条；生成专家 G3 采样。
- 项目有 `style_profile.json` → R13 句长 CV 门禁**真实命中**：CV=0.38 越界（目标带 0.61—0.7）→ 1 条 critical 拦截。证明节奏门禁非空转。
- AI 味守卫启用（slop_profile 存在）→ 2 条 warning + 语义任务包 task_C001_AF.md。
- 剧透锁：`task_C001_E10.md` 含 hidden 台账数据，主链给出 2 行提示并要求撰写正文时不与会话共用上下文（生成侧/检查侧隔离真实生效）。
- 三路检索：索引已建（9 章正文）；意图=default 命中 bm25/vector/graph 全 0（真实稿在 _data/compare 目录，pattern=第*章*.md 不匹配首次运行，第二次按目录重建后索引 9 章）——边界说明，非缺陷。
- 报告 `report_C001.md`：7 发现 / 1 拦截（R13 CV）/ HOLD。
- **发现疑点（已转何序）**：有章卡但字数门禁 0 违规时，`run_pipeline.py:388-391` 完全静默无输出——用户无法区分"执行并通过"与"没执行"，违反项目失败模式判据。属可本地修复真缺陷。

## 四、preflight 八模式（雨夜来信项目）

| 模式 | 结果 |
|---|---|
| openbook | 警告：L4 正文缺失（项目 `03_正文/` 目录实际为空）、五层辐射链不完整 |
| batch | 通过（0/0） |
| graph | 3 警告：N08 孤儿节点、支线 S01/S02 无汇入章 |
| symbolic | 无发现 |
| voice | 对白归属 0 人 / 0 发现 |
| routing | 规则组编号到 24（=通用 17 + 项目 7），非口径冲突 |
| trace | 旧值空、精确命中 0 |

## 五、文档同步状态（C062）

- 修复前：FROZEN 停在第六十六节（C061）、README 停在 C061、变更登记表停在 C061——C062 只在方法论报告与日志中。
- 主理人已补齐：FROZEN 第六十七节、README C062 条目、变更登记表 C062 行（倒序表头后插入）。
- 另识别真悬空项：#177 顶层审计明细（54 声明 / 15 冲突 / 20 不可证伪）**未落盘成独立文件**，压缩后仅存数字、明细丢失。已转何序据项目文档重建等价清单并标注"重建非原始快照"。

## 六、历史并发数据疑点（已转骆骋）

- `_concurrency.json`: append `expected_rows=80 / actual_rows=83 / registered_ids=80`，`empty_ids=0 duplicate_ids=0 errors=[]`；read `row_counts=["3"]`。
- 主理人初判：83 = 80 新增 + 3 原有（表头+旧行），属预期非缺陷；待骆骋实跑复核。

## 六点五、八域审查中发现并修复的真缺陷（进行中，待专家最终回报）

| # | 缺陷 | 位置 | 修复 | 复验 | 状态 |
|---|---|---|---|---|---|
| 1 | 字数门禁静默分支：有章卡+0 违规时无任何输出，用户无法区分"执行并通过"与"没执行" | run_pipeline.py:388-391 | 何序负责补"通过（0 条）"输出，只加可观测性不改判定 | 主理人 16:26 查仍未修；demo 9/4 保持 | 待确认 |
| 2 | 节点保护 fail-open：终局节点模块异常时静默跳过，提前兑现剧透章节被放行 | run_pipeline.py 原 477-478 | 关屿已改为 fail-closed critical（expert=NP），与字数门禁/风格守卫同口径 | 主理人 16:28 复验已落盘、demo 仍 9/4；已要求关屿补 D62 回归测试 | 已修，补测中 |
| 3 | D42/D43 资源泄漏：io.open().read() 未 close（ResourceWarning） | test_d42:70,80 / test_d43:40,74 | 苏雅负责改 with 语句，举一反三全 qa | 全量 unittest 575 OK（有 warning 不影响通过） | 待确认 |
| 4 | 方案文档 E11 边界/基线过时：写"不进基线"/"4 专家" | 02_方案:43,70 | 主理人加后续更新注（保留原文） | 已落盘 16:22 | 已修 |
| 5 | C062 文档未同步：FROZEN/README/变更登记停在 C061 | 三处 | 主理人补 FROZEN 第六十七节、README C062、变更登记 C062 行 | 已落盘 16:20 | 已修 |
| 6 | #177 审计明细未落盘：54/15/20 只剩数字 | 无文件 | 何序据项目文档重建等价清单，标注"重建非原始快照" | 方法论/交付审核_设计契约盘点.md 尚未生成 | 进行中 |

## 七、裁决要点（供 #179）

1. 生产关键能力缺口：本地语义回填通道三方对照 FAIL + 75% 不可复现 → 行为不确定，不具备生产可用性。
2. R13 门禁真实命中（真实项目 CV=0.38 拦截）→ 门禁体系非空转，这是正面证据。
3. 字数门禁静默分支（有章卡+0违规无输出）→ 可本地修复真缺陷，已转何序。
4. 未执行语义完整：--scenes / 画像缺失 / slop 缺失 / 章纲切片均有显式输出。
5. 零依赖 → pip-audit 不适用；非零漏洞证明。
