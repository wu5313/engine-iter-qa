# D5 性能·可靠性·恢复 第二次复评（2026-12-02，re2-d5）

审查对象：`_perf_gate.json` / `_perf_gate_result.json` / `_concurrency_wide.json` / `_memory_longrun.json` 及三次 `_run2` 重采日志、`test_d24_recovery.py`、`engine/llm.py`、`_final3_*.log`。全程只读（仅向系统临时目录写过一次重跑产物），未修改 engine 代码。

## 一、结论：有条件通过

上一轮 D5 的 4 项「待核实」中，本域 3 项已由最终代码上的重采/新证据闭环：①并发/内存基线已在最终代码重采；②SHA256 三份全部刷新且与磁盘实测逐字节一致；③故障恢复演练（snapshot→破坏→rollback 字节比对）与 LLM 降级日志均由 D24 两条测试在最终全量中通过锁定；「245 无原始日志」亦被 `_final3_pytest.log` 的 261 passed + 170 subtests 取代。性能门槛重跑 8/8、确定性一致、无性能退化反例，亦未发现生产 SLO 误宣称。唯「生产规模 SLO」按裁决规则 4 属硬性待核实，按规则 2 最多**有条件通过**；**生产 SLO 不得被宣称已验证或给出容量承诺**。

## 二、证据

1. **SHA256 刷新且精确匹配（本轮核心）**：实测 `sha256sum` 三份输入文件得 gate=`5335cb07…6001a4`、concurrency=`2a18128c…b0d97`、memory=`12ab78e6…b118b`，与 `_perf_gate_result.json:8-12` 声明三项逐字符一致。对照上轮 D5 记录（concurrency=`2290073a…e88b70c`、memory=`1c71f20c…3c9a11`），SHA256 确已刷新而非沿用旧值。
2. **重采在最终代码之后**：engine 最后改动时间 `run_eval.py` 00:58、`llm.py`/`report.py`/`run_pipeline.py`/`wordcount.py`/`preflight.py`/`graph_plan.py`/`repetition.py` 均为 00:59；重采产物 `_concurrency_wide.json` 01:09:27、`_memory_longrun.json` 01:10:34、`_perf_gate_result.json` 01:10:34，均晚于最终代码。`_concurrency_wide.py`/`_memory_longrun.py` 脚本虽为旧文件，但运行时按 meta 指向 `D:\Workbuddy\写作库\engine` 导入当前模块（`_concurrency_wide.json:5`），故确为最终代码实测。
3. **门槛 8/8 且确定性可复现**：独立重跑 `python _perf_gate.py --out <tmp>` → `[通过] 8/8 通过，0 不通过，0 待核实`（`_perf_gate_run2.log:1-9`），与提交结果逐项比对 `items identical=True`、`overall={'passed':8,'failed':0,'pending':0}`、`sha match=True`。`_perf_gate.py:39,191-194,252` 强制 scope=`local_baseline_not_production_slo`，拒绝伪装为生产 SLO。
4. **并发重采数据（`_concurrency_wide.json`）**：pipeline_16 p95=1.7063s（门槛 2.8）、mixed p95=1.5194s（门槛 2.8）、5 类场景 error_rate=0；append 16×10=160 行 `lost_rows=0/duplicate_ids=0/empty_ids=0/distinct_names=160`；read 32 次 error_rate=0；file_residue `residue_dirs=[]`、`engine_output_polluted=false`。`_concurrency_wide_run2.log:1-4` 为对应原始输出。
5. **内存长跑重采数据（`_memory_longrun.json` / `_memory_longrun_run2.log`）**：210 轮，engine 后半程净增 19064 B（门槛 65536 B）、`gc_garbage_nonzero_rounds=0`（门槛 0）、`gc_total_collected=19681`、`pipeline_error_rounds=[]`；`residual_slope_second_half=1044 B/round`、`r2=0.9996` 为线性缓增而非无界泄漏，verdict「未见无界泄漏（仅本地基线）」。RSS 仅辅助证据、不作阈值（`_memory_longrun_run2.log:24`）。
6. **恢复演练 + LLM 降级日志（D24）**：`test_d24_recovery.py:21-37` snapshot→改写破坏→rollback，断言 `open(fp).read()==original` 字节一致；`:39-52` 以 `mock.patch(urlopen, side_effect=OSError)` 断言 `chat()` 返回 None 且 stderr 含 `[API] 语义接口调用失败：boom`。`engine/llm.py:237-239` 为对应实现（异常不打 `return None` 静默吞错，写 stderr 后返回 None）。`_final3_unittest.log:158` 出现 D24 第 37 行 ResourceWarning（证明该用例实际执行），`:162-164` `Ran 261 tests in 43.352s` / `OK`，D24 计入通过。
7. **原始回归日志到位**：`_final3_pytest.log` `261 passed, 170 subtests passed in 48.68s`；`_final3_smoke.log` `3 passed, 258 deselected`；`_final3_unittest.log` 261/OK。上轮「245 无原始日志」待核实已消除。
8. **生产 SLO 口径一致（正面）**：`_perf_gate.json:2-6`、`_perf_gate_result.json:2-4`、`_gate_result.json:12,28,36`、`_recheck_gate_result.json:51` 均标注本地基线/非生产 SLO/维持待核实、禁止对外宣称已验证。未发现任何反向表述。

