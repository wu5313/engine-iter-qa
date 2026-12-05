# 复评 D4 · 冒烟 / 回归 / 探索性域独立复评（2026-12-02）

审查员：re2-d4 ｜ 范围：B2 冒烟/CI、B3 字数端到端、B4 run_eval CLI、回归/最终日志齐备性 ｜ 方式：只读审查 + 实时复跑（不修改 engine 代码）

## 一、结论

**通过（带一般级观察项）**。四个重点子项均实测成立，未发现阻断或维度不通过：

| 子项 | 结论 | 一句话依据 |
|---|---|---|
| smoke marker / CI | 通过 | `-m smoke` 实测 `3 passed, 258 deselected`；`--strict-markers` 无未注册告警 |
| 字数端到端 | 通过 | `test_d21` 5 条全过，`run_pipeline.py:195-215` 递归扫描已接线 |
| run_eval CLI | 通过 | `test_d22` 2 条全过，`--out` 生效、横幅与 `has_spoiler` 一致 |
| 三次/最终日志 | 通过（附时间线说明） | 三轮 pytest/unittest 齐备；smoke 后两轮齐备（第一轮早于 B2 产物） |

反例排查中确认 1 个一般级边界缺陷（章卡扫描越界到兄弟项目）与 1 处 brief 表述偏差（quality_gate 版本），均不阻断核心链路，详见第三、四节。

## 二、证据

### 1. smoke marker / CI
- `pytest.ini:5-6` 注册 `smoke` marker（`norecursedirs` 排除并发/缓存目录）。
- `.github/workflows/qa.yml:8-16` smoke job：`python -m pytest .workbuddy/qa -q -m smoke`；`:18-28` full job：全量 + `config_check.py --quiet`，两 job 分离。
- `test_d20_smoke.py:20` 用 `pytestmark = pytest.mark.smoke` 整文件打标；`:24-46` 三条分别覆盖 demo 基线（8 发现）、字数 helper、`run_eval --out` 隔离。
- **实测（仓库根执行 CI 原命令）**：`3 passed, 258 deselected in 1.73s`，EXIT=0。
- **实测 marker 注册**：`pytest .workbuddy/qa --collect-only -q --strict-markers` → `261 tests collected`，无 PytestUnknownMarkWarning。
- **实测依赖自足**：全量测试仅 stdlib + 本地 engine 模块，CI 只装 `pytest`（full job 加 `coverage`）即可运行。

### 2. 字数端到端
- `run_pipeline.py:195` `base_for_card = dirname(dirname(abspath(args.chapter)))`；`:200-204` `os.walk` 递归找 `*章卡*.md`；`:208-215` 无卡→`[字数门禁] 未启用`，有卡→`check_chapter` 并在有 finding 时合并入报告。
- `test_d21_wordcount_e2e.py:33-61` 五条：`test_01` 未启用不误报、`:39` shortage 拦截、`:45` 缺本章预算 fail-closed「检测不完整」、`:50` 根章卡同样适用、`:56` 标点凑数触发「字数虚高 / 🔴 拦截」。
- **实测**：随全量 `python -m pytest .workbuddy/qa -q` → `261 passed, 170 subtests passed in 82.02s`（EXIT=0），含上述 5 条。
- 另核 `engine` 目录下无任何「章卡」文件，故 demo 基线（`engine/demo/chapter.md`）不被字数门禁误触发，`[字数门禁] 未启用` 分支保持，`发现总数：8` 基线不变。

### 3. run_eval CLI
- `run_eval.py:83-84` 新增 `--out`，默认仍为 `engine/output`；`:71-75` 任务包固定落 `<out>/质检任务/eval_task.md`；`:58-63` 仅当 `has_spoiler(snapshot)` 为真才加「本包含剧透」横幅；`:108-110` stdout 同步打印 `[剧透提示]`。
- `test_d22_run_eval_cli.py:25-31` 验证 `--out` 被尊重且 out 顶层无 `.md`；`:33-40` 验证横幅、提示与 `NEEDLES` hidden 值未被过滤。
- `llm.py:39-64` `has_spoiler` 显式栈遍历、`MAX_SPOILER_NODES` 超限 fail-closed，`SPOILER_KEYS={可见性,visibility}` 与横幅口径一致。
- **实测**：`engine/output` 当前为空目录，未见任务包泄漏；`run_eval --mode check` 实测 `校验 8 题：0 不一致`（rc=0）。

