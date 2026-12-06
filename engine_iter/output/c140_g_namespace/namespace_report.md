# G 编号消歧命名视图（C140-ITER）

三套编号互不继承；本视图为只读显示层，生产标识符与历史工件均未改动。

## ① GE 生成专家

- 权威源：generation.py GUIDES ∪ config.routing_rules[].gen_expert
- 双源一致：True
- `GE1`（旧写 `G1`）
- `GE2`（旧写 `G2`）
- `GE3`（旧写 `G3`）
- `GE4`（旧写 `G4`）

## ② MG M14 治理关口

- 权威源：c127_five_gate_contract.json gates[].id
- `MG1`（旧写 `G1`，授权与批次对齐）
- `MG2`（旧写 `G2`，章卡定稿冻结）
- `MG3`（旧写 `G3`，生成前自检）
- `MG4`（旧写 `G4`，生成后质量门禁）
- `MG5`（旧写 `G5`，执行闭环与人工复核）

## ③ VG 变更验收门

- 权威源：各变更号判据 validity_gates

- C135：7 门（最大 G7）
- C137：7 门（最大 G7）
- C139：6 门（最大 G6）
- C140：0 门（最大 G0）

## 歧义与边界

- 跨套重叠旧编号：G1, G2, G3, G4
- G8：never_a_namespace_id; i7-1165G7 is a CPU model
- 生产标识符改名：False；历史工件改动：False；接入主链：False

## 引用规范

- 新写文档一律写 `GE1`—`GE4`、`MG1`—`MG5`、`VG-C139-5` 这类全前缀形式。
- 引用历史原文保留原字面，但须就近标注所属命名空间。
- 不回改任何历史章节、判据、报告或工件。
