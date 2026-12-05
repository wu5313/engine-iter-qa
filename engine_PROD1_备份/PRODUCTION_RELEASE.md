# 生产发布清单（PRODUCTION RELEASE）

> 本文件是生产版本的**唯一标识**。版本：`A/2.0 / PROD-1`；固化日期：2026-12-03；冻结依据：`FROZEN.md` 第六十八节（C063 交付审核）与第六十九节（C064 固化）。
> 固化纪律：只登记、不改动。任何 engine 行为、配置基线、阈值、路由组数、R1—R15 判定口径或历史 A/B 判据的改动，必须另起变更号、重跑本清单全部验证、重新计算哈希并换发布号；不得沿用 `PROD-1`。

## 1. 版本与范围

| 项 | 内容 |
|---|---|
| 引擎版本 | `A/2.0`（`config.json.meta.version`） |
| 运行模式 | `workbuddy`（规则本地执行，语义交会话大模型；主链不调用任何本地模型） |
| 基线专家 | `E1, E2, E4, E5, E11` |
| 通用路由 | 17 组；项目规则追加后实测 24 组 |
| 发布门禁 | R1/R3/R4/R5/R7 强制；R13/R14/R15 按项目画像启用；其余为提示层 |
| 生成专家 | G1—G4 采样型指导（示例池 + 三策略 + rubric + seed），不调模型、不产正文 |
| 生产裁决 | 具备生产条件（有条件通过），见 C063 第七节 |

**本发布号包含**：`engine/` 全部模块与配置、`方法论/C062…`、`方法论/交付审核_设计契约盘点.md` 所载最终态。
**本发布号不包含**：语义任务包回填内容、生产规模 SLO 数值、外部厂商端点实调结果、本地语义回填备份通道（C062 终裁不接入）。

## 2. 可复现验证（固化前实跑，2026-12-03）

工作目录：`D:/MoE-AI`；Python 3.13.14。

| # | 命令 | 实测结果 |
|---|---|---|
| 1 | `python -m compileall -q engine` | Exit 0 |
| 2 | `python engine/config_check.py --quiet` | 配置键 160 / 已引用 160 / 死参数 0 |
| 3 | `python -m unittest discover -s .workbuddy/qa -p 'test_d*.py'` | Ran 586 tests，OK，110.187s |
| 4 | `cd .workbuddy/qa && python -m pytest -q -W error::ResourceWarning` | 622 passed + 174 subtests，126.27s，零 warning |
| 5 | `cd engine && python run_pipeline.py --chapter demo/chapter.md --outline demo/outline.md --chapter-no 8 --ledger-dir demo/ledger` | 9 发现 / 4 拦截 / HOLD；退出码 2 为 HOLD 语义，非异常 |
| 6 | `python engine/run_pipeline.py --chapter 正向基线/Hy4flash_雨夜来信/_data/compare/c038_第01章.md --outline 正向基线/Hy4flash_雨夜来信/02_大纲/03_章卡_第1-30章.md --chapter-no 1 --ledger-dir 正向基线/Hy4flash_雨夜来信/04_台账` | 7 发现 / 1 拦截 / HOLD；R13 CV=0.38 越目标带 0.61—0.7 真实拦截；字数门禁显式“已执行，0 条违规” |
| 7 | 并发回归 `test_d63_ledger_concurrency.py` 十轮 | 零失败（C063 冻结证据） |

第 5、6 项是**负向对照夹具**：输入稿故意含违规，HOLD 是期望结果；若出现 `[OK] 通过`，应判定门禁失效而非生产可用。

## 3. 物理基线（SHA256）

