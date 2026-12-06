# G 编号消歧命名执行报告（C140-ITER）

- 裁决：**NAMESPACE_CLOSED**（六门 全过）

- VG-C140-1 OK：判据 status/hash/eol_policy 自洽
- VG-C140-2 OK：GE 4 项双源一致 / MG 5 项 / VG 覆盖 C135=7、C137=7、C139=6
- VG-C140-3 OK：GUIDES 与路由一致、C127 契约哈希未变、manifest 零差异
- VG-C140-4 OK：含 G 字面工件 36 份逐字节 sha256_lf 一致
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
