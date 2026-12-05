# D6 安全 / 剧透锁复评结果（T13 复评，2026-12-02）

## 结论：有条件通过

P0-1 四项硬要求（任务包落 `质检任务/`、含剧透横幅、保留 hidden 判题答案、顶层无 hidden 任务包）已闭环，深层嵌套/列表/常见别名与节点预算 fail-closed 均实测有效，未发现顶层泄漏或第二入口。但存在 4 项残留条件与 2 项待核实，故不能判「通过」。

## 证据

**1. run_eval 任务包隔离 / 横幅 / 判题答案（P0-1）**
- `engine/run_eval.py:71-74`：任务包写入 `os.path.join(out_dir, TASK_SUBDIR)/eval_task.md`；`TASK_SUBDIR="质检任务"`（`engine/llm.py:22`）。
- `engine/run_eval.py:58-63`：`has_spoiler(snapshot)` 为真时插入剧透横幅，横幅文字点名 `可见性=hidden` **与作者私藏字段**（成长线终点、伏笔谜底、反派真身）。
- `engine/run_eval.py:51-53,64-67`：snapshot 用 `led.load()` 原始 8 表、未过滤 hidden，整段 JSON 落盘 → 判题依据保留。
- `engine/run_eval.py:102`：`main()` 固定落 `engine/output/质检任务/`。实测 `ls engine/output/` 顶层无任何 `.md`，`质检任务/` 为空（CLI 尚未运行）。
- 回归：`test_d18_p0_fixes.py:47-81` T01–T04、`test_d13_security.py:104-169` T11–T13、`test_d05_taskpack.py:196-212` T28。本轮独立执行 `python -m pytest test_d18_p0_fixes.py test_d13_security.py test_d05_taskpack.py -q` → **30 passed, 31 subtests passed in 12.97s**。

**2. has_spoiler 深度 / 节点预算（`engine/llm.py:39-69`）**
- 显式栈迭代，无递归深度截断；旧 `if depth > 6: return False` 已删（`llm.py:46-49`）。
- 键规范化 `str(k).strip().lower() in SPOILER_KEYS`（`llm.py:60-61`），`SPOILER_KEYS={"可见性","visibility"}`（`llm.py:32`）。
- `MAX_SPOILER_NODES=100000`，超限即 fail-closed 返回 True（`llm.py:36,55-57`）。
- 既有证据：`_spoiler_deep_nesting.json` 30/30 checks passed；`_impl_spoiler_e2e.json` verdict=通过（d=7/10/2000 命中，横幅在、spoiler_files=1）。
- 本轮独立复算（`PYTHONDONTWRITEBYTECODE=1 python` 只读 import）：深层 7/30 dict、7 层 list 均 True；`HIDDEN`/` hidden ` 均 True；预算超限（末尾含 hidden 与全 known 两种）均 True。

**3. 顶层泄漏 / 第二入口排查**
- `has_spoiler` 生产调用点仅两处：`llm.py:193`（workbuddy_task）与 `run_eval.py:58`（task_mode）；两处写盘均经 `TASK_SUBDIR`（`llm.py:157-159`、`run_eval.py:71-73`）。
- 全 engine 写文件点盘点（Grep `open(...,"w")|.write(`）：任务包仅 `llm.py:197` 与 `run_eval.py:74`，均落子目录；顶层产物为 `report/guide/contextpack`（`run_pipeline.py:236-237,284-285`），D13 T11（`test_d13_security.py:104-121`）验证 author-readable 区 hidden needle 命中 0。
- E6 字段级私藏在注入前剥离：`experts.py:447-451` 按 `GENERATION_DROP` 过滤 character 行，`test_d05_taskpack.py:93-100` 通过。
- 残留归档 `.workbuddy/qa/_engine_backup_20261201_211642/run_eval.py` 仍为旧版（顶层写 `eval_task.md`），但非活跃入口，不构成现行泄漏。

**4. bandit / semgrep / trivy 证据口径**
- `quality_gate.json:48-52` 明示「trivy 空扫不作无漏洞证据、联网库扫描需单独授权」，口径正确。
- `_trivy.json` 仅元信息、**无 Results 数组**；`_trivy_stdout.txt` 显示 checks bundle 下载失败回退 embedded、`Detected config files num=0`、`language-specific files num=0` → 「0 findings」是空扫结果。
- bandit 0 findings 含 1 处定向豁免：`_bandit_final.json` 中 `llm.py` 的 `skipped_tests=1`，对应 `llm.py:233 # nosec B310 - scheme 已校验`（校验在 `llm.py:223`）；semgrep 0 findings 含 `llm.py:232 # nosemgrep`，理由同为 scheme 校验。豁免理由成立，但应表述为「定向豁免后 0」。
- `_final_metrics.json:101-111` 仍把 trivy `findings:0` 与 bandit/semgrep 并列为正向 `security_scan` 指标；`FROZEN.md:375` 写「semgrep/trivy 0 findings」，与 `quality_gate.json` 的降级口径存在张力。

## 阻断/条件/待核实

**阻断：无。**

