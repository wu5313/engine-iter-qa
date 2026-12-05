# -*- coding: utf-8 -*-
"""context_pack.py — T13 上下文包生成器（三层记忆 L0+L1+L2 装配）

设计要点：
1. 缓存友好排列：稳定前缀（名词表/禁词表/状态已知条目）置于最前，动态内容在后
   ——Prompt Caching 按"前缀命中"计费，稳定段在前才能命中缓存（输入成本降 50-90%）；
2. 可见性过滤（剧透锁）：hidden 条目与伏笔谜底永不进入生成上下文；
3. 注入预算：各节设上限，防上下文爆炸（长篇常量化目标 ≤ 8 万字符/章）。

人物卡/群像席位/CP 状态稳定段 + 成长与席位欠账动态段；
字段级剧透锁（作者私藏过往、CP 下一阶段标志、成长终点永不注入）；
修正节预算键与实际标题不匹配的既有缺陷（原 BUDGET 形同虚设）。

按章纲出场人物过滤（inject_mode=relevant）+ 名词表人物类去重。
理由：实测 20 人全量注入占上下文 57%，其中大部分本章不出场；稳定段逐章零变化。
"""
import os
import json
import re

# 节注入预算（字符），超出截断并标记。键必须与 add() 传入的 title 完全一致。
BUDGET = {
    "全书纲": 6000,
    "本卷卷纲/摘要": 5000,
    "章摘要": 400,      # 兼容旧键；实际标题见下方"第 N 章摘要"
    "名词表（T11，防漂移，已过滤剧透）": 6000,
    "名词表（T11，防漂移）": 6000,       # 旧键保留
    "状态追踪（T10，已过滤剧透）": 3000,
    "状态追踪（T10）": 3000,             # 旧键保留
    "叙事状态（NstAgent 三栏，chapter-safe）": 2500,
    "伏笔到期提醒（T8，表层提示/无谜底）": 2500,
    "伏笔到期提醒（T8）": 2500,          # 旧键保留
    "禁词表（T14 子集）": 500,
    "本章章纲（T6）": 800,
    # ---- 人物段 ----
    "人物卡（T4/T15，已过滤剧透）": 10000,
    "群像席位（T16）": 4500,
    "CP关系（T17，已过滤剧透）": 2500,
    "人物线提醒（T15/T16/T17）": 2000,
    "相关前文定位（三路检索，章号<本章）": 2500,
    "相关前文定位（检索未执行）": 500,
}

# 总预算不足时的裁剪顺序（越靠前越先裁）；本章章纲永不裁剪
TRIM_ORDER = ["章摘要", "本卷卷纲/摘要", "全书纲", "伏笔到期提醒", "人物线提醒",
              "群像席位", "CP关系", "人物卡", "叙事状态", "状态追踪", "名词表", "禁词表"]


def _title_key(title):
    """把'第 7 章摘要'归一到'章摘要'，其余按节名前缀匹配预算键。"""
    if title.startswith("第 ") and title.endswith(" 章摘要"):
        return "章摘要"
    if title in BUDGET:
        return title
    for k in BUDGET:
        if k in title:
            return k
    return title


def _shrink(text, limit):
    """JSON 数组按行裁剪（保住合法 JSON）；普通文本按字符裁剪。"""
    if not limit or len(text) <= limit:
        return text
    stripped = text.strip()
    if stripped.startswith("["):
        try:
            rows = json.loads(stripped)
            if isinstance(rows, list):
                keep = []
                for row in rows:
                    cand = keep + [row]
                    if len(json.dumps(cand, ensure_ascii=False, indent=1)) > max(120, limit - 120):
                        break
                    keep = cand
                cut = len(rows) - len(keep)
                if cut:
                    keep.append("[超出节预算，其余 %d 行已省略；请检查台账臃肿]" % cut)
                return json.dumps(keep, ensure_ascii=False, indent=1)
        except (ValueError, TypeError):
            pass
    return text[:limit] + "\n…[超出节预算截断 %d/%d 字符，请检查臃肿]" % (len(text), limit)


def _clip(text, label):
    return _shrink(text, BUDGET.get(_title_key(label)))


def _rows(led, name, for_generation):
    """生成态走剧透锁；检查态（for_generation=False）取原始台账。"""
    return led.visible_rows(name, for_generation=True) if for_generation else led.load(name)


