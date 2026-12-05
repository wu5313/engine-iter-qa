# -*- coding: utf-8 -*-
"""governance.py — 事前控制门禁

解决的是 engine 原有的定位缺口：E1—E10 只做章级事后校验，规划层/生成层/变更层
没有门禁。本模块提供三道事前控制，全部只读扫描、零第三方依赖、不自动改文件。

三道门禁：
1. 层级契约：五层父子辐射，向下具体化合法，向上逆向需门禁；版本一致性检查。
2. 批次对齐：批次章卡不得提前消耗卷级终局节点；回补必须提供情节素材来源。
3. 变更分级：T0—T3 四级，T2/T3 强制证据链与审批，T3 默认禁止 + 全文回溯。

第一性原理：文档体系是约束的传递链。祖先定义不变量，后代只做具体化。
若子级可大面积改写父级，约束链断裂，体系退化为事后追认。
"""
import os
import re
import glob

# 五层定义：目录模式 + 中文名 + 是否可被调用方修改
LAYERS = {
    "L0": {"name": "创作总案", "patterns": ["00_创作总案.md"], "role": "定位/规模/命题/地基"},
    "L1": {"name": "设定圣经", "patterns": ["01_设定/*.md"], "role": "世界规则/硬设定/唯一事实源"},
    "L2": {"name": "总纲卷纲", "patterns": ["02_大纲/0[12]*.md"], "role": "卷章数/节点章号/爽点分布"},
    "L3": {"name": "章卡", "patterns": ["02_大纲/03_*.md", "*章卡*.md"], "role": "六要素/不许清单/字数分解"},
    "L4": {"name": "正文", "patterns": ["03_正文/*.md"], "role": "落地层/不产生新设定"},
    "T":  {"name": "台账", "patterns": ["04_台账/*.md", "*台账*.md"], "role": "派生记录/伏笔状态变更"},
    "R":  {"name": "复盘", "patterns": ["05_复盘/*.md", "*复盘*.md"], "role": "事后归因/不定义事实"},
}

RANK = {"L0": 0, "L1": 1, "L2": 2, "L3": 3, "L4": 4, "T": 5, "R": 5}

CHANGE_LEVELS = {
    "T0": {"name": "补充", "desc": "不否定已有事实，只填空白", "approval": False, "trace": False},
    "T1": {"name": "细化", "desc": "在父级边界内增加细节", "approval": False, "trace": False},
    "T2": {"name": "修正", "desc": "改正事实错误，须有证据链", "approval": True, "trace": True},
    "T3": {"name": "重设", "desc": "否定已确立的不变量，默认禁止", "approval": True, "trace": True},
}

# 终局节点关键词：出现在卷纲"第N章"行即视为卷级锚点
TERMINAL_WORDS = ("死", "陨落", "筑基", "突破", "灭门", "离乡", "卷末", "大高潮",
                  "结丹", "元婴", "飞升", "终局", "散剑", "决战")
# 否定式标记：「筑基未成」「爷爷未死」不是节点，只是说明该节点尚未发生
NEGATION = ("未", "不", "没", "尚未", "还没")
# 章卡中只有标题行与目标行描述本章事件；冲突/钩子行里的境界词是背景，不作节点
CARD_EVENT_PREFIX = ("### 第", "① 目标", "①目标")
# 与 outline_slice.CHAPTER_HEAD_RE 同口径：##/###/####、**粗体**、单 # 均可。
# 目标行不带章号时靠块归属，不能因缺章号整行丢弃。
CARD_BLOCK_RE = re.compile(r"^(?:#{1,4}\s*|\*\*\s*)?第\s*(\d+)\s*章[^\n]*$", re.M)

VERSION_RE = re.compile(r"v(\d+)\.(\d+)")


def _card_block_events(card_text):
    """按章块收集事件行（标题行 + ①目标行），解决目标行漏检。"""
    marks = list(CARD_BLOCK_RE.finditer(card_text))
    if not marks:
        return {1: [line.strip() for line in card_text.splitlines()
                    if line.strip().startswith(CARD_EVENT_PREFIX)]}
    out = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(card_text)
        seg = card_text[m.start():end].splitlines()
        events = [seg[0].strip()] if seg else []
        events += [line.strip() for line in seg[1:]
                   if line.strip().startswith(("① 目标", "①目标"))]
        out.setdefault(int(m.group(1)), []).extend(events)
    return out


def G(gate, severity, title, detail="", evidence=""):
    return {"gate": gate, "severity": severity, "title": title,
            "detail": detail, "evidence": evidence}


def _read(fp):
    try:
        return open(fp, encoding="utf-8-sig").read()
    except (OSError, UnicodeDecodeError):
        return ""


def _rel(fp, base):
    try:
        return os.path.relpath(fp, base).replace("\\", "/")
    except ValueError:
        return fp


