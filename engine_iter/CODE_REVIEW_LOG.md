# CODE_REVIEW_LOG.md — E3 非 `qa_*` 顶层脚本批量审查

- 审查角色：dev-review（代码审查执行体）；审查时间：2026-12-05 04:12（文件快照）。
- 工作目录：`D:\MoE-AI\engine_iter`。
- 只读声明：本轮**未修改任何被审查脚本**，未改 `engine/`、`engine_PROD1_备份/`、`config/` 判据或共享文档；仅新建本报告 `CODE_REVIEW_LOG.md`。
- 并发说明：审查期间 `length_decoder_local_adapter.py` 于 04:10:57 被其他执行体更新（原裸 `urlopen` 已改为 `safe_url.safe_urlopen`）。本报告按更新后快照审查，表内 SHA256 为该快照前 12 位。

## 0. 顶部结论：无 blocker / 无 critical

本轮 128 个非 `qa_*` 顶层脚本中，**未发现 blocker、critical、major**。因此不触发“发现真 blocker/critical 立即通知 team-lead”的例外路径。风险统计：

| 等级 | 分组数 | 涉及文件数 | 说明 |
|---|---:|---:|---|
| blocker | 0 | 0 | 无 |
| critical | 0 | 0 | 无 |
| major | 0 | 0 | 无 |
| minor | 5 | 17 | 安全纵深/可移植性/退出码语义，均不构成生产放行阻断 |
| info | 5 | 17 | 已确认的良性降级、历史遗留或已修复项 |
| 已审查无疑似问题 | — | 94 | 逐文件见第 3 节基线表 |

历史两份 P1（报告 `.workbuddy/audit_reports/engine_iter_全栈测试与代码审查报告_20261205.md:132-144` 的 S-1/S-2）本轮复核**已修复、未见回归**，证据见 R-11。

## 1. 范围、基线与复核命令

### 1.1 范围边界

- 审查对象：顶层（不递归）`*.py` 中不放 `qa_` 前缀的全部文件。脚本生成清单计数：总 179、`qa_` 51、非 `qa_` 128（其中 `c0xx` 21、`gen/build/run` 7、`other` 100），与任务给定基线一致，**无排除项**。
- 这些文件按任务定义为实验/工具脚本；其中 `run_pipeline.py`、`release_gate.py`、`report.py`、`llm.py` 等在仓库内承担 CLI/主链职责。本审查**仅评价顶层脚本自身静态证据**，不追踪其它目录对它们的引用关系，也不把实验脚本的风险等级等同于生产模块。未为了“凑问题”上调等级。
- 未执行动态运行（实验脚本依赖本地 llama.cpp/Ollama 服务与冻结产物），因此本轮结论限于静态可证伪项。

### 1.2 基线计数命令（可原样复跑）

```bash
python - <<'PY'
import os, re
fs = sorted(f for f in os.listdir('.') if f.endswith('.py') and os.path.isfile(f))
qa = [f for f in fs if f.startswith('qa_')]
rest = [f for f in fs if not f.startswith('qa_')]
c0 = [f for f in rest if re.match(r'^c0\d+_', f)]
gbr = [f for f in rest if re.match(r'^(gen|build|run)_', f)]
print('total=%d qa=%d nonqa=%d c0xx=%d gbr=%d other=%d' % (
    len(fs), len(qa), len(rest), len(c0), len(gbr),
    len(rest) - len(c0) - len(gbr)))
PY
# 期望输出：total=179 qa=51 nonqa=128 c0xx=21 gbr=7 other=100
```

### 1.3 语法编译（compileall）

```bash
PYTHONPYCACHEPREFIX=/tmp/engine_iter_review_pycache python -m compileall -q \
  $(python -c "import os; print(' '.join(f for f in sorted(os.listdir('.')) if f.endswith('.py') and os.path.isfile(f) and not f.startswith('qa_')))")
echo "compileall_exit=$?"
# 实测：Python 3.13.14，compileall_exit=0（128/128 全部可编译）
```

`PYTHONPYCACHEPREFIX` 把 `.pyc` 重定向到工作区外，未在被审查目录生成缓存。

### 1.4 统一静态模式扫描命令（R-01～R-09 的复核入口）

```bash
python - <<'PY'
import os, re
files = sorted(f for f in os.listdir('.') if f.endswith('.py') and os.path.isfile(f) and not f.startswith('qa_'))
patterns = {
 'bare_urlopen': re.compile(r'urllib\.request\.urlopen\s*\('),
 'drive_letter': re.compile(r'[A-Za-z]:[\\/]'),
 'except_swallow': None,   # 见下方 AST 行对检查
 'exit0': re.compile(r'sys\.exit\(\s*0\s*\)'),
 'deprecated': re.compile(r'\bimp\b|distutils|pkg_resources|\bcgi\b|collections\.(?:Mapping|MutableMapping|Sequence|Iterable)|time\.clock|datetime\.utcnow|asyncio\.get_event_loop|locale\.getdefaultlocale|tempfile\.mktemp|\beval\(|\bexec\(|os\.popen|shell\s*=\s*True|xrange|basestring'),
}
for f in files:
    lines = open(f, encoding='utf-8', errors='replace').read().splitlines()
    for i, line in enumerate(lines, 1):
        for name, pat in patterns.items():
            if pat and pat.search(line):
                print('%s|%s|%d|%s' % (f, name, i, line.strip()[:140]))
        if re.match(r'\s*except\b', line) and i < len(lines):
            nxt = lines[i].strip()
            if re.match(r'^(pass|continue|return\b)', nxt):
                print('%s|except_swallow|%d|%s / %s' % (f, i, line.strip(), nxt[:60]))
PY
```

