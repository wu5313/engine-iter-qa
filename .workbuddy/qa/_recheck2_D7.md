# T13 第二次复评：D7 兼容 / 体验 / 可用性

> 审查日期：2026-12-02 ｜ 方式：只读静态核对 + 独立复算 + 复核本轮落盘日志，未盲信 brief 与初评结论
> 范围：FROZEN/方法论旧路径清零、README 版本/专家/demo/wordcount 同步、run_pipeline docstring、CLI 可用性；真实 UAT 与 3.8 真机按 brief 裁决规则处理（原著 113—118 缺失已获豁免，不作待核实/阻断）

## 一、结论

**有条件通过（最多有条件通过）。**

本域上一轮判「不通过」的两类问题——FROZEN 内部旧路径自相矛盾、README 版本/专家/demo/wordcount 四处失同步——本轮均已闭环；`run_pipeline.py` docstring 与 CLI 参数已一致，两个 CLI 的 `--help` 实跑可用，新增 `run_eval --out` 到位。本域无阻断、无不通过项。

但按 brief 裁决规则 6，本地环境无真实用户 UAT，属硬性待核实；3.8 真机本轮未重跑且新增模块未被覆盖；另有 GBK×中文空格交叉、Linux/macOS、CI 端到端未证实等待核实项。故本域不得标「通过」，结论为「有条件通过」。

## 二、证据

**1. FROZEN / 方法论旧路径清零（闭环）**
- 全库 Grep `output/task_`、`output/task`、`任务包.*output`、`打开 output`：**0 命中**。
- `engine/FROZEN.md:38` 已改为「engine 生成任务包（`<out>/质检任务/task_C0xx_Exx.md`）」；`:259` SOP 第 4 步已改为「打开 `<out>/质检任务/task_C0xx_Exx.md`」——与 `:390-399` 落盘目录隔离契约自洽。
- `方法论/04_人物塑造工程化与补充技巧.md:172` 已改为「`<out>/质检任务/task_C0xx_E6/E8/E9/E10.md`」，初评记录的第三处旧路径消除。
- 实现侧常量统一：`engine/llm.py:22 TASK_SUBDIR = "质检任务"`、`:157`；`engine/run_eval.py:22` 导入该常量、`:71` 用于任务目录。文档与实现口径一致。

**2. README 版本 / 专家 / demo / wordcount 同步（闭环）**
- 版本：`README.md:1`「A/1.3 使用说明」，与 `engine/config.json:4`、`FROZEN.md:3` 一致；`变更登记表.md:11` C004 已登记。
- 基线专家 E5：`README.md:13`「基线 E1/E2/E4/E5 + 路由 E3/E6/E7/E8/E9/E10」、`:62`「E1/E2/E4/E5 每章必跑」，与 `FROZEN.md:50/58`、`config.json` 一致；初评「漏 E5」消除。
- demo 数：`README.md:198`「8 发现 3 拦截（早期误记为 7 发现）」，与 `FROZEN.md:275`「8 发现 3 拦截 3 警告 2 信息；非 info 6 条」口径一致（3+3+2=8）。
- wordcount：`README.md:77` 配置说明点名 `quality_rules.wordcount`（组织级、项目层不可覆盖）、`:82` 专段说明三种预算写法与判定、`:141` 文件清单收录 `wordcount.py`。文档写法与 `engine/wordcount.py:44-47` 实现对照一致：「2000 字」→ 单值 `(\d{3,6})`（:84）、「2500-2700 字」→ 区间 `[-~—至]`（:78）、「3 场景 × 1000 字」→ 乘法 `(\d+)场景[×xX*](\d+)`（:72）；fail-closed 口径亦与 `:50` 返回值约定一致。
- 目录说明：`README.md:155-158` 已列 `<out>/质检任务/task_*.md` 为检查者专用，与 FROZEN 隔离契约一致。

**3. run_pipeline docstring 与 CLI 可用性（闭环）**
- `engine/run_pipeline.py:5` docstring 为 `[--pack-out]`，不再写 `<目录>`；`:77` 实现为 `action="store_true"`——二者一致，初评「按 docstring 传目录会报错」的漂移消除。
- `python run_pipeline.py --help` 实跑 rc=0，列出 `--chapter/--outline/--chapter-no/--ledger-dir/--out/--pack-out/--sync-ledger`；`python run_eval.py --help` 实跑 rc=0，`--out` 已存在，提示「任务包固定写入 `<out>/质检任务/eval_task.md`」。
- 跨 cwd 可用性：`_final3_unittest.log:177`「CLI --help：engine 内 / qa 目录 / 系统临时目录 均 rc=0」；`:178`「README 用法（按文档先 cd engine）rc=0」——README 快速开始命令可复现。
- 错误提示可操作：`_final3_unittest.log:181-183` 缺 `--ledger-dir`、正文路径不存在、章卡缺章均给中文提示且 rc=1，无 traceback 泄漏。
- 确定性兼容用例本轮实跑（`_final3_unittest.log`）：GBK 严格/文件重定向/gbk:replace（:170-172，rc=0）、中文+空格路径（:173，rc=0）、BOM 与 UTF-8（:179-180）、零第三方 import（:174）、任意 cwd（:175-177）。

