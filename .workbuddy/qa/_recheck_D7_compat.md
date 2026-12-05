# D7 复评：兼容 / 体验 / 可用性审查

> 审查日期：2026-12-02 ｜ 域：兼容 / 体验 / 可用性 ｜ 方式：只读静态核对 + 复核本轮证据，未盲信初评结论
> 必读：`engine/FROZEN.md`、`engine/变更登记表.md`、`engine/config.json`、`engine/README.md`、`.workbuddy/qa/quality_gate.json`、初评报告、本轮指标与实现/测试文件

## 结论：不通过

FROZEN.md 内部路径矛盾（初评 P8）**未闭环**：第 38、259 行仍指向顶层 `output/task_C0xx_Exx.md`，与第 385—394 行 `<out>/质检任务/` 新契约及 README.md:152-155 冲突；初评要求的「全库 `output/task_` 零命中」实测仍有 3 处。叠加 README 与新契约多处不一致、字数门禁缺用户文档，构成本域不通过。另有真实 UAT、Python 3.8 本轮真机等项须标待核实（按 brief 裁决规则不得标通过）。

## 证据

**1. FROZEN 内部路径自相矛盾（核心不通过项）**
- `engine/FROZEN.md:38`：「engine 生成任务包（`output/task_C0xx_Exx.md`）」
- `engine/FROZEN.md:259`：日常 SOP 第 4 步「打开 output/task_C0xx_Exx.md，WorkBuddy 会话执行语义检查并回填」
- `engine/FROZEN.md:385-394`：落盘目录隔离契约「任务包固定写入 `<out>/质检任务/`」，目录树示例 `<out>/质检任务/task_C009_E7.md`
- 全库 Grep `output/task_` 命中 3 处：`FROZEN.md:38`、`FROZEN.md:259`、`方法论/04_人物塑造工程化与补充技巧.md:172`。初评报告 :138/:142 的 P8 闭环条件未达成。
- 实现侧已是新契约：`engine/llm.py:22` `TASK_SUBDIR = "质检任务"`、`llm.py:157`、`engine/run_eval.py:71-74`。矛盾纯在文档，但 FROZEN 自称「固化基线」，用户无法据此判断哪个路径是真。

**2. README / FROZEN 与新契约不一致**
- `engine/README.md:13`、`:62` 基线专家写「E1/E2/E4」漏 E5；`engine/FROZEN.md:58`、`engine/config.json:277-282` 均为 E1/E2/E4/E5（E5 于 2026-12-01 由路由转基线）。用户按 README 会漏掉 E5 每章必跑这一事实。
- `engine/README.md:195` 仍写「demo 章 7 发现 3 拦截」；`engine/FROZEN.md:275` 已修订为「8 发现 3 拦截 3 警告 2 信息」并注明「早期记为 7」。README 未同步。
- `engine/README.md:1` 自称 v1.0；`engine/FROZEN.md:3`、`engine/config.json:4` 已为 A/1.2。版本未同步。
- README 文件清单（:108-138）与配置说明（:75-80）均未出现 `wordcount.py` / `quality_rules.wordcount`；字数门禁支持的预算写法（单值 / 区间 / 场景×字数）仅存在于 `engine/wordcount.py:41-50` 代码 docstring，用户无文档可依。

**3. 字数门禁与质检任务目录的可用性**
- 用户按 FROZEN SOP 第 4 步（:259）到顶层找任务包会找不到；README（:152-155）虽写对目录，但两处冲突无法自洽。
- `engine/run_eval.py:102`：`task_mode(cfg, led, cases, os.path.join(HERE, "output"))`——函数已参数化（:48）便于测试隔离，但 CLI 无 `--out`，用户运行 `python run_eval.py --mode task` 无法指定输出目录；FROZEN:379 的「不再硬编码」仅对函数签名成立。
- `engine/run_pipeline.py:5` docstring 写 `--pack-out <目录>`，但 `:77` 实为 `action="store_true"` 布尔开关；用户按 docstring 传目录会参数错误（README:25/44 用法正确，属代码 docstring 漂移）。
- 无章卡路径正确：`engine/run_pipeline.py:202-207` 明确「未启用（项目无章卡文件，非检查失败）」，只 stdout 提示不进报告，demo 8 发现基线未被误伤（符合 FROZEN:378）。