**条件：**
- **C1（run_eval 缺第二层运行时提示）**：`FROZEN.md:398-400` 定义「两层运行时提示」，但实现仅在 `run_pipeline.py:288-310`；`run_eval.py:101-103` 的 task 模式只打印路径，既不输出 `[剧透提示]`，也不在 `--out` 落项目内时提示排除「质检任务」。任务包本身有横幅+目录隔离，故非阻断，但 run_eval 已纳入 QA 后应与其对齐。
- **C2（has_spoiler 识别面为封闭集合）**：仅认 `可见性/visibility` 且值必须是**标量字符串** `hidden`。实测反例均返回 False：`可见度`、`visibility_level`、`可見性`（繁体）、`is_hidden` 等别名键；值 `["hidden"]`、`{"v":"hidden"}` 等结构化值（`_spoiler_deep_nesting.json:248-252` 亦把「列表值」列为不命中）。现行台账 schema 固定用 `可见性`+字符串（`ledger.py:14-28,40`），故不影响当前数据路径；但函数注释自称检测「注入数据」，对任意注入源不构成 robust 保障。
- **C3（字段级私藏不触发横幅，而横幅文案声称覆盖）**：`_spoiler_deep_nesting.json:287-301` 与本轮复算均证实 `终点状态/作者私藏过往 + 可见性=known` → `has_spoiler()=False`。`run_eval.py:58` 以 `has_spoiler(snapshot)` 决定是否加横幅，若项目所有行均 known 但私藏字段有值，则生成含私藏字段却**无横幅**的任务包（文件仍在 `质检任务/`，隔离是主防线，横幅是副防线）。`run_eval.py:60-61` 的横幅文字明确写「与作者私藏字段」，存在文案与检测能力不一致。
- **C4（扫描证据表述需收敛）**：`_final_metrics.json`/`FROZEN.md:375` 的「trivy 0 findings」应改述为「空扫、不作为无漏洞证据」；bandit/semgrep 的 0 应标注「含 nosec/nosemgrep 定向豁免（B310，scheme 已校验）」，不得表述为天然零问题。

**待核实：**
- **U1**：trivy 联网依赖库 / secret / misconfig 扫描未完成（checks bundle 回退 embedded、无配置文件、无 lockfile 被识别）；按 `quality_gate.json:51` 需单独授权才能出具「无漏洞」结论，本轮不得标通过。
- **U2**：真实 UAT——会话模型读取任务包后是否确实不把 hidden 内容带入写正文上下文——未实测，仅有目录隔离与 stdout/横幅的机制性约束（依赖人遵守），按裁决规则 4 标待核实。

## 反例排查

| 反例 | 结果 | 判定 |
|---|---|---|
| hidden 藏在第 7/10/30/2000 层 dict / list / mixed | `has_spoiler=True`，`_spoiler_deep_nesting.json` 18/18 深度项、`_impl_spoiler_e2e.json` d=2000 均通过 | 已修复 |
| hidden 藏在列表包装内 `[[[[[{"可见性":"hidden"}]]]]]` | True | 已修复 |
| 键别名 `Visibility`/` 可见性 `/`visibility` | `str().strip().lower()` 规范化后命中，True | 已修复 |
| 键别名 `可见度`/`visibility_level`/繁体`可見性`/`is_hidden` | **False** | C2，现行 schema 不产生，残留风险 |
| 值写成 `["hidden"]` / `{"v":"hidden"}` | **False**（字符串化为 `"['hidden']"` 不匹配） | C2，残留风险 |
| 值 `HIDDEN` / ` hidden ` / `hidden\n` | True（strip+lower） | 通过 |
| 字段级 `终点状态`+整行 known（无 hidden 标记） | **False**（设计如此） | C3 |
| 节点数 >100000 且 hidden 在末尾 / 全 known 无 hidden | 均 True（fail-closed，宁可误报不静默漏报） | 通过（代价是误报横幅） |
| 顶层输出残留 `eval_task.md` | `test_d18_p0_fixes.py:51-52,68-73` + `test_d13_security.py:161-165` 均断言零命中；实测 `engine/output/` 顶层为空 | 已修复 |
| 第二入口写出带 hidden 文件到顶层 | 生产仅 2 处任务包写入点，均经 `TASK_SUBDIR`；`generation.py:60-103` 的 guide 只取姓名/核心标签/禁忌行为，D13 T11 验证零 needle | 未发现 |
| 旧备份脚本含顶层写法 | `_engine_backup_20261201_211642/run_eval.py` 存在，但非活跃入口 | 残留归档，不计入阻断 |
| trivy「0 findings」被当成无漏洞证据 | `_trivy.json` 无 Results、`_trivy_stdout.txt` 空扫；`quality_gate.json` 已降级，但 `_final_metrics.json`/`FROZEN.md` 仍正向并列 | C4 / U1 |
| bandit/semgrep「0 findings」未披露豁免 | `llm.py:232-233` 有 nosemgrep + nosec B310，`llm.py:223` scheme 校验成立；SSRF（内网地址）未由此排除 | C4（工具链边界，非阻断） |
| eval_set 答案是否随包下发 | `run_eval.py:68-70` 只写「参考答案：[hidden]」占位，未写 `c["answer"]`；但 snapshot JSON 已含判题所需 hidden 数据，故答案实质保留；「下方校验值」文案与快照在上方矛盾 | 非阻断，文案误导，建议记录 |
