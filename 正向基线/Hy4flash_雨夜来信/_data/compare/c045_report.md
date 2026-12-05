# C045：画像自动构建——从审计数据一键生成 sentence_cv

## 1. 问题与结论

C044 让后续节奏 A/B 从项目画像读判据，玄幻项目若没有 `sentence_cv` 会 fail-closed。用户问："这个不能自动建吗？"

**结论：能。** C043 已把《绝世武神》2500 章分位算好并审计，手工抄录既多余又可能引入口径漂移。新增 `engine/cv_profile_bootstrap.py` 直接复用审计 JSON 自动生成画像。

## 2. 对抗式审查：自动建的是什么

第一性原理必须区分两种语义：

| 语义 | 单部作品够不够 | 本工具立场 |
|---|---|---|
| **本项目目标风格** | 够。一个项目本就对应一部目标作品，2500 章比言情项目用的 516 章更强 | ✅ 支持 |
| **玄幻题材通用画像** | 不够。单部作品不能代表整个题材 | ❌ 明确拒绝 |

因此生成物**必须自带边界标注**：`_note` 写明"单部作品标定，非题材通用画像；题材泛化未验证"，`_source` 记录作品名、题材、章节数、审计源。任何后续读者（人或程序）都能看出它不是题材常量。

## 3. 设计契约

```bash
python engine/cv_profile_bootstrap.py \
  --audit <c043_cv_crosswork.json> \
  --label 绝世武神 \
  --out <新项目>/04_台账/style_profile.json
```

四条硬约束：

1. **不重算**：只读 C043 已审计 JSON，避免同一指标出现第二套算法。
2. **来源自带**：强制写入作品名、题材、章数、审计源、单作品警告。
3. **防覆盖**：目标已有 `sentence_cv` 时默认拒绝，必须显式 `--force`；防止误把言情画像覆盖成玄幻数值。
4. **闭环校验**：生成后用 `cv_criteria.load()` 实际读一遍，读不通即 fail-closed，不留半成品；临时校验目录用完即删。

## 4. 实测：玄幻候选画像

从《绝世武神》2500 章审计数据一键生成，闭环验证通过：

```text
[bootstrap] 玄幻《绝世武神》2500章 → c044_xuanhuan_profile_candidate.json（新建）
[warn] 单部作品标定，非题材通用画像；题材泛化未验证
[verify] target=0.77 band=[0.71, 0.83] safe=[0.61, 0.93]
```

产物：`_data/compare/c044_xuanhuan_profile_candidate.json`。这是**候选画像**而非已启用项目画像——当前只有一个正向项目（言情），未擅自新建玄幻项目目录。言情项目 `04_台账/style_profile.json` 保持 `target=0.66` 未受影响。

防覆盖实测：不加 `--force` 再跑一次，输出 `[fail-closed] 目标已有 sentence_cv，拒绝覆盖`，言情画像 `p50=0.66`、`source=target_only + measured_quantiles` 均未变。

## 5. 产物

| 类别 | 文件 |
|---|---|
| 自动构建工具 | `engine/cv_profile_bootstrap.py`（零依赖） |
| 玄幻候选画像 | `_data/compare/c044_xuanhuan_profile_candidate.json` |
| 回归 | `.workbuddy/qa/test_d49_cv_bootstrap.py`（12 条） |

## 6. 边界

- 工具只生成 `sentence_cv` 字段（A/B 判据真正需要的部分）。项目的 `sentence_chars.p50`（R5）、`paragraph_chars.p50`（R7）仍需按项目目标另行确定——这两个进 C030 冻结门禁，不自动写。
- 玄幻候选画像只覆盖 CV 判据；若要跑完整 A/B，还需补齐上述门禁字段与章卡。
- 单一玄幻作品不足以标定玄幻题材通用画像；要宣称题材常量须多部玄幻语料重新审计。
- 本轮未新建玄幻项目、未改任何冻结门禁与既有项目画像。
