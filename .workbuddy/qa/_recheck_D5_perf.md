# D5 性能·可靠性·恢复 复评结果（2026-12-02，recheck-d5）

审查对象：`_perf_gate.json` / `_perf_gate_result.json` / `_d12_results.json` / `_concurrency_wide.json` / `_memory_longrun.json` 及对应脚本。全程只读，未修改 engine 代码。

## 结论：有条件通过

门槛判定本身可复现（8/8，SHA256 全部匹配），中断恢复证据在修复后代码上重测有效，D12 小规模 smoke 未见性能退化，且未发现任何把本地基线宣称为生产 SLO 的表述。但存在多处「待核实」：性能基线早于最终代码、故障注入/恢复演练仍缺失、并发/内存基线未在修复后重采、「245 通过」无原始日志。按 brief 裁决规则 2/4，最多「有条件通过」；**生产规模 SLO 不得被宣称已验证**。

## 证据

1. **门槛计算确定性可复现**：重跑 `python _perf_gate.py --out /tmp/_perf_gate_recheck_D5.json` → `[通过] 8/8 通过，0 不通过，0 待核实`，逐项 actual/op/threshold 与已提交的 `_perf_gate_result.json:16-142` 完全一致（diff 仅输出路径行不同）。三份输入 SHA256 全部匹配 `_perf_gate_result.json:9-11`：gate=`5335cb07…6001a4`、concurrency=`2290073a…e88b70c`、memory=`1c71f20c…3c9a11`。`_perf_gate.py:3,178` 声明只读基线、不发起压测；`:217,245-247` 字段缺失判「待核实」不默认通过；`:39,192-196` 强制 scope=`local_baseline_not_production_slo`，拒绝伪装成生产 SLO。
2. **基线采集早于最终代码（时效缺口）**：`_concurrency_wide.json`(Dec1 23:37)、`_memory_longrun.json`(Dec1 23:34)、`_perf_gate.json`(Dec1 23:48)；其后引擎改动 Dec2：`auto_boundary.py` 00:01、`preflight.py` 00:02、`governance.py` 00:05、`wordcount.py` 00:18、`run_eval.py` 00:16、`run_pipeline.py` 00:22、`repetition.py` 00:31。`_final_metrics.json:142` 自述「终检期间发现另一授权会话新增 auto_boundary.py 并将 version 改为 A/1.1…未回退」。故 8/8 反映修复前代码，≠当前代码性能。
3. **中断恢复（修复后重测、仍有效）**：`_d12_results.json`(Dec2 00:38，晚于最后引擎改动 00:31) 的 `D12-8_interruption_residue`：5 个终止点(0.05/0.15/0.25/0.35/0.45s) `any_half_reports=false`。`test_d12_perf.py:273-315` 多终止点扫描，`:306-309` 以「结论」关键字判半截报告；被测子进程调用当前 `run_pipeline.py`(00:22)，覆盖修复后代码。对照 `_impl_unittest_final.txt:144`(00:08，修复前) 0.25s 曾出现 `report_C008.md`，修复后该点为空——行为有波动但无半截报告。
4. **并发写入证据（部分有效、规模小）**：`_concurrency_wide.json`: `pipeline_16.p95_s=2.5419`，5 类场景 `error_rate=0`，`append.lost_rows=0/duplicate_ids=0/empty_ids=0`(160 行)，`read.error_rate=0`，`file_residue.residue_dirs=[]`、`engine_output_polluted=false`。但采集于修复前 run_pipeline；`ledger.py` 自 Dec1 22:21 未变，底层追加证据仍可参考，端到端并发未重测。`_gate_result.json:23` 自述「非生产规模 SLO」。
5. **245 回归未见性能退化，但 245 数无原始日志**：`_d12_results.json`(修复后) vs `_impl_unittest_final.txt:137-145`(修复前)：D12-1 median 0.2368s vs 0.3256s；D12-2 0.238 vs 0.3074；D12-3 0.2541 vs 0.3416；D12-4 0.4214 vs 0.4535；D12-5 0.2139 vs 0.2667；D12-9(1000行) 0.00065 vs 0.00081。规模外推 466/10k/100k 字 → 0.2368/0.238/0.2541s，近似常数，无 O(n) 失控。但 `test_d12_perf.py:6` 明确「不做并发压测，不设虚构阈值」，9 条仅 1 条硬断言(D12-6)，耗时无阈值，只能作趋势观察。且「245 passed/43.50s」仅见 `_final_metrics.json:2-9`/`_gate_result.json`/brief；磁盘原始日志为 `_impl_pytest_final.txt` 228 passed/71.83s、`_impl_unittest_final.txt:101` 235 tests/72.315s、`_all_final.txt:89` 227 tests、`_pytest_full.txt:5` 213 passed —— 无 245 原始输出，245 数为未证实断言。
6. **故障注入/恢复演练仍缺失**：初评报告 `:71`「备份无恢复演练」、`:81`「无故障注入」；全量搜索仅命中 `test_d09_idempotent.py:113-132` rollback 自动备份（非灾难恢复演练），`test_d10_robust.py`(13 条)为鲁棒性（空输入/GBK/公式注入等），非故障注入/降级演练。报告 `:45`「LLM 失败降级 4 路径实测」为初评结论，本轮无新增独立复测日志。
7. **生产 SLO 未被错误宣称（正面）**：`_perf_gate.json:2-6` scope+note「未在生产环境压测，不代表生产容量承诺」；`_perf_gate.py:39,192-196` 强制校验；`_gate_result.json:23`「非生产规模 SLO」；`_final_metrics.json:131`；初评报告 `:40`「无容量规划」。未发现宣称生产 SLO 已验证的表述。

## 阻断/条件/待核实

- **阻断**：无。未发现性能退化反例或生产 SLO 误宣称。
- **条件（放行前必须满足）**：
  1. 生产规模 SLO 维持「待核实」，禁止对外宣称已验证或给出容量承诺。
  2. 在最终代码（含 P0 修复 + A/1.1）上重采 `_concurrency_wide.json` / `_memory_longrun.json`，重跑 `_perf_gate.py` 并刷新三份 SHA256。
  3. 补故障注入/恢复演练证据（snapshot→破坏→rollback 字节比对），及报告 `:45` LLM 降级路径的独立复测日志。
  4. 提供「245 passed」对应的原始 pytest/unittest 输出日志。
- **待核实**：① 生产规模 SLO（规则4 硬要求）；② 故障注入/恢复演练；③ 修复后代码的并发/内存基线；④ 245 回归原始日志。

## 反例排查

1. 门槛确定性反例：重跑输出与提交结果逐项一致，SHA256 三份匹配；字段缺失→待核实逻辑(`_perf_gate.py:217`)已实现。未找到反例。
2. 性能退化反例：修复前后 D12 全项持平或更快，无退化。但 D12 无耗时阈值，不能据此反推「回归性能通过」。
3. 生产 SLO 误宣称反例：逐一检查 `_perf_gate.json`、`_perf_gate.py`、`_gate_result.json`、`_final_metrics.json`、初评报告，均为本地基线口径，未发现违规表述。
4. 无章卡误伤基线：D12-1 findings 三次均 8，D12-6 五次同一签名，未误伤。
5. 口径冲突：`_gate_findings.json:31-35` 将 D12 判「通过」而初评报告 `:81` 为「待核实」、本轮复评为「有条件通过」，存在口径漂移，需 team-lead 统一；`_gate_result.json:11`「并发压测无错误」有数据支撑但须附带「基线过期」标注。
6. hidden 泄漏/字数标点凑数/repetition 库调用：非本域，未审查，由对应域覆盖。
