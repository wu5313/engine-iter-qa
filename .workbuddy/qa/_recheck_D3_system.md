# D3 复评 · 系统 / E2E / UAT / BDD 域（2026-12-02）

> 审查员：recheck-d3｜执行档：本地离线、engine 只读、产物落临时目录｜全程未修改 engine 代码
> 复评对象：初评本域「不通过（阻断）」三条理由——① 无字数统计 ② 无核心旅程 ③ BDD 零 .feature

## 结论：不通过

理由：初评本域三条阻断理由中，①字数统计、②核心旅程两条已闭环（有本轮独立实测证据），但 ③BDD 仍为零 .feature / 零 BDD 框架，阻断未闭环；叠加真实 UAT 无用户证据（brief 裁决规则第 4 条强制「待核实」）。按规则 1（存在阻断 → 总体不通过）判本域不通过。已闭环项与未闭环项并列披露，未基于旧结论放行，也未把 demo 单章等同完整核心旅程。

## 证据

**① 字数统计能力——已闭环**
- 新增 `engine/wordcount.py:27-171`：`count_chars`/`count_han`/`parse_budget`/`check_chapter`/`describe`，含计数口径、预算解析、fail-closed、han_min_ratio 防标点凑数。
- 接入 `engine/run_pipeline.py:191-218`：与节点保护同层独立接入；有章卡 → `check_chapter` 结果进 findings；无章卡 → 仅 stdout 提示「未启用（项目无章卡文件，非检查失败）」，不进报告；异常 fail-closed 报 critical。
- 配置 `engine/config.json:373-381`：`wordcount.enabled=true`，min/max=0 走章卡预算，han_min_ratio=0.6，fail_closed=true，且显式不在 `rules_loader.OVERRIDABLE` 白名单（组织级门禁不可被项目覆盖）。

**② 核心旅程可复现——已闭环（本轮独立实测）**
- demo 单章实测：`python engine/run_pipeline.py --chapter engine/demo/chapter.md --outline engine/demo/outline.md --chapter-no 8 --ledger-dir engine/demo/ledger --out /tmp/d3_demo_out` → rc=2、8 发现 / 3 拦截、`[字数门禁] 未启用（项目无章卡文件，非检查失败）`、产出 `report_C008.md` + `guide_C008_G1.md` + `质检任务/task_C008_E3.md`、`task_C008_E7.md`。基线保持，与 `test_d00_acceptance.py:115-144` 断言（3 拦截/3 警告/2 info）一致。
- 完整旅程独立实测（非 demo、非单章）：自建带章卡项目（`/tmp/d3_journey`：`03_正文/chapter.md` + `02_大纲/03_章卡_第1-30章.md`（第 8 章预算 3000 字）+ `04_台账`）后跑 pipeline → rc=2、`[字数门禁] 1 条`、报告「发现总数：9 ｜ 拦截项：4」、WC finding「字数不足：441 字（下限 3000，差 2559）」、质检任务目录正常产出。**证明「开书→章卡→字数门禁→报告→质检任务目录」全链路可复现。**
- 六章夹具 `.workbuddy/qa/_six_chapter_rc.json`：21/21 场景通过，覆盖 run_pipeline clean_113~118(rc=0)/critical(rc=2)/error(rc=1) 与 preflight openbook/batch/change/graph 多态；但 `meta.disclaimer`（`_six_chapter_fixture.py:4-9`）明示为**合成替代夹具、非原语料、仅验证退出码契约**，不得据其判定原著需求符合性。
- UAT 判据仍不可判定：初评 `T13字数条款审查报告_20261201.md:35`「有机器基线但判据不可判定（日产能≥2章、L3<10%），无真实用户证据」，本轮未见新增可判定口径或真实用户记录。

**③ BDD——未闭环（阻断）**
- 全库 `find -iname "*.feature"` 零命中；无 behave/pytest-bdd 等 BDD 依赖与可执行 Gherkin 场景。初评本域阻断理由「BDD 零 .feature」本轮未修复。

## 阻断 / 条件 / 待核实

- **阻断**：BDD 零 `.feature`、零 BDD 框架，初评本域三条阻断理由之一未闭环。
- **待核实**（规则第 4 条强制，不得标通过）：
  - 真实 UAT 无用户参与证据；判据（日产能≥2章、L3<10%）仍不可判定（`_exploratory_charter.md:61`、`_exploratory_findings.md:103` 均标 UAT「不可测/待核实」）。
  - 六章夹具为合成语料且生成时间 `2026-12-01 23:41:52` **早于** `wordcount.py`（12-02 00:18），不含字数门禁环节；原著 113—118 真实语料上的字数门禁符合性待核实。
- **条件**（若本域欲转通过需满足）：① 补至少覆盖核心旅程的可执行 BDD 场景（.feature + runner）；② 补真实用户验收记录或使 UAT 判据可判定；③ 在原语料上复跑字数门禁端到端。

## 反例排查

- **demo 单章 ≠ 完整核心旅程**：已识别并按此处置——demo 仅佐证单章基线与「无章卡不误伤」，核心旅程以自建章卡项目 + 六章夹具佐证，未混同。
- **六章夹具时间倒挂反例**：发现该夹具早于 wordcount.py，不能作为「完整核心旅程含字数门禁」证据，已在证据/待核实项披露，避免误用。
- **无章卡误伤基线**：未误伤——demo 实测 8 发现保持，`[字数门禁] 未启用` 仅 stdout 不进报告。✓
- **字数门禁可被绕过（标点凑数）**：`test_d18_p0_fixes.py:115-121` 断言 han_min_ratio 触发「字数虚高」；字数超标 `test_08` 断言 warning。但标点凑数在真实 run_pipeline 全链路的端到端拦截本次未构造实测（非本域阻断，提示 S/实现域关注）。
- **质检任务目录剧透隔离**：`test_d18_p0_fixes.py:47-82` + `_impl_spoiler_e2e_final.txt` 断言顶层零 hidden、任务包落 `质检任务/`、含横幅、判题答案保留；本域实测 demo/构造项目均产出 task 包于该子目录。属 P0-1 域，本域不重复裁决。
- **用户价值闭环**：机器侧闭环（报告 + 任务包 + 字数门禁 + 注水联判）成立；真实创作场景有效性（作者用后质量是否提升）无 UAT 证据，不可判定，列为待核实。