def scan_project(base):
    """扫描项目目录，建立 {层: [(路径, 版本, 正文), ...]}。只读。"""
    out = {k: [] for k in LAYERS}
    seen = set()
    for code, meta in LAYERS.items():
        for pat in meta["patterns"]:
            for fp in glob.glob(os.path.join(base, pat)):
                if not os.path.isfile(fp) or fp in seen:
                    continue
                seen.add(fp)
                text = _read(fp)
                m = VERSION_RE.search(text[:400])
                ver = "v%s.%s" % m.groups() if m else ""
                out[code].append((fp, ver, text))
    return out


# ---------- 门禁一：层级契约 ----------
def check_hierarchy(base):
    """检查五层文档齐全性、版本一致性、同级冲突风险。"""
    f = []
    proj = scan_project(base)
    for code in ("L0", "L1", "L2", "L3", "L4"):
        if not proj[code]:
            f.append(G("层级契约", "warning", "%s %s 缺失" % (code, LAYERS[code]["name"]),
                       "五层辐射链不完整，下游将失去约束来源", base))
    versions = {}
    for code, files in proj.items():
        for fp, ver, _ in files:
            if ver:
                versions.setdefault(ver, []).append(_rel(fp, base))
    if len(versions) > 1:
        f.append(G("层级契约", "warning",
                   "发现 %d 个版本号并存：%s" % (len(versions), " / ".join(sorted(versions))),
                   "规划文件版本不一致时，模型可能同时读到互相矛盾的指令",
                   "; ".join("%s→%s" % (v, ",".join(ps[:2])) for v, ps in sorted(versions.items()))))
    # 同级一致性：同一层内同章号出现不同终局描述
    for code in ("L2", "L3"):
        chapter_nodes = {}
        for fp, _, text in proj[code]:
            for m in re.finditer(r"第\s*(\d+)\s*章[^\n]{0,40}", text):
                ch = int(m.group(1))
                seg = m.group(0)
                hits = [w for w in TERMINAL_WORDS if w in seg]
                if hits:
                    chapter_nodes.setdefault(ch, []).append((_rel(fp, base), hits))
        for ch, items in chapter_nodes.items():
            words = set(w for _, ws in items for w in ws)
            if len(items) > 1 and len(words) > 1:
                f.append(G("层级契约", "warning",
                           "第 %d 章在 %s 出现不同终局描述" % (ch, code),
                           "同一层对同一章的节点定义不一致，需人工裁决",
                           "; ".join("%s:%s" % (p, "/".join(ws)) for p, ws in items)))
    return f


# ---------- 门禁二：批次对齐 ----------
def _positive_hits(seg):
    """只取肯定式终局词：排除「筑基未成」「爷爷未死」这类否定说明。"""
    hits = []
    for w in TERMINAL_WORDS:
        for m in re.finditer(re.escape(w), seg):
            pre = seg[max(0, m.start() - 3):m.start()]
            post = seg[m.end():m.end() + 3]
            if any(n in pre or n in post for n in NEGATION):
                continue
            hits.append(w)
            break
    return hits


def extract_terminal_nodes(text):
    """从卷纲提取 {章号: [关键词]}，只认肯定式节点。"""
    nodes = {}
    for m in re.finditer(r"第\s*(\d+)\s*章[^\n]{0,60}", text):
        ch = int(m.group(1))
        seg = m.group(0)
        hits = _positive_hits(seg)
        if hits:
            nodes.setdefault(ch, set()).update(hits)
    return nodes


