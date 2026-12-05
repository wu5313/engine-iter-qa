# -*- coding: utf-8 -*-
"""report.py — 质检报告合并器
各专家 findings（JSON）→ 《本章质检报告》（Markdown）→ 拦截判定
拦截规则：存在 severity=critical 的发现 → hold=True（CLI 退出码 2）
"""
SEV_ORDER = ["critical", "warning", "info"]
SEV_ZH = {"critical": "🔴 拦截", "warning": "🟡 警告", "info": "🔵 信息"}


def _cell(value):
    """Markdown 表格单元格转义：证据原文含竖线/换行不得撑破四列表格。"""
    # 反斜杠本身不撑破 Markdown 表格，转义成 &#92; 反而破坏路径可读性
    # 与幂等归一化（两次不同 --out 的路径无法对齐）。只转义真正有列语义的竖线。
    return (str(value if value is not None else "")
            .replace("&", "&amp;").replace("|", "&#124;")
            .replace("\r", " ").replace("\n", "<br>"))


def normalize_finding(f, default_expert="GOV"):
    """把任意来源的 finding 补齐为标准结构。

    系统里有四个 finding 产出方，字段各不相同：
    - experts.Finding.to_dict → expert/severity/title/detail/evidence
    - governance.G()          → gate/severity/title/detail/evidence（无 expert）
    - symbolic / graph_plan   → severity/title/detail/evidence（无 expert、无 gate）
    - repetition              → 视情况只有 severity/title

    下游若直接索引 f["expert"] 或 f["severity"]，缺字段就会让整条流水线崩掉
    （已发生过一次 KeyError 退出）。统一在入口规范化，比在每个消费点写容错可靠。
    """
    if not isinstance(f, dict):
        return {"expert": default_expert, "severity": "info",
                "title": str(f), "detail": "", "evidence": ""}
    sev = f.get("severity") or "info"
    if sev not in SEV_ORDER:
        sev = "info"        # 未知级别按信息处理，避免排序与拦截判定出错
    return {
        "expert": f.get("expert") or f.get("gate") or default_expert,
        "severity": sev,
        "title": f.get("title") or "（未命名发现）",
        "detail": f.get("detail") or "",
        "evidence": f.get("evidence") or "",
    }


def exit_code(findings, incomplete=False, error=False, warning_as_error=False):
    """全引擎唯一的 findings→退出码映射：0=通过 1=错误/警告 2=拦截/检测不完整。

    入参统一走 normalize_finding，接受 dict/非 dict/gate 字段三种来源，
    避免某个 CLI 传原始 finding 时 `f.get` 崩掉或把 gate 级别当 info。
    """
    if error:
        return 1
    norm = [normalize_finding(f) for f in (findings or [])]
    if incomplete or any(f["severity"] == "critical" for f in norm):
        return 2
    if warning_as_error and any(f["severity"] == "warning" for f in norm):
        return 1
    return 0


def _active_experts(active_experts):
    """声明激活清单去重，保留顺序；空值按空清单处理。"""
    out = []
    for x in (active_experts or []):
        x = str(x)
        if x and x not in out:
            out.append(x)
    return out


def incomplete_detail(findings, active_experts=None):
    """C101-ITER / P0-4：检测不完整判定与诊断分母（单一真相源）。

    llm.enhance 的 _err 契约是「任一专家执行异常即结论不可作为放行依据」，
    因此 verdict 只看是否存在『专家执行异常』，不再用 len(errs)*2 比例淹没单点
    故障。分母仍机械计算并写入报告：优先取调用方传入的 active 声明清单（含
    激活但零发现的专家），未传时才兼容旧口径从 findings 反推。
    """
    norm = [normalize_finding(f) for f in (findings or [])]
    errs = [f for f in norm if "专家执行异常" in f["title"]]
    error_experts = list(dict.fromkeys(f["expert"] for f in errs))
    if active_experts is None:
        active = []
        covered = {f["expert"] for f in norm
                   if not f["expert"].startswith(("GOV", "NODE"))}
    else:
        active = _active_experts(active_experts)
        # 异常专家可能不在 active（注册表缺失注入），也必须计入分母
        covered = set(active) | set(error_experts)
    return {
        "incomplete": bool(errs),
        "errors": len(errs),
        "error_experts": error_experts,
        "denominator": len(covered),
        "covered": sorted(covered),
        "active": active,
    }


def incomplete_from_findings(findings, active_experts=None):
    """兼容旧调用的布尔包装；判定口径与 incomplete_detail 完全一致。"""
    return incomplete_detail(findings, active_experts)["incomplete"]


def merge(findings, chapter_no, route_log, gen_expert, dry_run,
          active_experts=None):
    order = {s: i for i, s in enumerate(SEV_ORDER)}
    findings = [normalize_finding(f) for f in findings]
    findings.sort(key=lambda f: (order.get(f["severity"], 9), f["expert"]))
    hold = any(f["severity"] == "critical" for f in findings)

    # 检测完整性保护：任一专家执行异常时，「无拦截」不等于「没问题」，
    # 而是「没查」。此时结论必须是「检测不完整」而不是「通过」。
    # C101-ITER / P0-4：分母取 active 声明清单，零发现专家同样计入。
    detail = incomplete_detail(findings, active_experts)
    incomplete = detail["incomplete"]
    errs = [f for f in findings if "专家执行异常" in f["title"]]
    if incomplete:
        hold = True      # 没查完就不能放行，即使没有 critical

    lines = ["# 本章质检报告 · 第 %d 章" % chapter_no, ""]
    lines.append("- 生成时间：自动流水线 ｜ dry-run：%s" % ("是" if dry_run else "否"))
    # route_log 兼容两种格式：旧版是关键词列表，新版是 {when_contains,source,...}
    def _rule_desc(g):
        if isinstance(g, dict):
            keys = g.get("when_contains") or []
            src = {"outline": "章纲", "body": "正文", "both": "章纲+正文"}.get(g.get("source"), "")
            return "/".join(keys[:2]) + ("[%s]" % src if src else "")
        return "/".join(g[:2]) if isinstance(g, (list, tuple)) else str(g)

    route_desc = "、".join(_rule_desc(g) for g in route_log) if route_log else "（无关键词命中）"
    lines.append("- 基线专家：每章必跑 ｜ 路由命中：%s ｜ 生成专家：%s" % (
        route_desc, gen_expert or "未路由"))
    if incomplete:
        verdict = ("**⚠ 检测不完整（%d 个专家执行异常 / 激活分母 %d，"
                   "结论不可作为发布依据）**"
                   % (detail["errors"], detail["denominator"]))
    elif hold:
        verdict = "**⛔ 暂缓发布（存在拦截项）**"
    else:
        verdict = "✅ 通过"
    lines.append("- 发现总数：%d ｜ 拦截项：%d ｜ 结论：%s" % (
        len(findings), sum(1 for f in findings if f["severity"] == "critical"), verdict))
    lines.append("")
    lines.append("| 级别 | 专家 | 发现 | 证据 |")
    lines.append("|---|---|---|---|")
    for f in findings:
        lines.append("| %s | %s | %s%s | %s |" % (
            SEV_ZH.get(f["severity"], _cell(f["severity"])), _cell(f["expert"]),
            _cell(f["title"]), ("；" + _cell(f["detail"])) if f.get("detail") else "",
            _cell(f.get("evidence", ""))))
    if not findings:
        lines.append("| — | — | 无发现 | — |")
    lines.append("")
    return "\n".join(lines), hold
