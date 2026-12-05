# LenVM 思想迁移——P2 会话跑通报告（C032）

## 1. 结论

**控制器闭环跑通并收敛**：目标 1200 字（字符口径），末态 **1214 字**，落入容差带 [1140,1260]，`hit=true`，`monotone=true`。这是 LenVM 思想的工程迁移（预判剩余长度 + 分段预算 + 偏差反馈 + 末段收束），**不是 LenVM 复刻**，不声称 token 级精确控制。

## 2. 实测轨迹

| 段 | 预算 | 实测 | 累计 | 偏差 | 说明 |
|---:|---:|---:|---:|---:|---|
| 1 | 200 | 230 | 230 | +30 | 会话超预算 15% |
| 2 | 179 | 245 | 475 | +75 | 预算按 alpha=0.5 收紧 |
| 3 | 144 | 245 | 720 | +120 | 连续超额，预算持续下压 |
| 4 | 100 | 196 | 916 | +116 | 短段相对误差放大（+96%） |
| 5 | 84 | 135 | 1051 | +51 | 预算触底，偏差回落 |
| 6 | 124 | 212→163 | 1214 | +14 | 末段按句末标点收束到容差带 |

反馈有效：预算从 200 动态压到 84，末段回升 124；偏差从 +120 收敛到 +14。

## 3. 对抗式审查发现并修复的三处真实缺陷

1. **目标可篡改**：`LengthController.target` 被外部改写后，预算仍按新目标计算，违反"目标创建时冻结"。新增 `_frozen_target`，`budget_for`/`observe`/`verdict` 一律用冻结值。D38 test_14 捕获。
2. **预算轨迹错位**：`observe()` 记录的 budget 取自 `self.trace[-1]`（上一段预算），导致轨迹失真、震荡检测失效。改为记录 `self._current_budget`。D38 test_16 捕获。
3. **截断留下未闭合引号**：末段收束按 `。` 切点截断，把对白内句号当句末，留下 `"你是谁。` 未闭合引号——与项目此前"引号保留"失效模式同源。改为切点须满足中英文引号均成对。D38 test_17/18 捕获。
4. **震荡指标无判别力**：原用 `|remaining|` 反弹次数，但累计长度单调递增，`remaining` 恒单调递减，该指标恒为 True。改为检测 budget 序列的反向大幅摆动。D38 test_15 捕获。

## 4. 能力边界（诚实声明）

| 项 | 状态 |
|---|---|
| 字符级长度控制 | 已实现，P2 实测命中 |
| token 级精确控制 | **未实现**。需 value model + 逐 token 解码干预；本机无编译器/torch/llama.cpp，Ollama API 只返回 logprobs 不提供注入式 logits 接口 |
| 会话生成器精度 | 6 段全部超预算，短段相对误差高达 +96%；控制器靠反馈纠正，但生成器本身不精确 |
| 末段收束 | 按句末标点截断；若末段本身无合适句末，仍可能落在容差带外，标 `exhausted` |

论文原文依据（arXiv:2604.27039 v2）：`estimates the remaining generation length at every decoding step`、`assigning a constant negative reward to each generated token`。LenVM 精确率 30.9→64.8 依赖训练 value model，本迁移不具备该前提。

## 5. 继承给本地模型的接口

`engine/length_decoder_local_adapter.py` 定义唯一接口：
- `build_prompt(controller, index, ctx)` — 控制器预算转模型提示词
- `call_ollama(prompt, model, endpoint)` — 生成一段，空响应 fail-closed
- `token_counter_from_response(resp)` — 从 `eval_count` 取真实 token 数；缺失即拒绝，禁止字符数冒充
- `run_local(target, model, segments, ...)` — 完整闭环

控制器不绑定任何模型；换后端只改 L2，判定逻辑不变。Ollama 的 `eval_count` 是整段返回后的统计，只能做事后 token 口径，**无法在生成中逐 token 干预**——这是与 LenVM 的本质差异，不得混淆。

## 6. 产物与回归

- `engine/LENVM_PLAN.md`：规划（能力边界、参数定义、分阶段路线）
- `engine/length_decoder.py`：控制器（零依赖、fail-closed）
- `engine/length_decoder_session.py` / `length_decoder_step.py`：会话驱动与逐段推进
- `engine/length_decoder_local_adapter.py`：本地模型接口契约
- `_data/compare/lenvm_p2/seg_00—05.md`：6 段原始正文
- `.workbuddy/qa/test_d38_length_decoder.py`（18 条）、`test_d39_length_decoder_adapter.py`（6 条）