def check_batch(base, card_path, volume_path=None, plan_path=None):
    """批次章卡不得提前消耗卷级终局节点。

    plan_path 为 L0 总案：卷纲可能与总案版本不同步，
    此时以总案的否定式标注（「爷爷未死，筑基未成」）为红线。
    """
    f = []
    card_text = _read(card_path)
    if not card_text:
        return [G("批次对齐", "warning", "章卡文件为空或不可读", "", card_path)]
    card_chapters = _card_block_events(card_text)

    if volume_path and os.path.exists(volume_path):
        vol_text = _read(volume_path)
        if plan_path and os.path.exists(plan_path):
            plan_text = _read(plan_path)
            plan_ver = VERSION_RE.search(plan_text[:400])
            vol_ver = VERSION_RE.search(vol_text[:400])
            if plan_ver and vol_ver and plan_ver.group(0) != vol_ver.group(0):
                f.append(G("层级契约", "warning",
                           "总案 %s 与卷纲 %s 版本不同步" % (plan_ver.group(0), vol_ver.group(0)),
                           "高版本总案的节点修订可能未下传到卷纲/章卡",
                           "%s ↔ %s" % (_rel(plan_path, base), _rel(volume_path, base))))
            vol_text = plan_text + "\n" + vol_text  # 总案否定式标注参与红线提取
        nodes = extract_terminal_nodes(vol_text)
        # 卷章段上界：卷纲中"章范围 1—80"或"第 1—80 章"
        m = re.search(r"(?:章范围|第)\s*(\d+)\s*[—\-~至]\s*(\d+)\s*章", vol_text)
        vol_end = int(m.group(2)) if m else 0
        min_node = min(nodes) if nodes else 0
        # 卷纲明确标注「未X」的节点 = 该书卷级红线，章卡不得肯定式兑现
        forbidden = {}
        for line in vol_text.splitlines():
            marks = [(m.start(), int(m.group(1)))
                     for m in re.finditer(r"第\s*(\d+)\s*章", line)]
            if not marks:
                continue
            for w in TERMINAL_WORDS:
                negs = [m.start() for m in re.finditer(
                    re.escape(w) + r"\s*(?:未|不成|未成|没)|(?:未|没)\s*" + re.escape(w), line)]
                for pos in negs:
                    # 一行多章号时，红线归给否定词之前最近的那一个章号
                    prior = [ch for p, ch in marks if p <= pos]
                    if prior:
                        forbidden.setdefault(prior[-1], set()).add(w)
        for ch, segs in sorted(card_chapters.items()):
            joined = " ".join(segs)
            # 红线：卷纲说"未X"，章卡标题/目标却肯定式写了 X
            for plan_ch, words in forbidden.items():
                hit = [w for w in words if w in joined and
                       not any(n in joined[max(0, joined.find(w) - 3):joined.find(w)] for n in NEGATION)]
                if hit and ch <= plan_ch:
                    f.append(G("批次对齐", "critical",
                               "第 %d 章兑现了卷纲明令「未发生」的节点「%s」（规划第 %d 章）" % (
                                   ch, "/".join(hit), plan_ch),
                               "卷纲已把该节点后移，章卡仍按旧版引爆 = 规划版本不同步",
                               "%s 第%d章 ↔ 卷纲第%d章" % (_rel(card_path, base), ch, plan_ch)))
            if not min_node or ch >= min_node:
                continue
            hit = [w for w in TERMINAL_WORDS if w in _positive_hits(joined)]
            if hit:
                f.append(G("批次对齐", "critical",
                           "第 %d 章提前出现卷级终局节点「%s」（最早规划第 %d 章）" % (
                               ch, "/".join(hit[:3]), min_node),
                           "批次提前引爆终局 → 卷提前收尾 → 回补时只能靠改设定制造冲突",
                           "%s 第%d章" % (_rel(card_path, base), ch)))
        if vol_end and card_chapters and max(card_chapters) >= vol_end:
            f.append(G("批次对齐", "info", "批次章号已覆盖卷末（卷终第 %d 章）" % vol_end,
                       "确认卷是否按规划收尾", _rel(card_path, base)))
    else:
        # 无卷纲时做自洽检查：章卡中"死/筑基"等是否集中在末两章
        terminal_ch = [ch for ch, segs in card_chapters.items()
                       if any(w in " ".join(segs) for w in ("死", "筑基", "突破"))]
        if terminal_ch and max(card_chapters) - min(terminal_ch) > 5:
            f.append(G("批次对齐", "warning",
                       "终局节点出现在第 %s 章，但批次延续至第 %d 章" % (
                           ",".join(map(str, sorted(terminal_ch))), max(card_chapters)),
                       "终局后仍有大量章节，需确认是否有回补素材来源",
                       _rel(card_path, base)))
    return f


def check_backfill_material(base, review_path):
    """回补方案必须提供情节素材来源，不得靠改设定制造冲突。"""
    f = []
    text = _read(review_path)
    if not text:
        return f
    if ("回补" in text or "补足" in text) and not re.search(r"素材|事件清单|新增事件|独立事件", text):
        f.append(G("批次对齐", "warning", "回补方案未列出情节素材来源",
                   "无素材清单时，执行层会以否定既有设定作为新冲突来源（T3 逆向变更）",
                   _rel(review_path, base)))
    return f


def suggest_replan(base, findings, volume_path=None):
    """动态分层大纲：把批次/规划告警转成局部重规划建议。

    自动化优先原则（FROZEN 第零节）：T0/T1 局部调整由规则给出建议；
    只有 T2/T3（影响全局）才需人工。本函数只输出建议，不自动改文件。
    """
    out = []
    for x in findings:
        title = x.get("title", "")
        if "兑现了" in title and "未发生" in title:
            out.append({
                "级别": "T1 细化",
                "建议": "将提前兑现的终局节点从本章移至规划章号；本章改写为前置事件（不否定已有正文）",
                "依据": title,
                "自动性": "规则可自动提出；执行需人确认（改章卡属 L3 局部）",
            })
        elif "提前出现卷级终局" in title:
            out.append({
                "级别": "T1 细化",
                "建议": "本章保留事件但降级为预兆/传闻，不作为正式兑现；终局留在规划章号",
                "依据": title,
                "自动性": "规则可自动提出",
            })
        elif "回补方案未列出情节素材来源" in title:
            out.append({
                "级别": "T0 补充",
                "建议": "补一份本次回补的独立事件清单（每事件含目标/冲突/信息增量），"
                        "禁止用否定既有设定制造冲突",
                "依据": title,
                "自动性": "规则可自动生成清单骨架，人填事件",
            })
        elif "支线" in title and "汇入章" in title:
            out.append({
                "级别": "T0 补充",
                "建议": "为该支线补汇入主线章号；若找不到汇入点则标记为废弃并停止推进",
                "依据": title,
                "自动性": "规则可自动检测并建议",
            })
        elif "卷末状态" in title:
            out.append({
                "级别": "T1 细化",
                "建议": "对齐卷末与下卷卷首的状态描述；确认终局节点未被重复引爆",
                "依据": title,
                "自动性": "规则可自动指出不一致字段",
            })
    return out


