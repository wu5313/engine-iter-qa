# -*- coding: utf-8 -*-
"""ai_flavor_guard.py — 番茄低质风险 / AI 味守卫（零依赖）

把番茄官方低质治理口径与 Antislop / StoryScope / WebNovelBench / MinimalLM 的
可迁移部分接到章级检查：

- Antislop 降级版：消费 `slop_profile.json`，检测短语/句首/句尾超基线；
- StoryScope：主题直说、情节过度工整、人物道德模糊、时间复杂度（语义任务包）；
- WebNovelBench：8 维质量面板（语义任务包）；
- MinimalLM：结构完整性检查，禁止半句截断；
- 番茄官方：梗概式写文、模板化拼接、流水账、空洞水文的可规则化部分。

本模块只给 warning 与任务包，不判定"是否 AI 生成"，也不能保证平台审核通过。
"""
from __future__ import unicode_literals

import io
import json
import os
import re
import sys

import slop_profile
import text_metrics
from wordcount import count_chars

SUMMARY_MARKERS = ("本章讲述", "这一章", "总的来说", "总而言之", "剧情走向",
                   "主角", "金手指", "接下来", "然后他", "随后他")
TIME_OPENERS = ("随后", "紧接着", "片刻后", "不一会儿", "下一刻", "然后",
                "忽然间", "骤然间")
END_OK = re.compile(r"[。！？!?…”\"']\s*$")

# B4 / C067-ITER：章末钩子三形态（长河 v4.0 M8）。只进语义任务包，
# 不新增程序 finding——标点信号不等于语义形态，避免把代理当判据。
HOOK_FORMS = ("未完成动作：动作正在发生却被截断",
              "未说出口的话：话到嘴边被情境打断或只说半句",
              "即时冲突：章末立刻出现新的对立或威胁")


def _af_cfg(cfg):
    return (((cfg or {}).get("quality_rules") or {}).get("ai_flavor_guard") or {})


def _finding(title, detail, evidence):
    return {"expert": "AF", "severity": "warning",
            "title": title, "detail": detail, "evidence": evidence}


GENERIC_ANTI = ("动作", "反应", "证据", "具体动作", "具体反应", "示例")


def _anti_constraints(card_text, chapter_no):
    """解析章卡 v3「反AI味约束」：禁用=...；必含=...；信息锚点=..."""
    if not (card_text or "").strip():
        return {"banned": [], "must": [], "anchors": []}
    try:
        import card_v3
        raw = card_v3.get_field(card_text, chapter_no, "反AI味约束")
    except ImportError:
        raw = ""
    out = {"banned": [], "must": [], "anchors": []}
    for part in re.split(r"[；;]", raw or ""):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        vals = [x.strip() for x in re.split(r"[、,，/]", v.strip())
                if x.strip() and x.strip() not in GENERIC_ANTI]
        key = k.strip()
        if key in ("禁用", "banned"):
            out["banned"] += vals
        elif key in ("必含", "must"):
            out["must"] += vals
        elif key in ("信息锚点", "anchors"):
            out["anchors"] += vals
    return out


def _rate(count, chars):
    return round(count * 10000.0 / max(chars, 1), 2)


def _cv(values):
    if len(values) < 2:
        return 0.0
    mean = sum(values) / float(len(values))
    if mean <= 0:
        return 0.0
    var = sum((v - mean) ** 2 for v in values) / float(len(values))
    return round((var ** 0.5) / mean, 3)


def _pct(values, p):
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 2)


def _style_quantiles(ledger_dir):
    """读 style_profile 的句长 P25/P75 目标；缺则 None（不制造新 finding）。"""
    if not ledger_dir:
        return None
    fp = os.path.join(ledger_dir, "style_profile.json")
    if not os.path.isfile(fp):
        return None
    try:
        with io.open(fp, encoding="utf-8-sig") as f:
            data = json.load(f)
        sc = (data or {}).get("sentence_chars") or {}
        p25, p75 = sc.get("p25"), sc.get("p75")
        if p25 and p75 and p75 > p25:
            return float(p25), float(p75)
    except (OSError, ValueError, TypeError):
        pass
    return None


def _sentence_lengths(body):
    out = []
    for s in re.split(r"[。！？!?\n]+", body or ""):
        s = slop_profile.PUNCT.sub("", s)
        if s:
            out.append(len(s))
    return out


