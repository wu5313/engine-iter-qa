# #4 独立复验 + #5 修复后复验 · 最终结论

**最终结论：通过。** F1/F2 两项均已在磁盘确认修复并闭环，全量测试与安全/性能门槛复验通过，未发现由修复引入的新回归。

## 两轮经过

- **R1 初验（不通过/阻断）**：`pytest` 1 failed / 227 passed、`unittest` 228 tests failures=1，均因 `test_d05_taskpack.py::test_27` 仍断言旧 `depth>6` 行为（F1）；另发现 `FROZEN.md:360` 旧描述「深度上限 6」（F2）。
- **R2 修复后复验**：F1/F2 落盘确认后首轮重跑仍红灯——但失败项为 `test_d11_01_py38_grammar`（29≠28），与 F1/F2 无关，系另一成员并发新增 `engine/auto_boundary.py`（00:01:41）触发的硬编码文件数断言。该成员 00:04:11 把断言改为 `assertGreaterEqual(len(PYFILES),28)` 后重跑恢复全绿。终检未改 engine 或该测试文件。

## 最终命令结果

| # | 命令 | 退出码 | 关键数字 | 结论 |
|---|---|---|---|---|
| C1 | `python -m pytest -q` | 0 | **228 passed**, 165 subtests, 71.83s | 通过 |
| C2 | `python -m unittest discover -p "test_*.py"` | 0 | **Ran 235, OK**, 72.315s | 通过 |
| C3 | `python -m compileall -q engine` | 0 | 0 错误 | 通过 |
| C4 | bandit `-r engine` | 0 | **0 问题**, 5984 loc | 通过 |
| C5 | `semgrep.exe scan --config p/default engine`（禁版本检查） | 0 | **0 findings / 0 errors**, 62 文件、293 规则 | 通过 |
| C6 | `python _perf_gate.py` | 0 | **8/8**, scope=local_baseline_not_production_slo | 通过 |
| C7 | `_impl_spoiler_e2e.py` | 0 | d=7/10/2000 全 True；d=3/d=7 横幅存在、spoiler_files=1 | 通过 |
| C8 | `_spoiler_deep_nesting.py` | 0 | 30/30 | 通过 |
| C9 | F1/F2 落盘核对 + FROZEN 阈值 | 0 | 两处已修复、旧文案 0 残留、FROZEN 硬阈值未变 | 通过 |

说明：C5 首跑曾因 semgrep.dev 读超时 rc=2（`_semgrep_final.json` 一度为 23:55 旧文件），禁用版本检查后 00:08:59 重新生成且 0 findings；另有本地规则离线探针佐证。C2 测试数从 228 增至 235 系并发新增测试所致。

## F1/F2 修复记录（已闭环）

- **F1〔原阻断〕** `test_d05_taskpack.py:194`（关屿修复）：由 `assertFalse(found)` 改为 `assertTrue(found, "迭代遍历后 7 层 hidden 仍应命中；深度截断已移除")`，旧文案删除，浅层断言保留。复验：C1/C2 全绿，test_27 按新行为通过。
- **F2〔原一般〕** `engine/FROZEN.md:360`（何序修复）：改为「显式栈迭代检测（支持 `可见性`/`visibility` 规范化匹配，无深度上限；节点预算 MAX_SPOILER_NODES=100000 超限 fail-closed）」；grep「深度上限 6」「递归检测（支持」0 残留，未触碰阈值。

## 观察与待核实

- **O1〔提示，非本轮回归〕**：并发新增 `auto_boundary.py` 引发 D11-01 硬编码数量断言红灯，已由该成员改为 `assertGreaterEqual` 修复，终检复核全绿。终检未介入 engine 改动。
- **待核实**：探索性测试（charter/时间盒/记录）无法静态判定，请主理人确认本轮是否有针对性探索会话；仓库无 `.git`，FROZEN 改动无法逐 hunk 归因本轮（阈值未变结论成立）。

## 证据

`_impl_verification.json`（结构化全量，含两轮记录与全部命令）、`_impl_pytest_final.txt`、`_impl_unittest_final.txt`、`_impl_d11_recheck.txt`、`_bandit_final.json`、`_semgrep_final.json` + `_impl_semgrep_final_stdout.txt`、`_semgrep_local_probe.json`、`_impl_perfgate.txt` + `_perf_gate_result.json`、`_impl_spoiler_e2e.py/json`、`_spoiler_deep_nesting.py/json`。

仅修改 QA 侧文件，未改 engine 源码，未联网（semgrep 仅用缓存规则/本地规则），未安装依赖。
