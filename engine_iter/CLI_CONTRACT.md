# CLI 退出码契约（C105-ITER）

> 本文件由 `qa_usability.py` 从 `report.exit_code()` 生成，禁止手工改表。
> 真相源：`report.py:46`（全引擎唯一 findings→退出码映射）。

| 退出码 | 语义 | 触发条件 | 真相源调用 |
|---|---|---|---|
| 0 | 通过 | findings=[] 且 incomplete=False、error=False | `report.exit_code([])` |
| 1 | 错误 / 前置校验失败 / 警告按错误处理 | error=True（路径、台账、配置等入参错误）；warning_as_error=True 且存在 warning | `report.exit_code([], error=True)`、`report.exit_code(warning, warning_as_error=True)` |
| 2 | 拦截 / 检测不完整 | 存在 critical 或 incomplete=True；incomplete=True（专家执行异常等） | `report.exit_code(critical)`、`report.exit_code([], incomplete=True)` |

## 第 4 码 3 的来源（非进程退出码，不得新增为 CLI 契约）

- `qa_c097.py:200` 断言工具产物 `gate.baseline_exit_code == 3`；该值由 `run_pipeline.py:261` 的 `_gate_snapshot(planned_exit)` 写入，是测试夹具注入的**基线快照字段**，不是 `sys.exit(3)`，也不是 report 的返回值。
- `report.exit_code()` 的返回集合只有 0/1/2；CLI 不得把 3 当作新的进程退出码。

## CLI 观测补充（数值相同、语义需区分）

- `run_pipeline.py --help` → 0；缺 `--chapter` → 2（argparse 解析错误，与 report 的 2=HOLD **数值相同但语义不同**）；正文存在但缺台账 → 1（前置错误）。
- `dashboard.py` / `quality_profile.py` 缺必填参数 → 2（argparse 解析错误）。
- `wordcount.py` 是纯函数模块、无 argparse CLI；`--help` 返回 0 但无 usage，该缺口记入 `output/usability/help_audit.json`，不伪造用法。