def check(body, cfg=None, ledger_dir=None, chapter_no=0, card_text=""):
    """返回 warning findings。画像缺失只 stderr 提示，不进报告，保持 demo 基线。"""
    af = _af_cfg(cfg)
    if af.get("enabled") is not True:
        return []
    prof = slop_profile.load(ledger_dir)
    if not prof:
        print("[AI味守卫] slop_profile.json 缺失，未启用（不进报告，保基线）",
              file=sys.stderr)
        return []
    body = body or ""
    chars = count_chars(body)
    out = []
    phrase_limit = float(af.get("phrase_per_10k_limit", 3) or 3)
    ratio_min = float(af.get("ratio_min", 2) or 2)
    theme_limit = float(af.get("theme_overexplain_per_10k", 2) or 2)
    conn_limit = float(af.get("template_connector_per_10k", 6) or 6)
    scan_chars = int(af.get("structure_scan_chars", 1200) or 1200)

    # 1) Antislop 降级版：短语/句首/句尾超人类基线
    hits = []
    for kind in ("phrases", "openers", "closers"):
        for item in (prof.get(kind) or [])[:20]:
            text = item.get("text") or ""
            if not text:
                continue
            n = body.count(text)
            rate = _rate(n, chars)
            ratio = float(item.get("ratio") or 0)
            if rate >= phrase_limit and ratio >= ratio_min:
                hits.append((kind, text, rate, ratio))
    if hits:
        hits.sort(key=lambda x: x[2], reverse=True)
        top = "；".join("%s「%s」%.1f/万字(基线%.1f倍)" % (k, t, r, ratio)
                       for k, t, r, ratio in hits[:5])
        out.append(_finding("AI味：套语超人类基线", top,
                            "04_台账/slop_profile.json"))

    # 2) 节奏均匀度：低 burstiness 是平台检测常见信号，只做软判据
    # IQR(P75-P25) 与 CV 的 r=0.702 来自「人类 vs AI 稿」混合样本，
    # 三部人类语料内部仅 0.231—0.355（C043），属组间效应；不新增 finding
    # 的结论仍由「IQR 升 critical 会误杀 9/34 章」独立支撑，共因只作辅助说明。
    # 目标值来自项目画像（言情单题材），诊断文本显式标注来源防跨题材误用。
    sents = _sentence_lengths(body)
    cv = _cv(sents)
    burst_min = float(af.get("burstiness_min", 0.55) or 0.55)
    human_cv = float((prof.get("metrics") or {}).get("human_sentence_cv") or 0)
    if cv < burst_min and (not human_cv or cv < human_cv * 0.8):
        detail = "本章句长变异系数 %.3f，低于阈值 %.3f；人类基线 %.3f" % (
            cv, burst_min, human_cv)
        targets = _style_quantiles(ledger_dir)
        if targets:
            p25, p75 = targets
            # IQR 诊断走统一 metrics 层（含 ASCII 引号归一化），
            # 判定条件仍用上面的 CV 原口径——两者独立，避免改冻结判定。
            iqr = text_metrics.iqr(text_metrics.sentence_lengths(body))
            detail += ("；IQR %.1f（目标 %.1f，P25/P75=%.1f/%.1f，"
                       "目标来源=项目画像/言情单题材）"
                       % (iqr, p75 - p25, p25, p75))
        out.append(_finding("AI味：句长节奏过于均匀", detail,
                            "第%d章" % chapter_no))

    # 3) StoryScope 可规则化部分：主题直说、模板连接词
    theme = sum(body.count(m) for m in slop_profile.THEME_MARKERS)
    theme_rate = _rate(theme, chars)
    if theme_rate > theme_limit:
        out.append(_finding("叙事诊断：主题直说风险",
                            "显式解释主题词 %d 处（%.1f/万字，阈值 %.1f）"
                            % (theme, theme_rate, theme_limit),
                            "第%d章（StoryScope over-explain 候选）" % chapter_no))
    conn = sum(body.count(m) for m in slop_profile.CONNECTORS)
    conn_rate = _rate(conn, chars)
    if conn_rate > conn_limit:
        out.append(_finding("AI味：模板连接词过密",
                            "连接词 %d 处（%.1f/万字，阈值 %.1f）"
                            % (conn, conn_rate, conn_limit),
                            "第%d章" % chapter_no))

    # 4) 番茄官方口径：梗概式写文 / 流水账 / 结构不完整
    scan = body[:scan_chars]
    summary_hits = sum(scan.count(m) for m in SUMMARY_MARKERS)
    dialogue_pairs = scan.count("“") // 2
    if summary_hits >= 2 and dialogue_pairs < 2:
        out.append(_finding("结构失常：梗概式写文风险",
                            "前 %d 字梗概标记 %d 处，对白不足 2 轮；"
                            "官方公告将「梗概式写文、复述剧情提纲」列为结构失常"
                            % (scan_chars, summary_hits),
                            "第%d章（fanqienovel.com 低质治理公告）" % chapter_no))
    flow_paras = [p for p in re.split(r"\n\s*\n", body)
                  if p.strip().startswith(TIME_OPENERS)]
    if len(flow_paras) >= 3:
        out.append(_finding("空洞水文：流水账式叙事风险",
                            "%d 个段落以时间/转场词开头（随后/紧接着/片刻后等）；"
                            "官方公告列为「机械罗列动作的流水账式叙事」" % len(flow_paras),
                            "第%d章" % chapter_no))
    tail = body.strip()
    if tail and not END_OK.search(tail):
        out.append(_finding("输出结构不完整",
                            "正文未以完整句/引号结束，疑似被截断；"
                            "请先补成完整句再提交检查",
                            "第%d章章末" % chapter_no))

    # 5) 章卡 v3 反AI味约束：本章禁用表达与必须出现的信息锚点
    cons = _anti_constraints(card_text, chapter_no)
    banned_hits = [w for w in cons["banned"] if w in body]
    if banned_hits:
        out.append(_finding("反AI味约束：命中禁用表达",
                            "章卡禁用：%s；正文命中：%s" % (
                                "、".join(cons["banned"]), "、".join(banned_hits)),
                            "第%d章章卡「反AI味约束」" % chapter_no))
    required = list(dict.fromkeys(cons["must"] + cons["anchors"]))
    missing = [w for w in required if w not in body]
    if missing:
        out.append(_finding("反AI味约束：缺信息锚点",
                            "章卡要求出现：%s；正文缺失：%s" % (
                                "、".join(required), "、".join(missing)),
                            "第%d章章卡「反AI味约束」" % chapter_no))
    return out


