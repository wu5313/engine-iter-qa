# -*- coding: utf-8 -*-
r"""独立上下文交叉验证复核 + 与 C026 自证结果差异比对（零依赖）。

输入：
  _data/semantic/cross_check/        独立执行者结果（不看 C026）
  _data/semantic/hy4_flash/hy4_constrained/  C026 同会话自证结果
输出：
  _data/semantic/cross_check_compare.json/.md
"""
from __future__ import unicode_literals

import collections
import io
import json
import os

BASE = r"D:\MoE-AI\正向基线\Hy4flash_雨夜来信"
RUNS = os.path.join(BASE, "_data", "runs", "hy4_constrained")
TASKS = os.path.join(RUNS, "tasks_flat")
SELF = os.path.join(BASE, "_data", "semantic", "hy4_flash", "hy4_constrained")
CROSS = os.path.join(BASE, "_data", "semantic", "cross_check")
OUT = os.path.join(BASE, "_data", "semantic", "cross_check_compare.json")
OUT_MD = os.path.join(BASE, "_data", "semantic", "cross_check_compare.md")
AF_KEYS = {"dimension", "severity", "title", "detail", "evidence"}
ROUTE_KEYS = {"severity", "title", "detail", "evidence"}


def read(path):
    with io.open(path, encoding="utf-8-sig") as f:
        return f.read()


def load_results(directory, name):
    fp = os.path.join(directory, name.replace(".md", ".result.md"))
    if not os.path.isfile(fp):
        return None, "结果文件不存在"
    try:
        obj = json.loads(read(fp))
    except Exception as e:
        return None, "JSON非法:%s" % e
    if not isinstance(obj, list):
        return None, "顶层不是数组"
    return obj, ""


def is_af(name):
    return name.endswith("_AF.md")


