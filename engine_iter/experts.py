# -*- coding: utf-8 -*-
"""experts.py — 专家实现体（MoE 治理层）
原则：
1. 规则优先：确定性事实检查（E1/E2/E3/E4/E5）以规则引擎为准，零模型可跑；
2. LLM 增强档（E6/E7 及规则专家的语义增强）走 llm.py，未配置 key 时自动 dry-run；
3. 每个专家输出结构化发现（findings），必须引用位置/台账行（可证伪原则）。
"""
import os
import re
import sys
from llm import LLMClient
from ledger import GENERATION_DROP  # 字段级剧透锁：检查任务包亦不得含作者私藏

SEV = {"critical": 0, "warning": 1, "info": 2}

NAME_PATTERNS = [
    r"[「《\"]([\u4e00-\u9fa5]{2,6})[」》\"]",
    r"([\u4e00-\u9fa5]{1,3}(?:剑宗|仙宗|宗门|秘境|坊市|丹阁))",
    r"(?:叫|喊|姓)([\u4e00-\u9fa5]{2,4})(?=[。！？，、\s”])",
    r"([\u4e00-\u9fa5]{1,3}(?:烽台|石碑|账|牌|律|灯|司|家|村))(?![\u4e00-\u9fa5])",
]
STOP_NAME = set("在的于是了看光处出到上下这那又就把与和及或有其为被从他她它我你之把地对说向来一声什么怎么咱们他们你们我们两个一个没有自己东西时候人员过台名字灯油 守灯 对账 合账 清账 记账 还账 看账 点灯 像灯 活人看账 鬼看账 面对全村 进村 回家 按律 世家 铁门 收摊 起来 完了 错了 共议 守塔 桑名无咎 等律灯 到司主堂 没有点灯 什么灯 出书吏牌 是还账 很多木牌 夜里守灯 是记账 有一笔账 不是假账 可有假账 当众合账 下卷合账 里不看灯 算一笔账 看灯 木牌 烽台灯".split())
# 专名不含结构助词、代词、量词与时态助词——命中即判为普通短语，非专名
NON_NAME = set("的着过那这我你他她它咱自己个块句遍次些两们盏本座份批层部摞只双封页枚幅章篇棵根缕丝寸尺")
# 专名结构：人物须以书中既有姓氏开头；非人物须带地名/势力/器物/制度的结构后缀
# 常见姓氏（覆盖百家姓前 120 位 + 复姓首字）。窄表会漏掉真实人物：
# 早期仅 25 姓，导致「钱通」「苏挽」「阿宁」不被识别，对白统计与专名检测双双漏检。
SURNAMES = set(
    "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜"
    "戚谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳酆鲍史唐"
    "费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于时傅皮卞齐康伍余元卜顾孟平黄"
    "和穆萧尹湛汪祁毛禹狄米贝明臧计伏成戴谈宋茅庞熊纪舒屈项祝董梁杜阮"
    "蓝闵席季麻强贾路娄危江童颜郭梅盛林刁钟徐邱骆高夏蔡田樊胡凌霍虞万"
    "支柯昝管卢莫经房裘缪干解应宗丁宣贲邓郁单杭洪包诸左石崔吉钮龚程嵇"
    "邢滑裴陆荣翁荀羊惠甄曲家封芮羿储靳汲邴糜松井段富巫乌焦巴弓牧隗山"
    "谷车侯宓蓬全郗班仰秋仲伊宫宁仇栾暴甘钭厉戎祖武符刘景詹束龙叶幸司"
    "韶郜黎蓟薄印宿白怀蒲邰从鄂索咸籍赖卓蔺屠蒙池乔阴胥能苍双闻莘党翟"
    "谭贡劳逄姬申扶堵冉宰郦雍璩桑桂濮牛寿通边扈燕冀郏浦尚农温别庄晏柴"
    "瞿阎充慕连茹习艾鱼容向古易慎戈廖庾终暨居衡步都耿满弘匡国文寇广禄"
    "阙东欧沃利蔚越夔隆师巩厍聂晁勾敖融冷訾辛阚那简饶空曾沙养鞠须丰巢"
    "关蒯相查后荆红游竺权逯盖益桓公慕容司徒司空"
)
STRUCT_SUFFIX = ("街", "巷", "台", "关", "宗", "司", "市", "堂", "阁", "碑", "岭", "城",
                 "渡", "沟", "村", "账", "牌", "灯", "册", "律", "训", "典", "条陈", "世家", "门")


def extract_name_candidates(text, with_explicit=False):
    """专名候选抽取（E5 与 naming_tool 共用同一规则，防两套口径漂移）。
    返回 {候选名: 出现次数}。仅作候选，不自动认定专名。
    with_explicit=True 时额外返回「由『叫/喊/姓X』显式引入」的候选集合。"""
    counts = {}
    explicit = set()
    for idx, pat in enumerate(NAME_PATTERNS):
        for m in re.findall(pat, text):
            name = m if isinstance(m, str) else "".join(m)
            if not (2 <= len(name) <= 6):
                continue
            if name in STOP_NAME or any(ch in NON_NAME for ch in name):
                continue
            if all(ch in STOP_NAME for ch in name):
                continue
            if not (name[0] in SURNAMES or name.endswith(STRUCT_SUFFIX)):
                continue
            counts[name] = counts.get(name, 0) + 1
            if idx == 2:
                explicit.add(name)
    return (counts, explicit) if with_explicit else counts


# 否定语境：命中词前若干字内出现这些词，说明该行为被否定而非发生。
# 注意排除「不禁/不觉/不由得」——它们含「不」但表肯定。
NEGATORS = ("从不", "绝不", "决不", "从未", "未曾", "没有", "不会", "不肯", "不能",
            "不敢", "不愿", "不想", "不曾", "并非", "不是", "不像", "谈不上",
            "不至于", "万万不", "根本不", "压根不", "别", "莫", "勿", "未", "没")
