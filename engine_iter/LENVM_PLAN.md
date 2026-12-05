# LenVM token 级精确长度控制——可行性规划（A/1.0）

## 0. 一句话结论

**真·LenVM 复刻在本机不可行**：它需要训练一个 value model 并在每步解码读取模型内部状态预测剩余长度；本机无编译器、无 torch/transformers/numpy、无 llama.cpp，Ollama API 只返回 logprobs 而不提供逐 token 注入式干预。**可落地的是它的控制思想**：把"剩余长度预测 + 逐段预算 + 偏差反馈修正"做成确定性控制器，在分段生成的每一段之间动态修正下一段预算，使最终长度收敛到目标。这与用户理解的"预判填充长度、动态调整填充过程的规则和参数"方向一致，但对象是**段落预算**而非 token logits。

## 1. LenVM 原文机制（arXiv:2604.27039 v2，2026-07-20）

摘要原文关键句：
- `estimates the remaining generation length at every decoding step`
- `formulating length modeling as a value estimation problem and assigning a constant negative reward to each generated token`
- `predicts a bounded, discounted return that is a monotone proxy for the remaining generation horizon`

论文实测：LIFEBench-token 上 Qwen2.5-7B-Instruct 的 exact-length score 从 30.9 → 64.8（一次通过），结合 LCG 达 83.6；GSM8K 近 200 token 时保留约 63% Pass@1，而硬 token 预算下仅 6%。

由此可推导三点：
1. **长度控制的价值不在"截断"，而在"提前知道还能写多少"**——硬预算截断会把答案砍断（63% vs 6%）。
2. **控制粒度是 token 步**，需要模型每一步输出长度 value。
3. **精确控制依赖 value model + 解码干预**，不是靠 prompt 说"写 1500 字"能达到的。

## 2. 本机能力边界（实测，非推测）

| 能力 | 状态 | 证据 |
|---|---|---|
| Ollama 返回 logprobs | 支持 | API 文档 `logprobs` / `top_logprobs` 字段 |
| Ollama 逐 token 注入 logits | **不支持** | API 只有 `options`（含 num_predict），无 logits processor 接口 |
| GGUF 直连 | **不可行** | 无编译器、无 llama.cpp / llama_cpp-python，仅 Ollama blob |
| torch / transformers / numpy | **不可用** | `importlib.util.find_spec` 全 False |
| 会话模型逐 token 干预 | **不可行** | 只有黑盒 API，返回整段文本 |

**裁决**：不训练 value model、不改 logits。以"分段生成 + 剩余长度预测 + 预算动态修正"实现可控闭环，明确标注为**LenVM 思想迁移**，不是 LenVM 复刻。

## 3. 系统定义（第一性原理）

设目标长度为 `T`（字符口径或 token 口径），生成分 `N` 段，第 `i` 段实际产出 `a_i`。

**预判（plan）**：开工前把 `T` 拆成各段预算 `b_i = T / N`（可按章卡场景数加权）。
**观测（observe）**：每段生成后测量累计 `A_i = Σa_k` 与剩余 `R_i = T - A_i`。
**修正（correct）**：下一段预算 `b_{i+1} = R_i / (N - i)`，再乘偏差修正系数。
**停止（stop）**：当 `A_i` 进入 `[T-δ, T+δ]` 收敛；超出上限则截断到句子边界；低于下限则补写。

这就是用户说的"预判填充长度 + 动态调整填充过程"，落到段落而非 token。

### 3.1 参数（运行前写死，不事后调参）

| 参数 | 默认 | 含义 |
|---|---:|---|
| `target` | 由调用方给 | 目标长度（字符或 token） |
| `tolerance` | 0.05 | 相对容差 δ/T，进入即收敛 |
| `segments` | 6 | 预分段数（对应章卡场景预算） |
| `alpha` | 0.5 | 偏差修正系数：把历史偏差回填到下一段的比例 |
| `hard_max` | 1.10×T | 超过则强制收束 |
| `min_chunk` | 20 | 单段最小长度，避免碎段 |
| `count_mode` | `char` | `char` 或 `token`（需后端返回 token 数） |

## 4. 三层架构与边界

