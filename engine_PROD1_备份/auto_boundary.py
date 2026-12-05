# -*- coding: utf-8 -*-
"""auto_boundary.py — 原六条边界的自动兜底（零第三方依赖）

解决 FROZEN.md 第十四节里两项仍标「部分自动/需人填」的边界：

1. **不许清单自动推导**：不许清单本质是「本章不得提前兑现的事物」，可从三个
   确定性来源推导，不是猜作者意图——
   - 节点保护（卷末终局 / 全书终局 / 不可逆节点）
   - character.csv 的「禁忌行为」（人设底线）
   - foreshadow.csv 未回收伏笔的谜底/表层提示
   推导结果写入 finding 的 detail，供作者直接抄进章卡，缺失不再「仅 warning」。

2. **同义改写旧值自动候选**：辐射同步只做字符串精确匹配，改值后「陨落→身死」
   这类语义改写会漏。本模块不假装能用字符级解决语义，但能自动生成候选集——
   - 台账别名表（id_map.csv / character.csv 别名列）里的同实体异名
   - 复合词拆分后的子串（「苏挽剑心」→「苏挽」「剑心」）
   - 常见同义动词/称谓映射（陨落/身死/殒命 …）——规则表，可审计可扩充
   候选喂给 governance.radiate / find_residue 扩展扫描，把「人工补旧值」变成
   「自动生成候选 + 报告里列出，人只做确认」。

设计原则：只生成结论与建议，不自动改写任何文件（FROZEN.md:296 决策边界）。
"""
import os
import re
from difflib import SequenceMatcher

# 常见同义改写映射。只收「同一实体的不同字面」，不收近义概念（那会误报）。
# 每条是 (规范词, [同义写法])；辐射时用旧值反查同义，生成候选旧值。
SYNONYM_GROUPS = [
    ("陨落", ["身死", "殒命", "毙命", "丧命", "归天", "薨"]),
    ("突破", ["破境", "晋升", "进阶", "踏入", "跨入"]),
    ("母亲", ["娘", "娘亲", "母亲大人", "生母"]),
    ("父亲", ["爹", "爹爹", "家父", "生父"]),
    ("师父", ["师尊", "师傅", "先生", "授业恩师"]),
    ("死", ["亡", "殁", "故去", "离世", "咽气"]),
    ("剑心", ["剑意", "心剑", "剑道之心"]),
    ("内门", ["内门弟子", "核心弟子", "亲传"]),
    ("赐剑籍", ["赐予剑籍", "授予剑籍", "登记剑籍"]),
    ("留锋二字", ["留锋", "留锋二字之约", "留锋之诺"]),
]

_GENERIC_SUFFIX = ("二字", "之约", "之诺", "真相", "大人", "弟子", "恩师")
_MIN_CAND_LEN = 2


def _read(fp):
    try:
        with open(fp, encoding="utf-8-sig") as f:
            return f.read()
    except (OSError, UnicodeError):
        return ""


def _csv_rows(fp):
    """极简 CSV 读取（不依赖 csv 模块的复杂转义，项目台账为简单逗号分隔）。"""
    import csv
    try:
        with open(fp, encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))
    except (OSError, UnicodeError, ValueError):
        return []


def _pick_table(ledger_dir, name):
    """在台账目录（含子目录）里找 name.csv / name.json。"""
    if not ledger_dir or not os.path.isdir(ledger_dir):
        return None
    for root, _dirs, files in os.walk(ledger_dir):
        for fn in files:
            if fn == name + ".csv" or fn == name + ".json":
                return os.path.join(root, fn)
    return None


def _find_ledger_dir(base):
    """从项目根找 04_台账 目录。"""
    if not base or not os.path.isdir(base):
        return None
    for root, dirs, _files in os.walk(base):
        for d in dirs:
            if d in ("04_台账", "ledger", "台账"):
                return os.path.join(root, d)
    return None


def _split_items(value):
    """台账字段里的多值切分：、，,／/；; 都算分隔符。"""
    if not value:
        return []
    return [x.strip() for x in re.split(r"[、，,／/；;]", str(value)) if x.strip()]


# ---------------------------------------------------------------------------
# 一、不许清单自动推导
# ---------------------------------------------------------------------------