NEG_FALSE_FRIENDS = ("不禁", "不觉", "不由得", "不由", "忍不住", "禁不住", "恨不得")


def is_negated(text, pos, window=10):
    """判断 text[pos] 处的命中是否处于否定语境。

    两层收敛：①否定作用域止于最近的分句标点/转折词——「从不杀妇孺，昨日却杀了
    守门人」中第二处「杀」不得被前句豁免；②识别「抬不起/动不了」这类可能补语否定。
    返回 True 表示应视为否定（不构成违规）。
    """
    head = text[max(0, pos - window):pos]
    # 作用域边界：标点之后重新起算；「却/但/然而」也开启新的肯定分句
    cut = -1
    for ch in "，。；！？、,.!?;":
        cut = max(cut, head.rfind(ch))
    for word in ("却", "但", "然而"):
        cut = max(cut, head.rfind(word))
    head = head[cut + 1:]
    for ff in NEG_FALSE_FRIENDS:
        if ff in head:
            return False          # 假否定，实际是肯定表述
    # 可能补语否定：「抬不起」「动不了」「吃不上」
    if re.search(r"不(起|动|了|上|住|成|来|去)\s*$", head):
        return True
    return any(n in head for n in NEGATORS)


def find_unnegated(text, phrase):
    """返回 phrase 在 text 中所有「非否定语境」的出现位置。"""
    out, start = [], 0
    while True:
        pos = text.find(phrase, start)
        if pos < 0:
            break
        if not is_negated(text, pos):
            out.append(pos)
        start = pos + 1
    return out


class Finding:
    def __init__(self, expert, severity, title, detail="", evidence=""):
        self.expert = expert
        self.severity = severity      # critical(拦截) / warning / info
        self.title = title
        self.detail = detail
        self.evidence = evidence      # 证据：台账行/原文位置（可证伪）

    def to_dict(self):
        return {"expert": self.expert, "severity": self.severity,
                "title": self.title, "detail": self.detail, "evidence": self.evidence}


def _count_ban_words(text, ban):
    hits = []
    for w, limit in ban.items():
        n = text.count(w)
        if n > limit:
            hits.append((w, n, limit))
    return hits


def _count_density_ban(text, caps, enforce=False, note=""):
    """按每万字密度检查风格词，按章聚合成至多一条 finding。

    阶段 1 默认 shadow（enforce=False）：只出 warning，不进拦截。
    密度 = 词次数 * 10000 / 去空白字符数，与逆向测量脚本同口径。
    """
    n_chars = len(re.sub(r"\s+", "", text))
    over = []
    for w, cap in (caps or {}).items():
        n = text.count(w)
        density = n * 10000.0 / max(1, n_chars)
        warn = float(cap.get("warn", 0) or 0)
        critical = float(cap.get("critical", 0) or 0)
        if warn and density > warn:
            over.append((w, n, density, warn, critical))
    if not over:
        return []
    over.sort(key=lambda x: -x[2])
    sev = "critical" if enforce and any(x[2] > x[4] > 0 for x in over) else "warning"
    words = "、".join("%s×%d（%.1f/万）" % (x[0], x[1], x[2]) for x in over[:6])
    title = "风格词密度超标：%s（共 %d 词）" % (words, len(over))
    detail = "阶段 1 为 shadow 观察，不拦截；%s" % (
        note or "warn/critical 来自通用配置或项目语料实测（见 project_rules.json）")
    return [(sev, title, detail, "正文全文")]


class BaseExpert:
    code = "E0"
    name = "基类"

    def __init__(self, cfg, ledger, llm):
        self.cfg = cfg
        self.led = ledger
        self.llm = llm
        self.qr = cfg.get("quality_rules", {})

    def run(self, ctx):
        raise NotImplementedError


class E1Hard(BaseExpert):
    """硬伤专家（纯规则）：禁词超标 / 段落超长"""
    code, name = "E1", "硬伤专家"

    def run(self, ctx):
        f = []
        body = ctx["body"]
        for w, n, limit in _count_ban_words(body, self.qr.get("ban_words", {})):
            pos = body.find(w) + 1
            f.append(Finding("E1", "warning", "禁词超标：%s ×%d（上限 %d）" % (w, n, limit),
                             "建议按 T14 替换策略改为动作具象化", "正文第 %d 字符处" % pos))
        for sev, title, detail, evidence in _count_density_ban(
                body, self.qr.get("ban_words_density", {}),
                enforce=self.qr.get("density_enforce", False) is True,
                note=self.qr.get("density_note", "")):
            f.append(Finding("E1", sev, title, detail, evidence))
        warn_par = self.qr.get("max_par_len", 220)
        crit_par = int(self.qr.get("critical_par_len", 0) or 0)
        for i, p in enumerate(body.split("\n"), 1):
            n = len(p.strip())
            if n > warn_par:
                sev = "critical" if crit_par and n > crit_par else "warning"
                f.append(Finding("E1", sev, "第 %d 行段落超长（%d 字）" % (i, n),
                                 "网文段落建议 1-4 行，大段堆砌劝退", "第 %d 行" % i))
        # 章内完全重复句：零误报硬伤，教程库 11_010「表达重复」
        try:
            from repetition import check_text
            for x in check_text(body, label="本章正文", config=self.cfg):
                f.append(Finding("E1", x["severity"], x["title"], x["detail"], x["evidence"]))
        except (ImportError, OSError, ValueError):
            pass
        return f


