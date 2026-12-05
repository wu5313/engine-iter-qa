# -*- coding: utf-8 -*-
"""graph_plan.py — 图结构叙事规划检查（零第三方依赖）

方案洞察：叙事规划应在事件图/人物图上做，而非文本序列。
现有 T5 模板已有主线因果链、支线表、转折清单，但都是人工填写要求，
没有自动检查。本模块把表格解析为有向图，做确定性拓扑分析。

四项检查：
1. 孤儿节点：主线节点无前驱且非起点
2. 不可达结局：从起点无法到达结局节点
3. 支线无汇入：支线触发章已过但汇入章为空（与 governance 的 check_subline_convergence 互补——那个查表格，这个查图）
4. 转折无铺垫：关键转折的前置铺垫章晚于转折章

用法：
  python graph_plan.py --project <小说目录> [--out report.md]
  python preflight.py --project <小说目录> --mode graph
"""
import argparse
import glob
import os
import re
import sys
from collections import defaultdict, deque


def _read(fp):
    return open(fp, encoding="utf-8-sig").read()


def _rel(fp, base):
    try:
        return os.path.relpath(fp, base).replace("\\", "/")
    except ValueError:
        return fp


def _int(v):
    """解析章号：兼容 '12' / '12章' / '第12章'。"""
    m = re.search(r"\d+", str(v or ""))
    return int(m.group(0)) if m else 0


def _parse_table(text, header_hint):
    """从 Markdown 找含 header_hint 的表格，返回 list[dict]。"""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if header_hint not in line or not line.strip().startswith("|"):
            continue
        headers = [c.strip() for c in line.strip().strip("|").split("|")]
        rows = []
        for ln in lines[i + 2:]:  # 跳过分隔行
            if not ln.strip().startswith("|"):
                break
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if len(cells) == len(headers):
                rows.append(dict(zip(headers, cells)))
        if rows:
            return rows
    return []


def _find_plan_files(base):
    out = []
    for pat in ("**/00_创作总案.md", "**/01_六卷总纲.md", "**/*总纲*.md", "**/*大纲*.md"):
        out += glob.glob(os.path.join(base, pat), recursive=True)
    return sorted(set(out))


def analyze(base):
    """解析所有规划文件，做图拓扑检查。"""
    findings = []
    all_text = ""
    files = _find_plan_files(base)
    for fp in files:
        all_text += _read(fp) + "\n"

    # 1. 主线因果链
    nodes = _parse_table(all_text, "节点ID")
    edges = defaultdict(list)
    indeg = defaultdict(int)
    node_ids = set()
    if nodes:
        for n in nodes:
            nid = n.get("节点ID", "").strip()
            if not nid:
                continue
            node_ids.add(nid)
            # 从"起因"/"结果"文本中引用其他节点ID
            for field in ("起因", "结果", "关联伏笔ID", "不可逆改变"):
                for ref in re.findall(r"[A-Z]+-\d+", n.get(field, "") or ""):
                    if ref != nid:
                        edges[ref].append(nid)
                        indeg[nid] += 1
        # 孤儿节点：无入边且不是第一个节点
        first = nodes[0].get("节点ID", "").strip()
        for nid in node_ids:
            if nid != first and indeg[nid] == 0:
                findings.append({
                    "severity": "warning",
                    "title": "因果链节点 %s 无前驱引用（孤儿节点）" % nid,
                    "detail": "节点应能追溯到起因；否则应删除或补前驱",
                    "evidence": "主线因果链表",
                })
        # 不可达结局：从第一个节点 BFS
        if first:
            seen, q = {first}, deque([first])
            while q:
                cur = q.popleft()
                for nxt in edges.get(cur, []):
                    if nxt not in seen:
                        seen.add(nxt)
                        q.append(nxt)
            unreachable = node_ids - seen
            if len(unreachable) > len(node_ids) * 0.5:
                findings.append({
                    "severity": "warning",
                    "title": "%d/%d 个因果节点从起点不可达" % (len(unreachable), len(node_ids)),
                    "detail": "多数节点无可达路径，因果链可能写成事件清单",
                    "evidence": "主线因果链表",
                })

    # 2. 支线汇入
    sublines = _parse_table(all_text, "支线ID")
    for s in sublines:
        sid = s.get("支线ID", "").strip()
        trigger = _int(s.get("触发章"))
        merge = s.get("汇入主线章", "") or s.get("汇入章", "")
        if sid and trigger and not _int(merge):
            findings.append({
                "severity": "warning",
                "title": "支线 %s 触发于第 %d 章但无汇入章" % (sid, trigger),
                "detail": "无汇入点的支线不允许存在；补汇入章或砍掉",
                "evidence": "支线表",
            })

    # 3. 转折铺垫
    turns = _parse_table(all_text, "转折ID")
    for t in turns:
        tid = t.get("转折ID", "").strip()
        ch = _int(t.get("章"))
        setup = _int(t.get("前置铺垫章"))
        if tid and ch and setup and setup > ch:
            findings.append({
                "severity": "warning",
                "title": "转折 %s 前置铺垫章 %d 晚于转折章 %d" % (tid, setup, ch),
                "detail": "铺垫必须在转折之前；章号写反或转折位置需调整",
                "evidence": "关键转折清单",
            })

    return findings, {"nodes": len(node_ids), "sublines": len(sublines), "turns": len(turns)}


def report(findings, stats):
    lines = ["# 图结构叙事规划检查", "",
             "- 解析：因果节点 %d / 支线 %d / 转折 %d" % (
                 stats["nodes"], stats["sublines"], stats["turns"]),
             "- 发现 %d" % len(findings), "",
             "| 级别 | 发现 | 证据 |", "|---|---|---|"]
    for x in findings:
        lines.append("| %s | %s%s | %s |" % (
            "🟡 警告" if x["severity"] == "warning" else x["severity"],
            x["title"], ("；" + x["detail"]) if x.get("detail") else "",
            x.get("evidence", "")))
    if not findings:
        lines.append("| — | 无发现 | — |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--out", help="报告输出路径")
    args = ap.parse_args()
    fs, stats = analyze(os.path.abspath(args.project))
    text = report(fs, stats)
    print(text)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    from report import exit_code
    sys.exit(exit_code(fs, warning_as_error=True))


if __name__ == "__main__":
    main()