def _extract_node_segments(base, plan_path=None):
    """从总案/卷纲原文提取节点片段，**保留** ／ 与括号作为边界。

    与 governance.extract_node_protection 用同样的三类锚点，但不做清洗——
    那份清洗为子串匹配服务（删掉标点），这里为拆节点服务（必须留边界）。
    """
    out = []
    files = []
    if plan_path and os.path.exists(plan_path):
        files.append(plan_path)
    for name in ("00_创作总案.md", "01_六卷总纲.md"):
        for root, _dirs, fs in os.walk(base or ""):
            if name in fs:
                files.append(os.path.join(root, name))
    for fp in dict.fromkeys(files):
        text = _read(fp)
        rel = _rel(fp, base)
        for m in re.finditer(r"(?:第?[一二三四五六七]卷|[卷][一二三四五六七])末[，、]?([^\n|。]{4,80})", text):
            out.append((m.group(1).strip(), "%s:「%s」" % (rel, m.group(0)[:28])))
        for m in re.finditer(r"(?:大结局|终章|全书最后)[：:，、]?([^\n|。]{4,80})", text):
            out.append((m.group(1).strip(), "%s:「%s」" % (rel, m.group(0)[:28])))
        for m in re.finditer(r"([^\n|。]{4,50})(?:从此)?不可逆", text):
            out.append((m.group(1).strip(), "%s:「%s」" % (rel, m.group(0)[:28])))
    return out


def derive_forbidden(base, led=None, plan_path=None):
    """从确定性来源推导「不许清单」，返回去重后的短语列表。

    来源：
      A. governance.extract_node_protection 的节点（卷末/终局/不可逆）
      B. character.csv「禁忌行为」「底线」列
      C. foreshadow.csv 未回收伏笔的「谜底」列（有则取，无则跳过）
      D. 节点保护栏位里显式写「X 不得点破」的 X

    每项为 {"item", "source"}，便于 finding 引用出处（可证伪）。
    """
    out, seen = [], set()

    def add(item, source, strip_neg=False):
        """归一化后加入。

        strip_neg=True 时剥离否定前缀——用于 character.禁忌行为：
        「不铸杀自己人的剑」是底线描述，正文写这句话恰恰是**遵守**底线。
        不许清单要的是「不得发生的事」，故必须反转为「铸杀自己人的剑」，
        否则会把守底线的正文误报成违规（对抗式审查：语义反转）。
        """
        item = str(item)
        item = item.replace("**", "").replace("`", "").replace("*", "")
        item = re.sub(r"^[*\-•\s]+|[*\-•\s]+$", "", item).strip()
        # 去掉孤立的半截括号（原文被正则截断时残留）
        item = re.sub(r"[（(][^）)]*$", "", item).strip()
        item = re.sub(r"^[）)]+", "", item).strip()
        item = item.rstrip("：:").strip()
        item = re.sub(r"(?:不得|不可|禁止|不许|不能)(?:点破|提及|揭|出现|兑现)$", "", item).strip()
        if strip_neg:
            # 「不/从不/没有 + 动词」→ 去掉否定，还原为被禁止的行为本身
            neg = re.match(r"^(?:从不|没有|未曾|不再|不|禁|勿|莫)(.+)$", item)
            if neg and len(neg.group(1)) >= 2:
                item = neg.group(1)
        if not (2 <= len(item) <= 24):
            return
        k = item[:12]
        if k in seen:
            return
        seen.add(k)
        out.append({"item": item, "source": source})

    # A + D：节点保护。
    # 不能直接吃 governance.extract_node_protection 的结果——它返回前会把
    # 「（」「）」「／」全部删掉，「制度性打脸（卷三、卷六）／万人开炉（卷六终局）」
    # 变成「制度性打脸卷三、卷六万人开炉卷六终局」，节点边界永久丢失。
    # 所以从原文重新提取，保留分隔符，拆完再清洗。
    for raw, src in _extract_node_segments(base, plan_path):
        for seg in re.split(r"[／/]", raw):
            seg = re.sub(r"[（(][^）)]*[）)]", "", seg).strip()
            seg = re.sub(r"(?:第?[一二三四五六七八九十\d]+卷|卷[一二三四五六七八九十\d]+)+$", "", seg).strip()
            for part in _split_items(seg):
                add(part, src)

    # B/E：人物禁忌行为
    ledger_dir = led if isinstance(led, str) else _find_ledger_dir(base)
    rows = []
    if led is not None and not isinstance(led, str):
        try:
            rows = led.load("character") or []
        except (OSError, ValueError, KeyError, AttributeError):
            rows = []
    if not rows and ledger_dir:
        rows = _csv_rows(_pick_table(ledger_dir, "character") or "")
    for r in rows:
        who = r.get("姓名", "") or r.get("角色", "")
        for key in ("禁忌行为", "底线", "不许", "禁止行为"):
            for item in _split_items(r.get(key)):
                add(item, "character.csv[%s].%s" % (who, key), strip_neg=True)

    # C：未回收伏笔的谜底（不是所有伏笔都有谜底字段，缺则跳过）
    frows = []
    if led is not None and not isinstance(led, str):
        try:
            frows = led.load("foreshadow") or []
        except (OSError, ValueError, KeyError, AttributeError):
            frows = []
    if not frows and ledger_dir:
        frows = _csv_rows(_pick_table(ledger_dir, "foreshadow") or "")
    for r in frows:
        status = str(r.get("状态", "") or r.get("回收状态", ""))
        if "收" in status and "未" not in status and "回" in status:
            continue          # 已回收的不算不许
        for key in ("谜底", "真相", "核心秘密"):
            for item in _split_items(r.get(key)):
                add(item, "foreshadow.csv[%s].%s" % (r.get("编号", ""), key))

    return out