| 文件 | SHA256 | 字节 |
|---|---|---|
| `engine/config.json` | `4bbb571629eb21a6afc30e60b624854647a20355688e72d00f782ea35bde2214` | 18726 |
| `engine/release_gate.py` | `df0fee1b746a4964bd455afef028ff376919d9491e297dff026adb4d436e2a91` | 12141 |
| `engine/run_pipeline.py` | `2e5239e814f65c47e5f26db41a6d793e852c0d6b44ca44b23f0f79ccdd5ec6f6` | 35367 |
| `engine/experts.py` | `c175fe83734e9d16b323cd96c0f492660177b4754ebbe56d1e330213c61b4baf` | 46102 |
| `engine/llm.py` | `243f7fc59ff3210fdbf6f06b3120e2f7029e1c72d2e0c2f5305be4175eaff1ed` | 23712 |
| `engine/ledger.py` | `042b27af35774c1f3fe92093ccff9ec659c431ae8df66058810eb2036e396be7` | 24694 |
| `engine/id_registry.py` | `0f5a7e045896cf503c630c505497072979ee8b4d08964a136bb31320ec831836` | 8794 |
| `engine/review_queue.py` | `5398ebc242a05c87a8443e1276342e6d8f6aaeb6af37e4bf433ca13d31e42f35` | 11419 |
| `engine/transition.py` | `4c4c6c75875977f7c2e8a816991e13f3c942ca6ba0515e94366c2591a686e18d` | 11606 |
| `engine/generation.py` | `73c50b5270a46c8b1348a7fd95732a726ba6ce307faf6fe6d2aedf2c294cfb6f` | 12430 |
| `engine/whitelist_apply.py` | `4a226b7cd7ea0986b6e7c69392a09a2b1c424244abb69279f358759be0833252` | 11822 |
| `engine/FROZEN.md` | `c782635543c49293b58ac73c734d4a125058be824a2097b44ba54063d880a889` | 191128 |
| `engine/README.md` | `6be55e725f600529c5af26e2fd4a46af946f949c7e8fb83d2cb347cbf731b37f` | 71132 |
| `engine/变更登记表.md` | `ab15611dba538b5b477934d84307610273a2c20f4dcf71ede680c6cd7c0cdbeb` | 74161 |
| `方法论/C062_GPU100复测与项目交付审核裁决.md` | `b9c953c4399c3d52b213f2b434c43f048ea65d279e88776068ad5189e480e588` | 15446 |
| `方法论/交付审核_设计契约盘点.md` | `f829e028161b494e1c06c266fc0e9f54ce253092d7d35450a4cae0acb5cfb9ba` | 30202 |

复核方式：

```bash
cd D:/MoE-AI
python -c "import hashlib;print(hashlib.sha256(open('engine/config.json','rb').read()).hexdigest())"
```

任一哈希不符即停止投产，按变更登记表回溯，不得以“只是清理过文件”放行。

## 4. 投产前置条件（未并入本发布号）

| 条件 | 状态 | 解封判据 |
|---|---|---|
| 语义任务包回填闭环 | 未完成（项目内容完结度） | 逐包机械复核字段与回填证据，不伪造回填 |
| 生产规模 SLO 定义 | 未完成 | 用当前 engine 实测定义，不拿旧副本 77.8s 冒充 |
| 外部厂商端点实调 | 未完成（仅 API 模式需要） | 端点可用、鉴权通路、回填契约实测通过 |

本地 7B 的用途仅限工具侧（字符级长度控制 P3、对标实验），生产主链调用数为 0；语义通道仍为 WorkBuddy 唯一通道，C062 终裁不变。

## 5. 清理边界

- 可清理：本地模型下载分片/安装包/非 qwen2.5:7b 模型、QA 大体积工具缓存与备份副本、过程日志与实验中间稿（须先出清单并人工确认）。
- 必须保留：本清单所列全部文件、`.workbuddy/qa/test_*.py` 回归源码与 `quality_gate.json`/`_d12_baseline.json`、`engine/demo/`、真实项目章卡与台账、C062/C063 报告与一手证据底稿。
- 清理后重跑第 2 节全部命令并复核第 3 节哈希；结果不一致即回滚清理。