### 4. 三次 / 最终日志齐备性
| 轮次 | pytest | smoke | unittest | 时间 |
|---|---|---|---|---|
| `_recheck_*` | 245 passed + 165 subtests | **缺** | 245 OK | 00:46 |
| `_recheck2_*` | 259 passed + 170 subtests | 3 passed, 256 deselected | 259 OK | 01:04 |
| `_final3_*` | 261 passed + 170 subtests | 3 passed, 258 deselected | 261 OK | 01:12 |

- `_final3_pytest.log` / `_final3_smoke.log` / `_final3_unittest.log` 与本次实时复跑逐字一致（261 / 3+258 / 261），brief 数字属实。
- 日志时间线与产物 mtime 自洽：`pytest.ini`、`qa.yml`、`test_d20_smoke.py` 均为 01:02-01:03 创建，晚于第一轮 00:46，故第一轮无 smoke 日志是「当时尚未实现」而非遗漏；`test_d24_recovery.py` 01:11 新增 2 条，故 `_recheck2_*` 的 259 与 `_final3_*` 的 261 非矛盾。
- `quality_gate.json:40-46` 的 `pytest_min_passed=261 / smoke_min_passed=3 / bdd_scenarios_min=5` 与最终实测一致。

## 三、阻断 / 条件 / 待核实

- **阻断**：无。
- **条件**：无（本域不需要附加条件即可判定通过）。
- **待核实**：无（本域无悬而未决项）。
- **一般级观察项（已实证，非待核实）**：
  1. **章卡扫描越界（一般级）**：`run_pipeline.py:195` 以正文路径的**两级父目录**为扫描根，而非项目根。扁平布局（正文直接放项目根）时扫描根上移到项目父目录，会吸入**兄弟项目**的 `*章卡*.md`，导致误拦截。复现见第四节。标准 `03_正文/` 布局不受影响（test_d21 覆盖），故不阻断。
  2. **brief 表述偏差（非代码缺陷）**：brief 第 18 行称 `quality_gate.json` 同步到版本 A/1.3；实测 `quality_gate.json:3` 仍为 `"A/1.0"`，`_final_metrics.json` 亦自述 `gate_source: quality_gate.json A/1.0`，而 `FROZEN.md:3` / `README.md:1` 为 A/1.3。门禁文件与指标文件内部自洽，仅 brief 措辞不准。
  3. **日志尾部顺序（仅需知悉）**：`_final3_unittest.log` 的 `Ran 261 tests ... OK` 在第 162-164 行，其后仍有测试 print 的 MEASURE/D11 输出（stdout/stderr 合流缓冲），不影响 `OK` 结论。

## 四、反例排查

1. **【已复现反例】扁平布局 + 兄弟项目章卡 → 误拦截**。构造父目录下 `projA/章卡.md`（第 8 章预算 1000 字）与 `projB/第0008章.md`（100 字，无章卡），对 projB 跑 `run_pipeline.py`：输出 `[字数门禁] 1 条：字数门禁：min=章卡预算 max=章卡预算 ...`，`report_C008.md` 含「字数不足」。即：projB 自身未采用字数分解体系，却因兄弟项目章卡被判 fail。根因 `run_pipeline.py:195`（`dirname(dirname(...))`），建议改为以含 `project.json` 的最近祖先为项目根，或限制扫描不跨项目边界。严重度一般，不影响测试覆盖的标准布局。
2. **CI 工作目录/配置文件发现**：尝试从仓库根以 `.workbuddy/qa` 为参数运行，`pytest.ini` 被正确识别为 rootdir 配置（`--strict-markers` 无告警），marker 生效，无「marker 未注册」类反例。
3. **demo 基线误触发排查**：全 `engine` 树无 `*章卡*.md`，冒烟 `test_01` 的 `发现总数：8` 基线不被字数门禁污染，无反例。
4. **CLI 隔离泄漏排查**：`engine/output` 为空，`test_d22`/冒烟 `test_03` 均传 `--out`，未发现任务包写到默认目录的旁路。
5. **剧透横幅一致性排查**：`has_spoiler` 与横幅文案均只以 `可见性=hidden` 为依据（不再声称过滤字段级私藏），`NEEDLES` 实测仍存在于任务包，未发现「横幅声称与实现不符」的反例（`_final_metrics.json` 另记有 depth 7/10/2000 命中证据）。
6. **重复执行确定性（探索性 OUT-1）**：`_exploratory_findings.md:52-59` 已锁定同目录两次报告字节一致；本轮未见新反例。该文档另列 CLI-1 负数章号（一般级）、LED-2 脏台账告警（待核实）及六项不可测（UAT/WCG/Linux/macOS/LLM 语义/生产 47%），属既有结论，本域不重复计入。
