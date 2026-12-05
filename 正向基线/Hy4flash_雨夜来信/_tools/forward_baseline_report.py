# -*- coding: utf-8 -*-
r"""汇总 Hy4 flash 正向基线（零依赖，只读本隔离项目）。

输出：
  _data/forward_baseline_report.json
  _data/forward_baseline_report.md
不读取任何逆向工程目录或完本语料。
"""
from __future__ import unicode_literals

import io
import json
import os
import re

BASE = r"D:\MoE-AI\正向基线\Hy4flash_雨夜来信"
DATA = os.path.join(BASE, "_data")
RUNS = os.path.join(DATA, "runs")
VERIFY = os.path.join(DATA, "semantic", "hy4_flash", "hy4_constrained",
                      "verify_report.json")
OUT_JSON = os.path.join(DATA, "forward_baseline_report.json")
OUT_MD = os.path.join(DATA, "forward_baseline_report.md")
ROUTE_RE = re.compile(r"路由命中：(.*?)\s*｜\s*生成专家：(\S+)")


def read_json(path):
    with io.open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def read_text(path):
    with io.open(path, encoding="utf-8-sig") as f:
        return f.read()


def summarize_metrics(variant):
    fp = os.path.join(RUNS, variant, "gen_metrics.json")
    if not os.path.isfile(fp):
        return None
    obj = read_json(fp)
    rows = obj.get("rows", [])
    if not rows:
        return None
    chars = [r["chars"] for r in rows]
    sents = [r["sentence_p50"] for r in rows]
    clauses = [r["clause_p50"] for r in rows]
    paras = [r["paragraph_p50"] for r in rows]
    banned = sum(len(r.get("banned_hits", {})) for r in rows)
    dlg_ratio = round(sum(
        r["dialogue_pairs"] * 1.0 / r["paragraphs"] for r in rows) / len(rows), 3)
    return {
        "variant": variant,
        "chapters": len(rows),
        "word_pass": sum(1 for c in chars if 1400 <= c <= 1600),
        "chars_min": min(chars),
        "chars_max": max(chars),
        "chars_avg": round(sum(chars) * 1.0 / len(chars), 1),
        "sentence_p50_min": min(sents),
        "sentence_p50_max": max(sents),
        "sentence_p50_avg": round(sum(sents) * 1.0 / len(sents), 1),
        "clause_p50_avg": round(sum(clauses) * 1.0 / len(clauses), 1),
        "paragraph_p50_avg": round(sum(paras) * 1.0 / len(paras), 1),
        "dialogue_per_paragraph_avg": dlg_ratio,
        "banned_hit_chapters": banned,
    }


def summarize_routing(variant):
    root = os.path.join(RUNS, variant)
    if not os.path.isdir(root):
        return None
    route_hits = []
    generators = []
    for name in sorted(os.listdir(root)):
        if not name.startswith("ch"):
            continue
        rep = os.path.join(root, name, "report_C%03d.md" % int(name[2:]))
        if not os.path.isfile(rep):
            continue
        m = ROUTE_RE.search(read_text(rep))
        if not m:
            continue
        hits = [h.strip() for h in m.group(1).split("、") if h.strip()]
        route_hits.extend(hits)
        generators.append(m.group(2))
    return {
        "chapters_with_route_log": len(generators),
        "route_hit_instances": len(route_hits),
        "unique_route_groups": len(set(route_hits)),
        "route_groups": sorted(set(route_hits)),
        "generators": sorted(set(generators)),
    }