**4. 兼容性证据（已测 / 未测分列）**
- Python 3.8 语法静态：`test_d11_compat.py:105-150` 用 `ast.parse(feature_version=(3,8))` 检查全部 engine/*.py；本轮 245 通过包含该用例（`_gate_result.json:7`）。历史 `_all_py38.txt:89-91` 为 `Ran 227 tests ... OK`、`:96` `3.8 语法失败=0`。
- Python 3.8 真机本轮未重跑：`_final_metrics.json:16`「本轮主回归在 Python 3.13.14 完成，未重跑 3.8 真机，不得把 227 当作本轮通过数」；`_gate_findings.json:49` 同口径。`wordcount.py` 文件时间 2026-12-02 00:18 晚于 `_all_py38.txt` 的 12-01 22:26，新增模块未被 3.8 真机覆盖 → 待核实。
- GBK：`test_d11_compat.py:152-191` 覆盖 gbk 严格 / 文件重定向 / gbk:replace；中间态日志 `_impl_unittest_final.txt:109-111` rc=0、无 UnicodeEncodeError；`_gate_findings.json:49` 确认本轮 GBK 控制台通过。
- 中文路径：`test_d11_compat.py:193-216` 覆盖中文+空格路径，`:423-443` 覆盖 stdout 路径可读；`_impl_unittest_final.txt:112` rc=0；本轮工作目录 `D:\Workbuddy\写作库` 本身即中文路径。
- GBK × 中文路径交叉：对抗自查发现初评 :42 的缺口已部分闭合——D11-02 在 GBK 环境下经 `03_正文` / `04_台账` 中文子目录（`_common.py:37,39`）运行且 rc=0。但 D11-02 路径无空格、D11-03 有空格却用 UTF-8，故「GBK × 中文空格路径」仍未覆盖 → 低优先级待核实。
- Linux/macOS：无本轮证据 → 待核实。
- 真实用户测试（UAT）：无真实用户操作记录；初评报告 :35/:43 已标注，本轮无新增 → 待核实。

## 阻断 / 条件 / 待核实

- **阻断（不通过）**：FROZEN.md:38/259 旧路径未随新契约修订，P8 闭环条件「全库 `output/task_` 零命中」未达成；用户按固化基线的 SOP 找不到任务包。
- **不通过**：README 基线专家漏 E5、demo 发现数停留旧口径、版本停留 v1.0；README 文件清单/配置说明无 wordcount，字数门禁不可按文档正确使用。
- **待核实**：① Python 3.8 本轮真机（新增 `wordcount.py` 未被 3.8 覆盖）；② GBK × 中文空格路径交叉；③ Linux/macOS；④ 真实用户测试 UAT；⑤ `run_eval` CLI 无 `--out` 对实际用户的影响（仅函数级隔离测试，无 CLI 级用例）。
- **条件**：若修订 FROZEN:38/259 与 README:1/13/62/195，并在 README 增补字数门禁章节（预算格式 / fail-closed / 质检任务目录），本域可转「有条件通过」；UAT 与 3.8 真机仍须保留待核实。

## 反例排查

- **hidden 是否从别的入口泄漏**：顶层零 hidden 由 `test_d18_p0_fixes.py:68-81` 断言；CLI 仍写 `engine/output/质检任务/`，未见新增顶层泄漏入口（安全域结论不重复）。
- **字数门禁被标点凑数绕过**：`engine/wordcount.py:152-159` 对「纯汉字占比 < han_min_ratio」只报 **warning** 而非 critical；即标点凑数可使字数达标且报告不阻断，与 FROZEN:383「注水由 repetition/E1 联判」的预期存在落差——用户可能误以为字数门禁挡住注水。属未闭环反例，建议交实现 / 安全域复核是否需提级。
- **无章卡误伤基线**：`run_pipeline.py:205-207` 明确「未启用（项目无章卡文件，非检查失败）」，demo 8 发现基线未变 → 反例未成立。
- **quality_gate 与报告文案冲突**：`quality_gate.json` 三口径并列与 `_final_metrics.json` 一致，未见 90.1% / 18/18 冒充放行依据；冲突集中在 README/FROZEN 的 demo 发现数与版本号，详见证据 2。
- **repetition main 库调用**：非本域，未复核（交代码审查域）。
