# D4 冒烟/回归/探索性测试 · 独立复评（2026-12-02）

审查员：recheck-d4（冒烟/回归/探索性）。只读审查，未修改 engine 代码。

## 结论：不通过

三项 P0 修复在「库函数层」确有回归用例且本域独立实跑通过，但初评本域两项阻断（无独立冒烟集/marker/CI、227 全绿漏检孤儿入口）并未完全闭环：冒烟设施仍不存在；孤儿入口只补了函数层，`run_eval` CLI 真实入口与 `wordcount` 接线层仍是覆盖盲区；探索性记录停留在 P0 修复之前。按 brief 裁决规则 1/3，本域判不通过，不得据此放行。

## 证据

### 1. 独立冒烟集与 marker：仍不存在（阻断未消除）
- `pytest.ini:1-5` 仅 `testpaths/norecursedirs/python_files`，无 `markers` 声明、无 `-m smoke` 分组。
- 全库检索 `smoke|冒烟|pytest.mark|@pytest` 仅 4 处命中，均非测试标记（小说正文「皮在冒烟」、`experts.py:522` 局部变量 `markers`）；仓库无 `.github/`、无 `*.yml` 工作流、无 Makefile/冒烟脚本。
- 初评 `T13字数条款审查报告_20261201.md:36` 判「冒烟测试 不通过：无独立冒烟集、无 marker，全量 51s 才能跑完」；`:70`、`:156` 要求「smoke marker + CI job」「CI 纳入 wordcount 用例」，本轮均未见落地。现全量 245 用例 43.5s（brief:27），改动仍需全量跑。
- `quality_gate.json:41-47` 无 smoke/CI 条目；`_gate_result.json` 宣称「8 个测试域全部通过」，但其 8 域清单中**没有** D4 冒烟/回归/探索性（仅 `:dimensions` 末项「D14b 死参数 + QA 流程」疑似并入，未给本域证据）。门禁声明与初评域结论冲突。

### 2. 回归套件覆盖：数量增加，新模块覆盖不完整
- 新增 `test_d18_p0_fixes.py`（10 用例）、`test_d17_auto_boundary.py`（7 用例）。本域独立实跑 `pytest test_d18_p0_fixes.py test_d17_auto_boundary.py test_d11_compat.py -q` → **28 passed + 15 subtests passed in 15.01s**，退化为「缺陷回流长期保留」的最小回归基线确实存在。
- 已覆盖：`wordcount` 纯函数（count_chars/count_han、parse_budget、fail-closed、边界、标点凑数、关闭）`test_d18:87-126`；`run_eval.task_mode` 的隔离/横幅/判题答案/顶层零 hidden `test_d18:47-81`；`auto_boundary` 纯函数 `test_d17:45-99`；剧透深度/精度既有 `test_d04a_spoiler.py:186-265`、`test_d05_taskpack.py:184-196`。
- 盲区 A（接线层）：`run_pipeline.py:191-218` 字数门禁（章卡扫描、无章卡仅 stdout 提示、有章卡缺预算 fail-closed、异常 critical 上报）**无任何 committed 用例端到端覆盖**。初评 `:154` 明示交付物 `test_d17_wordcount.py`「端到端 rc=2」，实际 `test_d17_auto_boundary.py` 内容为 auto_boundary，字数端到端用例从未实现。
- 盲区 B（CLI 入口）：`run_eval.py:102` 在 `--mode task` 时仍硬编码 `os.path.join(HERE, "output")`，无 `--out` 参数；D18 只调 `task_mode(..., self.out)` 库函数，真实 CLI 入口未以子进程覆盖。初评 P3 根因即「run_eval 硬编码 HERE/output 与夹具隔离冲突」，`FROZEN.md:379` 仅声明「task_mode 接受 out_dir（不再硬编码）」，CLI 层硬编码仍在。
- 盲区 C（下游接线）：`auto_boundary` 的派生结果是否真正进入 `governance.py`/`experts.py` 拦截链，仅测函数输出，未测链路生效。
- 「连续 3 次全绿」闭环条件（初评 `:93`、`:107`）无任何产物证据：QA 目录仅单轮 pytest/unittest 日志，无三次连跑记录。