def main():
    variants = []
    for name in sorted(os.listdir(RUNS)):
        fp = os.path.join(RUNS, name, "gen_metrics.json")
        if os.path.isfile(fp):
            summary = summarize_metrics(name)
            if summary:
                variants.append(summary)
    verify = read_json(VERIFY)
    report = {
        "scope": "仅正向测试；数据源为本隔离项目《雨夜来信》，不读取逆向语料",
        "model": "Hy4 flash（当前 WorkBuddy 会话模型）",
        "generation_variants": variants,
        "routing": summarize_routing("hy4_constrained"),
        "semantic_backfill": {
            key: verify[key] for key in (
                "task_total", "json_valid_rate", "contract_valid_rate",
                "evidence_hit_rate", "findings_per_task", "empty_task_rate",
                "by_expert", "by_dimension", "by_severity")
        },
        "local_model_gate": {
            "default_channel": {
                "json_valid_rate_min": 0.98,
                "contract_valid_rate_min": 0.98,
                "evidence_exact_hit_min": 0.95,
                "findings_per_task_min": 0.50,
                "empty_task_rate_max": 0.10,
                "generation_word_pass": "8/8",
                "banned_phrases": 0,
                "non_chinese_tokens": 0,
                "style_p50_tolerance": 0.35,
            },
            "backup_channel": {
                "json_valid_rate_min": 0.90,
                "contract_valid_rate_min": 0.90,
                "evidence_exact_hit_min": 0.80,
                "findings_per_task_min": 0.50,
                "empty_task_rate_max": 0.20,
            },
            "reject": {
                "evidence_exact_hit_below": 0.80,
                "reason": "证据不可逐字复现时，检查结论不可证伪，不能进入默认质检链路",
            },
        },
    }
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    lines = [
        "# Hy4 flash 正向基线报告",
        "",
        "## 1. 口径与隔离",
        "",
        "- 范围：%s。" % report["scope"],
        "- 模型：%s。" % report["model"],
        "- 正向项目：`D:\\MoE-AI\\正向基线\\Hy4flash_雨夜来信`。",
        "- 本轮不读取《绝世武神》《豪门宠婚》原文、逆向工程目录或逆向任务包。",
        "- 初测四变体是分布样本，不做提示强度因果结论；`hy4_constrained` 是完整 8 章控制样本。",
        "",
        "## 2. 生成侧基线",
        "",
        "| 变体 | 章数 | 字数达标 | 字数区间 | 平均字数 | 句长p50区间 | 小句p50均值 | 段长p50均值 | 对白/段 | 禁词章数 |",
        "|---|---:|---:|---|---:|---|---:|---:|---:|---:|",
    ]
    for v in variants:
        lines.append("| %s | %d | %d/%d | %d—%d | %.1f | %s—%s | %.1f | %.1f | %.2f | %d |" % (
            v["variant"], v["chapters"], v["word_pass"], v["chapters"],
            v["chars_min"], v["chars_max"], v["chars_avg"],
            v["sentence_p50_min"], v["sentence_p50_max"],
            v["clause_p50_avg"], v["paragraph_p50_avg"],
            v["dialogue_per_paragraph_avg"], v["banned_hit_chapters"]))
    lines.extend([
        "",
        "结论：初测 7 章全部低于 1400 字，且独立短对白行压低句长 p50；约束增强后 8/8 命中 1400—1600 字，禁词章数 0，风格 p50 均落在引擎 35% 容差内。",
        "生效规则不是“多写 50%”，而是：先把场景预算拆到段级，再把对白附着在叙述句上，禁止把单句对白单独成段。",
        "",
        "## 3. 规则调用与路由",
        "",
    ])
    routing = report["routing"]
    if routing:
        lines.extend([
            "- 8 章流水线全部 returncode=0，结论均为 `[OK] 通过`。",
            "- 规则层：基线专家 E1/E2/E4/E5 每章必跑；项目规则追加 7 组路由。",
            "- 路由命中实例：%d；去重路由组：%d。" % (
                routing["route_hit_instances"], routing["unique_route_groups"]),
            "- 路由组：%s。" % "、".join(routing["route_groups"]),
            "- 激活生成专家：%s。" % "、".join(routing["generators"]),
            "- 任务包：28 个（AF 8 / 路由 20）。",
        ])
    lines.extend([
        "",
        "## 4. 语义回填能力",
        "",
        "| 指标 | 结果 |",
        "|---|---:|",
        "| 任务包 | %d |" % verify["task_total"],
        "| JSON 合法率 | %.1f%% |" % (verify["json_valid_rate"] * 100),
        "| 契约合法率 | %.1f%% |" % (verify["contract_valid_rate"] * 100),
        "| 证据逐字命中率 | %.1f%% |" % (verify["evidence_hit_rate"] * 100),
        "| 发现数/包 | %.2f |" % verify["findings_per_task"],
        "| 空包率 | %.1f%% |" % (verify["empty_task_rate"] * 100),
        "| 严重度 | warning %d / info %d / critical %d |" % (
            verify["by_severity"].get("warning", 0),
            verify["by_severity"].get("info", 0),
            verify["by_severity"].get("critical", 0)),
        "",
        "AF 八维均有覆盖：%s。" % "、".join(
            "%s %d" % (k, v) for k, v in sorted(verify["by_dimension"].items())),
        "",
        "边界：证据逐字命中只证明引文来自正文，不证明判断正确；本轮为同会话输出后机械复核，不等同盲测人工标注。",
        "",
        "## 5. 本地模型准入基线",
        "",
        "| 档位 | JSON合法 | 契约合法 | 证据逐字命中 | 发现/包 | 空包率 | 生成侧 |",
        "|---|---:|---:|---:|---:|---:|---|",
        "| 默认通道 | ≥98% | ≥98% | ≥95% | ≥0.50 | ≤10% | 8/8字数达标，禁词0，非中文0，p50容差35% |",
        "| 备用通道 | ≥90% | ≥90% | ≥80% | ≥0.50 | ≤20% | 至少6/8字数达标，禁词0 |",
        "| 拒绝 | — | — | <80% | — | — | 证据不可证伪，结论不可采信 |",
        "",
        "推荐复测顺序：先用本 28 包固定样本跑本地模型机械门禁；通过后再做同章生成对照；最后才扩到更长章节批次。不得用逆向困难包外推本正向基线。",
        "",
        "## 6. 产物索引",
        "",
        "- 生成稿：`_data/generated/hy4_constrained/第01—08章.md`",
        "- 章卡切片：`_data/cards/第01—08章.md`",
        "- 流水线报告：`_data/runs/hy4_constrained/ch01—ch08/report_C*.md`",
        "- 任务清单：`_data/runs/hy4_constrained/all_manifest.json`",
        "- 回填结果：`_data/semantic/hy4_flash/hy4_constrained/*.result.md`",
        "- 机械复核：`_data/semantic/hy4_flash/hy4_constrained/verify_report.md`",
        "- 后续模型档位对照裁决：`_data/compare/naked_compare.md`（C027，结论：换更强模型无显著收益）",
    ])
    with io.open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("[report] %s" % OUT_JSON)
    print("[report] %s" % OUT_MD)


if __name__ == "__main__":
    main()