def _parse_cast_from_outline(outline_text):
    """从 T6 章纲「⑧ 出场人物」解析白名单。支持顿号/逗号/斜杠分隔。"""
    if not outline_text:
        return set()
    m = re.search(r"出场人物[^\n：:]*[：:]\s*([^\n]+)", outline_text)
    if not m:
        return set()
    raw = m.group(1)
    names = re.split(r"[、，,／/；;]", raw)
    return set(x.strip() for x in names if 1 <= len(x.strip()) <= 8)


def _scan_cast_from_body(body, characters, limit=500, ledger=None, all_chars=None):
    """兜底：从正文扫描已登记人物。仅在章纲无出场人物字段时使用。

    limit 语义：>0 只扫前 N 字；<=0 表示扫全文。
    早期固定 500 字，只覆盖典型章的 25%——人物在后半章出场时人物卡不会被注入，
    生成时容易写崩人设。全文扫描只是字符串包含检查，成本可忽略，故默认走全文。
    """
    if not body:
        return set()
    head = body[:limit] if (limit and limit > 0) else body
    if ledger is not None:
        try:
            hits = ledger.entities_in(head)
            if hits:
                name_to_row = {r.get("姓名"): r for r in (all_chars or [])}
                out = set()
                for rid, info in hits.items():
                    nm = info.get("name", "")
                    if nm in name_to_row:
                        out.add(nm)
                if out:
                    return out
        except (AttributeError, TypeError, ValueError):
            pass
    return set(name for name in characters if name and name in head)


def _filter_character_rows(rows, cast, absent_fields):
    """出场角色保留全卡；未出场角色降维为索引行，保住姓名识别但不喂细节。"""
    if not cast:
        return rows
    full, brief = [], []
    for r in rows:
        name = r.get("姓名", "")
        if name in cast:
            full.append(r)
        else:
            brief.append({k: r.get(k, "") for k in absent_fields if k in r})
    return full + brief


def _trim_total(pack, cap):
    """总注入预算：超限时按 TRIM_ORDER 从低价值节开始裁剪，保住本章章纲。"""
    size = sum(len(s["text"]) for s in pack["sections"])
    if size <= cap:
        return
    for key in TRIM_ORDER:
        if size <= cap:
            break
        for s in pack["sections"]:
            if size <= cap:
                break
            if key not in s["title"]:
                continue
            over = size - cap
            if len(s["text"]) > over + 40:
                new_text = _shrink(s["text"], len(s["text"]) - over)
                size -= len(s["text"]) - len(new_text)
                s["text"] = new_text
            else:
                size -= len(s["text"])
                s["text"] = "[超出总预算，本节已移除]"


