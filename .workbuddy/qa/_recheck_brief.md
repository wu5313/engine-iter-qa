# T13 字数条款复评统一口径（2026-12-02）

## 目标
独立复评以下修复是否闭环，并重算门禁。不得基于旧结论直接放行。

1. 指标口径修复：
   - 90.1% 是 cherry-pick 六模块加权覆盖率，仅作参考，不得作放行依据。
   - 全引擎覆盖率 38.9%（目标 ≥35）与关键模块最低 0%（本轮暂不阻断、待补测）必须并列披露。
   - 历史「≥75%」阈值无来源，已废止。
   - 变异真实口径：单次全量 17/18=94.4%（目标 ≥80）；M05 是新增用例后单独复验，不得计入单次全量分母。历史「18/18」是两次拼合。
   - 阈值单一真相源：`.workbuddy/qa/quality_gate.json` A/1.0。
2. NameError 修复：`engine/repetition.py` 顶部已有 `import sys`，隔离加载后调用 `main()` 不应再抛 NameError。
3. 三项 P0：
   - P0-1 剧透锁旁路：`engine/run_eval.py` 任务包写入 `<out>/质检任务/eval_task.md`，含剧透横幅，保留 hidden 判题答案，顶层无 hidden 任务包。
   - P0-2 字数能力：`engine/wordcount.py` 计数、预算解析、fail-closed；`engine/run_pipeline.py` 接线；无章卡时只 stdout 提示，不进报告，demo 保持 8 发现基线。
   - P0-3 孤儿入口回归：`run_eval` 纳入 QA，`.workbuddy/qa/test_d18_p0_fixes.py` 覆盖隔离、横幅、判题答案、字数、fail-closed、边界、标点凑数、开关等。

## 必读文件
- 初评报告：`.workbuddy/qa/T13字数条款审查报告_20261201.md`
- 门禁配置：`.workbuddy/qa/quality_gate.json`
- 指标文件：`.workbuddy/qa/_final_metrics.json`、`.workbuddy/qa/_gate_result.json`、`.workbuddy/qa/_cov_report.txt`、`.workbuddy/qa/_mutation.json`
- 固化文件：`engine/FROZEN.md`、`engine/变更登记表.md`、`engine/config.json`
- 实现文件：`engine/llm.py`、`run_eval.py`、`run_pipeline.py`、`wordcount.py`、`auto_boundary.py`、`governance.py`、`preflight.py`、`repetition.py`
- 测试文件：`.workbuddy/qa/test_d17_auto_boundary.py`、`test_d18_p0_fixes.py`、`test_d11_compat.py`

## 本轮新实测证据（需独立核验，不得盲信）
- pytest：245 passed + 165 subtests，43.50s，Python 3.13.14
- unittest discover：Ran 245 tests，OK，39.792s
- config_check：配置键 78 个，已引用 78，疑似死参数 0
- JSON 校验：`quality_gate.json`、`_gate_result.json`、`_final_metrics.json` 全部通过
- 只读 AST 解析：`engine/*.py` + `.workbuddy/qa/test_*.py` 共 49 文件，0 语法错误；pyc 写入在本沙箱被拦截，因此本轮不宣称 compileall 通过
- NameError 隔离复测：`importlib` 单独加载 `engine/repetition.py` 后调用 `main()`，未抛 NameError；rc=2 是样例文件本身重复句命中后的正常拦截退出

## 裁决规则
1. 任一「阻断」或任一维度「不通过」=> 总体不通过。
2. 存在「待核实」=> 最多「有条件通过」。
3. 只有八域齐备且无阻断/不通过/待核实才可「通过」。
4. 无法实测的项目（真实 UAT、联网漏洞扫描授权、生产规模 SLO、Python 3.8 本轮真机）必须标「待核实」，不得标「通过」。
5. 每个结论必须有 file:line 或命令输出证据。
6. 对抗式审查：主动找反例，例如 hidden 是否从别的入口泄漏、字数门禁是否仍可被标点凑数绕过、无章卡是否误伤基线、quality_gate 是否与报告文案冲突、repetition main 是否还有作为库调用失败的路径。
7. 不得把历史 227/228/235 当作本轮通过数；不得把 90.1% 当放行依据；不得把 18/18 当单次全量变异率。

## 输出约定
每个域审查员只写自己的结果文件，不得修改 engine 代码，不得改其他审查员文件。
结果文件格式：Markdown，含「结论：通过/有条件通过/不通过/待核实」「证据」「阻断/条件/待核实」「反例排查」四节。