def write_semantic_task(out_dir, chapter_no, body, card_text="", ledger_dir="",
                        genre=""):
    """落 StoryScope + WebNovelBench 语义任务包；只给检查者，不进正文上下文。

    章卡按章号切片（C065-ITER）：run_pipeline 递归拼接全部章卡文件，直接
    [:4000] 会注入其它章或模板头部。复用 outline_slice.slice_chapter 与
    wordcount.parse_budget 同口径；有章节标记却缺本章时 fail-closed 不给
    错误章卡，避免检查者据非本章预算做出判断。
    """
    if not out_dir:
        return ""
    card_text = card_text or ""
    try:
        from outline_slice import slice_chapter
        card_text, _slice_status = slice_chapter(card_text, chapter_no)
    except (ImportError, OSError, ValueError, TypeError):
        card_text = ""  # 切片不可用时宁缺勿错，不注入未切片的全量章卡
    task_dir = os.path.join(out_dir, "质检任务")
    os.makedirs(task_dir, exist_ok=True)
    fp = os.path.join(task_dir, "task_C%03d_AF.md" % chapter_no)
    text = """# 第%d章 AI味与叙事质量任务包

> 题材：%s ｜ 执行：WorkBuddy 会话大模型 ｜ 回填：仅结论，不回写正文

请按以下 8 维检查本章正文，只输出 JSON 数组，每项
{{"dimension":"...","severity":"warning|info","title":"...","detail":"...","evidence":"..."}}：
1. 主题是否直说/过度解释（over-explain）。
2. 情节是否过度工整、单线收束（tidy single-track plot）。
3. 人物选择是否缺乏道德模糊与代价。
4. 时间复杂度：是否缺少倒叙、并行线或未解线索。
5. 主角与重要配角动机是否明确且由事件展现。
6. 节奏是否层层递进，是否存在长篇幅无实质推进。
7. 文字质感：词藻堆砌、句式呆板、病句。
8. 爽点与钩子是否自然，是否模板化拼接。

判据来源：StoryScope（arXiv 2604.03136）、WebNovelBench（Findings EACL 2026）、
番茄小说低质治理公告（fanqienovel.com/writer/zone/article/7642544663915675672）。
任务包只供检查者使用，禁止与写正文共用上下文。

## 章末钩子三形态复核（B4，仅语义判断）

请另外判断本章结尾是否落在以下三形态之一，并作为一条 finding 返回：
%s
若三者皆非，判 warning「章末钩子形态缺失」并引用末段原文；若符合其一，
不额外出题。不要仅凭问号/感叹号判定——标点信号只是占位提示。

## 本章正文

%s

## 本章章卡（切片）

%s
""" % (chapter_no, genre or "未标注", "；".join(HOOK_FORMS),
       (body or "")[:12000], (card_text or "")[:4000])
    with io.open(fp, "w", encoding="utf-8") as f:
        f.write(text)
    return fp


def describe(af_cfg):
    return ("AI味守卫 enabled=%s phrase>=%s/万字 ratio>=%s burstiness<%s "
            "theme>%s/万字 connector>%s/万字 semantic_task=%s" % (
                af_cfg.get("enabled"), af_cfg.get("phrase_per_10k_limit"),
                af_cfg.get("ratio_min"), af_cfg.get("burstiness_min"),
                af_cfg.get("theme_overexplain_per_10k"),
                af_cfg.get("template_connector_per_10k"),
                af_cfg.get("semantic_task")))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", required=True)
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--chapter-no", type=int, default=1)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    with io.open(args.chapter, encoding="utf-8-sig") as f:
        text = f.read()
    cfg_fp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    with io.open(cfg_fp, encoding="utf-8") as f:
        cfg = json.load(f)
    findings = check(text, cfg, args.ledger_dir, args.chapter_no)
    if args.out and _af_cfg(cfg).get("semantic_task"):
        task = write_semantic_task(args.out, args.chapter_no, text, "",
                                   args.ledger_dir)
        if task:
            print("[AI味守卫] 语义任务包：" + task)
    print(json.dumps(findings, ensure_ascii=False, indent=2))