| 层 | 职责 | 可插拔点 |
|---|---|---|
| L1 控制器（确定性） | 预算拆分、剩余预测、偏差修正、收敛判定 | 零依赖 Python 模块 |
| L2 生成器（LLM） | 按段预算写正文 | 会话模型 / 本地模型，统一 `generate(prompt, budget)` 接口 |
| L3 计数器 | 每段测量实际长度 | `char` 本地确定性；`token` 需后端返回 eval_count 或 logprobs |

**关键约束**：L1 不与任何模型绑定；L2 换模型不改控制器；L3 的 token 口径必须可验证，中文字符与 token 不是 1:1，禁止默认等价。

## 5. 分阶段路线

| 阶段 | 内容 | 验收 |
|---|---|---|
| P1 | 实现 L1 控制器（本文件同目录 `length_decoder.py`） | 单元测试：收敛、超长截断、欠长补写、边界失败 |
| P2 | 用 WorkBuddy 会话作为 L2 跑通端到端 | 至少 1 章正文，逐段预算/实际/修正轨迹可复现 |
| P3 | 接本地 qwen2.5:7b（核显） | 同章对照，记录 token 口径与耗时 |
| P4 | 继承到工具模型能力 | 与 `wordcount`/`release_gate` 双口径对齐，不绕过质量门禁 |

**进度（2026-12-03）**：P1 完成（D38 19 条）；P2 完成并验收 5/5（1214 字命中）；P3 完成（本地 7B 3/3 命中 + 生产目标 1500 通过引擎字数门禁）；P4 已执行专家与路由全量复核（链路通过、发布门禁 4/4 HOLD，根因 R7 段长越界）。**内存参数已回退（C036）**：num_ctx 4096→8192、keep_alive 2m→默认（不写字段走 Ollama 5m）；降参仅省约 0.2GB 却使严格命中率 4/4→2/3，用户裁决回退。回退后 P3 目标 1500 复验：1426 字入 [1425,1575]（**擦边命中**，超下限 1 字）、字数门禁 0 critical，但完整发布门禁仍因 R4+R7 段长问题 HOLD。**剩余边界（C060 更新）**：控制器仍只管总字数不管段落分布；C037 `paragraph_balance.py` / C038 `sentence_balance.py` 已提供发布后显式修复器并在实测中把 HOLD 稿清理到通过，但按盲测纪律**未接入 `run_pipeline` 自动调用**。因此「把段长预算纳入控制器或交 generation_loop」本身仍未闭环，需另行授权并连动 C030 冻结门禁回归，不能把显式后处理当成控制器已具备能力。

## 6. 验收口径（运行前写死）

1. **长度命中**：最终长度落在 `[T-δ, T+δ]`。
2. **收敛性**：逐段剩余偏差单调不增（允许 1 次反弹）——对应实现 `remaining_monotone`；**另**检测预算反向大幅摆动，对应 `budget_stable`。两个判据不得同名（C033 修正：原 `monotone` 一名两义属契约破裂，已拆名）。注意 `remaining_monotone` 在累计单调生成下恒真，判别力弱，不能单独作为收敛证据。
3. **不破坏文体**：截断只在句末标点处；补写不得重复已有句。
4. **fail-closed**：生成器返回空、计数失败、预算非法 → 显式报错，不伪造达标。
5. **口径诚实**：字符控制不得宣称 token 级精确；token 级必须有后端计数或 logprobs 证据。

## 7. 失效模式防线

- **假精确**：用字符数冒充 token 数 → `count_mode` 显式标注，报告同时给两种口径。
- **修正震荡**：alpha 过大导致预算来回摆 → alpha 默认 0.5，单调性检查告警。
- **段落污染**：补写复制前文 → 补写后跑 `repetition` 已有检查。
- **目标漂移**：运行中改 T → 目标在控制器创建时冻结，改目标须新建实例。
- **工具角色错配**：拿长度控制器当生成器 → 控制器只产出预算与判定，正文一律由 L2 生成。

## 8. 边界声明

- 本规划不声称复现 LenVM，不声称 token 级精确控制已实现。
- 会话模型与本地模型输入不等价，P2/P3 对照只测长度控制能力。
- 不训练、不微调、零第三方依赖，符合项目硬约束。