def check_card_completeness(base, card_path, led=None):
    """章卡生成契约完整性。按**章节块**逐章校验，不做全文匹配。

    为什么必须按块：模板自带「字段速查表」列出所有字段名，若全文匹配，
    速查表会把「缺字段」掩盖成「已覆盖」——模板与检查器共用同一套词汇，
    形成共因失效，检查永远通过。实测：只填 3 项、缺 5 项的章卡获零警告。

    分级：能自动兜底的字段只提示；确实依赖作者意图的才警告。
    """
    f = []
    text = _read(card_path)
    if not text:
        return f
    rel = _rel(card_path, base)

    # 按 `### 第 N 章` 切块：第 0 块是头部说明（含速查表），必须排除
    parts = re.split(r"^###\s*第\s*(\d+)\s*章.*$", text, flags=re.M)
    if len(parts) < 3:
        return [G("章卡完整", "info",
                  "章卡尚无章节正文（仅有模板说明）",
                  "填写章节后才会做字段完整性检查；当前不构成缺陷", rel)]

    chapters = []
    for i in range(1, len(parts) - 1, 2):
        chapters.append((int(parts[i]), parts[i + 1]))
    total = len(chapters)

    auto_fields = {
        "出场人物": "实体链接可从正文兜底（含别名）",
        "节点保护": "可从总案/卷纲自动提取终局节点",
    }
    # 「不许清单」已从 manual 降为 auto：可由节点保护 + 人物禁忌行为 +
    # 未回收伏笔谜底确定性推导（auto_boundary.derive_forbidden），无需作者手填。
    # 字数分解仍属人工意图（每章预算），保留 warning。
    manual_fields = {
        "字数分解": r"字数分解|字数与场景|字数",
    }

    for name, how in auto_fields.items():
        miss = [no for no, blk in chapters if not re.search(name, blk)]
        if len(miss) == total:
            f.append(G("章卡完整", "info",
                       "全部 %d 章无「%s」字段，已由系统兜底" % (total, name), how, rel))

    for name, pat in manual_fields.items():
        miss = [no for no, blk in chapters if not re.search(pat, blk)]
        if len(miss) == total:
            f.append(G("章卡完整", "warning",
                       "全部 %d 章缺「%s」" % (total, name),
                       "该字段依赖作者意图，无自动替代；缺失会使对应检查失效", rel))
        elif miss:
            show = "、".join("C%d" % n for n in miss[:8]) + ("…" if len(miss) > 8 else "")
            f.append(G("章卡完整", "warning",
                       "「%s」缺 %d/%d 章（%s）" % (name, len(miss), total, show),
                       "下游能力会部分降级；补齐可恢复", rel))

    # 不许清单自动兜底：缺该字段的章，不再只报「依赖作者意图」，
    # 而是从确定性来源推导可抄写的清单（FROZEN 第十四节第 5 条自动化）。
    pat = r"不许清单|禁写"
    miss = [no for no, blk in chapters if not re.search(pat, blk)]
    if miss:
        try:
            from auto_boundary import derive_forbidden, forbidden_hint
            items = derive_forbidden(base, led)
            hint = forbidden_hint(base, led)
            if items:
                show = "、".join("C%d" % n for n in miss[:8]) + ("…" if len(miss) > 8 else "")
                f.append(G("章卡完整", "info",
                           "缺「不许清单」%d/%d 章（%s），已自动推导 %d 项" % (
                               len(miss), total, show, len(items)),
                           "建议清单：" + hint + "。来源：节点保护/人物禁忌行为/未回收伏笔谜底；"
                           "此为确定性推导，非作者意图猜测，可直接抄入章卡",
                           rel + " + 04_台账 + 00_创作总案"))
            else:
                f.append(G("章卡完整", "warning",
                           "缺「不许清单」%d/%d 章且无来源可推导" % (len(miss), total),
                           "总案/卷纲无节点声明、台账无禁忌行为与伏笔谜底；"
                           "请先补台账，系统即可自动推导", rel))
        except (ImportError, OSError, ValueError, TypeError) as ex:
            # 自动兜底失败不得静默——明确报出，符合 FROZEN「没跑要有输出」
            f.append(G("章卡完整", "warning",
                       "「不许清单」自动推导失败：%s" % ex,
                       "auto_boundary 模块不可用；请检查安装", rel))
    return f