def forbidden_hint(base, led=None, plan_path=None, limit=8):
    """给作者看的「建议不许清单」文本，直接可抄进章卡。"""
    items = derive_forbidden(base, led, plan_path)
    if not items:
        return ""
    show = items[:limit]
    return "、".join(x["item"] for x in show) + (
        "…（共 %d 项）" % len(items) if len(items) > limit else "")


# ---------------------------------------------------------------------------
# 二、同义改写旧值自动候选
# ---------------------------------------------------------------------------

def synonym_candidates(old_value, alias_rows=None, extra=None):
    """给旧值生成同义/形近候选，供辐射扫描扩展。

    不保证语义正确——返回的是**候选**，由报告列出、人确认。
    这样「同义改写需人工补旧值」变成「自动生成候选，人只确认」。
    """
    old = str(old_value or "").strip()
    if len(old) < 2:
        return []
    cands, seen = [], {old}

    def add(x):
        x = str(x or "").strip()
        if len(x) >= _MIN_CAND_LEN and x != old and x not in seen:
            seen.add(x)
            cands.append(x)

    # 1) 规则同义词表：旧值命中规范词或同义词时，补齐同组其他写法
    for canon, variants in SYNONYM_GROUPS:
        group = [canon] + list(variants)
        if any(v in old or old in v for v in group if v):
            for v in group:
                add(v)
        # 旧值含规范词的可替换形式：「剑祖陨落」→「剑祖身死」
        if canon in old:
            for v in variants:
                add(old.replace(canon, v))

    # 2) 台账别名：同一实体的异名，是最可靠的同义来源
    for r in (alias_rows or []):
        std = r.get("标准名") or r.get("姓名") or r.get("名称") or ""
        aliases = _split_items(r.get("别名")) + _split_items(r.get("异名"))
        if old == std or old in aliases:
            if std:
                add(std)
            for a in aliases:
                add(a)

    # 3) 复合词拆分：去掉常见后缀 / 按顿号拆
    core = old
    for suf in _GENERIC_SUFFIX:
        if core.endswith(suf) and len(core) > len(suf) + 1:
            add(core[:-len(suf)])
    for part in re.split(r"[之的与和]", old):
        if len(part) >= _MIN_CAND_LEN and part != old:
            add(part)

    # 4) 显式补充（调用方从变更登记表读到的历史旧值）
    for x in (extra or []):
        add(x)

    return cands


def expand_radiate_values(old_value, ledger_dir=None, extra=None, limit=20):
    """给 governance.radiate 用的候选旧值全集（含原值）。

    ledger_dir 下 id_map.csv / character.csv 的别名行会被读入。
    """
    alias_rows = []
    if ledger_dir:
        for name in ("id_map", "character", "naming"):
            alias_rows.extend(_csv_rows(_pick_table(ledger_dir, name) or ""))
    out = [old_value] + synonym_candidates(old_value, alias_rows, extra)
    seen, uniq = set(), []
    for x in out:
        if x and x not in seen:
            seen.add(x)
            uniq.append(x)
    return uniq[:limit]


def residue_like(base, old_value, new_value="", min_sim=0.7, max_hits=30):
    """形近残留检测（复用 governance.find_residue，此处提供独立实现以便无侵入调用）。"""
    try:
        from governance import find_residue
        return find_residue(base, old_value, new_value, min_sim, max_hits)
    except (ImportError, OSError, ValueError, TypeError):
        pass
    out = []
    L = len(old_value or "")
    if L < 3:
        return out
    for root, _dirs, files in os.walk(base):
        for fn in files:
            if not fn.endswith(".md"):
                continue
            fp = os.path.join(root, fn)
            for i, line in enumerate(_read(fp).splitlines(), 1):
                line = line.strip()
                if not line or old_value in line or (new_value and new_value in line):
                    continue
                best = 0.0
                for j in range(len(line)):
                    win = line[j:j + L]
                    if len(win) < L:
                        break
                    sim = SequenceMatcher(None, old_value, win).ratio()
                    if sim > best:
                        best = sim
                if best >= min_sim:
                    out.append({"file": _rel(fp, base), "line": i,
                                "text": line[:60], "sim": round(best, 2)})
                    if len(out) >= max_hits:
                        return out
    return out


def _rel(fp, base):
    try:
        return os.path.relpath(fp, base).replace("\\", "/")
    except ValueError:
        return fp