def build_pack(cfg, ledger, paths, chapter_no, outline_text, for_generation=True, body=None,
               retrieval_hits=None, retrieval_meta=None):
    """paths: dict(bg=全书纲路径, vol=卷纲/摘要路径, summaries=章摘要目录)

    排序策略（缓存友好）：稳定段（名词表/禁词/状态/人物卡/群像/CP）在前，
    半稳定段（全书纲/卷纲/摘要）居中，纯动态段（本章章纲/到期提醒/欠账）在后。

    body: 本章正文（可选）。inject_mode=relevant 且章纲无出场人物字段时，
          从正文前 N 字扫描人名兜底。
    """
    pack = {"chapter_no": chapter_no, "for_generation": for_generation, "sections": []}

    def add(title, text, src, stable=False):
        if not text:
            return
        pack["sections"].append({"title": title, "src": src,
                                 "stable": stable, "text": _clip(text, title)})

    ctx_cfg = cfg.get("context", {})
    mode = ctx_cfg.get("inject_mode", "full")
    all_chars = _rows(ledger, "character", for_generation)
    naming_rows = _rows(ledger, "naming", for_generation)
    cast = set()
    if mode == "relevant":
        cast = _parse_cast_from_outline(outline_text)
        if not cast and ctx_cfg.get("fallback_body_scan", True) and body:
            # 两表都是已登记事实，合并去重后扫描，堵住「名词表有人、人物卡没人」的漏
            scan_names = [r.get("姓名", "") for r in all_chars]
            scan_names += [r.get("正名", "") for r in naming_rows
                           if r.get("类别") == "人物"]
            cast = _scan_cast_from_body(
                body, list(dict.fromkeys(n for n in scan_names if n)),
                ctx_cfg.get("body_scan_chars", 500),
                ledger=ledger, all_chars=all_chars)
        if cast:
            pack["cast"] = sorted(cast)   # 记录本章判定结果，便于审计

    # ===== 稳定段（缓存命中区，靠前）=====
    if mode == "relevant" and ctx_cfg.get("dedup_naming_category", True):
        # 人物类与人物卡重复：剔除后人物身份由人物卡单一来源提供
        naming_rows = [r for r in naming_rows if r.get("类别") != "人物"]
    add("名词表（T11，防漂移，已过滤剧透）",
        json.dumps(naming_rows, ensure_ascii=False, indent=1),
        "ledger/naming.csv", stable=True)
    add("禁词表（T14 子集）",
        json.dumps(cfg.get("quality_rules", {}).get("ban_words", {}), ensure_ascii=False),
        "config.json", stable=True)
    add("状态追踪（T10，已过滤剧透）",
        json.dumps(_rows(ledger, "state", for_generation), ensure_ascii=False, indent=1),
        "ledger/state.csv", stable=True)
    # NstAgent 三栏状态：文件存在才注入，chapter-safe 过滤在模块内完成。
    try:
        import narrative_state
        add("叙事状态（NstAgent 三栏，chapter-safe）",
            narrative_state.build_context_section(getattr(ledger, "base", ""),
                                                  chapter_no),
            "ledger/narrative_state.json", stable=False)
    except (ImportError, OSError, ValueError):
        pass
    # 人物三表进入稳定前缀区——人物档案逐章复用，是 Prompt Caching 的最佳命中对象
    char_rows = all_chars
    ensemble_rows = _rows(ledger, "ensemble", for_generation)
    if mode == "relevant" and cast:
        absent = ctx_cfg.get("absent_character_fields", ["姓名", "核心标签", "席位等级"])
        char_rows = _filter_character_rows(all_chars, cast, absent)
        # 群像席位同样过滤：未出场角色只留角色名与功能席位
        ensemble_rows = [r if r.get("角色") in cast else
                         {k: r.get(k, "") for k in ("角色", "功能席位") if k in r}
                         for r in ensemble_rows]
    add("人物卡（T4/T15，已过滤剧透）",
        json.dumps(char_rows, ensure_ascii=False, indent=1),
        "ledger/character.csv", stable=True)
    add("群像席位（T16）",
        json.dumps(ensemble_rows, ensure_ascii=False, indent=1),
        "ledger/ensemble.csv", stable=True)
    add("CP关系（T17，已过滤剧透）",
        json.dumps(_rows(ledger, "cp", for_generation), ensure_ascii=False, indent=1),
        "ledger/cp.csv", stable=True)

    # ===== 半稳定段 =====
    for key, label in [("bg", "全书纲"), ("vol", "本卷卷纲/摘要")]:
        fp = paths.get(key)
        if fp and os.path.exists(fp):
            add(label, open(fp, encoding="utf-8").read()[:6000], fp)

    # 相邻章摘要（L1）
    sd = paths.get("summaries")
    if sd and os.path.isdir(sd):
        for d in (-3, -2, -1):
            fp = os.path.join(sd, "C%03d.json" % (chapter_no + d))
            if os.path.exists(fp):
                try:
                    with open(fp, encoding="utf-8") as f:
                        s = json.load(f)
                    add("第 %d 章摘要" % (chapter_no + d),
                        json.dumps(s, ensure_ascii=False), fp)
                except (OSError, ValueError) as ex:
                    # 读不了就显式记入上下文，不能静默少一节还让调用方以为装配完整
                    add("第 %d 章摘要（读取失败）" % (chapter_no + d),
                        "无法读取 %s：%s；该摘要未纳入本次上下文" % (fp, ex), fp)

    # ===== 动态段（缓存末尾）=====
    if for_generation:
        # 剧透锁：伏笔只给表层提示，谜底永不出现在生成上下文
        due, overdue = ledger.foreshadow_due(chapter_no)
        vis_rows = ledger.visible_rows("foreshadow", for_generation=True)
        keep = [r for r in vis_rows if r["编号"] in
                {x["编号"] for x in due} | {x["编号"] for x in overdue}]
        if keep or due or overdue:
            # 二次清洗：due/overdue 为原始台账行（含谜底），只保留安全字段
            def _safe(rows):
                out = []
                for r in rows:
                    hidden = (r.get("可见性") or "").strip() in ("hidden", "meta")
                    out.append({
                        "编号": r.get("编号"),
                        "表层提示": "(隐藏伏笔，内容已脱敏)" if hidden else
                                   (r.get("表层提示") or "(表层提示未填写)"),
                        "计划回收章": r.get("计划回收章"),
                    })
                return out
            safe = _safe
            add("伏笔到期提醒（T8，表层提示/无谜底）",
                json.dumps({"到期": safe(due), "超期": safe(overdue), "活跃伏笔(表层)": keep},
                           ensure_ascii=False, indent=1), "ledger/foreshadow.csv")
        # 人物线提醒——只给"该做什么"，不给"答案是什么"
        reminders = {}
        pending = ledger.growth_pending(chapter_no)
        if pending:
            reminders["成长线待推进"] = [{"角色": r.get("角色"), "当前阶段": r.get("当前阶段"),
                                          "起点状态": r.get("起点状态")} for r in pending]
        debts = ledger.character_debt(chapter_no)
        if debts:
            reminders["记忆点欠账"] = [{"角色": r.get("姓名"), "欠章数": gap}
                                      for r, gap in debts]
        cast = ledger.ensemble_overdue(chapter_no)
        if cast:
            reminders["群像席位欠账"] = [{"角色": r.get("角色"), "功能席位": r.get("功能席位"),
                                          "欠章数": gap} for r, gap in cast]
        cpdue, cpover = ledger.cp_due(chapter_no, cfg.get("quality_rules", {}).get("cp_due_window", 5))
        if cpdue or cpover:
            # 安全字段：只给关系编号与计划章，不给下一阶段标志（那是剧透）
            reminders["CP阶段临近"] = [{"关系编号": r.get("关系编号"), "计划章": r.get("允许下一阶段章")}
                                      for r in cpdue + cpover]
        if reminders:
            add("人物线提醒（T15/T16/T17）",
                json.dumps(reminders, ensure_ascii=False, indent=1), "ledger/character,ensemble,cp,growth")
    # A/2.1 三路检索命中节：只给候选原文定位，不给正文全文（避免上下文膨胀）。
    # 由 run_pipeline 传入，已做 chapter-safe（章号 < 当前章），不会剧透。
    if for_generation and retrieval_hits:
        lines = []
        for h in retrieval_hits[:8]:
            ch = h.get("chapter", 0)
            hp = os.path.join(paths.get("body_dir", ""),
                              "第%04d章" % ch) if paths.get("body_dir") else ""
            kinds = "/".join(h.get("match_kind", [])) or h.get("route", "")
            # RRF 融合后来源记在 route_scores 的键里（bm25/vector/graph）
            routes = h.get("route_scores") or {}
            if routes:
                kinds = kinds or "+".join(sorted(routes))
            lines.append({
                "章号": ch,
                "文件": h.get("file", ""),
                "命中来源": kinds or "未知",
                "RRF分": h.get("rrf_score") or h.get("score"),
                "文件路径提示": hp,
            })
        add("相关前文定位（三路检索，章号<本章）",
            json.dumps({"命中": lines,
                        "检索状态": retrieval_meta or {},
                        "提示": "仅为候选定位；确定性事实以台账为准，语义判定由会话完成。"},
                       ensure_ascii=False, indent=1),
            "hybrid_retrieval", stable=False)
    elif for_generation and retrieval_meta and retrieval_meta.get("status") == "error":
        # 检索失败必须显式进上下文，不能静默少一节让调用方以为装配完整
        add("相关前文定位（检索未执行）",
            "三路检索执行失败：%s；本次上下文不含历史召回。"
            % retrieval_meta.get("reason", "未知原因"),
            "hybrid_retrieval", stable=False)

    if outline_text:
        add("本章章纲（T6）", outline_text, "本章输入")

    # 总预算（config.quality_rules.inject_budget_chars）
    _trim_total(pack, cfg.get("quality_rules", {}).get("inject_budget_chars", 80000))
    return pack


def pack_to_text(pack):
    parts = ["# 上下文包 · 第 %d 章（for_generation=%s）" % (pack["chapter_no"], pack["for_generation"]), ""]
    stable = [s for s in pack["sections"] if s["stable"]]
    dynamic = [s for s in pack["sections"] if not s["stable"]]
    if stable:
        parts.append("<!-- 稳定前缀区：Prompt Caching 命中区，内容逐章复用勿改动顺序 -->")
    for s in stable:
        parts.append("## %s（来源：%s）" % (s["title"], s["src"]))
        parts.append(s["text"])
        parts.append("")
    if dynamic:
        parts.append("<!-- 动态区 -->")
    for s in dynamic:
        parts.append("## %s（来源：%s）" % (s["title"], s["src"]))
        parts.append(s["text"])
        parts.append("")
    return "\n".join(parts)
