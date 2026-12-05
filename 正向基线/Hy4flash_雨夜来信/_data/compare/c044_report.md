# C044：执行 C043 五项判据建议（项目化 + 阈值收紧 + 证据修正）

## 1. 执行范围与纪律

按用户裁决执行 C043 报告第 7 节的五项建议。执行前做对抗式审查：

> C041/C042 是**已裁决的历史实验**，判据"运行前写死、不事后修改"是项目纪律。
> 直接改历史脚本常量与 manifest 会构成事后改判据翻案。

因此采用**面向未来实验的判据单一真相源**：历史脚本与 manifest 保持原样作为记录，新建模块供后续实验使用，并用敏感性分析如实量化新阈值对历史结论的影响。C030 冻结门禁零改动。

## 2. 五项建议落地

| # | 建议 | 落地方式 | 状态 |
|---|---|---|---|
| 1 | CV 目标项目化 | 新增 `engine/cv_criteria.py`，从 `style_profile.sentence_cv` 读 target/band/safe；快照写入 manifest，运行时校验漂移 fail-closed | ✅ |
| 2 | `CV_GAIN_MIN` 0.02→0.04 | `cv_criteria.GAIN_MIN_DEFAULT=0.04`（可显式覆盖）；历史脚本不改 | ✅ |
| 3 | P25 带 `[12,16]` 保留 | `P25_BAND_DEFAULT=(12.0,16.0)`，三部语料 p50=12.00—13.00 支撑 | ✅ |
| 4 | IQR 目标标注题材来源 | 画像 `_note` 写明言情单题材、玄幻 40.0 不可混用；`ai_flavor_guard` 诊断文本标来源 | ✅ |
| 5 | FROZEN 第四十六节补注 | 0.702 为混合样本、三部内部 0.231—0.355，共因降级为辅助证据 | ✅ |

撤回原 C043 建议中的"pooled≈0.67"：跨题材 pooling 会掩盖题材差异，与"目标项目化"直接冲突。已在 C043 报告中标注撤回。

## 3. cv_criteria 契约

```python
crit = cv_criteria.load(ledger_dir)          # 从项目画像读取
snap = cv_criteria.snapshot(crit, base)      # 实验前写入 manifest.criteria
cv_criteria.verify(manifest["criteria"], crit)  # 运行时校验，漂移 fail-closed
```

言情项目读出的数值与原硬编码**完全一致**：

```text
来源=style_profile.sentence_cv | CV目标=0.66 | 带=[0.61, 0.7]
安全=[0.55, 0.78] | gain_min=0.04 | P25带=[12.0, 16.0]
```

数值不变、来源改变——证明迁移不会改变历史实验的语义，只消除题材错配风险。

**fail-closed 覆盖**：画像缺失、字段缺失、分位非严格递增、数值越界、快照漂移（含来源漂移）全部抛 `CriteriaError`，不静默回退硬编码常量。玄幻画像（合成测试）读出 CV 目标 0.77、安全带 [0.61,0.93]，与言情不同，证明项目化真实生效。

## 4. 敏感性分析：新阈值对历史结论的影响

按 `gain_min=0.04` 重算 C041/C042 历史报告，其余判据布尔量沿用原报告，**不改历史结论**：

| 实验 | 原阈值 0.02 | 新阈值 0.04 | 翻转组 | 裁决 |
|---|---:|---:|---|---|
| C041 | 1/6 | 1/6 | 无 | INEFFECTIVE → INEFFECTIVE |
| C042 | 3/6 | **2/6** | pair5（gain=0.033） | INEFFECTIVE → INEFFECTIVE |

C042 的 pair1（0.106）与 pair6（0.165）远超新阈值，pair5（0.033）落入 0.02—0.04 的"风格漂移不可裁决区"后转不达标。**两次实验的裁决方向均不变**，收紧阈值没有翻案，只是把边缘组排除。C041/C042 报告与 manifest 一字未改。

数据：`_data/compare/c044_criteria_snapshot.json`。

## 5. 产物

| 类别 | 文件 |
|---|---|
| 判据模块 | `engine/cv_criteria.py`（零依赖，不改冻结门禁） |
| 快照脚本 | `_tools/c044_criteria_snapshot.py`（只读历史报告） |
| 快照数据 | `_data/compare/c044_criteria_snapshot.json` |
| 画像标注 | `04_台账/style_profile.json`（两处 `_note`，仅文本） |
| 诊断标注 | `engine/ai_flavor_guard.py`（IQR 来源文本与注释） |
| 回归 | `.workbuddy/qa/test_d48_cv_criteria.py`（11 条） |

## 6. 边界

- 本轮改的是**后续实验的判据读取方式与阈值**，不改 C041/C042 的历史裁决；历史报告保留原判据作为记录。
- 只有 `sentence_cv` 字段被项目化；R5/R7 的 C030 冻结门禁完全未动。
- `cv_criteria` 读的是项目画像，玄幻项目需自建画像并复核题材来源，不能直接套言情画像。
- 单一玄幻作品不足以标定玄幻目标带；如需落地玄幻项目，须多部玄幻语料重新标定。
- IQR 来源标注只改诊断文本，不改变 `ai_flavor_guard` 的判定条件（D42 测试全通过）。