## 2. 风险项逐条清单（文件:行号 + 证据 + 复核命令）

### R-01｜minor｜12 个 C0xx 实验脚本使用裸 `urllib.request.urlopen`

- 证据（均为 `with urllib.request.urlopen(req, timeout=timeout) as r:` 形态）：
  - `c072_output_format_diagnosis.py:55`
  - `c073_nothink_diagnosis.py:53`
  - `c074_nothink_length_guide.py:61`
  - `c075_nothink_nobias_baseline.py:60`
  - `c076_minicpm5_bias_ab.py:62`
  - `c077_determinism_gate.py:64`
  - `c078_prompt_ab.py:61`
  - `c079_bias_ab.py:61`
  - `c082_paragraph_bias_ab.py:63`
  - `c092_human_corpus_ab.py:188`
  - `c093_profile_schema_fix.py:198`
  - `c094_anchor_prompt.py:239`
- 为什么不升级：这些脚本的 URL 来自运行前冻结的 `*_criteria.json`，实测 17 份判据中的端点均为 `http://127.0.0.1:8080/...`；`token_length_guide.py:96-109` 对判据做 `status=locked_before_running` 与 `criteria_hash` 双重校验，正常路径不接受外来端点。且脚本均非生产主链。
- 为什么仍记 minor：仓库已有统一防线 `safe_url.py:43-63,66-91`（scheme 白名单 + 跳转复用校验），`token_length_guide.py:117-118` 已接入；上述 12 个实验脚本未接入，属安全纵深回退，不是当前可利用漏洞。
- 复核：
  ```bash
  python - <<'PY'
  import glob
  for f in sorted(glob.glob('c0*_*.py')):
      for i, l in enumerate(open(f, encoding='utf-8'), 1):
          if 'urllib.request.urlopen' in l: print('%s:%d: %s' % (f, i, l.strip()))
  PY
  ```

### R-02｜minor｜2 个一次性辅助脚本硬编码 Windows 绝对路径

- `_install_minicpm5_ollama.py:11` — `BASE = r"D:\MoE-AI\_models\ollama"`
- `_install_minicpm5_ollama.py:14` — `SRC = r"D:\MoE-AI\engine_iter\_c071_runtime\models\MiniCPM5-1B-Q4_K_M.gguf"`
- `_freeze_c097_criteria.py:66` — `"c096_report_path": "D:/MoE-AI/engine_iter/output/c096_sentence_force/s096_report.json"`
- `_freeze_c097_criteria.py:70` — `"c096_samples_path": "D:/MoE-AI/engine_iter/output/c096_sentence_force/s096_samples.jsonl"`
- 判定：前两者是本机一次性安装脚本，换机即失效但不影响生产；后两者写入冻结判据，属于历史实验资产，`path_resolver.py:2-13` 已明确“不原地改写、提供占位符解析”。故 minor，非 blocker。
- 复核：`python -c "import re; [(print(f,i,l.strip())) for f in ['_install_minicpm5_ollama.py','_freeze_c097_criteria.py'] for i,l in enumerate(open(f,encoding='utf-8'),1) if re.search(r'[A-Za-z]:[\\\\/]',l)]"`

### R-03｜info｜3 个文件的绝对路径仅出现在文档/帮助文本

- `init_project.py:13` — `python init_project.py --project "D:/作品/新书" --name "书名"`
- `style_profile_bootstrap_multi.py:14-15` — `--work "斗破苍穹=C:/Users/wumeng/Downloads/..."` 等
- `slop_profile_precheck.py:17-18` — `--ai "灯下无谱=D:/x.md" --human "斗破=C:/斗破.txt"` 等
- 判定：为用法示例/argparse help，不是运行时常量；不计入可移植性缺陷。

### R-04｜minor｜`run_pipeline.py` 两处静默降级（其中一处为宽异常）

- `run_pipeline.py:647-648` — `except ImportError: pass`，包住 `from rules_loader import merge_config, describe_merge`；模块缺失时项目规则层静默不加载。
- `run_pipeline.py:691-693` — `except Exception: pass`，包住 `timeout_policy.apply(...)`；注释 `:681-682` 明确该层只观测/回放、默认 noop，“不得把超时策略故障升为 critical”。
- 判定：两处均不改变 findings/报告/退出码，第二处有显式设计理由；但缺少 stderr 留痕，遇真实故障不可见。实验/工具尺度记 minor；若未来把 rules_loader 失败当门禁输入，必须重新评估。
- 复核：`python -c "ls=open('run_pipeline.py',encoding='utf-8').read().splitlines(); [print(i+1,ls[i].strip(),'/',ls[i+1].strip()) for i in range(len(ls)-1) if ls[i].strip().startswith('except') and ls[i+1].strip()=='pass']"`