class E2State(BaseExpert):
    """状态专家（规则启发式 + LLM 语义增强）：正文与状态追踪表比对"""
    code, name = "E2", "状态专家"

    def run(self, ctx):
        f = []
        body = ctx["body"]
        rows = self.led.state_rows()
        if not rows:
            f.append(Finding("E2", "info", "状态追踪表为空", "请先初始化 T10 台账", "ledger/state.csv"))
            return f
        for pair in self.qr.get("state_conflict_pairs", []):
            lh = pair["ledger_has"]
            bh = pair["body_has"]
            hit_rows = [r for r in rows if lh in (r.get("伤势") or "") or lh in json_flat(r)]
            positions = find_unnegated(body, bh) if bh else []
            if not hit_rows or not positions:
                continue
            # 施动者归属：「双手」必须出现在台账命中对象的同一分句里。
            # 全文存在性判断会把「叶孤鸿双手负后」误判成叶尘的状态矛盾。
            names = [r.get("对象", "") for r in hit_rows if r.get("对象")]
            owned = False
            for pos in positions:
                left = max([body.rfind(ch, 0, pos) for ch in "。！？；\n"] + [-1])
                right_candidates = [body.find(ch, pos) for ch in "。！？；\n" if body.find(ch, pos) >= 0]
                right = min(right_candidates) if right_candidates else len(body)
                clause = body[left + 1:right]
                if not names or any(n in clause for n in names):
                    owned = True
                    break
            if owned:
                who = "、".join(names)
                f.append(Finding("E2", "critical",
                                 "状态矛盾：台账[%s]已记录「%s」，正文出现「%s」" % (who, lh, bh),
                                 "连续性事故，发布前必须修正", "state.csv 伤势列 ↔ 正文关键词「%s」" % bh))
        # 混合专家分层：规则层永不路由化（不变量检查）；
        # 语义层仅在路由命中时启用，避免每章生成任务包浪费会话上下文。
        if ctx.get("routed", True) or not self.qr.get("split_hybrid_experts", False):
            prompt = ("对照以下状态表 JSON 与本章正文，找出境界/法宝/灵石/人脉不一致之处，"
                      "仅输出 JSON 数组[{severity,title,detail,evidence}]，无问题输出 []。"
                      "severity 取 critical/warning/info，evidence 必须引用正文位置或台账行。\n"
                      "状态表：%s\n正文：%s")
            f += self.llm.enhance(self.code, prompt, {"state": rows[:10]}, body, ctx)
        return f


class E3Timeline(BaseExpert):
    """时间线专家（规则算术 + LLM 增强）：年份提取与台账比对"""
    code, name = "E3", "时间线专家"

    def run(self, ctx):
        f = []
        body = ctx["body"]
        last = self.led.timeline_last_year()
        # 年份：2—4 位数字。原先只认 4 位（1[5-9]xx / [2-9]xxx），
        # 仙侠/架空常用三位纪年（如「409 年」）会全部漏提，导致下游年份比对永远为空。
        years = []
        for m in re.finditer(r"([1-9]\d{1,3})\s*年", body):
            head = body[max(0, m.start() - 6):m.start()]
            tail = body[m.end():m.end() + 4]
            # 「走了 15 年」「X 年之后」是历时，不是叙事纪年
            if any(w in head for w in ("走了", "过了", "过去了", "历时", "经过了", "修炼了")):
                continue
            if any(tail.startswith(w) for w in ("之后", "后", "过去", "之间", "间", "里")):
                continue
            years.append(int(m.group(1)))
        if last and years:
            try:
                base_year = int(last.get("叙事年份") or 0)
            except ValueError:
                base_year = 0
            for y in years:
                if base_year and y < base_year:
                    f.append(Finding("E3", "warning",
                                     "正文年份 %d 早于台账最新叙事年 %d（若为倒叙请忽略）" % (y, base_year),
                                     "时间线回溯检查", "timeline.csv 末行 ↔ 正文「%d 年」" % y))
        # 闭关算术：入关 X 年 + N 年 → 出关应为 X+N（语序鲁棒：入关基数缺失时用台账末年；re.S 跨段落）
        # 时长必须紧贴「年之后/后/过去/间」或「闭关X年」，不能取任意「X年」——
        # 语序为「409 年，叶尘闭关。三年之后，412 年出关」时，原式会把纪年 409 误当时长。
        dur = None
        md = re.search(r"([一二三四五六七八九十百两\d]+)\s*年(?:之后|后|过去|之间|间|里)", body)
        if md:
            dur = cn_num(md.group(1))
        else:
            md = re.search(r"(?:闭关|修炼|一过)\s*([一二三四五六七八九十百两\d]+)\s*年", body)
            if md:
                dur = cn_num(md.group(1))
        m = re.search(r"(\d{3,4})\s*年出关", body)
        if m and dur:
            cout = int(m.group(1))
            cin = None
            m2 = re.search(r"(\d{3,4})\s*年.*?闭关", body)
            if m2:
                cin = int(m2.group(1))
            elif last and last.get("叙事年份"):
                try:
                    cin = int(last["叙事年份"])
                except ValueError:
                    cin = None
            if cin and dur and cin + dur != cout:
                base_src = "正文入关年" if m2 else "timeline.csv 末行(%d年)" % cin
                f.append(Finding("E3", "critical",
                                 "时间算术错误：%d 年 + 闭关 %d 年 ≠ 出关 %d 年（应为 %d）" % (cin, dur, cout, cin + dur),
                                 "时间线漂移，发布前必须修正",
                                 "%s ↔ 正文「%s」" % (base_src, m.group(0)[:30])))
        # 语义层：时间跳跃的叙述衔接是否清楚。tier 声明为 rule+llm，
        # 原先从不调用 enhance——配置说一套、实现做一套，属参数与实际不符。
        # 仅在被路由命中（本章确有时间跳跃）时启用，避免每章生成任务包。
        # C129：缺省极性统一为 True（与 E2/E11 一致）。此前为 False，与另外两个
        # 读 routed 的专家相反——生产路径恒显式写入该键故不生效，但直接调用
        # run(ctx) 时会静默关掉语义层，属潜伏陷阱。守卫 qa_c129 第 4 测锁定一致性。
        if ctx.get("routed", True):
            prompt = ("检查本章时间处理的读者可读性：时间跳跃处是否有明确锚点"
                      "（如「三年后」「次年春」）、倒叙与顺叙的切换是否交代清楚、"
                      "是否存在同一事件被写成两个时间的矛盾。"
                      "仅输出 JSON 数组 [{severity,title,detail,evidence}]，无问题输出 []。\n\n"
                      "时间线台账末条与本章提取的年份（JSON）：%s")
            f += self.llm.enhance(self.code, prompt,
                                  {"时间线末条": last or {}, "正文年份": years[:5]},
                                  body, ctx)
        return f


