# -*- coding: utf-8 -*-
"""preflight.py — 事前控制统一入口

三道门禁：
  1. 层级契约：五层文档版本一致性 + 同级冲突
  2. 批次对齐：批次章卡不得提前兑现卷级终局节点
  3. 变更门禁：T0—T3 分级 + 审批 + 回溯

用法：
  python preflight.py --project <小说目录> --mode openbook
  python preflight.py --project <小说目录> --mode batch
  python preflight.py --project <小说目录> --mode change \
      --level T3 --old "你娘" --new "沈清霜" --source L4 --target L1 \
      --reason "..." --approval "主编" --evidence "42章"

退出码：0=通过；1=存在 warning；2=存在 critical（拦截）
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from governance import (check_hierarchy, check_batch, check_backfill_material,
                        check_subline_convergence, check_volume_continuity,
                        check_change, radiate, report, suggest_replan,
                        check_card_completeness, extract_node_protection,
                        find_residue, audit_routing,
                        check_hook_rotation, check_emotion_arc)  # noqa: E402
from graph_plan import analyze as graph_analyze, report as graph_report  # noqa: E402
from symbolic import check_all as symbolic_check  # noqa: E402


def _exit_by_findings(findings):
    """统一退出码契约：0 通过 / 1 警告 / 2 拦截（FROZEN 第七节）。"""
    from report import normalize_finding, exit_code
    norm = [normalize_finding(f) for f in findings]
    sys.exit(exit_code(norm, warning_as_error=True))


def _find(base, names):
    """在项目目录递归找文件：先精确名，再按「编号前缀 + 类型词」通配。

    通配用于兼容章号范围变更（如 03_章卡_第1-30章.md → 03_章卡_第1-80章.md）。
    """
    all_files = []
    for root, _, files in os.walk(base):
        all_files += [os.path.join(root, f) for f in files]
    for name in names:
        for fp in all_files:
            if os.path.basename(fp) == name:
                return fp
    for name in names:
        parts = os.path.basename(name).replace(".md", "").split("_")
        if len(parts) < 2:
            continue
        prefix, kind = parts[0], parts[1]
        for fp in sorted(all_files):
            b = os.path.basename(fp)
            if b.endswith(".md") and b.startswith(prefix + "_") and kind in b:
                return fp
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True, help="小说项目根目录（含 00_创作总案.md 等）")
    ap.add_argument("--mode", choices=["openbook", "batch", "change", "trace",
                                       "graph", "symbolic", "voice", "routing"], default="openbook")
    ap.add_argument("--card", help="章卡文件路径（batch 模式可自动探测）")
    ap.add_argument("--volume", help="卷纲文件路径（batch 模式可自动探测）")
    ap.add_argument("--level", choices=["T0", "T1", "T2", "T3"], help="变更级别")
    ap.add_argument("--old", help="旧值（用于回溯扫描）")
    ap.add_argument("--new", help="新值")
    ap.add_argument("--source", default="L4", help="发起层（L0—L4/T/R）")
    ap.add_argument("--target", default="L1", help="被改层（L0—L4/T/R）")
    ap.add_argument("--reason", default="", help="变更原因")
    ap.add_argument("--approval", default="", help="审批人（T2/T3 必填）")
    ap.add_argument("--evidence", default="", help="证据链（T2/T3 必填）")
    ap.add_argument("--chapter-no", type=int, default=0, help="symbolic：只检查到该章")
    ap.add_argument("--out", help="报告输出路径（默认写到项目根目录）")
    args = ap.parse_args()

    base = os.path.abspath(args.project)
    findings = []
    verdict = None
    hits = []

    if args.mode == "openbook":
        findings += check_hierarchy(base)
        card = args.card or _find(base, ["03_章卡_第1-30章.md", "章卡.md"])
        vol = args.volume or _find(base, ["02_卷纲_第一卷.md", "卷纲.md"])
        plan = _find(base, ["00_创作总案.md"])
        if card and vol:
            findings += check_batch(base, card, vol, plan)
        review = _find(base, ["01_卷一复盘.md", "卷一复盘.md"])
        if review:
            findings += check_backfill_material(base, review)
        if card:
            findings += check_card_completeness(base, card)
            findings += check_hook_rotation(base, card)
            findings += check_emotion_arc(base, card)
        findings += check_subline_convergence(base, plan)
        volume_files = [os.path.join(root, f) for root, _, files in os.walk(base)
                        for f in files if "卷纲" in f and f.endswith(".md")]
        findings += check_volume_continuity(base, volume_files)
        nodes = extract_node_protection(base, plan)
        if nodes:
            print("自动提取节点保护 %d 条（来自总案/卷纲，非人工填栏位）：" % len(nodes))
            for n in nodes:
                print("  [%s] 「%s」计划 %s" % (
                    n["scope"], n["node"][:18], n["planned"] or "未定章号"))
            print()
        suggestions = suggest_replan(base, findings)
        if suggestions:
            print("动态重规划建议（T0/T1 局部，规则自动生成）：")
            for s in suggestions:
                print("  [%s] %s" % (s["级别"], s["建议"]))
            print("  （建议不自动执行；T2/T3 全局变更仍走变更门禁）\n")

    elif args.mode == "batch":
        card = args.card or _find(base, ["03_章卡_第1-30章.md", "章卡.md"])
        vol = args.volume or _find(base, ["02_卷纲_第一卷.md", "卷纲.md"])
        plan = _find(base, ["00_创作总案.md"])
        if not card:
            findings.append({"gate": "批次对齐", "severity": "warning",
                             "title": "未找到章卡文件", "detail": "请用 --card 指定", "evidence": base})
        else:
            findings += check_batch(base, card, vol, plan)
        review = _find(base, ["01_卷一复盘.md"])
        if review:
            findings += check_backfill_material(base, review)
        if card:
            findings += check_card_completeness(base, card)
        nodes = extract_node_protection(base, plan)
        if nodes:
            print("自动提取节点保护 %d 条（来自总案/卷纲，非人工填栏位）：" % len(nodes))
            for n in nodes:
                print("  [%s] 「%s」计划 %s" % (n["scope"], n["node"][:18], n["planned"] or "未定章号"))
            print()
            findings.append({"gate": "节点保护", "severity": "info",
                             "title": "已自动提取 %d 条终局节点（无需手填⑪）" % len(nodes),
                             "detail": "章节出现这些节点时将与规划章号比对",
                             "evidence": "、".join(n["node"][:10] for n in nodes[:4])})
        suggestions = suggest_replan(base, findings)
        if suggestions:
            print("动态重规划建议（T0/T1 局部，规则自动生成）：")
            for s in suggestions:
                print("  [%s] %s" % (s["级别"], s["建议"]))
            print("  （建议不自动执行；T2/T3 全局变更仍走变更门禁）\n")

    elif args.mode == "change":
        if not args.level:
            ap.error("change 模式必须指定 --level")
        findings, verdict, hits = check_change(
            base, args.level, args.old or "", args.new or "", args.reason,
            args.approval, args.evidence, args.source, args.target)

    elif args.mode == "graph":
        fs, stats = graph_analyze(base)
        text = graph_report(fs, stats)
        out = args.out or os.path.join(base, "preflight_graph.md")
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(text)
        print("报告：%s" % out)
        _exit_by_findings(fs)

    elif args.mode == "symbolic":
        from ledger import Ledger
        led_dir = os.path.join(base, "04_台账")
        if not os.path.isdir(led_dir):
            print("❌ 缺少台账目录：%s（请先运行 init_project.py）" % led_dir)
            sys.exit(1)
        body_dir = os.path.join(base, "03_正文")
        if not os.path.isdir(body_dir):
            body_dir = ""
        fs = symbolic_check(Ledger(led_dir), args.chapter_no, body_dir=body_dir)
        findings = fs
        title = "符号推理矛盾检查"
        text = report(findings, title)
        out = args.out or os.path.join(base, "preflight_symbolic.md")
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(text)
        print("报告：%s" % out)
        _exit_by_findings(findings)

    elif args.mode == "voice":
        from ledger import Ledger
        from voice import analyze as voice_analyze
        led_dir = os.path.join(base, "04_台账")
        if not os.path.isdir(led_dir):
            print("❌ 缺少台账目录：%s（请先运行 init_project.py）" % led_dir)
            sys.exit(1)
        body_dir = os.path.join(base, "03_正文")
        if not os.path.isdir(body_dir):
            print("需要 03_正文 目录")
            sys.exit(1)
        names = [r.get("姓名", "") for r in Ledger(led_dir).load("character") if r.get("姓名")]
        if not names:
            # 无台账时从「X说/道」模式提取说话人，能力不因缺台账而失效
            from voice import extract_speakers
            names = extract_speakers(body_dir)
            print("（无 character 台账，从对白提取说话人 %d 个：%s）" % (
                len(names), "、".join(names[:8])))
        profiles, vfs = voice_analyze(body_dir, names)
        print("对白归属 %d 人 ｜ 发现 %d 条" % (len(profiles), len(vfs)))
        for who, p in sorted(profiles.items(), key=lambda x: -x[1]["lines"])[:10]:
            print("  %-6s %3d 句 均长 %.1f 高频 %s" % (
                who, p["lines"], p["avg_len"], "/".join(p["top"][:3])))
        for x in vfs:
            if x["severity"] != "info":
                print("  [%s] %s" % (x["severity"], x["title"]))
        out = args.out or os.path.join(base, "preflight_voice.md")
        with open(out, "w", encoding="utf-8") as fh:
            fh.write("# 对白声音指纹\n\n")
            for who, p in sorted(profiles.items(), key=lambda x: -x[1]["lines"]):
                fh.write("- %s：%d 句，均长 %.1f，高频 %s\n" % (
                    who, p["lines"], p["avg_len"], "/".join(p["top"][:3])))
            for x in vfs:
                fh.write("\n[%s] %s\n%s\n" % (x["severity"], x["title"], x["detail"]))
        print("报告：%s" % out)
        _exit_by_findings(vfs)

    elif args.mode == "routing":
        import json as _json
        cfg = _json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))
        try:
            from rules_loader import merge_config
            led_dir = os.path.join(base, "04_台账")
            cfg = merge_config(cfg, led_dir if os.path.isdir(led_dir) else "")
        except ImportError:
            pass
        rows, rfs = audit_routing(base, cfg)
        print("%-4s %-34s %-8s %s" % ("组", "关键词", "状态", "激活"))
        for r in rows:
            print("%2d   %-34s %-8s %s" % (
                r["idx"], "/".join(r["keys"])[:32], r["status"], r["activate"]))
        print()
        for f in rfs:
            print("  [%s] %s" % (f["severity"], f["title"]))
        # 级别标记必须与退出码同源：统一走 governance.report()，不再手写
        # "[warning]" 文本，否则报告看不出警告而进程却按 warning 退出 1。
        detail = ["| 组 | 关键词 | 状态 | 激活 |", "|---|---|---|---|"]
        for r in rows:
            detail.append("| %d | %s | %s | %s |" % (
                r["idx"], "/".join(r["keys"]), r["status"], "、".join(r["activate"])))
        text = report(rfs, "路由可达性审计")
        text += "\n## 路由命中明细\n\n" + "\n".join(detail) + "\n"
        out = args.out or os.path.join(base, "preflight_routing.md")
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(text)
        print("报告：%s" % out)
        _exit_by_findings(rfs)

    elif args.mode == "trace":
        old = args.old or ""
        hits = radiate(base, old)
        print("辐射同步：旧值「%s」精确命中 %d 处" % (old, len(hits)))
        for h in hits[:50]:
            print("  %s %s:%d %s" % (h["layer"], h["file"], h["line"], h["text"]))

        # 同义改写旧值自动候选：不再要求人工补旧值（FROZEN 第十四节第 6 条）
        try:
            from auto_boundary import expand_radiate_values
            ledger_dir = os.path.join(base, "04_台账")
            if not os.path.isdir(ledger_dir):
                alt = [p for p in (
                    os.path.join(base, "ledger"), os.path.join(base, "台账"))
                    if os.path.isdir(p)]
                ledger_dir = alt[0] if alt else None
            cands = expand_radiate_values(old, ledger_dir)[1:]  # 去掉原值本身
        except (ImportError, OSError, ValueError, TypeError) as ex:
            cands = []
            print("\n[提示] 同义候选生成失败：%s（不阻断精确匹配）" % ex)
        if cands:
            print("\n同义改写候选旧值（自动生成，共 %d 个——确认后按这些再 scan）：" % len(cands))
            seen_files = {(h["file"], h["line"]) for h in hits}
            extra = 0
            for c in cands:
                chits = [x for x in radiate(base, c)
                         if (x["file"], x["line"]) not in seen_files]
                if chits:
                    extra += len(chits)
                    print("  「%s」→ 另命中 %d 处：" % (c, len(chits)))
                    for h in chits[:6]:
                        print("     %s %s:%d %s" % (
                            h["layer"], h["file"], h["line"], h["text"]))
                        seen_files.add((h["file"], h["line"]))
            if not extra:
                print("  候选均未命中新位置（原值已覆盖全部引用）")
        else:
            print("\n同义改写候选：无（旧值过短或词库未覆盖；可手工指定 --old）")

        if args.new:
            res = find_residue(base, old, args.new)
            if res:
                print("\n近似残留（编辑距离，可能是错字/字序）：")
                for h in res[:20]:
                    print("  %s %s:%d 「%s」sim=%.2f" % (
                        h["layer"], h["file"], h["line"], h["seg"], h["sim"]))
            else:
                print("\n近似残留：无（形近已排除；语义同义见上方自动候选）")

    if args.mode != "trace":
        title = {"openbook": "开书事前控制报告", "batch": "批次事前控制报告",
                 "change": "变更门禁报告"}[args.mode]
        text = report(findings, title)
        if verdict:
            text += "\n**裁决：%s**\n" % verdict
        if hits:
            text += "\n辐射范围（%d 处，前 20 条）：\n\n" % len(hits)
            for h in hits[:20]:
                text += "- %s %s:%d\n" % (h["layer"], h["file"], h["line"])
        out = args.out or os.path.join(base, "preflight_%s.md" % args.mode)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(text)
        print("报告：%s" % out)
        n_crit = sum(1 for x in findings if x["severity"] == "critical")
        n_warn = sum(1 for x in findings if x["severity"] == "warning")
        print("结论：%s（critical %d / warning %d）" % (
            "拦截" if n_crit else ("警告" if n_warn else "通过"), n_crit, n_warn))
        from report import exit_code
        sys.exit(exit_code(findings, warning_as_error=True))


if __name__ == "__main__":
    main()