### R-05｜minor｜`run_c100_samples.py` 批量退出码不反映子任务失败

- `run_c100_samples.py:50-53` 用 `subprocess.Popen` 并保留 `rc`；`:60` 记录 `rc` 与 `report`；`:65,69-70` 用 `ok = sum(1 for r in records if r.get("report"))` 定义 `complete`；`:81-82` 直接 `main()` 未返回非零。
- 判定：子进程失败时 `rc` 如实写入 manifest，未伪造成功结果；但进程退出码恒为 0，`complete` 只表示“有报告文件”。若调用方只看退出码会误判。实验批量脚本记 minor，建议改为 `return 1 if any(r['rc'] != 0 for r in records) else 0`。
- 复核：`python -c "ls=open('run_c100_samples.py',encoding='utf-8').read().splitlines(); [print(i+1,l) for i,l in enumerate(ls) if 'rc' in l or 'complete' in l]"`

### R-06｜minor｜`symbolic.py` CLI 有发现仍退出 0

- `symbolic.py:282-286` — `if not fs: print("无矛盾 ✅")`；随后无条件 `sys.exit(0)`。对其他 `sys.exit(0)` 已核：`entity_linker.py:86`、`naming_tool.py:267`、`rules_loader.py:226`、`run_eval.py:103` 均为 help/校验成功分支，非掩盖失败。
- 判定：`symbolic` 未被 `run_pipeline` 作为门禁调用（仅 `experts.py:679-680` 用其常量），独立 CLI 退出码不承载门禁语义，记 minor 而非 critical。

### R-07｜info｜13 处 `except ...: pass` 均为良性回退/跳坏记录

逐条证据（文件:行号 — 异常类型 / 紧随语句）：

- `ai_flavor_guard.py:115-116` — `(OSError, ValueError, TypeError)` / `pass`，画像分位不可用返回 `None`
- `auto_boundary.py:304-305` — `(ImportError, OSError, ValueError, TypeError)` / `pass`，import 失败后走本地实现
- `context_pack.py:80-81` — `(ValueError, TypeError)` / `pass`，结构化裁剪失败后走截断回退
- `context_pack.py:128-129` — `(AttributeError, TypeError, ValueError)` / `pass`，回退字面匹配
- `context_pack.py:227-228` — `(ImportError, OSError, ValueError)` / `pass`，可选叙事状态段不注入
- `experts.py:206-207` — `(ImportError, OSError, ValueError)` / `pass`，可选重复检查失败
- `experts.py:465-466` — `(ImportError, OSError, ValueError, TypeError)` / `pass`，历史呼应增强失败，E6 主 finding 仍在 `:467` 产出
- `generation.py:105-106` / `generation.py:109-110` — `(TypeError, ValueError)` / `pass`，配置整数非法用默认值
- `id_registry.py:183-184` — `(ImportError, OSError, ValueError)` / `pass`，自动补登失败返回已建 registry
- `init_project.py:84-85` — `(OSError, ValueError)` / `pass`，读已有 meta 失败仍走 `:86` 的拒绝覆盖分支
- `preflight.py:234-235` — `ImportError` / `pass`，规则合并不可用则用通用配置继续审计

判定：无一条吞掉进程退出码，也未把失败伪装成检查通过；作为整洁度观察留痕，不升级。

### R-08｜info｜5 个画像/配置加载器异常时返回 `None`，调用方均显式降级

- `release_gate.py:58-59`、`quality_profile.py:39-40`、`platform_profile.py:53-54`、`style_guard.py:44-45`、`init_data.py:229-230` — `except (OSError, ValueError): return None`
- 调用方留痕：`release_gate.py:222-227`（stderr 提示 R5/R7 未启用）、`style_guard.py:65-71`（stderr 提示并保留 demo 基线）、`platform_profile.py:96-98`（输出“未配置平台档案”）、`quality_profile.py:74-78`（`profile_present` 显式标记）、`init_data.py:222-225`（缺骨架按不存在处理）。
- 判定：属于“显式关闭/标记”，不是静默放行；记 info。注意 R-11 的 S-1 修复已覆盖 `release_gate.py:105-119` 的判据加载异常路径。

### R-09｜info｜`review_queue.py` 锁文件以文本模式打开但未写编码

- `review_queue.py:60` — `with open(fp, "a") as init:`；`:63` — `with open(fp, "a+") as fh:`；写入内容仅 `"0"`（ASCII），无中文/多字节数据，不构成编码崩溃风险。

### R-10｜info｜未来兼容检查无命中

- 模式扫描（`imp`、`distutils`、`pkg_resources`、`cgi`、`collections.Mapping`、`time.clock`、`datetime.utcnow`、`asyncio.get_event_loop`、`locale.getdefaultlocale`、`tempfile.mktemp`、`eval(`、`exec(`、`os.popen`、`shell=True`、`xrange`、`basestring`）在 128 个非 `qa_*` 文件中 **0 命中**。
- 100+ 文件保留 `from __future__ import unicode_literals`（如 `path_resolver.py:15`、`safe_url.py:15`），这是 Python 2 兼容遗留，在 Python 3.13.14 下无害且 compileall 全通过，不作为缺陷。
- 复核：运行第 1.4 节脚本的 `deprecated` 分组，期望无输出。