### 3. 探索性测试：charter 与记录齐备，但为修复前快照
- `_exploratory_charter.md`（1-73 行）与 `_exploratory_findings.md`（1-120 行）格式合规：H1–H8 启发式、五要素分组（CLI/LED/OUT/PATH/FLAG/AUX）、不可测项逐条声明、无 traceback 证据链。
- 但两份文件 mtime 均为 12-01 23:36，早于 P0 修复（`test_d18_p0_fixes.py` 12-02 00:20、`run_eval.py`/`wordcount.py` 00:0x）。`_exploratory_findings.md:95` 仍记「配置键 72 个」，本轮实测 78 个；`:89` 仅探 `run_eval --mode check`（旧入口），未探 `--mode task` 剧透隔离、字数门禁、auto_boundary。按 brief 裁决规则「不得基于旧结论直接放行」，此项不能充当新模块已探索的证据。

### 4. 「227 全绿漏检孤儿入口」：部分修复
- 已闭环：`run_eval` 被 QA 引用（`test_d18:22` `from run_eval import task_mode`）；隔离/横幅/判题答案保留/顶层 zero hidden 四条回流用例（`test_d18:47-81`）；`FROZEN.md:377,379` 与 `变更登记表` 已登记；顶层任务包不再残留。
- 未闭环：CLI `main()` 硬编码路径（证据 2-B）；`test_d00_acceptance.py:150-151` 仍按设计排除 `质检任务` 目录，函数层由 `test_d18:74-81` 兜底，但 CLI 层无兜底；三次全绿缺失。

## 阻断/条件/待核实

- **阻断 1**：无独立冒烟集、无 pytest marker、无 CI 分组（初评 P2 原样未修复）；门禁却宣称 8 域全通过且未列本域。
- **阻断 2**：字数门禁 `run_pipeline.py:191-218` 无端到端回归；初评承诺的「端到端 rc=2」用例缺失，fail-closed/无章卡分支仅靠代码审阅与单次人工实测，未固化。
- **条件（若要转有条件通过）**：补 `-m smoke` 冒烟子集（至少含 D18 四项 P0 用例 + demo 基线）并使 CI/脚本可单独执行；补 `run_eval --mode task` 子进程回归 + `wordcount` 端到端 rc=2 用例；更新探索 charter/findings 追加 P0 修复后探查。
- **待核实**：`run_eval` CLI 实际写入 `engine/output/质检任务/eval_task.md`（`run_eval.py:102`）在本沙箱未实跑，是否含 hidden 仅静态推断；初评要求的「连续 3 次全绿」无产物，需补跑取证。

## 反例排查

1. **hidden 是否从别的入口泄漏**：`run_eval.task_mode` 已隔离（`test_d18:47-81`），`llm.workbuddy_task` 既有 `test_d05_taskpack:196-196`/`test_d04a_spoiler:225-249` 覆盖深度与 fail-closed；但两者共享 `TASK_SUBDIR`，CLI 实际落盘路径在 `engine/output` 且未被回归执行——若有人从项目根做全仓扫描且未排除该目录，仍有暴露面（FROZEN.md:400 靠提示规避，非测试保证）。
2. **字数门禁是否仍可绕过**：`test_d18:115-121` 证明标点凑数会报 warning；`wordcount.py:132-136` 的 fail-closed 仅做函数级断言，接线层的「有章卡缺本章预算 → critical」`run_pipeline.py:204-209` 未被端到端测试，存在「章卡存在但脚本未产出 finding」未被捕获的可能。
3. **无章卡是否误伤基线**：`run_pipeline.py:205-207` 仅 stdout 提示、不进 findings，`test_d00:135-144` 的 demo 8 发现基线可作间接防护；但这是「反向证明」，一旦有人给 demo 加章卡即会改变基线，缺少 dedicated 用例锁定该分支。
4. **新模块覆盖盲区汇总**：`wordcount` 接线、`auto_boundary` 下游、`run_eval` CLI 三处均为「函数被测、入口/链路未测」，与初评 P3 的「夹具隔离反造盲区」同型，尚未真正消除。
5. **`repetition.main()` 库调用**：brief 已给隔离复测证据（importlib 加载后 main() 不再 NameError，rc=2 为样例命中）；`test_d11:446+` 未覆盖该 as-library 路径，属其他域边界，本域仅记录不越权裁决。

> 交付：本文件为本域唯一产出；未修改 engine 代码、未改其他审查员文件。