class E4Foreshadow(BaseExpert):
    """伏笔专家（纯规则 + 登记总线）：到期提醒 / 超期拦截 / 揭秘后留新钩"""
    code, name = "E4", "伏笔专家"

    def run(self, ctx):
        f = []
        n = ctx["chapter_no"]
        # 揭秘旧钩子时必埋新钩子（教程库 07_003）：钩子类检查并入 E4 基线，
        # 因伏笔回收可在任意章发生，挂在路由专家 E7 会漏检。
        rows = self.led.load("foreshadow")
        revealed = [r for r in rows if _int(r.get("实际回收章")) == n]
        planted = [r for r in rows if _int(r.get("埋设章")) == n]
        need = self.qr.get("new_hook_per_reveal", 1)
        if revealed and len(planted) < len(revealed) * need:
            f.append(Finding("E4", "warning",
                             "本章回收 %d 条伏笔，仅新埋 %d 条（建议至少 %d 条）" % (
                                 len(revealed), len(planted), len(revealed) * need),
                             "揭秘旧钩子时同步埋新钩，否则读者拿到答案后失去追读理由；"
                             "净增数仍受 T8 存活 ≤15 条上限约束",
                             "foreshadow.csv 实际回收章=%d / 埋设章=%d" % (n, n)))
        due, overdue = self.led.foreshadow_due(n, self.qr.get("foreshadow_due_window", 10))

        def _desc(row):
            # hidden 行仍须参与超期检查，但不得把剧透描述写进作者可读报告。
            if (row.get("可见性") or "").strip() in ("hidden", "meta"):
                return "(隐藏伏笔，内容已脱敏)"
            return (row.get("表层提示") or row.get("伏笔内容") or "")[:30]

        for r in overdue:
            f.append(Finding("E4", "critical", "伏笔 %s 已超期未回收（计划第 %s 章回收）" % (r["编号"], r["计划回收章"]),
                             _desc(r), "foreshadow.csv 行[%s]" % r["编号"]))
        for r in due:
            f.append(Finding("E4", "warning", "伏笔 %s 距计划回收（第 %s 章）≤ %d 章，请置顶进章纲" % (
                r["编号"], r["计划回收章"], self.qr.get("foreshadow_due_window", 10)),
                _desc(r), "foreshadow.csv 行[%s]" % r["编号"]))
        return f


class E5Naming(BaseExpert):
    """名词专家（纯规则）：表外专名检测（防名词漂移/幻觉造名）"""
    code, name = "E5", "名词专家"

    def run(self, ctx):
        f = []
        body = ctx["body"]
        known = set()
        variants = set()
        for r in self.led.naming_table():
            if r.get("正名"):
                known.add(r["正名"])
                for v in (r.get("禁用变体") or "").split("/"):
                    if v.strip():
                        variants.add(v.strip())
        # 先抹除正名再查变体：变体可能是正名的子串（如「三十七烽台」⊂「第三十七烽台」），
        # 直接子串匹配会把正确写法误判为禁用变体。
        scan_body = body
        for k in sorted(known, key=len, reverse=True):
            scan_body = scan_body.replace(k, "")
        for v in variants:
            if v in scan_body:
                f.append(Finding("E5", "critical", "禁用变体「%s」出现，应为「%s」" % (
                    v, next((r["正名"] for r in self.led.naming_table() if v in (r.get("禁用变体") or "")), "?")),
                    "名词漂移", "naming.csv"))
        # 启发式：弯引号对话也纳入（原版只识别「」《》与英文直引号，本书对话全部漏检）
        counts, explicit = extract_name_candidates(body, with_explicit=True)
        novel = []
        for c, n in counts.items():
            if c in known or any(c in k or k in c for k in known if len(k) >= 2):
                continue
            # 「此人名叫X」是作者主动引入的新专名，出现 1 次也必须报；
            # 偶然出现的短语仍按 2 次阈值压噪。
            if n < 2 and c not in explicit:
                continue
            novel.append(c)
        if novel:
            f.append(Finding("E5", "warning", "发现 %d 个名词表外专名：%s" % (len(novel), "、".join(sorted(novel)[:6])),
                             "请确认并登记入 T11 名词表（AI 不得擅造设定）", "正文引号/模式匹配"))
        return f


def _int(v, default=0):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return default


def _split(v):
    return [x.strip() for x in str(v or "").replace("、", "/").split("/") if x.strip()]