## 三、阻断/条件/待核实

- **阻断**：无。未发现性能退化、门槛不达标、恢复失败或生产 SLO 误宣称。
- **条件（放行前保持）**：
  1. 生产规模 SLO 维持「待核实」，禁止对外宣称已验证或给出容量承诺（裁决规则 4/本任务硬约束）。
  2. 存在一处 QA 夹具残留：`qa_conc_wide_5jdz91ek` 目录仍在磁盘（`_concurrency_wide.json:107-112` 的 `qa_temp_dirs_before/after` 均含它），为上一轮产物、非本轮 engine 输出污染（`engine_output_polluted=false`）；建议清理，但不影响本轮门槛判定。
- **待核实**：① 生产规模 SLO（规则 4 硬要求，本域不接受「已验证」结论）；② 次级：历史 QA 临时目录清理（非阻断）。上轮其余 3 项（并发/内存基线、恢复演练、回归日志）本轮已闭环，不再列为待核实。

## 四、反例排查

1. **SHA256/确定性反例**：三份哈希实测与声明精确一致，独立重跑 items/overall/sha 三项 identical；`_perf_gate.py:217` 字段缺失判待核实逻辑仍在。未找到反例。
2. **性能退化反例**：重采实际值（1.7063/1.5194/19064）均优于门槛且优于上轮基线（上轮 2.5419/2.5208/18730 量级），无退化。但 `_perf_gate.json` mtime 为 12-01 23:48、`observed_at_authoring` 与 rationale 仍写旧基线值 2.5419/2.5208/18730，与重采实际值不一致——此为说明性文字，不影响门槛（读的是 concurrency/memory 文件），建议后续刷新文案避免误读。
3. **恢复/降级反例**：D24 两条均在最终 261 测试中通过；`test_d24_recovery.py:37` 裸 `open().read()` 产生 ResourceWarning，属告警非断言失败。LLM 降级为 `mock.patch(urlopen)` 的单元级验证，证明代码路径写 stderr 并返回 None，非真实外部 API 中断演练；作为「降级日志」证据充分，但不等于生产级故障注入。
4. **生产 SLO 误宣称反例**：逐一检查 4 份门槛/汇总文件与 brief，均为本地基线口径，未发现违规表述。
5. **残留目录反例**：`residue_dirs=[]` 仅统计本轮 tmp_root（k2b16mvv）前缀，未覆盖上一轮遗留的 `5jdz91ek`；已列为次级待核实，非 engine 输出污染。
6. **越界说明**：hidden 泄漏/字数标点凑数/repetition 库调用/UAT 用户证据不属于本域，未审查，由对应域覆盖；本结论不包含对 UAT 的通过判定。
