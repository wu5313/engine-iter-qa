# 探索性测试章程（Charter）· engine_iter（C105-ITER 刷新轮）

- **被测对象**：`D:\MoE-AI\engine_iter`（当前迭代目录，只读源码）
- **对象刷新说明**：父目录 `.workbuddy/qa/_exploratory_charter.md` / `_exploratory_findings.md`（12-01）针对旧 `engine`，本报告整体替换为 engine_iter 现场证据；不引用旧行号、不沿用旧结论。
- **环境**：Windows，`os.name=nt`，Python 3.13，离线；子进程强制 `PYTHONIOENCODING=utf-8`；所有写入仅落 `tempfile` 临时目录或 `engine_iter/output/`。
- **禁止**：不修改 `engine/`、`engine_PROD1_备份/`；不改 demo 夹具与冻结判据；不访问任何模型端点；不调用外部模型 API。

## 1. 目标（Why）
在既有 `qa_*.py` 脚本覆盖之外，用启发式探查发现「脚本没写到的边界」：
1. CLI 参数层：必填/缺参/路径错位是否给可操作提示，是否泄漏 traceback；
2. 中文编码路径：输出目录含中文与空格、台账非 UTF-8 时是否 fail-closed；
3. 台账输出一致性：看板重复执行的 JSON 计数与 Markdown 字节是否稳定；
4. 门禁边界：字数不足、裸对白 + 单句段、专家异常不完整是否按既定口径落报告与退出码。

产出：`findings_engine_iter.md`，交主理人汇总裁决；本轮不下最终门禁裁决。

## 2. 范围（In / Out）
**In（本轮探）**
- CLI：`run_pipeline.py`、`config_check.py`、`dashboard.py`、`quality_profile.py`、`wordcount.py` 的 `--help` 与缺参。
- 路径：`--out` 含空格+中文；`--ledger-dir` 传空串；GBK 编码台账。
- 台账：`dashboard.py` 同一台账两次运行的 stdout 计数与 `dashboard.md` 字节。
- 门禁：章卡预算触发字数不足；R3/R4 触发；`report.merge` 的专家异常不完整。
- 退出码：与 `CLI_CONTRACT.md` 的 0/1/2 表逐项对照。

**Out（明确不探）**
- 模型端点、API key、热备切档、任何真实 LLM 语义回填；
- 性能压测、安全扫描、跨平台 OS 矩阵、无障碍审计（属其他维度 / 无环境）；
- 真实用户验收（无作者在场，转 UAT 代理维度）。

## 3. 启发式（8 条）
| 编号 | 启发式 | 具体动作 |
|---|---|---|
| H1 | 极值参数 | `--help` 全跑；必填参数逐个不传，观察 rc 与 stderr |
| H2 | 路径错位 | `--ledger-dir ""`、`--out` 含空格+中文 |
| H3 | 脏编码注入 | `character.csv` 写 GBK，观察是否被拒 |
| H4 | 幂等与重放 | `dashboard.py` 同台账跑两次，比对 stdout 计数与文件字节 |
| H5 | 中文/特殊字符 | 临时项目路径与输出路径含中文、空格，观察报告是否落盘 |
| H6 | 门禁边界 | 章卡预算 800-1000 + 短正文；裸对白段 + 单句短段 |
| H7 | 故障注入 | 注入 1 个「专家执行异常」finding，观察 verdict 与 exit |
| H8 | traceback 嗅探 | 所有 CLI 输出统一检查是否出现 `Traceback` |

## 4. 时间盒（Timebox）
- 单轮上限 30 分钟：章程与分组探查 ≤20 min，证据整理与不可测标注 ≤10 min。
- 本轮实际：CLI 5 组 + 路径/编码 3 组 + 台账 1 组 + 门禁 3 组 + 退出码 1 组，一次性批处理完成；单点不复试超过 2 次。
- 命令统一由标准库 `subprocess` 执行，stdout/stderr 原文落证据，不靠记忆复述。

## 5. 记录格式（五要素）
每条发现按以下五要素齐备记录：
1. **问题描述**：看到 / 没看到什么；
2. **出处 / 复现路径**：`engine_iter/<文件>:<行号>` + 实际命令；
3. **判定**：正常 / 缺陷（严重度：阻断/严重/一般）/ 待核实；
4. **证据**：实际 stdout/stderr/报告原文（逐字引用，不推测）；
5. **闭环建议**：能否闭环、复测方式与通过标准。

编号分组：`CLI-x`（参数）、`ENC-x`（编码路径）、`LED-x`（台账一致性）、`GATE-x`（门禁边界）、`EXIT-x`（退出码）。

## 6. 不可测声明（本轮明确不可测，不是没做）
| 项 | 原因 | 处置 |
|---|---|---|
| 真实用户验收 UAT | 用户睡眠、无作者签字 | 不可测；转 `uat/UAT_PLAN.md` 与 `qa_uat_proxy.py`（开发者代理） |
| 真实 LLM 语义回填 | 离线且禁止调用外部模型 API | 不可测；只覆盖规则层与 dry-run |
| 真实项目风格画像 CV 越界 | 仓库无作者实测 `style_profile.json` | 待核实；不得用合成画像冒充 UAT-4 |
| Linux / macOS | 本机 `os.name=nt` | 不可测；不跨推 Windows 行为 |
| 无障碍 / WCAG | CLI + Markdown，无 GUI | 不适用，非本轮范围 |
| 模型端点 / 热备 | 显式 Out of scope | 不探、不写结论 |

## 7. 退出标准
- In-scope 的 8 条启发式至少执行一轮并留取原文证据；
- 每条发现五要素齐备，出处为 engine_iter 当前文件:行号，证据为当前 CLI 实际输出；
- 不可测项逐条声明原因；
- 结果与 `qa_usability.py` / `qa_uat_proxy.py` 交叉核对，交主理人裁决；执行者不下最终结论。