### R-11｜info｜历史 P1 fail-open 复核：已修复，无回归

- S-1（原 `release_gate` fail_closed 空转）：当前 `release_gate.py:94-96` 注释明确 `require_profile` 只管画像文件是否存在；`:105-119` 的 `except Exception` 在 `fail_closed=True` 时产出 R13 critical。未见旧逻辑。
- S-2（原 `incomplete` 阈值不稳）：当前 `report.py:72-98` 的 `incomplete_detail` 只看是否存在“专家执行异常”（`:92`），分母优先取 `active_experts`（`:83-90`）；`run_pipeline.py:1145` 以 `active_experts=active` 传入。未见 `len(errs)*2` 比例判定。
- 判定：两项已闭环，本轮不重复计数为风险；若后续改动相关行需重审。

## 3. 审查对象基线清单（128 条，逐条结论）

SHA256 为快照前 12 位，用于证伪“审查的是哪版文件”；行数为 `splitlines()` 计数。

| # | 文件 | 行数 | SHA256(前12) | 职责标签 | 实验性 | 本轮审查结论 |
|---:|---|---:|---|---|---|---|
| 1 | `_freeze_c097_criteria.py` | 100 | `4dcfc0d02834` | 判据冻结（一次性） | 是 | R-02(minor) |
| 2 | `_freeze_c098_criteria.py` | 117 | `ac7166131443` | 判据冻结（一次性） | 是 | 已审查无疑似问题 |
| 3 | `_freeze_c099_criteria.py` | 90 | `7cd531ff4175` | 判据冻结（一次性） | 是 | 已审查无疑似问题 |
| 4 | `_freeze_c100_criteria.py` | 88 | `edc649362a15` | 判据冻结（一次性） | 是 | 已审查无疑似问题 |
| 5 | `_install_minicpm5_ollama.py` | 63 | `377d32343832` | 本地模型安装辅助 | 是 | R-02(minor) |
| 6 | `_qa_demo_replay.py` | 49 | `035f7ffe41a8` | QA 回放夹具（非测试模块） | 辅助 | 已审查无疑似问题 |
| 7 | `ab_log.py` | 87 | `831ed68432ea` | prompt/模型/检索策略 A/B 日志 | 否（工具/模块） | 已审查无疑似问题 |
| 8 | `ai_flavor_guard.py` | 338 | `e1f3626393e3` | 番茄低质风险 / AI 味守卫 | 否（工具/模块） | R-07(info) |
| 9 | `alias_miner.py` | 371 | `84b56903ae89` | 从正文动态发现别名 | 否（工具/模块） | 已审查无疑似问题 |
| 10 | `arc_profile.py` | 159 | `5cc13295ee63` | 人物弧线档案只读加载器 | 否（工具/模块） | 已审查无疑似问题 |
| 11 | `audit_baseline_experts.py` | 102 | `9d545d41142b` | baseline 专家静态激活审计 | 否（工具/模块） | 已审查无疑似问题 |
| 12 | `audit_expert_contribution.py` | 173 | `718ba12b3310` | 专家逐章 finding 贡献度审计 | 否（工具/模块） | 已审查无疑似问题 |
| 13 | `auto_boundary.py` | 339 | `69d339075b71` | 原六条边界的自动兜底 | 否（工具/模块） | R-07(info) |
| 14 | `branch_merge.py` | 139 | `0d6077883b66` | 分支合并清单 | 否（工具/模块） | 已审查无疑似问题 |
| 15 | `branch_scope.py` | 162 | `d7924098d426` | 剧情分支 ID 与缓存路径隔离 | 否（工具/模块） | 已审查无疑似问题 |
| 16 | `brief_freeze.py` | 154 | `d9953e209eb2` | 章 brief 哈希冻结与更正记录 | 否（工具/模块） | 已审查无疑似问题 |
| 17 | `build_c094_anchors.py` | 148 | `0de7846faf98` | 资产生成工具 | 是 | 已审查无疑似问题 |
| 18 | `c072_output_format_diagnosis.py` | 413 | `67d95ffc0eee` | C0xx 实验脚本 | 是 | R-01(minor) |
| 19 | `c073_nothink_diagnosis.py` | 439 | `81d402a6491c` | C0xx 实验脚本 | 是 | R-01(minor) |
| 20 | `c074_nothink_length_guide.py` | 364 | `4d8f431bb564` | C0xx 实验脚本 | 是 | R-01(minor) |
| 21 | `c075_nothink_nobias_baseline.py` | 418 | `766677c7cdfd` | C0xx 实验脚本 | 是 | R-01(minor) |
| 22 | `c076_minicpm5_bias_ab.py` | 407 | `7eb15ec93c20` | C0xx 实验脚本 | 是 | R-01(minor) |
| 23 | `c077_determinism_gate.py` | 509 | `a07a80dc0e90` | C0xx 实验脚本 | 是 | R-01(minor) |
| 24 | `c078_prompt_ab.py` | 426 | `0e86ec64cbab` | C0xx 实验脚本 | 是 | R-01(minor) |
| 25 | `c079_bias_ab.py` | 465 | `9fed028fcc0e` | C0xx 实验脚本 | 是 | R-01(minor) |
| 26 | `c080_critical_scope_diagnosis.py` | 299 | `917d588c5da1` | C0xx 实验脚本 | 是 | 已审查无疑似问题 |
| 27 | `c082_paragraph_bias_ab.py` | 588 | `204b318df1fc` | C0xx 实验脚本 | 是 | R-01(minor) |
| 28 | `c083_nanbeige_test.py` | 323 | `9774fd935800` | C0xx 实验脚本 | 是 | 已审查无疑似问题 |
| 29 | `c087_xuanhuan_corpus.py` | 342 | `ec0af6336e43` | C0xx 实验脚本 | 是 | 已审查无疑似问题 |
| 30 | `c088_xuanhuan_dual_corpus.py` | 250 | `40607ace669f` | C0xx 实验脚本 | 是 | 已审查无疑似问题 |
| 31 | `c089_xuanhuan_rhythm.py` | 171 | `dbc2c4f2149d` | C0xx 实验脚本 | 是 | 已审查无疑似问题 |
| 32 | `c090_xuanhuan_rhythm.py` | 169 | `9bbb21bfb587` | C0xx 实验脚本 | 是 | 已审查无疑似问题 |
| 33 | `c091_xuanhuan_import.py` | 121 | `2991b68eb0df` | C0xx 实验脚本 | 是 | 已审查无疑似问题 |
| 34 | `c092_human_corpus_ab.py` | 810 | `cc9fd0e189af` | C0xx 实验脚本 | 是 | R-01(minor) |
| 35 | `c093_profile_schema_fix.py` | 824 | `84e7d5ff2e81` | C0xx 实验脚本 | 是 | R-01(minor) |
| 36 | `c094_anchor_prompt.py` | 891 | `e05bfafda458` | C0xx 实验脚本 | 是 | R-01(minor) |
| 37 | `c095_session_model.py` | 329 | `69e97f9847be` | C0xx 实验脚本 | 是 | 已审查无疑似问题 |
| 38 | `c096_sentence_force.py` | 364 | `01456b894541` | C0xx 实验脚本 | 是 | 已审查无疑似问题 |
| 39 | `c108_mutation_probe.py` | 339 | `4cb247c959c5` | 变异测试探针 | 是 | 已审查无疑似问题 |
| 40 | `card_v3.py` | 140 | `659002587c8c` | 章卡六要素审计 + 三项控制要素 | 否（工具/模块） | 已审查无疑似问题 |
| 41 | `config_check.py` | 161 | `93e9be95ff35` | 配置键有效性审计 | 否（工具/模块） | 已审查无疑似问题 |
| 42 | `context_budget.py` | 132 | `f3e71bf92613` | 上下文预算报告与降级阶梯 | 否（工具/模块） | 已审查无疑似问题 |
| 43 | `context_pack.py` | 374 | `ab687df84f54` | T13 上下文包生成器 | 否（工具/模块） | R-07(info) |
| 44 | `cost_ledger.py` | 246 | `a85c55abc986` | 章级成本与资源账本 | 否（工具/模块） | 已审查无疑似问题 |
| 45 | `cv_criteria.py` | 159 | `b28b70980cee` | 节奏 A/B 判据单一真相源 | 否（工具/模块） | 已审查无疑似问题 |
| 46 | `cv_profile_bootstrap.py` | 179 | `edc8b1886819` | 跨题材语料画像自动生成 | 否（工具/模块） | 已审查无疑似问题 |
| 47 | `dashboard.py` | 180 | `3e2217e7a8d3` | 文本化质量看板 | 否（工具/模块） | 已审查无疑似问题 |
| 48 | `distributional_semantic.py` | 277 | `39ce6f485c82` | 零依赖分布式语义向量 | 否（工具/模块） | 已审查无疑似问题 |
| 49 | `draft_state.py` | 52 | `33a9a6c8136d` | HOLD 草稿态标记与 canon 注入隔离 | 否（工具/模块） | 已审查无疑似问题 |
| 50 | `economic_feedback.py` | 208 | `dc05d476fe20` | M12 经济反馈只读加载与关联观察 | 否（工具/模块） | 已审查无疑似问题 |
| 51 | `entity_linker.py` | 94 | `19c40f994b65` | 实体链接：把正文提及解析为统一 ID | 否（工具/模块） | 已审查无疑似问题 |
| 52 | `experts.py` | 809 | `c175fe83734e` | 专家实现体 | 否（工具/模块） | R-07(info) |
| 53 | `gate.py` | 146 | `a5046a884d31` | 门控路由器 | 否（工具/模块） | 已审查无疑似问题 |
| 54 | `gen_c095_samples.py` | 73 | `df350a80b106` | 样本固化工具 | 是 | 已审查无疑似问题 |
| 55 | `gen_c096_samples.py` | 84 | `21410e0ec0c5` | 样本固化工具 | 是 | 已审查无疑似问题 |
| 56 | `generation.py` | 285 | `73c50b5270a4` | G1—G4 采样型生成专家 | 否（工具/模块） | R-07(info) |
| 57 | `generation_loop.py` | 210 | `2bccac6f7528` | finding→补丁任务→复测闭环 | 否（工具/模块） | 已审查无疑似问题 |
| 58 | `genre_profile.py` | 257 | `14dd2e3d46a6` | 四题材项目档案 | 否（工具/模块） | 已审查无疑似问题 |
| 59 | `governance.py` | 852 | `5936d33dd093` | 事前控制门禁 | 否（工具/模块） | 已审查无疑似问题 |
| 60 | `graph_plan.py` | 185 | `434aa8ab7c83` | 图结构叙事规划检查 | 否（工具/模块） | 已审查无疑似问题 |
| 61 | `hybrid_retrieval.py` | 308 | `1b80352ce462` | 三路混合检索 + RRF 融合 | 否（工具/模块） | 已审查无疑似问题 |
| 62 | `id_registry.py` | 212 | `0f5a7e045896` | 统一 ID 体系 | 否（工具/模块） | R-07(info) |
| 63 | `init_data.py` | 534 | `2120f6aeae59` | 缺数据任务的初始化闭环 | 否（工具/模块） | R-08(info) |
| 64 | `init_project.py` | 162 | `31cc1eddfa62` | 新小说项目初始化与防污染 | 否（工具/模块） | R-03(info)/R-07(info) |
| 65 | `inspection.py` | 120 | `2dcbdb1c02ea` | 每日/每周巡检清单自动生成 | 否（工具/模块） | 已审查无疑似问题 |
| 66 | `inspection_archive.py` | 72 | `64ac71dc08f6` | 巡检清单定时生成与归档 | 否（工具/模块） | 已审查无疑似问题 |
| 67 | `k8_config.py` | 74 | `ed6061cbfc51` | MoE-K8AI A/2.0 配置加载器 | 否（工具/模块） | 已审查无疑似问题 |
| 68 | `ledger.py` | 541 | `042b27af3577` | 台账读写库 | 否（工具/模块） | 已审查无疑似问题 |
| 69 | `ledger_sync.py` | 155 | `17c64ae55af3` | 台账自动回写 | 否（工具/模块） | 已审查无疑似问题 |
| 70 | `length_decoder.py` | 236 | `0f983b416ad9` | 分段长度控制解码器 | 否（工具/模块） | 已审查无疑似问题 |
| 71 | `length_decoder_local_adapter.py` | 111 | `71474abb572f` | 本地模型后端适配器 | 否（工具/模块） | 已审查无疑似问题（并发更新后复核：`safe_url.safe_urlopen` 已在位） |
| 72 | `length_decoder_p3.py` | 150 | `1501d75033c7` | 本地 qwen2.5 长度控制 P3 实验 | 否（工具/模块） | 已审查无疑似问题 |
| 73 | `length_decoder_session.py` | 103 | `d7c5fb2b59c5` | WorkBuddy 会话长度控制驱动 | 否（工具/模块） | 已审查无疑似问题 |
| 74 | `length_decoder_step.py` | 63 | `900bcca6589c` | 逐段预算提示工具 | 否（工具/模块） | 已审查无疑似问题 |
| 75 | `llm.py` | 487 | `243f7fc59ff3` | 模型适配层 | 否（工具/模块） | 已审查无疑似问题（`:403-405` scheme 白名单已校验） |
| 76 | `memory_sync.py` | 226 | `9f74d9b5828a` | 派生缓存同步状态 | 否（工具/模块） | 已审查无疑似问题 |
| 77 | `merge_regression.py` | 101 | `2f73d514e929` | 分支合并后语义回归包 | 否（工具/模块） | 已审查无疑似问题 |
| 78 | `migrate_ids.py` | 76 | `d39c80a8dc35` | 补 ID 主键并同步 id_map | 否（工具/模块） | 已审查无疑似问题 |
| 79 | `model_baseline.py` | 97 | `79e5859f4fd2` | 模型/prompt/检索参数基线 | 否（工具/模块） | 已审查无疑似问题 |
| 80 | `model_router.py` | 137 | `196b26974676` | API 模式多通道热备 | 否（工具/模块） | 已审查无疑似问题 |
| 81 | `moe_scheduler.py` | 263 | `8b8f32e2664a` | MoE 调度总线 | 否（工具/模块） | 已审查无疑似问题 |
| 82 | `naming_tool.py` | 308 | `15b34f07049d` | T11 名词表自动补登工具 | 否（工具/模块） | 已审查无疑似问题 |
| 83 | `narrative_state.py` | 216 | `3f6b769f067c` | NstAgent 式叙事状态三栏 | 否（工具/模块） | 已审查无疑似问题 |
| 84 | `outline_slice.py` | 67 | `e2ee1cf79409` | 从整册章卡切出本章章纲 | 否（工具/模块） | 已审查无疑似问题 |
| 85 | `override_ledger.py` | 184 | `26270046afb4` | Override 合同 | 否（工具/模块） | 已审查无疑似问题 |
| 86 | `paragraph_balance.py` | 396 | `2f5e4715d911` | 段落分布修复器 | 否（工具/模块） | 已审查无疑似问题 |
| 87 | `path_resolver.py` | 83 | `0d5869921428` | 可移植路径解析工具 | 否（工具/模块） | 已审查无疑似问题 |
| 88 | `planner.py` | 189 | `92584af05633` | Plan→Critic→Write 前置行动序列 | 否（工具/模块） | 已审查无疑似问题 |
| 89 | `platform_profile.py` | 138 | `7d831befbca2` | 平台档案与可改编性字段 | 否（工具/模块） | R-08(info) |
| 90 | `preflight.py` | 332 | `5d4acd02fb2f` | 事前控制统一入口 | 否（工具/模块） | R-07(info) |
| 91 | `quality_profile.py` | 149 | `d23b979b7dba` | 统一质量画像聚合器 | 否（工具/模块） | R-08(info) |
| 92 | `release_gate.py` | 285 | `fc16af31b6bf` | 发布前强制门禁 | 否（工具/模块） | R-08(info)/R-11(info) |
| 93 | `repetition.py` | 203 | `04da0a787c86` | 重复表达检测 | 否（工具/模块） | 已审查无疑似问题 |
| 94 | `report.py` | 156 | `9bbf8abf18f0` | 质检报告合并器 | 否（工具/模块） | R-11(info) |
| 95 | `retrieval.py` | 149 | `271b27af4a13` | 轻量原文检索 | 否（工具/模块） | 已审查无疑似问题 |
| 96 | `review_queue.py` | 323 | `5398ebc242a0` | 审校工单轻量流转 | 否（工具/模块） | R-09(info) |
| 97 | `route_exec_closure.py` | 57 | `cc317ff30543` | 路由激活→专家执行闭环差集 | 否（工具/模块） | 已审查无疑似问题 |
| 98 | `rules_loader.py` | 233 | `4face6109b0e` | 通用规则与项目规则分层合并 | 否（工具/模块） | 已审查无疑似问题 |
| 99 | `run_c100_samples.py` | 82 | `2bd19dce6613` | 批量跑章实验 | 是 | R-05(minor) |
| 100 | `run_eval.py` | 126 | `1fd3aac72237` | 回归评测执行器 | 否（工具） | 已审查无疑似问题 |
| 101 | `run_manifest.py` | 166 | `69f1bbd1fdb7` | 章级任务清单工具 | 否（工具） | 已审查无疑似问题 |
| 102 | `run_pipeline.py` | 1174 | `b8415a8144a7` | 流水线 CLI 入口 | 否（工具） | R-04(minor) |
| 103 | `safe_url.py` | 91 | `6086c59d4dbe` | 安全 URL 访问工具 | 否（工具/模块） | 已审查无疑似问题 |
| 104 | `scene_budget.py` | 232 | `75ac06739669` | 场景预算 v3 与钩子信号前置 | 否（工具/模块） | 已审查无疑似问题 |
| 105 | `semantic_vector.py` | 194 | `240bb43386c7` | 零依赖语义向量路 | 否（工具/模块） | 已审查无疑似问题 |
| 106 | `sentence_balance.py` | 320 | `830b38ea06a5` | 句级平衡修复器 | 否（工具/模块） | 已审查无疑似问题 |
| 107 | `sentence_merge.py` | 166 | `094254b27a81` | 句级合并候选 | 否（工具/模块） | 已审查无疑似问题 |
| 108 | `sentence_rhythm_profile.py` | 201 | `e3c29e60a4ea` | 分档句长节奏画像只读加载 | 否（工具/模块） | 已审查无疑似问题 |
| 109 | `session_precision.py` | 212 | `b669aee7c6fe` | C097 会话模型句级精度只读回放 | 否（工具/模块） | 已审查无疑似问题 |
| 110 | `slop_profile.py` | 234 | `063688089daa` | Antislop 式套语画像 | 否（工具/模块） | 已审查无疑似问题 |
| 111 | `slop_profile_precheck.py` | 212 | `f86cddb0ac65` | 语料组合可证伪预检 | 否（工具/模块） | R-03(info) |
| 112 | `snapshot_policy.py` | 129 | `84b0ddf38545` | 快照保留策略与冷热归档 | 否（工具/模块） | 已审查无疑似问题 |
| 113 | `snapshot_restore.py` | 120 | `c2235ce28673` | 快照冷库恢复到热库 | 否（工具/模块） | 已审查无疑似问题 |
| 114 | `style_guard.py` | 113 | `61e7b3d9ca3a` | 成品风格指纹守卫 | 否（工具/模块） | R-08(info) |
| 115 | `style_profile_bootstrap_multi.py` | 202 | `220841afdc77` | 多部作品 style_profile 候选标定 | 否（工具/模块） | R-03(info)/R-07(info) |
| 116 | `symbolic.py` | 290 | `4d13104958b2` | 神经符号主动矛盾检测 | 否（工具/模块） | R-06(minor) |
| 117 | `temporal_kg.py` | 347 | `74b2861855dc` | 零依赖时序叙事知识图谱 | 否（工具/模块） | 已审查无疑似问题 |
| 118 | `tension_proxy.py` | 158 | `5fd06d20c81c` | M7 情节与张力轻量观测代理 | 否（工具/模块） | 已审查无疑似问题 |
| 119 | `text_metrics.py` | 75 | `bf174f22d582` | 统一句长 metrics 层 | 否（工具/模块） | 已审查无疑似问题 |
| 120 | `timeout_policy.py` | 222 | `f605c7f84802` | 三态超时回退策略 | 否（工具/模块） | 已审查无疑似问题 |
| 121 | `token_length_guide.py` | 731 | `146723e35f9d` | Token 级长度指引实验 | 否（工具/模块） | 已审查无疑似问题 |
| 122 | `trace_context.py` | 115 | `fb7342fa98f4` | 全链路 trace id | 否（工具/模块） | 已审查无疑似问题 |
| 123 | `transition.py` | 255 | `4c4c6c758759` | 场景级过渡约束校验 | 否（工具/模块） | 已审查无疑似问题 |
| 124 | `version_tool.py` | 145 | `917fdc155f9f` | 文件快照 / diff / 回退 | 否（工具/模块） | 已审查无疑似问题 |
| 125 | `voice.py` | 209 | `cadcf34722e6` | 对白声音指纹 | 否（工具/模块） | 已审查无疑似问题 |
| 126 | `webnovel_panel.py` | 176 | `c0a1b000f39f` | 项目内百分位评测面板 | 否（工具/模块） | 已审查无疑似问题 |
| 127 | `whitelist_apply.py` | 293 | `4a226b7cd7ea` | 误报白名单人工落地工具 | 否（工具/模块） | 已审查无疑似问题 |
| 128 | `wordcount.py` | 174 | `bbd98b296a01` | 字数分解可验证门禁 | 否（工具/模块） | 已审查无疑似问题 |