def extract_node_protection(base, plan_path=None):
    """从总案/卷纲自动提取「节点保护」清单，取代模板栏位靠人填。

    抓取三类声明：
    1. 卷末事件：`卷一末为护主角而死`、`第X卷末…`
    2. 终局锚点：`大结局`、`终章`、`全书最后`
    3. 不可逆节点：`从此不可逆`、`一旦…就无法回头`

    返回 [{"node","planned","scope","source"}]。planned 为可推断的章号区间描述，
    无法定位时留空——调用方据此提示「需人工确认章号」而非假装精确。
    """
    f = []
    files = []
    if plan_path and os.path.exists(plan_path):
        files.append(plan_path)
    for name in ("00_创作总案.md", "01_六卷总纲.md"):
        for root, _dirs, fs in os.walk(base):
            if name in fs:
                files.append(os.path.join(root, name))
    seen = set()
    for fp in files:
        if fp in seen:
            continue
        seen.add(fp)
        text = _read(fp)
        if not text:
            continue
        rel = _rel(fp, base)
        # 1. 卷末事件
        for m in re.finditer(r"(第?[一二三四五六七]卷|[卷][一二三四五六七])末[，、]?([^\n|。]{4,40})", text):
            node = m.group(2).strip(" ，、|")
            if len(node) >= 4:
                f.append({
                    "node": node,
                    "planned": "%s 末" % m.group(1),
                    "scope": "卷级终局",
                    "source": "%s:「%s」" % (rel, m.group(0)[:28]),
                })
        # 2. 终局锚点
        for m in re.finditer(r"(?:大结局|终章|全书最后)[：:，、]?([^\n|。]{4,40})", text):
            node = m.group(1).strip(" ，、|")
            if len(node) >= 4:
                f.append({"node": node, "planned": "全书末", "scope": "全书终局",
                          "source": "%s:「%s」" % (rel, m.group(0)[:28])})
        # 3. 不可逆节点
        for m in re.finditer(r"([^\n|。]{4,30})(?:从此)?不可逆", text):
            node = m.group(1).strip(" ，、|")
            if len(node) >= 4:
                f.append({"node": node, "planned": "", "scope": "不可逆节点",
                          "source": "%s:「%s」" % (rel, m.group(0)[:28])})
    out, keys = [], set()
    for x in f:
        node = re.sub(r"[*_`|（）()／/]", "", x["node"]).strip(" ：:，、")
        if not (4 <= len(node) <= 20):
            continue          # 过短无意义，过长多半是复合串
        if node.count("／") or node.count("、") > 2:
            continue
        k = node[:12]
        if k in keys:
            continue
        keys.add(k)
        x["node"] = node
        out.append(x)
    return out


def check_against_node_protection(base, chapter_no, body, plan_path=None):
    """用自动提取的节点保护清单检查本章是否提前兑现终局。"""
    findings = []
    nodes = extract_node_protection(base, plan_path)
    if not nodes or not body:
        return findings
    for n in nodes:
        node = n["node"]
        if not node or node not in body:
            continue
        findings.append({
            "expert": "NODE", "gate": "节点保护", "severity": "critical",
            "title": "第 %d 章出现终局节点「%s」（计划：%s）" % (
                chapter_no, node[:20], n["planned"] or "未定章号"),
            "detail": "终局节点提前兑现会让后续失去悬念；确认为预兆/传闻而非正式兑现",
            "evidence": n["source"],
        })
    return findings


def audit_routing(base, cfg):
    """路由规则可达性审计：找出在本书语料里永不命中的规则。

    分层统计，因为不同层的命中含义不同：
    - 设定层（L1）有但正文无 → 体系里有这个概念，正文尚未写到（**不算失效**）
    - 章纲/总纲有但正文无 → 规划期路由，设计如此（**不算失效**）
    - 四层全无 → 本书确无此情节类型，规则永久空转（**需处置**）

    早期版本只扫 L2/L3/L4，把「设定有、正文未写到」误判为零命中——
    实测某书 16 组中 11 组被判失效，补扫设定层后实为 3 组。
    """
    proj = scan_project(base)
    layers = {
        "L1": "\n".join(t for _f, _n, t in proj.get("L1", [])),
        "L2": "\n".join(t for _f, _n, t in proj.get("L2", [])),
        "L3": "\n".join(t for _f, _n, t in proj.get("L3", [])),
        "L4": "\n".join(t for _f, _n, t in proj.get("L4", [])),
    }

    rows = []
    for i, rule in enumerate(cfg.get("routing_rules", []), 1):
        keys = rule.get("when_contains", [])
        hits = {code: [k for k in keys if k in text] for code, text in layers.items()}
        total = sum(len(v) for v in hits.values())
        if total == 0:
            status = "全书零命中"
        elif not hits["L4"] and not (hits["L2"] or hits["L3"]):
            status = "仅设定层"          # 体系里有，正文未写到
        elif not hits["L4"]:
            status = "规划层"            # 总纲/卷纲有，正文无；能否命中取决于当章章纲
        else:
            status = "已生效"
        rows.append({"idx": i, "keys": keys, "activate": rule.get("activate", []),
                     "hits": {k: v for k, v in hits.items() if v},
                     "status": status})

    findings = []
    # 只有「全书零命中」才算失效；其余是未写到或设计使然
    zero = [r for r in rows if r["status"] == "全书零命中"]
    for r in zero:
        findings.append(G("路由可达", "warning",
                          "第 %d 组路由全书零命中，%s 不会被它触发" % (
                              r["idx"], "、".join(r["activate"])),
                          "关键词：%s。若本书确无该情节类型可忽略；"
                          "否则请在项目层 project_rules.json 补本书用词" % "/".join(r["keys"][:4]),
                          "config.json routing_rules[%d]" % r["idx"]))
    dead = sorted({e for r in zero for e in r["activate"]}
                  - {e for r in rows if r["status"] != "全书零命中"
                     for e in r["activate"]})
    if dead:
        findings.append(G("路由可达", "warning",
                          "以下专家全书都不会被路由触发：%s" % "、".join(dead),
                          "仍可能由基线或人工触发；如需自动覆盖该维度，须补项目层路由词",
                          "audit_routing"))
    pending = [r for r in rows if r["status"] == "仅设定层"]
    if pending:
        findings.append(G("路由可达", "info",
                          "%d 组路由在设定中有、正文未写到，届时会自然生效" % len(pending),
                          "、".join("#%d" % r["idx"] for r in pending) +
                          "。注意：路由按当章章纲+正文全文匹配，"
                          "设定层的命中不代表本章正文会触发",
                          "audit_routing"))
    plan = [r for r in rows if r["status"] == "规划层"]
    if plan:
        findings.append(G("路由可达", "info",
                          "%d 组路由只在规划文档出现（总纲/卷纲）" % len(plan),
                          "、".join("#%d" % r["idx"] for r in plan) +
                          "。是否触发取决于当章章纲是否含关键词；章纲无这些词时不会命中",
                          "audit_routing"))
    return rows, findings