class E6Persona(BaseExpert):
    """人设一致性专家（规则+LLM）：底线违规 / 记忆点欠账 / 行为底层逻辑缺位。

    第一性原理：读者判断"活人"= 可预测性（底层逻辑稳定）+ 意外性（反差细节）。
    规则层只查可证伪的硬事实（底线短语、复现间隔），语义层交 WorkBuddy 判人设崩塌。
    """
    code, name = "E6", "人设专家"

    def run(self, ctx):
        f = []
        body, n = ctx["body"], ctx["chapter_no"]
        rows = self.led.characters_in(body)
        if not rows:
            f.append(Finding("E6", "info", "本章无台账人物出场，规则检查跳过",
                             "人物卡未登记时无法判定，先补 T4/T15", "ledger/character.csv"))
        for r in rows:
            who = r.get("姓名", "?")
            for bad in _split(r.get("禁忌行为")):
                if bad not in body:
                    continue
                # 否定语境不算违规：「他从不杀妇孺」不是底线破坏
                positions = find_unnegated(body, bad)
                if not positions:
                    f.append(Finding("E6", "info",
                                     "%s 的禁忌行为「%s」仅出现在否定语境，不构成违规" % (who, bad),
                                     "已自动排除否定表述，无需处理", "character.csv[%s]" % who))
                    continue
                evidence = "character.csv[%s].禁忌行为 ↔ 正文关键词「%s」" % (who, bad)
                # 迭代式状态化 RAG：发现人设疑似冲突时，自动回溯历史原文作证据。
                # 索引不存在则静默跳过——检索是增强项，不是依赖。
                try:
                    import json as _json
                    from retrieval import search as _search
                    idx_path = self.cfg.get("repetition", {}).get("evidence_index", "")
                    if not idx_path:
                        idx_path = os.path.join(str(self.led.base), "..", "index.json")
                    if os.path.exists(idx_path):
                        idx = _json.load(open(idx_path, encoding="utf-8"))
                        hits = _search(idx, "%s %s" % (who, r.get("行为底层逻辑", "")),
                                       top=3, exclude_chapter=n)
                        if hits:
                            evidence += "；历史呼应章 " + ",".join(
                                "C%d" % h["chapter"] for h in hits)
                except (ImportError, OSError, ValueError, TypeError):
                    pass
                f.append(Finding("E6", "critical",
                                 "人设底线违规：%s 出现禁忌行为「%s」（第 %d 处，非否定语境）" % (
                                     who, bad, positions[0]),
                                 "违反行为底层逻辑，发布前必须改写；若为剧情必需须走变更登记重构底线",
                                 evidence))
            if not (r.get("行为底层逻辑") or "").strip():
                f.append(Finding("E6", "warning", "%s 未登记行为底层逻辑" % who,
                                 "无底层逻辑即无法判定崩人设，群像长篇必填", "character.csv[%s]" % who))
            last = _int(r.get("上次记忆点章"))
            gap = _int(r.get("记忆点复现间隔"), 20)
            if last and n - last > gap:
                f.append(Finding("E6", "warning",
                                 "%s 记忆点欠账：距上次复现已 %d 章（阈值 %d）" % (who, n - last, gap),
                                 "外貌记忆点/习惯细节长期不复现 → 角色沦为纸片人；本章至少复现 1 次",
                                 "character.csv[%s].上次记忆点章=%d" % (who, last)))
        prompt = self.cfg.get("experts", {}).get("E6", {}).get(
            "prompt", "对照人物卡检查本章是否人设崩塌：行为是否违反底层逻辑，是否只用标签直说而非事件展现。"
                      "仅输出 JSON 数组[{severity,title,detail,evidence}]，无问题输出[]。")
        # 检查类任务可读 hidden 整行，但字段级私藏（作者私藏过往）永不外泄。
        safe_cards = [{k: v for k, v in r.items()
                       if k not in GENERATION_DROP.get("character", [])}
                      for r in rows[:6]]
        f += self.llm.enhance("E6", prompt, {"人物卡": safe_cards}, body, ctx)
        return f


class E8Ensemble(BaseExpert):
    """群像席位专家（规则+LLM）：席位重叠 / 出场欠账 / 引入事件缺失 / 共同目标缺位。"""
    code, name = "E8", "群像专家"

    def run(self, ctx):
        f = []
        body, n = ctx["body"], ctx["chapter_no"]
        rows = [r for r in self.led.load("ensemble")
                if r.get("状态") in ("", "活跃", "进行中")]
        if not rows:
            f.append(Finding("E8", "info", "群像席位表为空",
                             "先填 T16；单人视角作品可忽略", "ledger/ensemble.csv"))
        seats = {}
        for r in rows:
            who, seat = r.get("角色", "?"), (r.get("功能席位") or "").strip()
            if seat:
                if seat in seats:
                    f.append(Finding("E8", "warning",
                                     "群像席位重复：%s 与 %s 同为「%s」" % (seats[seat], who, seat),
                                     "两个角色功能重合 → 读者记不住任一个；需拆席位或合并人物",
                                     "ensemble.csv[%s/%s].功能席位" % (seats[seat], who)))
                else:
                    seats[seat] = who
            first = _int(r.get("首次出场章"))
            if first == n and not (r.get("引入事件") or "").strip():
                f.append(Finding("E8", "warning", "%s 首次登场无引入事件" % who,
                                 "群像人物必须由事件触发入局，否则是空降工具人",
                                 "ensemble.csv[%s].首次出场章=%d" % (who, first)))
        for r, gap in self.led.ensemble_overdue(n):
            f.append(Finding("E8", "warning",
                             "群像欠账：%s 已 %d 章未出场（阈值 %s）" % (
                                 r.get("角色", "?"), gap, r.get("欠账阈值", "30")),
                             "长篇群像需维持席位存在感，可安排支线或提点；不必强行轮流出场",
                             "ensemble.csv[%s].上次出场章=%s" % (r.get("角色", "?"), r.get("上次出场章", ""))))
        if len(rows) > 1 and not any((r.get("共同目标") or "").strip() for r in rows):
            f.append(Finding("E8", "warning", "主角团缺少共同长期目标",
                             "无共同目标则群像只是一群同场的人，无法共担长线剧情",
                             "ensemble.csv 共同目标列全空"))
        prompt = self.cfg.get("experts", {}).get("E8", {}).get(
            "prompt", "按群像席位表检查本章：新人物是否由事件引入、各角色反应是否可区分、"
                      "是否有人抢主角风头。仅输出 JSON 数组，无问题输出[]。")
        f += self.llm.enhance("E8", prompt, {"席位表": rows[:8]}, body, ctx)
        return f


