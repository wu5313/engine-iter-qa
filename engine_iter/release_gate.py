# -*- coding: utf-8 -*-
r"""release_gate.py — 发布前强制门禁（C030，零依赖）

把 C029 真盲测中实测失败的量化规则提升为引擎级 critical 门禁：
  R1 字数        → 复用 wordcount.check_chapter（已 critical），本模块不重复产出
  R3 禁单句独立成段 → 通用强制
  R4 对白附着叙述   → 通用强制
  R5 句长 p50      → 目标取项目 04_台账/style_profile.json
  R7 段长 p50      → 目标取项目 04_台账/style_profile.json

第一性原理：C029 证明模型一次生成能稳定满足「有没有」（R2/R6/R8—R12 均 8/8），
不能稳定满足「是多少」（R1/R3/R4/R5/R7 失败）。量化规则必须由机械执行器强制，
仅有模板文档描述不算闭环。

目标值不硬编码：R5/R7 从项目画像读取，容差由 config 提供。
画像缺失 = 该项目未采用量化目标体系，显式 stderr 提示（与 style_guard 同先例），
不伪造 critical；模块自身异常由调用方 fail-closed 上报。

C101-ITER / P0-3：require_profile 只管「画像文件本身不存在」；画像存在但
sentence_cv 缺失/非法等判据加载失败，由 rhythm_gate.fail_closed 决定 critical。
"""
from __future__ import unicode_literals

import io
import json
import os
import re
import sys

PROFILE_NAME = "style_profile.json"
PUNCT = re.compile(r"[。！？，、；：“”‘’（）《》\s…—\-]")
SENT_SPLIT = re.compile(r"[。！？\n]+")
PARA_SPLIT = re.compile(r"\n\s*\n")
QUOTED = re.compile(r"“[^”]*”")


def _pct(values, p):
    """与 style_guard / template_checker 同口径的线性插值中位数。"""
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 2)