def check_hook_rotation(base, card_path):
    """章末钩子类型轮换检查：同类连用超过三章（第 4 章起）报警。

    章卡长期只有「章末钩子」字段却无消费方——填了没人看，等于死字段。
    FROZEN 口径为「同类连用 >3 章报警」；3 章是容忍窗口，第 4 章起才提醒。
    这是可确定性判定的，无需语义理解。

    解析格式：`- **章末钩子**（悬念）：……` 或 `章末钩子：反转`
    """
    f = []
    text = _read(card_path)
    if not text:
        return f
    parts = re.split(r"^###\s*第\s*(\d+)\s*章.*$", text, flags=re.M)
    if len(parts) < 3:
        return f
    rel = _rel(card_path, base)

    seq = []          # [(章号, 类型)]
    for i in range(1, len(parts) - 1, 2):
        no, blk = int(parts[i]), parts[i + 1]
        m = re.search(r"章末钩子[^\n]{0,6}[（(]\s*([^）)]{2,8})\s*[）)]", blk)
        if not m:
            m = re.search(r"章末钩子[^\n：:]*[：:]\s*([^\n，。]{2,8})", blk)
        if m:
            seq.append((no, m.group(1).strip()))

    if len(seq) < 3:
        return f

    run_type, run_len, run_start = None, 0, None
    for no, ty in seq:
        if ty == run_type:
            run_len += 1
        else:
            if run_len > 3:
                f.append(G("钩子轮换", "warning",
                           "第 %d—%d 章连续 %d 章钩子同为「%s」" % (
                               run_start, run_start + run_len - 1, run_len, run_type),
                           "同类钩子连用超过三章会让读者产生预期疲劳；"
                           "建议换用其他类型（悬念/危机/期待/反转/信息缺口）", rel))
            run_type, run_len, run_start = ty, 1, no
    if run_len > 3:
        f.append(G("钩子轮换", "warning",
                   "第 %d—%d 章连续 %d 章钩子同为「%s」" % (
                       run_start, run_start + run_len - 1, run_len, run_type),
                   "同类钩子连用超过三章会让读者产生预期疲劳", rel))
    return f


def check_emotion_arc(base, card_path):
    """情绪曲线检查：填了但无起伏等于没填。

    章卡长期有「情绪曲线」字段而无人消费——填了没人看。可确定性判定的只有
    「是否有走向」：单段（无分隔符）或全段相同，都说明该章情绪是平的。
    语义级的「起伏是否合理」仍需 LLM，不做规则硬判。

    解析格式：`- **情绪曲线**：压 → 压 → 一星火` 或 `压/扬/收`
    """
    f = []
    text = _read(card_path)
    if not text:
        return f
    parts = re.split(r"^###\s*第\s*(\d+)\s*章.*$", text, flags=re.M)
    if len(parts) < 3:
        return f
    rel = _rel(card_path, base)

    flat, single, missing = [], [], []
    for i in range(1, len(parts) - 1, 2):
        no, blk = int(parts[i]), parts[i + 1]
        m = re.search(r"情绪曲线[^\n：:]*[：:]\s*([^\n]{2,60})", blk)
        if not m:
            missing.append(no)
            continue
        segs = [x.strip(" 。，、") for x in re.split(r"[→\->/／|]+", m.group(1)) if x.strip(" 。，、")]
        if len(segs) <= 1:
            single.append(no)
        elif len(set(segs)) == 1:
            flat.append(no)

    def brief(nums):
        s = "、".join("C%d" % n for n in nums[:8])
        return s + ("…" if len(nums) > 8 else "")

    if single:
        f.append(G("情绪曲线", "warning",
                   "%d 章情绪曲线只有单段、无走向（%s）" % (len(single), brief(single)),
                   "用「压→压→扬」这类箭头标出章节内的情绪变化；单段说明全章情绪是平的",
                   rel))
    if flat:
        f.append(G("情绪曲线", "warning",
                   "%d 章情绪曲线各段相同、无起伏（%s）" % (len(flat), brief(flat)),
                   "全段同一情绪（如「压→压→压」）说明该章没有情绪推进", rel))
    if missing and len(missing) == (len(parts) - 1) // 2:
        f.append(G("情绪曲线", "info",
                   "全部章无「情绪曲线」字段", "该字段目前无可自动替代来源", rel))
    return f