class E9CP(BaseExpert):
    """CP 关系专家（规则+LLM）：天然冲突 / 致命吸引 / 阶段跳跃 / 偏爱未具象。"""
    code, name = "E9", "CP关系专家"

    def run(self, ctx):
        f = []
        body, n = ctx["body"], ctx["chapter_no"]
        rows = [r for r in self.led.load("cp")
                if r.get("状态") in ("", "进行中", "活跃")]
        if not rows:
            f.append(Finding("E9", "info", "CP 关系表为空",
                             "无感情线的作品可忽略；填写后才会做阶段剧透检查", "ledger/cp.csv"))
        for r in rows:
            rid = r.get("关系编号", "?")
            pair = "%s×%s" % (r.get("角色A", "?"), r.get("角色B", "?"))
            if not (r.get("天然冲突") or "").strip():
                f.append(Finding("E9", "warning", "CP %s（%s）缺少天然冲突" % (rid, pair),
                                 "只有和谐无对抗 → 感情线发干，糖写不长", "cp.csv[%s].天然冲突" % rid))
            if not (r.get("致命吸引") or "").strip():
                f.append(Finding("E9", "warning", "CP %s（%s）缺少致命吸引" % (rid, pair),
                                 "只有冲突无吸引 → 走到一起显得硬凑", "cp.csv[%s].致命吸引" % rid))
            allowed = _int(r.get("允许下一阶段章"))
            markers = _split(r.get("下一阶段标志"))
            if allowed and markers and n < allowed and any(m in body for m in markers):
                f.append(Finding("E9", "critical",
                                 "CP 阶段提前：%s 在第 %d 章出现下一阶段标志（计划第 %d 章）" % (
                                     pair, n, allowed),
                                 "感情线越过铺垫直接跳阶段，读者会觉突兀且提前消耗张力",
                                 "cp.csv[%s].允许下一阶段章=%d ↔ 正文标志「%s」" % (
                                     rid, allowed, markers[0])))
            if any(k in body for k in ("偏爱", "特殊对待", "例外", "只给他")) and \
                    not (r.get("偏爱证据") or "").strip():
                f.append(Finding("E9", "warning", "CP %s 写到偏爱但无具象证据" % rid,
                                 "偏爱必须落到细节动作（例：同一块饼只给女主加馅），不能直说",
                                 "cp.csv[%s].偏爱证据 为空 ↔ 正文偏爱关键词" % rid))
        due, overdue = self.led.cp_due(n, self.qr.get("cp_due_window", 5))
        for r in overdue:
            f.append(Finding("E9", "warning",
                             "CP %s 阶段计划已过 %d 章仍未推进" % (
                                 r.get("关系编号", "?"), n - _int(r.get("允许下一阶段章"))),
                             "关系悬停过久会失去张力，需在卷纲重排", "cp.csv 允许下一阶段章"))
        prompt = self.cfg.get("experts", {}).get("E9", {}).get(
            "prompt", "检查本章 CP 推进：冲突与吸引是否同时存在、偏爱是否具象、"
                      "阶段推进是否有足够铺垫。仅输出 JSON 数组，无问题输出[]。")
        # 检查类任务必须看得到 hidden 行（FROZEN 剧透处理原则）：
        # 用 visible_rows 会把 hidden CP 全过滤掉，检查者拿空表判「通过」。
        f += self.llm.enhance("E9", prompt, {"CP表": rows[:6]}, body, ctx)
        return f


class E10Growth(BaseExpert):
    """人物成长线专家（规则+LLM）：无理由成长 / 反向成长洗白 / 成长断节。"""
    code, name = "E10", "成长线专家"

    def run(self, ctx):
        f = []
        body, n = ctx["body"], ctx["chapter_no"]
        rows = self.led.load("growth")
        if not rows:
            f.append(Finding("E10", "info", "成长线表为空",
                             "先填 T15；长篇每人至少一条核心/辅助/反向成长线", "ledger/growth.csv"))
        for r in rows:
            who, typ = r.get("角色", "?"), r.get("成长类型", "")
            stage = _int(r.get("阶段序号"))
            trigger = _int(r.get("触发章"))
            change = _int(r.get("改变章"))
            if not typ:
                f.append(Finding("E10", "warning", "%s 未声明成长类型" % who,
                                 "须标注核心成长线/辅助成长线/反向成长线", "growth.csv[%s]" % who))
            if stage >= 2 and not (r.get("触发事件") or "").strip():
                f.append(Finding("E10", "critical", "%s 已进入改变阶段但无触发事件" % who,
                                 "无理由成长是崩人设的高发形态：困境→挣扎→改变→沉淀缺一不可",
                                 "growth.csv[%s].阶段序号=%d" % (who, stage)))
            if stage >= 2 and change and trigger and change < trigger:
                f.append(Finding("E10", "critical", "%s 改变章(%d)早于触发章(%d)" % (who, change, trigger),
                                 "因果倒置，台账本身矛盾", "growth.csv[%s]" % who))
            if "反向" in typ and stage >= 2 and not (r.get("沉淀章") or "").strip():
                f.append(Finding("E10", "warning", "%s 反向成长缺沉淀章，易被判为强行洗白" % who,
                                 "反派成长≠洗白：必须经困境→挣扎→改变→沉淀，结局可悲剧但逻辑要闭环",
                                 "growth.csv[%s].沉淀章 为空" % who))
            if change and n >= change:
                for kw in _split(r.get("起点状态")):
                    if len(kw) >= 2 and kw in body:
                        f.append(Finding("E10", "warning",
                                         "%s 已进入改变阶段，正文仍出现起点状态「%s」" % (who, kw),
                                         "若刻意回潮须写清触发倒退的事件，否则视为成长断节",
                                         "growth.csv[%s].改变章=%d ↔ 正文「%s」" % (who, change, kw)))
        prompt = self.cfg.get("experts", {}).get("E10", {}).get(
            "prompt", "按困境→挣扎→改变→沉淀四段检查本章人物成长：是否无理由突变、"
                      "是否跳过挣扎过程、反派是否强行洗白。仅输出 JSON 数组，无问题输出[]。")
        f += self.llm.enhance("E10", prompt, {"成长线": rows[:6]}, body, ctx)
        return f