def load_profile(ledger_dir):
    """读取项目风格画像；不存在或非法返回 None。"""
    if not ledger_dir:
        return None
    fp = os.path.join(ledger_dir, PROFILE_NAME)
    if not os.path.exists(fp):
        return None
    try:
        with io.open(fp, encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _clean(body):
    """剔除 Markdown 标题行——与 template_checker / forward_baseline.metrics 同口径。

    漏掉这一步会把「# 第 1 章 雨夜来信」当作单句短段，制造全面误报。
    """
    return re.sub(r"^#.*$", "", body or "", flags=re.M)


def paragraphs(body):
    """空行分段，去首尾空白；与 template_checker R3/R4/R7 同口径。"""
    return [p.strip() for p in PARA_SPLIT.split(_clean(body)) if p.strip()]


def _finding(rule, title, detail, evidence, severity="critical"):
    return {"expert": "RG", "severity": severity,
            "title": "[%s] %s" % (rule, title),
            "detail": detail, "evidence": evidence}


def _rhythm_check(body, ledger_dir, rg, out):
    """C050：P25/CV/IQR 发布门禁 R13/R14/R15。

    独立函数的原因：R5/R7 因画像缺失提前返回时，节奏门禁仍必须执行；
    否则「require_profile=true」项目会因旧画像缺字段而绕过新增门禁。
    """
    rhythm = rg.get("rhythm_gate") or {}
    # 历史调用方使用最小 cfg（只有 release_gate.enabled）时不应被新门禁追溯改变。
    # 新门禁必须由完整 config 显式 enabled=true 才启用。
    if rhythm.get("enabled") is not True:
        return out
    require_profile = rhythm.get("require_profile", False) is True
    rhythm_fail_closed = rhythm.get("fail_closed", True) is not False
    # C101-ITER / P0-3：require_profile 只决定「画像文件本身不存在」是否算异常；
    # 画像存在但 sentence_cv 缺失/非法等判据加载失败，完全由 fail_closed 决定。
    # 这样 fail_closed=true 不再被 require_profile=false 覆盖成 fail-open。
    profile_fp = os.path.join(ledger_dir, PROFILE_NAME) if ledger_dir else ""
    if not profile_fp or not os.path.exists(profile_fp):
        if require_profile and rhythm_fail_closed:
            out.append(_finding("R13", "检测不完整：风格画像缺失，节奏判据不可用",
                                "项目已声明 require_profile=true，画像本身不存在不得放行",
                                "04_台账/%s" % PROFILE_NAME))
        # require_profile=false 时 check() 已 stderr 提示，避免重复说明/改变 demo 基线
        return out
    try:
        import cv_criteria
        import text_metrics
        crit = cv_criteria.load(ledger_dir)
        diag = text_metrics.profile(body, normalize=True)
    except Exception as ex:
        msg = "节奏门禁判据加载失败：%s" % ex
        if rhythm_fail_closed:
            out.append(_finding("R13", "检测不完整：%s" % msg,
                                "rhythm_gate.fail_closed=true，判据不可用不得放行",
                                "cv_criteria.load/text_metrics.profile"))
        else:
            print("[发布门禁] %s（fail_closed=false，显式提示不拦截）" % msg,
                  file=sys.stderr)
        return out

    cv = diag.get("cv")
    cv_safe = crit.get("cv_safe") or []
    cv_band = crit.get("cv_band") or []
    cv_mode = str(rhythm.get("cv_check", "band") or "band")
    cv_lo, cv_hi = (cv_safe if cv_mode == "safe" and len(cv_safe) == 2
                    else cv_band if len(cv_band) == 2 else (None, None))
    if cv_lo is not None and (cv is None or not (cv_lo <= cv <= cv_hi)):
        out.append(_finding(
            "R13", "句长 CV 越界：%s（%s区间 %s—%s）" % (
                cv, "安全带" if cv_mode == "safe" else "目标带", cv_lo, cv_hi),
            "CV 目标来自 style_profile.sentence_cv；CV 过高同样不像人类，按目标带判",
            "04_台账/%s:sentence_cv" % PROFILE_NAME))

    p25 = diag.get("p25")
    p_lo, p_hi = (rhythm.get("p25_band") or crit.get("p25_band") or [None, None])[:2]
    if p_lo is not None and (p25 is None or not (float(p_lo) <= p25 <= float(p_hi))):
        out.append(_finding(
            "R14", "句长 P25 越界：%s（区间 %s—%s）" % (p25, p_lo, p_hi),
            "P25 描述短句分布；过低表示碎句堆积，过高表示节奏单调",
            "04_台账/%s / config.quality_rules.release_gate.rhythm_gate.p25_band"
            % PROFILE_NAME))

    try:
        iqr_max = float(rhythm.get("iqr_max", 0) or 0)
    except (TypeError, ValueError):
        iqr_max = 0.0
    iqr = diag.get("iqr")
    if iqr_max > 0 and iqr is not None and iqr > iqr_max:
        out.append(_finding(
            "R15", "句长 IQR 越界：%s（上限 %s）" % (iqr, iqr_max),
            "IQR 为诊断离散度；仅当项目显式配置 iqr_max>0 才拦截",
            "config.quality_rules.release_gate.rhythm_gate.iqr_max"))
    return out


def check(body, card_text="", chapter_no=0, cfg=None, ledger_dir=None):
    """返回 critical findings 列表；R1 不在本模块产出。

    card_text 保留在签名中以便统一接线，本模块当前不消费章卡
    （量化目标来自画像，字数预算来自 wordcount）。
    """
    rg = ((cfg or {}).get("quality_rules") or {}).get("release_gate") or {}
    if rg.get("enabled") is False:
        return []

    # 显式 None 判断：用 `or` 会把合法但非正的 0 当假值回填默认，
    # 导致「配置写了不生效」——C028 的 [] 假值 bug 同型。
    def _num(key, default, cast):
        raw = rg.get(key)
        return default if raw is None else cast(raw)

    tol = _num("tolerance", 0.35, float)
    short_min = _num("single_sentence_min_chars", 25, int)
    narr_min = _num("dialogue_narration_min_chars", 10, int)
    dlg_exception_ratio = _num("dialogue_exception_ratio", 1.0, float)
    dlg_exception_tol = _num("dialogue_exception_tolerance", 0.42, float)
    fail_closed = rg.get("fail_closed", True) is not False

    # 配置非法不得静默按默认值放行——那是「检查了但没按配置检查」。
    if tol <= 0 or tol >= 1 or short_min < 0 or narr_min < 0:
        msg = ("release_gate 配置非法：tolerance=%s single_sentence_min_chars=%s "
               "dialogue_narration_min_chars=%s" % (tol, short_min, narr_min))
        if fail_closed:
            return [_finding("CFG", "检测不完整：发布门禁配置非法", msg,
                             "config.quality_rules.release_gate")]
        print("[发布门禁] %s（fail_closed=false，已降级）" % msg, file=sys.stderr)
        return []

    body = _clean(body)
    out = []
    paras = paragraphs(body)

    # R3：段落仅 1 句且去标点后 < short_min → critical
    short = []
    for p in paras:
        parts = [s for s in SENT_SPLIT.split(p) if s.strip()]
        if len(parts) == 1 and len(PUNCT.sub("", parts[0])) < short_min:
            short.append(parts[0][:24])
    if short:
        out.append(_finding(
            "R3", "单句独立成段 %d 处" % len(short),
            "段落仅 1 句且去标点后不足 %d 字；示例：%s"
            % (short_min, " / ".join(short[:3])),
            "第%d章正文" % chapter_no))

    # R4：含中文引号的段落，非对白叙述不足 narr_min → critical
    naked = []
    for p in paras:
        if "“" not in p:
            continue
        quoted = "".join(QUOTED.findall(p))
        narration = PUNCT.sub("", p.replace(quoted, ""))
        if len(narration) < narr_min:
            naked.append(p[:30])
    if naked:
        out.append(_finding(
            "R4", "裸对白段 %d 处" % len(naked),
            "对白未附着叙述，非对白部分不足 %d 字；示例：%s"
            % (narr_min, " / ".join(naked[:3])),
            "第%d章正文" % chapter_no))

    # R5/R7：目标值来自项目画像；无画像 = 功能未启用（显式 stderr）
    profile = load_profile(ledger_dir)
    if not profile:
        print("[发布门禁] 风格画像未加载，R5/R7 未启用（%s）" % PROFILE_NAME,
              file=sys.stderr)
        return _rhythm_check(body, ledger_dir, rg, out)

    sent_target = (profile.get("sentence_chars") or {}).get("p50")
    para_target = (profile.get("paragraph_chars") or {}).get("p50")
    if not sent_target or not para_target:
        print("[发布门禁] 画像缺 sentence_chars.p50 / paragraph_chars.p50，"
              "R5/R7 未启用（%s）" % PROFILE_NAME, file=sys.stderr)
        return _rhythm_check(body, ledger_dir, rg, out)

    sents = [PUNCT.sub("", s) for s in SENT_SPLIT.split(body or "")]
    s50 = _pct([len(s) for s in sents if s], .5)
    dlg_ratio = (sum(p.count("“") for p in paras) * 1.0 / len(paras)) if paras else 0.0
    use_tol = dlg_exception_tol if dlg_ratio > dlg_exception_ratio else tol
    s_lo, s_hi = sent_target * (1 - use_tol), sent_target * (1 + use_tol)
    if s50 is not None and not (s_lo <= s50 <= s_hi):
        out.append(_finding(
            "R5", "句长中位数越界：%s（区间 %.1f—%.1f）" % (s50, s_lo, s_hi),
            "对白/段=%.3f%s；目标 p50=%s，容差 %.0f%%。短句独立成段会把 p50 切碎，"
            "须按段级预算把对白写进叙述句" % (
                dlg_ratio, "（触发对白例外）" if use_tol != tol else "",
                sent_target, use_tol * 100),
            "04_台账/%s" % PROFILE_NAME))

    p50 = _pct([len(PUNCT.sub("", p)) for p in paras], .5)
    p_lo, p_hi = para_target * (1 - tol), para_target * (1 + tol)
    if p50 is not None and not (p_lo <= p50 <= p_hi):
        out.append(_finding(
            "R7", "段长中位数越界：%s（区间 %.1f—%.1f）" % (p50, p_lo, p_hi),
            "目标 p50=%s，容差 %.0f%%；每段 2—3 句、整段 35—55 字符是达标手段"
            % (para_target, tol * 100),
            "04_台账/%s" % PROFILE_NAME))

    # C050：P25/CV/IQR 从诊断判据升级为项目化发布门禁 R13/R14/R15。
    return _rhythm_check(body, ledger_dir, rg, out)


def describe(rg):
    """当前生效门槛的可读描述，防静默覆盖。"""
    if not rg or rg.get("enabled") is False:
        return "发布前强制门禁：已关闭"
    rhythm = rg.get("rhythm_gate") or {}
    return ("发布前强制门禁：R1=wordcount | R3<%s字 | R4>=%s字 | "
            "R5/R7容差=%s | 对白例外>%s且容差=%s | fail_closed=%s | "
            "节奏门禁=%s(cv_check=%s,p25=%s,iqr_max=%s,require_profile=%s,"
            "fail_closed=%s,异常策略=%s)" % (
                rg.get("single_sentence_min_chars", 25),
                rg.get("dialogue_narration_min_chars", 10),
                rg.get("tolerance", 0.35),
                rg.get("dialogue_exception_ratio", 1.0),
                rg.get("dialogue_exception_tolerance", 0.42),
                rg.get("fail_closed", True),
                rhythm.get("enabled", True) is not False,
                rhythm.get("cv_check", "band"),
                rhythm.get("p25_band", [12, 16]),
                rhythm.get("iqr_max", 0),
                rhythm.get("require_profile", False),
                rhythm.get("fail_closed", True) is not False,
                "判据异常产R13 critical" if rhythm.get("fail_closed", True) is not False
                else "判据异常仅stderr提示"))