# ---------- 规划质量检查（有声明才检查）----------
def check_subline_convergence(base, plan_path=None):
    """支线汇入点检查：触发章已过但汇入章为空 = 孤儿支线。

    只检查文件中确实出现了「支线表」声明的情况；未采用该模板的项目不报警。
    """
    f = []
    fp = plan_path or _find_first(base, ("00_创作总案.md", "01_六卷总纲.md"))
    if not fp or not os.path.exists(fp):
        return f
    text = _read(fp)
    if "支线" not in text:
        return f
    # 表格行：| 支线ID | 触发章 | ... | 汇入主线章 | 状态 | ...
    for line in text.splitlines():
        if not line.strip().startswith("|") or "支线" in line and "支线ID" in line:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4:
            continue
        # 定位含数字的章号单元格作为触发章；汇入列取表头位置或倒数第二/三列
        num_cells = [i for i, c in enumerate(cells) if re.fullmatch(r"\d+\s*章?", c)]
        if not num_cells:
            continue
        trigger_i = num_cells[0]
        merge_i = trigger_i + 2  # 典型顺序：触发章 | 核心冲突 | 汇入章
        merge_val = cells[merge_i] if merge_i < len(cells) else ""
        if not merge_val or merge_val in ("—", "-", "待定", "?", "无"):
            f.append(G("规划质量", "warning",
                       "支线「%s」触发章已登记但汇入章为空" % cells[0][:20],
                       "无汇入点的支线不允许存在；补汇入章或砍掉该支线",
                       "%s：%s" % (_rel(fp, base), line.strip()[:60])))
    return f


def check_volume_continuity(base, volume_files):
    """卷首/卷末状态衔接检查：只检查显式声明了卷首状态与卷末状态的卷纲。"""
    f = []
    states = []
    for fp in sorted(volume_files):
        text = _read(fp)
        start = re.search(r"卷首状态[：:]\s*([^\n]+)", text)
        end = re.search(r"卷末状态[：:]\s*([^\n]+)", text)
        if not (start and end):
            continue  # 未采用该模板，跳过
        states.append((fp, start.group(1).strip(), end.group(1).strip()))
    for i in range(len(states) - 1):
        fp, _, this_end = states[i]
        next_fp, next_start, _ = states[i + 1]
        # 逐词比对：卷末与下卷卷首的状态描述应有实质重合
        a = set(re.findall(r"[\u4e00-\u9fa5]{2,6}", this_end))
        b = set(re.findall(r"[\u4e00-\u9fa5]{2,6}", next_start))
        if a and b and not (a & b):
            f.append(G("规划质量", "warning",
                       "卷末状态与下一卷卷首状态无重合描述",
                       "两卷状态须衔接；此处可能是卷末节点提前引爆或下卷起点写错",
                       "%s「%s」↔ %s「%s」" % (
                           _rel(fp, base), this_end[:20],
                           _rel(next_fp, base), next_start[:20])))
    return f


def _find_first(base, names):
    """按给定文件名顺序找第一个存在者。"""
    for name in names:
        fp = os.path.join(base, name)
        if os.path.exists(fp):
            return fp
    return None