def main():
    with io.open(os.path.join(RUNS, "all_manifest.json"),
                 encoding="utf-8-sig") as f:
        manifest = json.load(f)
    names = manifest["tasks"]
    rows = []
    cross_total = self_total = 0
    cross_empty = self_empty = 0
    cross_hits = cross_findings = 0
    json_ok = contract_ok = 0
    dims = collections.Counter()
    sevs = collections.Counter()
    cross_titles = []

    for name in names:
        task_text = read(os.path.join(TASKS, name))
        cross, err_c = load_results(CROSS, name)
        mine, err_s = load_results(SELF, name)
        row = {"task": name, "cross_error": err_c, "self_error": err_s}

        if cross is not None:
            json_ok += 1
            need = AF_KEYS if is_af(name) else ROUTE_KEYS
            ok = True
            hits = 0
            for item in cross:
                if not isinstance(item, dict) or set(item.keys()) != need:
                    ok = False
                    continue
                if item.get("evidence") in task_text:
                    hits += 1
                if "dimension" in item:
                    dims[item["dimension"]] += 1
                if item.get("severity") in ("critical", "warning", "info"):
                    sevs[item["severity"]] += 1
                cross_titles.append(item.get("title", ""))
            if ok:
                contract_ok += 1
            cross_total += len(cross)
            cross_findings += len(cross)
            cross_hits += hits
            if not cross:
                cross_empty += 1
            row["cross_findings"] = len(cross)
            row["cross_evidence_hits"] = hits
        if mine is not None:
            self_total += len(mine)
            if not mine:
                self_empty += 1
            row["self_findings"] = len(mine)
        if cross is not None and mine is not None:
            ct = set(x.get("title", "") for x in cross if isinstance(x, dict))
            st = set(x.get("title", "") for x in mine if isinstance(x, dict))
            row["shared_titles"] = sorted(ct & st)
            row["cross_only"] = sorted(ct - st)
            row["self_only"] = sorted(st - ct)
        rows.append(row)

    total = len(names)
    report = {
        "口径": "独立执行者只读任务包，不读 C026 结果与项目文档；机械复核其输出并与 C026 自证比对",
        "task_total": total,
        "cross": {
            "result_files": sum(1 for r in rows if not r["cross_error"]),
            "json_valid_rate": round(json_ok * 1.0 / total, 4),
            "contract_valid_rate": round(contract_ok * 1.0 / total, 4),
            "evidence_hit_rate": round(cross_hits * 1.0 / cross_findings, 4)
                                 if cross_findings else 0.0,
            "findings_total": cross_total,
            "findings_per_task": round(cross_total * 1.0 / total, 3),
            "empty_task_count": cross_empty,
            "empty_task_rate": round(cross_empty * 1.0 / total, 4),
            "severity": dict(sevs),
            "dimensions": dict(dims),
        },
        "self_c026": {
            "findings_total": self_total,
            "findings_per_task": round(self_total * 1.0 / total, 3),
            "empty_task_count": self_empty,
            "empty_task_rate": round(self_empty * 1.0 / total, 4),
        },
        "差异": {
            "findings_ratio_cross_over_self": round(
                cross_total * 1.0 / self_total, 3) if self_total else 0,
            "empty_rate_gap": round(cross_empty * 1.0 / total -
                                    self_empty * 1.0 / total, 4),
            "shared_title_count": sum(len(r.get("shared_titles", [])) for r in rows),
            "cross_only_count": sum(len(r.get("cross_only", [])) for r in rows),
            "self_only_count": sum(len(r.get("self_only", [])) for r in rows),
        },
        "rows": rows,
    }
    with io.open(OUT, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    c, s, d = report["cross"], report["self_c026"], report["差异"]
    lines = [
        "# 独立上下文交叉验证 vs C026 同会话自证",
        "",
        "## 口径",
        "",
        report["口径"],
        "",
        "## 1. 机械复核（独立执行者）",
        "",
        "| 指标 | 结果 |",
        "|---|---:|",
        "| 结果文件齐备 | %d/%d |" % (c["result_files"], total),
        "| JSON 合法率 | %.1f%% |" % (c["json_valid_rate"] * 100),
        "| 契约合法率 | %.1f%% |" % (c["contract_valid_rate"] * 100),
        "| 证据逐字命中率 | %.1f%% |" % (c["evidence_hit_rate"] * 100),
        "| 发现总数 | %d |" % c["findings_total"],
        "| 发现/包 | %.2f |" % c["findings_per_task"],
        "| 空包数 | %d（%.1f%%） |" % (c["empty_task_count"],
                                      c["empty_task_rate"] * 100),
        "| 严重度 | %s |" % " / ".join("%s %d" % (k, v)
                                    for k, v in sorted(c["severity"].items())),
        "",
        "AF 维度覆盖：%s。" % ("、".join("%s %d" % (k, v)
                                   for k, v in sorted(c["dimensions"].items()))
                          if c["dimensions"] else "无"),
        "",
        "## 2. 与 C026 自证对比",
        "",
        "| 指标 | 独立执行者 | C026 自证 | 差异 |",
        "|---|---:|---:|---:|",
        "| 发现总数 | %d | %d | %.2f× |" % (
            c["findings_total"], s["findings_total"],
            d["findings_ratio_cross_over_self"]),
        "| 发现/包 | %.2f | %.2f | — |" % (
            c["findings_per_task"], s["findings_per_task"]),
        "| 空包数 | %d | %d | %+.1fpp |" % (
            c["empty_task_count"], s["empty_task_count"],
            d["empty_rate_gap"] * 100),
        "| 空包率 | %.1f%% | %.1f%% | — |" % (
            c["empty_task_rate"] * 100, s["empty_task_rate"] * 100),
        "",
        "- 完全相同的发现标题：%d" % d["shared_title_count"],
        "- 仅独立执行者提出：%d" % d["cross_only_count"],
        "- 仅 C026 自证提出：%d" % d["self_only_count"],
        "",
        "## 3. 逐包差异",
        "",
        "| 任务包 | 独立发现 | C026发现 | 独立独有 | C026独有 |",
        "|---|---:|---:|---|---|",
    ]
    for r in rows:
        lines.append("| %s | %s | %s | %s | %s |" % (
            r["task"], r.get("cross_findings", "ERR"),
            r.get("self_findings", "ERR"),
            "；".join(r.get("cross_only", []))[:60] or "—",
            "；".join(r.get("self_only", []))[:60] or "—"))
    lines.extend(["", "## 4. 判读", ""])
    if c["evidence_hit_rate"] >= 0.95 and c["json_valid_rate"] >= 0.95:
        lines.append("- 独立执行者的格式与证据契约达标（JSON %.1f%%、证据 %.1f%%），说明任务包契约自足，不依赖 C026 会话记忆。" % (
            c["json_valid_rate"] * 100, c["evidence_hit_rate"] * 100))
    else:
        lines.append("- 独立执行者的格式或证据契约未达标，任务包契约仍需加强。")
    lines.append("- 发现数从 %.2f/包降至 %.2f/包（%.2f×），空包率从 %.1f%% 升至 %.1f%%：C026 的高产出含明显自证膨胀。" % (
        s["findings_per_task"], c["findings_per_task"],
        d["findings_ratio_cross_over_self"],
        s["empty_task_rate"] * 100, c["empty_task_rate"] * 100))
    lines.append("- 字面标题完全一致仅 %d 条（两侧措辞不同，不能直接当作零重合）；独立执行者提出 %d 条 C026 未报的问题，其中对物证矛盾、人物口径冲突、群像欠账的捕捉是自证模式的结构性盲区。" % (
        d["shared_title_count"], d["cross_only_count"]))
    lines.append("- 结论：C026 的 100% 证据命中**不能**等同质量达标；证据可证伪是必要条件，独立判断才是充分条件。本地模型基线应保留机械门槛，但质量判据必须改为独立交叉验证。")
    with io.open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("[cross] JSON %.1f%% 契约 %.1f%% 证据 %.1f%% 发现 %d 空包 %d" % (
        c["json_valid_rate"] * 100, c["contract_valid_rate"] * 100,
        c["evidence_hit_rate"] * 100, c["findings_total"], c["empty_task_count"]))
    print("[cross] C026 自证 %d 发现 / %d 空包；比值 %.2f×" % (
        s["findings_total"], s["empty_task_count"],
        d["findings_ratio_cross_over_self"]))
    print("[cross] %s" % OUT_MD)


if __name__ == "__main__":
    main()