class E11SceneMap(BaseExpert):
    """场景/地图一致性专家（规则+LLM，C050 新增）。

    第一性原理：地点、空间、环境是独立于人物/状态/伏笔的不变量。
    它不应长期寄生在 E2/E3/E5 的副产物里；但真实事故样本不足，
    故 E11 只作为路由专家，不进基线。

    规则层不重写 transition.py 的状态机：run_pipeline 预先算出
    transition_findings 并注入 ctx；E11 单独运行时也可自行调用。
    """

    code, name = "E11", "场景地图专家"
    # C054 修复（C053 发现「词表过宽致规则空转」）：旧词表含单字通名
    # （光/声/雨/火/冷/热等），4998 章真实语料中感官计数=0 仅 2 章，
    # E11-2 恒不触发。新词表只用双字感官动词，经 4998 章标定命中率
    # 22.97%（旧 0%、体感属性组 39.8%、环境实体组 54.1%），既有区分度
    # 又不章章报警。C053 历史证据用冻结词表（见 c053_e11_evidence.py）。
    SENSORY = ("看见", "望见", "瞧见", "瞥见", "听见", "听到",
               "嗅到", "闻到", "摸到", "触到", "望向", "打量")
    TRANSITION_MARKERS = ("离开", "来到", "进入", "走出", "回到", "穿过", "抵达",
                          "转过", "另一侧", "片刻后", "与此同时")

    def _transition_findings(self, ctx):
        tf = ctx.get("transition_findings")
        if tf is not None:
            if ctx.get("transition_findings_in_report"):
                return [], "主链已计入报告"
            return [x for x in tf if isinstance(x, dict)], "主链注入"
        scenes = ctx.get("scenes_doc")
        # C052：空列表/空对象也是「已提供但结构非法」，必须交给
        # transition.check() 产出 critical；不能与「未提供」混同后静默跳过。
        if scenes is None:
            return None, "未提供场景序列"
        try:
            import transition
            tr = (self.cfg.get("transition") or {})
            block = tr.get("block_on_forbidden")
            got = transition.check(scenes, str(getattr(self.led, "base", "") or ""),
                                   ctx.get("chapter_no", 0),
                                   block_on_forbidden=block)
            return [x for x in got if isinstance(x, dict)], "E11 自调用 transition.check"
        except (ImportError, OSError, ValueError, TypeError) as ex:
            return [{"severity": "warning", "title": "场景状态转移检查失败",
                     "detail": str(ex), "evidence": "E11.transition"}], "执行失败"

    def _place_candidates(self, body):
        try:
            import symbolic
            pattern = r"([\u4e00-\u9fa5]{2,8}?(?:%s))" % symbolic.PLACE_SUFFIX
            return sorted(set(re.findall(pattern, body or "")))
        except (ImportError, re.error):
            return []

    def run(self, ctx):
        f = []
        body = ctx.get("body", "") or ""
        n = ctx.get("chapter_no", 0)
        tf, source = self._transition_findings(ctx)
        if tf is None:
            # 不把「没查」写进报告制造假发现；显式 stderr 即可。
            print("[E11] 未提供场景序列，场景状态转移未执行（不是检查通过）",
                  file=sys.stderr)
        else:
            for x in tf:
                f.append(Finding(
                    "E11", x.get("severity") or "warning",
                    x.get("title") or "场景状态转移发现",
                    x.get("detail") or "",
                    x.get("evidence") or "E11.transition/%s" % source))

        known_rows = [r for r in self.led.load("naming")
                      if any(k in str(r.get("类别", "") or r.get("类型", "") or "")
                             for k in ("地点", "地名", "场景", "地图"))]
        known = set(str(r.get("正名", "") or r.get("名称", "")).strip()
                    for r in known_rows)
        known.discard("")
        # 正文裸扫地点候选噪声高（「他知道」「仿佛一片无边的海」都会命中通名），
        # 只在提供了场景序列、确认本章进入场景治理时启用；否则归 E5 实体规则。
        if ctx.get("scenes_doc") or tf:
            candidates = self._place_candidates(body)
            novel = [p for p in candidates if len(p) >= 3 and p not in known]
            if novel:
                f.append(Finding(
                    "E11", "warning", "正文出现 %d 个地点候选未登记：%s" % (
                        len(novel), "、".join(novel[:6])),
                    "地点与人物/势力同属实体身份；若为本作地名须登记名词表，避免后续场景漂移",
                    "正文地点模式 ↔ naming.csv 地点类"))

            switches = sum(body.count(m) for m in self.TRANSITION_MARKERS)
            sensory = sum(body.count(m) for m in self.SENSORY)
            if switches >= 2 and sensory == 0:
                f.append(Finding(
                    "E11", "warning", "多场景切换但全章无环境锚点",
                    "连续切换地点却无感官/具体环境细节，读者难以建立空间感",
                    "正文场景切换标记=%d，环境锚点=0" % switches))

        # C059：E11 进基线后必须遵守与其他 rule+llm 专家相同的语义层门控。
        # 基线专家每章跑规则层，但 LLM 任务包只在路由命中时生成，
        # 否则每章多一个会话任务包（成本失控且无谓上下文占用）。
        if not ctx.get("routed", True):
            return f
        prompt = self.cfg.get("experts", {}).get("E11", {}).get(
            "prompt",
            "检查本章场景与地图一致性：地点切换是否有锚点、空间关系是否自洽、"
            "环境描写是否承担信息增量而非空铺陈。仅输出 JSON 数组"
            "[{severity,title,detail,evidence}]，无问题输出[]。\n\n"
            "本书地点与场景数据（JSON）：%s")
        safe_rows = [{k: v for k, v in r.items() if k not in GENERATION_DROP.get("naming", [])}
                     for r in known_rows[:8]]
        f += self.llm.enhance("E11", prompt, {"地点表": safe_rows,
                                              "场景序列": ctx.get("scenes_doc") or {}},
                              body, ctx)
        return f