# ---------- 门禁三：变更分级 ----------
def check_change(base, level, old_value, new_value, reason="", approval="", evidence="",
                 source_layer="L4", target_layer="L1"):
    """T0—T3 变更门禁。返回 (findings, decision)。"""
    f = []
    lv = CHANGE_LEVELS.get(level)
    if not lv:
        return [G("变更门禁", "critical", "未知变更级别 %s（须为 T0—T3）" % level, "", "")], "拒绝"
    src, tgt = RANK.get(source_layer, 9), RANK.get(target_layer, 9)
    upward = src > tgt  # 子级改父级 = 逆向
    if upward and level in ("T0", "T1"):
        f.append(G("变更门禁", "critical",
                   "逆向变更（%s→%s）不得使用 %s 级" % (source_layer, target_layer, level),
                   "向上重新定义父级必须用 T2/T3，并走审批与回溯", ""))
    if lv["approval"] and not approval:
        f.append(G("变更门禁", "critical", "%s 级变更缺少审批人" % level,
                   "T2/T3 必须有人审批，AI 不得自行生效", ""))
    if lv["trace"] and not evidence:
        f.append(G("变更门禁", "critical", "%s 级变更缺少证据链" % level,
                   "须引用旧值原文出处（章号/文件行）", ""))
    # 逆向回溯扫描：找出所有含旧值的正文与规划文件
    hits = []
    if old_value and lv["trace"]:
        for code in ("L0", "L1", "L2", "L3", "L4", "T"):
            for fp, _, text in scan_project(base)[code]:
                for i, line in enumerate(text.splitlines(), 1):
                    if old_value in line:
                        hits.append({"layer": code, "file": _rel(fp, base),
                                     "line": i, "text": line.strip()[:60]})
        if hits and not upward:
            f.append(G("变更门禁", "warning", "旧值「%s」仍出现在 %d 处" % (old_value, len(hits)),
                       "同级/向下变更仍需同步这些位置",
                       "; ".join("%s:%s:%d" % (h["layer"], h["file"], h["line"]) for h in hits[:6])))
        if hits and level == "T3":
            f.append(G("变更门禁", "critical",
                       "T3 重设被默认禁止：旧值「%s」已写入 %d 处正文/规划" % (old_value, len(hits)),
                       "已落笔的不变量不得否定重设；如确需重审，须全书级裁决并回改全部命中位置",
                       "; ".join("%s:%s:%d" % (h["layer"], h["file"], h["line"]) for h in hits[:8])))
    decision = "拒绝" if any(x["severity"] == "critical" for x in f) else "通过"
    return f, decision, hits


def radiate(base, old_value):
    """辐射同步：祖先改一条，列出所有引用它的下级文件与位置。"""
    hits = []
    if not old_value:
        return hits
    proj = scan_project(base)
    for code in ("L0", "L1", "L2", "L3", "L4", "T", "R"):
        for fp, _, text in proj[code]:
            for i, line in enumerate(text.splitlines(), 1):
                if old_value in line:
                    hits.append({"layer": code, "file": _rel(fp, base),
                                 "line": i, "text": line.strip()[:80]})
    return hits


def find_residue(base, old_value, new_value="", min_sim=0.7, max_hits=30):
    """辐射残留近似检测：找与旧值形近但未被替换的表述。

    字符串替换只能命中精确匹配；改名时写错一个字、字序颠倒都会漏。
    本函数用编辑距离（difflib，标准库）在行内滑动窗口比对：
    「剑祖陨落」vs「剑祖殒落」相似度 0.75，可检出。

    **明确边界**：真正的同义改写（「陨落」→「身死」）相似度不足，检不出——
    那是语义问题，须交 LLM 任务包，不假装字符级能解决。
    """
    from difflib import SequenceMatcher
    out = []
    if not old_value or len(old_value) < 3:
        return out          # 短词误报率高，且同义改写基本不可能靠字面发现
    L = len(old_value)
    proj = scan_project(base)
    for code in ("L0", "L1", "L2", "L3", "L4", "T", "R"):
        for fp, _, text in proj[code]:
            for i, line in enumerate(text.splitlines(), 1):
                line = line.strip()
                if not line or old_value in line:
                    continue            # 精确命中由 radiate 负责
                if new_value and new_value in line:
                    continue            # 已替换
                best = None
                for w in (L - 1, L, L + 1):
                    if w < 3 or w > len(line):
                        continue
                    for st in range(0, len(line) - w + 1):
                        seg = line[st:st + w]
                        if seg == new_value:
                            continue
                        sim = SequenceMatcher(None, old_value, seg).ratio()
                        if sim >= min_sim and (best is None or sim > best[0]):
                            best = (sim, seg)
                if best:
                    out.append({"layer": code, "file": _rel(fp, base), "line": i,
                                "seg": best[1], "sim": round(best[0], 2),
                                "text": line[:60]})
                    if len(out) >= max_hits:
                        return out
    return out


def report(findings, title="事前控制报告"):
    """合并为 Markdown 报告。

    入口统一走 report.normalize_finding：symbolic/graph/voice 等产出方不带
    gate/expert 字段，旧版硬索引 x["gate"] 会让 preflight symbolic 必崩。
    字段归一必须发生在消费入口，而不是要求每个产出方自行补齐。
    """
    from report import normalize_finding, _cell

    sev = {"critical": "🔴 拦截", "warning": "🟡 警告", "info": "🔵 信息"}
    rows = [normalize_finding(x, default_expert="GOV") for x in findings]
    lines = ["# %s" % title, "",
             "- 发现总数：%d ｜ 拦截项：%d" % (
                 len(rows), sum(1 for x in rows if x["severity"] == "critical")), "",
             "| 级别 | 门禁 | 发现 | 证据 |", "|---|---|---|---|"]
    for x in rows:
        lines.append("| %s | %s | %s%s | %s |" % (
            sev.get(x["severity"], x["severity"]), _cell(x["expert"]),
            _cell(x["title"]), ("；" + _cell(x["detail"])) if x.get("detail") else "",
            _cell(x.get("evidence", ""))))
    if not rows:
        lines.append("| — | — | 无发现 | — |")
    return "\n".join(lines) + "\n"