**4. 兼容性证据（已测 / 未测分列）**
- Python 3.8 语法：独立复算 `ast.parse(feature_version=(3,8))` 覆盖 `engine/*.py` 全部 **30 文件、0 错误**（含新增 `wordcount.py`/`report.py`/`run_eval.py`）；`_final3_unittest.log:169` D11-01 记录「3.8 语法失败=0；3.9+ 语法=0」。注：用例打印标签仍写「28 文件」为陈旧字面量，但 `test_d11_compat.py:23` 实为 `glob.glob(engine/*.py)`，实际覆盖 30 文件，不影响结论。
- Python 3.8 真机：**本轮未重跑**。`_all_py38.txt` 时间 12-01 22:26，早于 `wordcount.py`（12-02 00:18）与 B1—B5 新增用例（01:02—01:11）；`_final_metrics.json:17`、`_gate_findings.json:49` 均明确「本轮主回归在 Python 3.13.14 完成，未重跑 3.8 真机，不得把 227 当作本轮通过数」。→ 待核实。
- 真实 UAT：无真实用户操作记录；brief 裁决规则 6 明示本地无真实用户 UAT，不得伪造通过。→ 硬性待核实。
- Linux/macOS：无本地实测；`.github/workflows/qa.yml` 配置 ubuntu-latest + Python 3.11 的 smoke/full 两 job，但为本地仓库配置，无 CI 实际运行回执。→ 待核实。
- GBK × 中文空格路径交叉：`test_d11_compat.py:154` D11-02 用无中文/空格的临时路径，`:195` D11-03 有中文+空格但未设 GBK 环境——交叉场景仍未覆盖。→ 低优先级待核实。

**5. 新增 B1—B5 与契约修复的可用性旁证**
- `features/t13_core_journey.feature` 5 场景（无章卡不误伤 demo、字数不足拦截、缺预算 fail-closed、章卡在根目录、run_eval 任务包隔离）与 `test_d19_bdd.py` 零依赖 runner 落盘；`pytest.ini` 注册 `smoke`；`test_d20_smoke.py` 3 条；`.github/workflows/qa.yml` 分 smoke/full。
- 本轮日志：`_final3_pytest.log` 261 passed + 170 subtests；`_final3_smoke.log` 3 passed / 258 deselected。BDD 场景「无章卡不误伤 demo 基线，退出码 2 且报告含 8 发现」直接支撑 README/FROZEN 的 demo 口径。

## 三、阻断 / 条件 / 待核实

- **阻断**：无。
- **不通过**：无（上一轮 FROZEN 旧路径矛盾、README 四处失同步已闭环）。
- **待核实**：
  1. 真实用户 UAT（无记录，brief 规则 6 硬性待核实）——这是本域只能「有条件通过」的主因；
  2. Python 3.8 真机本轮未重跑，新增 `wordcount.py`/`report.py`/`run_eval.py` 及 B1—B5 用例未被 3.8 运行时覆盖（静态语法已覆盖）；
  3. GBK × 中文+空格路径交叉未覆盖；
  4. Linux/macOS 无实测，CI 仅配置未证实端到端运行；
  5. 体验瑕疵（非阻断）：`README.md` 代码围栏奇数——`grep '^```'` 显示 8/19、23/27、33/54、86/92、145/185 成对，**第 192 行单独开栏无闭合**，导致 `:194`「前三项按规模启用…」与 `:196-199`「回归基线」被渲染为代码块。内容本身正确，仅渲染受损；属既有瑕疵，建议补一个闭合围栏。
- **条件**：若补真实 UAT 记录、本轮重跑 3.8 真机覆盖新增模块，可转「通过」；README 围栏瑕疵为文档编辑，不属 engine 代码改动，建议一并修复但不作为门禁条件。

## 四、反例排查

- **旧路径是否从别的入口回流**：全库 Grep 四种旧路径模式均 0 命中；`方法论/04:172` 第三处亦已改新契约，未见新入口。成立。
- **README wordcount 文档与实现是否对得上**：三种写法逐条对照 `wordcount.py:72/78/84` 正则，均可命中；fail-closed 与 `:50` 一致。无反例。
- **docstring 与 argparse 是否仍有漂移**：`run_pipeline.py:5` 与 `:77` 一致，`--help` 实跑无 `--pack-out <目录>` 形态；README:25/44 用法亦为裸 `--pack-out`。无反例。
- **CLI `--out` 是否空有参数**：`run_eval.py:83` 有默认值、`:104` 实际传入 `task_mode`、`:71` 拼接目录；`--help` 可见且 `test_d22` CLI 级锁定。无反例。
- **无章卡是否误伤 demo 8 发现基线**：BDD 场景 1 明确断言「退出码 2 且报告含 8 发现 + stdout 提示未启用」，`FROZEN.md:378`、`README.md:198` 同口径。无反例。
- **3.8「28 文件」标签是否掩盖漏测**：标签陈旧但 `test_d11_compat.py:23` 用 glob 覆盖全部 30 个 `engine/*.py`，独立复算 0 错误，非漏测。无反例。
- **版本口径是否混用**：`config.json:4`/`FROZEN.md:3`/`README.md:1` 均为引擎 A/1.3；`quality_gate.json:3` A/1.0 是门禁阈值源自身版本（`effective_from` 2026-12-02），`_final_metrics.json:55/117` 引用 A/1.0 作阈值来源，非引擎版本，不构成漂移。
- **`test_d20_smoke.py:31` ResourceWarning（未闭合文件句柄）**：见 `_final3_unittest.log:134`，属代码质量域低优先项，不影响 CLI 可用性与本域结论，未在本域展开。
