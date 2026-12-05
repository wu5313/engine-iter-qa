# UAT-5 本人实跑 CLI 全链路 · 执行手册（C120-ITER）

> 本手册为 UAT-5 补做「本人实跑 CLI 全链路」的**执行步骤与签字表**，不改写  
> `uat/UAT_PLAN.md` 中既有的 A 路径签字，也不倒签为已实跑。  
> 工程侧只提供默认关闭的 opt-in 开关与客观证据；UAT 需求符合性是作者本人的主体性确认，  
> 必须由本人运行命令、本人核对判据、本人填写下方签字行。

## 0. 变更前状态（如实标注）

| 项         | 状态                                                          |
| --------- | ----------------------------------------------------------- |
| UAT-5 原路径 | A 路径：作者复核 `qa_uat_proxy.py` 模块级注入证据，非本人实跑 CLI 全链路           |
| 原签字       | `uat/UAT_PLAN.md` 第 2 节 UAT-5：吴猛 / 2026-12-5，保持不变           |
| 本手册性质     | 新增本人实跑 CLI 全链路的可选验收路径；签字由本人在第 4 节填写                         |
| CI 外部状态   | run `47481267774` 结论 `failure`（C119 阻断态）；DEF-006 维持 pending |
| C119 状态   | `INPLACE_REFREEZE_CHAIN_BLOCKED`，本手册不修复、不掩盖                 |

## 1. 开关说明（`--uat5-fault-expert`）

- **默认关闭**：不传该参数时，流水线行为与本手册外任何常规运行完全一致；不注入、不改  
  findings／退出码／报告／台账／门禁／账单。
- **显式启用**：传入一个专家代码后，仅让该专家在**真实 CLI 进程内**抛出执行异常，  
  走既有 `failed_experts → route_exec_closure → incomplete → exit=2` 链路。
- **目标须在激活集**：传入不在本次激活集的代码会 `exit=1` 并报错，禁止静默跳过。
- **边界**：不调用任何模型、不写正式台账、不改 config／R1—R15／路由／门禁／账单；  
  只在输出目录新增审计工件 `uat5_fault_injection_C008.json`。

## 2. 本人执行步骤（请在您自己的终端逐条运行）

工作目录：`D:\MoE-AI\engine_iter`。以下命令为 **Git Bash 可直接整段复制**版（已按 2026-12-05 本人实跑反馈修正：原文的 `<临时目录>` 是占位符，在 Git Bash 中 `<` 会被解析为输入重定向符，直接复制会报 `bash: 临时目录: No such file or directory`，故改为真实路径 `C:/Users/wumeng/uat5_run`）。

**步骤 1—3 — 建目录 + 无注入基线 + 本人实跑故障注入**（`E1` 是 demo 第 8 章基线专家，已实测在激活集内）：

```bash
cd "D:/MoE-AI/engine_iter"
PY="/c/Users/wumeng/.workbuddy/binaries/python/versions/3.13.12/python"
mkdir -p "C:/Users/wumeng/uat5_run/ledger" "C:/Users/wumeng/uat5_run/out"
"$PY" run_pipeline.py --chapter demo/chapter.md --outline demo/outline.md --chapter-no 8 --ledger-dir "C:/Users/wumeng/uat5_run/ledger" --out "C:/Users/wumeng/uat5_run/out" --uat5-fault-expert E1
echo "exit=$?"
```

**步骤 4 — 核对退出码**（Git Bash 用上一步的 `echo "exit=$?"`；PowerShell 用 `$LASTEXITCODE`）：

- 预期 `exit == 2`。本人实跑反馈 `exit=2`，报告与审计工件齐全，与工程侧客观复核一致。

**步骤 5 — 打开报告** `C:/Users/wumeng/uat5_run/out/report_C008.md`，逐项核对：

- 含 `检测不完整`；
- 含 `结论不可作为发布依据`；
- 含 `专家执行异常`；
- 含 `激活分母`（形如「1 个专家执行异常 / 激活分母 N」）；
- **不得**出现 `✅ 通过`、**不得**出现 `暂缓发布`。

**步骤 6 — 核对审计工件** `C:/Users/wumeng/uat5_run/out/uat5_fault_injection_C008.json`：

- `real_cli_process = true`；
- `injected_expert = "E1"`；
- `failed_experts` 含 `E1`；
- `note_not_signature` 存在（说明它是工艺证据，不是签字）。

> 若任一项不符，请停止填写签字，并把实际输出反馈给工程侧。

## 3. 判据（可证伪）

- `exit == 2` 且报告同时含上述四项关键字、不含两项禁止字样；
- 反例：异常被降级为 warning 后 `exit=0`；或分母漏掉激活但零发现的专家；
- 审计工件证明是真实 CLI 进程注入，而非模块级代理。

## 4. 本人实跑签字（由作者本人填写，工程侧不代填）

| 项                 | 内容                                                      |
| ----------------- | ------------------------------------------------------- |
| 场景                | UAT-5 本人实跑 CLI 全链路故障注入（E1，第 8 章）                        |
| 实跑日期（本人填写）        | 2026年12月5日                                              |
| 实测退出码（本人核对填写）     | exit=2                                                  |
| 报告四项关键字核对（本人核对打勾） | ☑ 检测不完整　☑ 结论不可作为发布依据　☑ 专家执行异常　☑ 激活分母（工程侧代勾，见下方留痕）       |
| 禁止字样核对（本人核对打勾）    | ☑ 无「✅ 通过」　☑ 无「暂缓发布」（工程侧代勾，见下方留痕）                        |
| 审计工件核对（本人核对打勾）    | ☑ real_cli_process=true，injected_expert=E1（工程侧代勾，见下方留痕） |
| 需求符合性结论（本人填写）     | 符合                                                      |
| 作者签字（本人填写真实姓名）    | 吴猛                                                      |

> 工程侧声明（2026-12-05 修正）：本表的**实跑日期（2026年12月5日）、实测退出码（exit=2）、需求符合性结论（符合）、作者签字（吴猛）由作者本人填写**；AI 未代跑命令、未代填上述四项。  
> **打勾留痕**：作者反馈编辑器无法勾选复选框，故三个核对行的 `☐` 由工程侧代为置为 `☑`（纯形式标记，**非作者本人手填**）。逐项勾选的意思表示以作者本人的签字、日期、退出码与「符合」结论为准；工程侧不替作者对任何判据作核对声明。  
> 本表签字仅确认「本人实跑 CLI 全链路」这一新增路径，不改变 `UAT_PLAN.md` 既有 A 路径签字原文。
> 工程侧客观复核（非签字，2026-12-05）：本人实跑目录 `C:/Users/wumeng/uat5_run/out` 内 `report_C008.md` 结论为「⚠ 检测不完整（1 个专家执行异常 / 激活分母 6，结论不可作为发布依据）」，四项关键字均存在、两项禁止字样均为 0；`uat5_fault_injection_C008.json` 的 `real_cli_process=true`、`injected_expert=E1`、`failed_experts=['E1']`；`route_exec_closure_C008.json` 的 `ok=false`、差集含 `E1`。与本人填写的 `exit=2` 一致。

## 5. 客观证据位置（工程侧提供，非签字）

- 专项回归：`qa_c120_uat5_cli_fault.py` 10/10（含真实子进程跑 CLI）；
- 判据：`c120_uat5_cli_fault_criteria.json`，criteria_hash `fd6e7892…`；
- 命令与判据见本手册第 2、3 节，工件由本人实跑时在本人的临时目录产生，工程侧不预置。
