# G 编号消歧命名执行报告（C140-ITER）

- 裁决：**NAMESPACE_CLOSED**（六门 全过）

- VG-C140-1 OK：判据 status/hash/eol_policy 自洽
- VG-C140-2 OK：GE 4 项双源一致 / MG 5 项 / VG 覆盖 C135=7、C137=7、C139=6
- VG-C140-3 OK：GUIDES 与路由一致、C127 契约哈希未变、manifest 零差异
- VG-C140-4 OK：含 G 字面的入库工件 31 份逐字节 sha256_lf 一致；未入库并行产物 5 份另列排除
- VG-C140-5 OK：demo rc=2、主链闭包不含消歧模块、config 可加载
- VG-C140-6 OK：qa_c140 守卫与 bandit/compileall 由回归命令验证，见报告

## 冻结边界

- 生产标识符不改名、历史 36 份工件字节不变、不接主链、不调模型。
- G8 从未作为编号出现；i7-1165G7 为 CPU 型号。

## 全量回归读数

- engine_iter `qa_*.py`：**678 passed**（C139 基线 668 + C140 新增 10），148.51s。
- bandit（仓库根同参 `-ll`）：High 0 / Medium 0；compileall OK。
- 仓库根 `.workbuddy/qa`：**612 passed / 9 skipped / 1 failed / 174 subtests passed**；唯一失败 `test_d47_c043_crosswork::test_01_c041_baseline_reproduced`（2500≠516 外部语料基线漂移，与本变更零因果，CI 已 deselect）。
- `config_check --quiet`：配置键 160 / 已引用 160 / 疑似死参数 0。
- 专项守卫 `qa_c140.py`：10 passed；执行器 VG-C140-1…6 全过。

## CI 首轮失败与同变更号修正（装置口径，非引擎行为）

- 提交 `dfd2be9` 的 `qa` run `47602651341` 中 `engine_iter QA` pytest step 失败；CodeQL `47602651275` success，full/smoke 两 job success。API 日志 403（限流），按 C135 纪律用纯净克隆 + `CI_PORTABLE_SUBSET=1 PYTHONUTF8=1 pytest qa_*.py` 同参复现，定位 `qa_c140.py::T140::test_05`：`output/c136_xuanhuan_contribution/guide_C0*_G1.samples.json` 共 5 份未入库 C136 并行产物在纯净克隆不存在。
- 修正：manifest 取样范围改为「git 入库工件」，保留 31 份入库工件逐字节 sha256_lf 复算（门槛不放宽），5 份未入库产物另列 `excluded_untracked` 不参与存在性断言；`qa_c140::test_05` 与执行器 detail 同步。判据、冻结阈值、生产标识符、历史工件均零改动。提交 `ed7277f`。
- 首轮 failure 事实保留不回改；真实 CI run_id 只回填 FROZEN／变更登记表，不进判据与工件断言。