## 4. 交接说明

- 本报告不替代主链 fail-closed 验证；R-01/R-04/R-05 如未来被接入发布门禁，需在接入前重新评级。
- 建议后续（非本轮修改）：12 个 C0xx 脚本改用 `safe_url.safe_urlopen`；`run_c100_samples.py` 反映子进程退出码；`symbolic.py` CLI 用非零码表达有 finding。
- 所有结论可由第 1 节命令 + 第 2 节文件:行号复核；本报告未对任何被审查文件做写入。

## 5. C118-ITER 增量审查（2026-12-05，追加章节）

- 范围：C110 原基线审查 128 个非 `qa_*` 顶层脚本；当前非 `qa_*` 顶层脚本 131 个，新增 3 个未纳入 C110 快照，本次只读补审。原 128 条清单与 R-01—R-11 结论不回改。
- 方式：静态逐行审查；不调用模型/网络，不执行这 3 个脚本，不修改任何被审文件。三者已有专项 QA 覆盖（`qa_prepare_uat.py`、`qa_reliability_kill_drill.py`、`qa_uat_evidence_consistency.py`），本轮不重复动态测试。
- 结论：**无 blocker / 无 critical / 无 major**；3 个文件各 1 项 minor，均为工具边界或冻结口径约束，不构成生产放行阻断。