class LLMOnlyExpert(BaseExpert):
    """纯 LLM 档专家（E7 节奏质感）：规则层为空，全部依赖语义判断。

    早期在 dry_run 时提前 return 占位，绕过了 enhance 的任务包生成逻辑——
    而 workbuddy 模式恒为 dry_run，等于 E7 永远不产出任务包、也不做任何检查，
    是「该参与而实际未参与」。现在统一交给 enhance：它内部已区分
    workbuddy（生成任务包）/ api（直调）/ 未配置（降级）。
    """
    def run(self, ctx):
        prompt = self.cfg["experts"].get(self.code, {}).get("prompt") or (
            "检查本章节奏与质感：场景切换是否有锚点、段落长度是否有起伏、"
            "是否存在说明文式倾倒设定、对话与动作比例是否失衡。"
            "仅输出 JSON 数组 [{severity,title,detail,evidence}]，无问题输出 []。\n\n"
            "本章章纲（JSON）：%s")
        findings = self.llm.enhance(self.code, prompt,
                                    {"outline": ctx.get("outline", "")},
                                    ctx["body"], ctx)
        return findings or [Finding(self.code, "info", "无发现", "", "")]


def json_flat(row):
    return " ".join(str(v) for v in row.values())


def cn_num(s):
    """中文数字/阿拉伯数字 → int。支持十/百/千（仙侠长闭关常见「百年」）。"""
    s = str(s or "").strip()
    if s.isdigit():
        return int(s)
    m = {"两": 2, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7,
         "八": 8, "九": 9, "十": 10}
    for unit, scale in (("千", 1000), ("百", 100)):
        if unit in s:
            a, _, b = s.partition(unit)
            high = (m.get(a, 1) if a else 1) * scale
            return high + (cn_num(b) if b else 0)
    if len(s) == 1:
        return m.get(s, 0)
    if "十" in s:
        a, _, b = s.partition("十")
        return (m.get(a, 1) if a else 1) * 10 + (m.get(b, 0) if b else 0)
    return 0


EXPERT_CLASSES = {
    "E1": E1Hard, "E2": E2State, "E3": E3Timeline,
    "E4": E4Foreshadow, "E5": E5Naming,
    "E6": E6Persona, "E7": LLMOnlyExpert,
    "E8": E8Ensemble, "E9": E9CP, "E10": E10Growth,
    "E11": E11SceneMap,
}


def build_experts(cfg, ledger, llm):
    """按配置实例化专家（MoE 专家注册表）"""
    out = {}
    for code, meta in cfg.get("experts", {}).items():
        cls = EXPERT_CLASSES.get(code)
        if cls:
            e = cls(cfg, ledger, llm)
            e.code, e.name = code, meta.get("name", cls.name)
            out[code] = e
    return out


# C139-ITER：设计-构造-实现三对一致性的只读契约审计。
# 语义层产出形态是平台模式约束（workbuddy=任务包占位、api=回填结论），
# 不是专家能力缺失（C136 铁律）；本函数只输出对照，不接主链、不改行为。
_DECLARED_CAP = {
    "rule": (True, False),       # (规则层, 语义层)
    "rule+llm": (True, True),
    "llm": (False, True),
}


def _run_source(cls):
    """取类 run() 的源码；AST 优先，退化到 inspect。"""
    import inspect
    try:
        return inspect.getsource(cls.run)
    except (OSError, TypeError):
        return ""


def expert_contract_audit(cfg):
    """逐专家输出 tier 声明 / 实现类 / 规则层 / 语义层 / 运行时产出形态。

    只读：不实例化、不调用模型、不改配置。供 qa 断言三对一致性：
    - design_construct：tier 声明的能力 vs 实现类 run() 源码中的能力；
    - design_runtime：workbuddy 模式下 rule+llm / llm 的语义层只产 info 任务包。
    """
    import ast
    rows = []
    for code, meta in (cfg.get("experts") or {}).items():
        cls = EXPERT_CLASSES.get(code)
        declared = (meta.get("tier") or "").strip()
        want_rule, want_llm = _DECLARED_CAP.get(declared, (None, None))
        src = _run_source(cls) if cls else ""
        has_llm = ".enhance(" in src
        # 规则层：run() 内 append(Finding(...)) 的实质规则产出。
        # LLMOnlyExpert 只有 return findings or [Finding(占位)]，不算规则层。
        has_rule = ("append(Finding(" in src)
        mode = ((cfg.get("meta") or {}).get("mode") or "workbuddy")
        if mode == "workbuddy" and (want_llm or has_llm):
            runtime = "info_task_pack"
        elif want_llm or has_llm:
            runtime = "verdict_or_task_pack"
        else:
            runtime = "rule_findings_only"
        rows.append({
            "code": code,
            "name": meta.get("name", ""),
            "declared_tier": declared,
            "impl_class": cls.__name__ if cls else "",
            "declared_rule": want_rule,
            "declared_llm": want_llm,
            "impl_rule": has_rule,
            "impl_llm": has_llm,
            "contract_ok": (want_rule == has_rule and want_llm == has_llm),
            "runtime_semantic": runtime,
        })
    return {"total": len(rows), "all_contract_ok": all(r["contract_ok"] for r in rows),
            "rows": rows}
