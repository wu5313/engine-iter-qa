# -*- coding: utf-8 -*-
"""wordcount.py — T6 第⑨项「字数分解」的可验证门禁（零第三方依赖）

解决审查报告 P2：全仓无字数统计/断言，governance.py:346 仅正则存在性检查，
写 0 字或 5000 字都通过。

设计原则（第一性原理）：
  字数 = 信息增量 × 表达密度。只查字数挡不住注水，故本模块**只做字数维度**，
  注水判据复用现有 repetition.check_text / E1Hard（禁词/段落），不新造语义判断。

计数口径（必须显式，否则全角占位符会虚增字数）：
  - count_chars : 去空白后的 Unicode 码点数（含标点，对应番茄「字数」口径）
  - count_han   : 纯汉字数（[\u4e00-\u9fff]），用于识别「标点凑数」
  - 全角占位符（U+3000 全角空格、＿＿＿＿ 下划线填空、□○× 等）一律剔除

失败策略：fail-closed。模块加载/预算解析/配置非法 → critical「检测不完整」，
不得静默放行（FROZEN.md:398「没跑要有输出」）。
"""
import re

# 全角/占位符：这些不算正文字数（BD 表单全角占位符约定、Markdown 填空）
_PLACEHOLDER = re.compile(r"[\u3000\uFF3F_＿□○×●▪◇◆…—\-—]+")
_HAN = re.compile(r"[\u4e00-\u9fff]")
_WS = re.compile(r"\s+")


def count_chars(text):
    """去空白、去占位符后的字符数（含标点）——对应平台「字数」口径。"""
    if not text:
        return 0
    return len(_PLACEHOLDER.sub("", _WS.sub("", str(text))))


def count_han(text):
    """纯汉字数——用于识别标点/空行凑数（字数虚高但信息量为零）。"""
    if not text:
        return 0
    return len(_HAN.findall(str(text)))


def parse_budget(card_text, chapter_no=None, min_default=0, max_default=0):
    """从章卡第⑨项解析本章字数预算。

    支持三种写法：
      「⑨ 字数分解：3000 字」
      「⑨ 字数分解：2500-2700 字」（区间）
      「⑨ 字数分解：3 场景 × 1000」（总量 3000）
    按 `### 第 N 章` 切块，避免模板速查表掩盖缺字段（与 governance 同口径）。

    返回 {"target":int,"min":int,"max":int,"source":str} 或 None（解析失败/fail-closed 由调用方处理）。
    """
    if not card_text:
        return None
    parts = re.split(r"^###\s*第\s*(\d+)\s*章.*$", str(card_text), flags=re.M)
    blocks = []
    for i in range(1, len(parts) - 1, 2):
        no = int(parts[i])
        if chapter_no is None or no == chapter_no:
            blocks.append((no, parts[i + 1]))
    if not blocks:
        return None

    for no, blk in blocks:
        # 章卡用 markdown 粗体「**字数与场景**：」书写，先去标记再匹配，
        # 否则 ** 挡在字段名与冒号之间，正则永不命中 → 误判 fail-closed。
        clean = blk.replace("**", "").replace("`", "")
        m = re.search(r"(?:⑨|⑨\s*)?(?:字数分解|字数与场景|字数)[：:]\s*([^\n]+)", clean)
        if not m:
            continue
        raw = m.group(1).strip()
        # 场景 × 单场景字数 → 总量
        mult = re.search(r"(\d+)\s*(?:个)?\s*场景\s*[×xX*]\s*(\d+)", raw)
        if mult:
            target = int(mult.group(1)) * int(mult.group(2))
            return {"target": target, "min": min_default or target,
                    "max": max_default or target, "source": "C%d:%s" % (no, raw[:40])}
        # 区间 a-b / a~b / a—b
        rng = re.search(r"(\d{3,6})\s*[-~—至]\s*(\d{3,6})", raw)
        if rng:
            lo, hi = int(rng.group(1)), int(rng.group(2))
            return {"target": (lo + hi) // 2, "min": lo, "max": hi,
                    "source": "C%d:%s" % (no, raw[:40])}
        # 单值
        one = re.search(r"(\d{3,6})", raw)
        if one:
            n = int(one.group(1))
            return {"target": n, "min": min_default or n,
                    "max": max_default or n, "source": "C%d:%s" % (no, raw[:40])}
    return None