| 文件 | 行数 | SHA256 前 12 位 | 等级 | 证据与判定 | 建议 |
|---|---:|---|---|---|---|
| `prepare_uat.py` | 315 | `4146f5d36e41` | info | `:1-17` 明确不写正式 output、不调模型/网络、签字栏留空；`:143-152` `subprocess.run` 用参数列表、`shell=False`、timeout=300；`:220-231` UAT-5 明确只给路径，不伪造故障注入 | 保持工具边界 |
| `prepare_uat.py` | 315 | `4146f5d36e41` | minor | `:277-281` 对 `os.path.join(out_dir, "work")` 执行 `shutil.rmtree(ignore_errors=True)`；`:279-281` 工作目录由 `--out` 派生，若调用方把 `--out` 指向个人目录，会删除其下 `work` 子目录 | 后续若通用化，增加 out 路径白名单/显式确认；当前默认 `output/uat_prepared`，非主链 |
| `reliability_kill_drill.py` | 208 | `258972b3715f` | info | `:51-69` 只在 `tempfile.mkdtemp` 临时目录建工作区；`:112-123` 只 kill 自己启动的子进程；`:156-157` finally 清理临时目录；无网络调用 | 保持临时目录边界 |
| `reliability_kill_drill.py` | 208 | `258972b3715f` | minor | `:117` 以固定 `time.sleep(0.05)` 判断子进程是否存活，属时序探测；慢机器上可能误判进程已退出 | 若未来跨机复现，改为轮询 + 超时上限；当前目标环境 11/11 实测通过 |
| `uat_evidence_consistency.py` | 329 | `cecbf4a46625` | info | `:1-7` 明确只读、不改门禁、不写正文；`:39-48` 去噪语义指纹排除 `executed_at`/`stdout_excerpt`；`:99-305` 只读核验、0 模型调用、0 网络调用 | 保持只读边界 |
| `uat_evidence_consistency.py` | 329 | `cecbf4a46625` | minor | `:77-92` 认领表解析硬编码 `B（大奉打更人·玄幻）` 前缀；这是 C113 冻结口径，不是通用解析器 | 若接受其他作者画像须另起变更号重冻，不在本轮原地改 |

- 增量边界：本次审查只追加本节；不把 C110 的 128 条结论外推到新增 3 个文件，也不把这 3 个脚本提升为生产模块。当前非 `qa_*` 顶层脚本计数 131、`qa_*` 顶层脚本计数 60，均以 `D:/MoE-AI/engine_iter` 当前快照为准。