def _finding(severity, title, detail, evidence, expert="WC"):
    """标准 finding 结构（与 report.normalize_finding 对齐）。"""
    return {"expert": expert, "severity": severity, "title": title,
            "detail": detail, "evidence": evidence}


def check_chapter(body, card_text=None, chapter_no=0, cfg=None, budget=None):
    """检查本章字数，返回 finding 列表。

    cfg 取 config.quality_rules 下的 wordcount 段：
      {"enabled":true,"min_chars":0,"max_chars":0,"han_min_ratio":0.8,
       "tolerance":0,"fail_closed":true}
    min_chars/max_chars 为 0 时表示以章卡预算为准；两者都无 → fail-closed critical。
    """
    qr = (cfg or {}).get("quality_rules", {}) or {}
    wc = qr.get("wordcount", {}) or {}
    if wc.get("enabled") is False:
        return []

    lo_cfg = int(wc.get("min_chars", 0) or 0)
    hi_cfg = int(wc.get("max_chars", 0) or 0)
    tol = int(wc.get("tolerance", 0) or 0)
    ratio_min = float(wc.get("han_min_ratio", 0) or 0)
    fail_closed = wc.get("fail_closed", True) is not False

    # 预算优先级：显式传入 > 配置 > 章卡解析
    if budget is None:
        budget = parse_budget(card_text, chapter_no, lo_cfg, hi_cfg)
    lo = lo_cfg or (budget or {}).get("min", 0)
    hi = hi_cfg or (budget or {}).get("max", 0)

    def closed(title, detail):
        if not fail_closed:
            return [_finding("warning", "字数检查不完整（降级为警告）", detail,
                             "正文/章卡", "WC")]
        return [_finding("critical", "检测不完整：" + title, detail,
                         "正文/章卡", "WC")]

    if not lo and not hi:
        return closed("无字数预算",
                      "章卡缺『⑨ 字数分解』且 config.quality_rules.wordcount 未设 "
                      "min_chars/max_chars。字数无法判定，不得静默放行；"
                      "请补章卡预算或配置全局门槛。")

    # 非法区间不得静默修正——「3000-2000」说明章卡本身不可信，必须 fail-closed。
    if hi and lo and hi < lo:
        return closed("字数预算区间非法",
                      "下限 %d 大于上限 %d；请修正章卡第⑨项" % (lo, hi))

    n_chars = count_chars(body)
    n_han = count_han(body)
    src = (budget or {}).get("source", "config")

    f = []
    if lo and n_chars < lo - tol:
        f.append(_finding("critical",
                          "字数不足：%d 字（下限 %d，差 %d）" % (n_chars, lo, lo - n_chars),
                          "按 T6 第⑨项预算补齐；优先展开场景与细节，勿用重复动作/心理活动注水"
                          "（注水会由 E1/repetition 拦截）", "预算来源：%s" % src))
    if hi and n_chars > hi + tol:
        f.append(_finding("warning",
                          "字数超标：%d 字（上限 %d，超 %d）" % (n_chars, hi, n_chars - hi),
                          "检查是否有冗余铺垫或注水段落；必要时拆章", "预算来源：%s" % src))
    if ratio_min and n_chars:
        ratio = n_han / float(n_chars)
        if ratio < ratio_min:
            f.append(_finding("critical",
                              "字数虚高：纯汉字占比 %.0f%%（下限 %.0f%%）" % (
                                  ratio * 100, ratio_min * 100),
                              "大量标点/空行/数字凑数；%d 字符中仅 %d 汉字" % (n_chars, n_han),
                              "预算来源：%s" % src))
    return f


def describe(wordcount_cfg):
    """返回当前生效门槛的可读描述，供报告打印（防静默覆盖）。"""
    wc = (wordcount_cfg or {}).get("quality_rules", {}).get("wordcount", {}) or {}
    if wc.get("enabled") is False:
        return "字数门禁：已关闭"
    return "字数门禁：min=%s max=%s tolerance=%s han_ratio>=%s fail_closed=%s" % (
        wc.get("min_chars", 0) or "章卡预算", wc.get("max_chars", 0) or "章卡预算",
        wc.get("tolerance", 0), wc.get("han_min_ratio", 0),
        wc.get("fail_closed", True))
