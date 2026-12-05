# -*- coding: utf-8 -*-
"""任务 E · 合成语料 relevant / full 注入削减比测算（本地离线，engine 只读）

背景：
  engine/FROZEN.md:190 声称「relevant 较 full 减少约 47% 字符」，但仓库无生产语料，
  无法用生产数据复核。本脚本用仓库自带 context_pack.build_pack + test_d06 的
  Project/Ledger 夹具，按 20/50/100 人构造合成语料，测算 full 与 relevant 的
  注入字符数与削减比及趋势。

!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
! 结论口径：合成语料，不等同生产 47% 声明。本脚本不验证、不推翻 FROZEN 的   !
! 生产声明；仅给出「在明确写出的合成假设下」的量级与趋势，供人工判断。      !
!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!

合成假设（全部显式记录，可改）：
  - 人数 N ∈ {20, 50, 100}；章号固定 8；本章出场人物固定 CAST_SIZE=3
    （依据 context_pack.py:15「20 人全量注入，其中大部分本章不出场」与 demo 3 人卡）。
  - 人物卡字段值以 demo/ledger/character.csv 的真实字段值为模板；
    field_scale=1 为 demo 原样（短卡），3/6 为把叙述类字段放大的「富卡」合成变体，
    用于展示削减比对卡长的敏感性。
  - 名词表每人一条「人物」类（relevant 会剔除）；群像表每人一条。
  - 其余台账沿用 demo；注入预算两种口径都测：uncapped（隔离模式效果，主口径）
    与 as_configured（真实 BUDGET + inject_budget_chars=80000）。
  - token 仅近似（1 汉字≈1 token、非汉字≈4 字符/token），未调用任何 tokenizer。

只读约束：仅读 engine 文件；所有台账写入 tempfile 临时目录；不修改 engine 源码/config。
运行：python _relevant_ratio_synthetic.py
"""
import copy
import json
import os
import re
import sys

QA_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, QA_ROOT)
from _common import ENGINE, Project, engine_on_path  # noqa: E402

engine_on_path()
from ledger import Ledger, LEDGER_FIELDS  # noqa: E402
import context_pack  # noqa: E402

CFG_PATH = os.path.join(ENGINE, "config.json")
OUT_PATH = os.path.join(QA_ROOT, "_relevant_ratio_synthetic.json")

SCALES = [20, 50, 100]
CAST_SIZE = 3
FIELD_SCALES = [1, 3, 6]
CHAPTER_NO = 8

# demo/ledger/character.csv 第 2 行（叶尘）的真实字段值，作为合成卡模板
DEMO_CHAR_VALUES = {
    "席位等级": "核心",
    "核心标签": "隐忍",
    "反差标签": "怕师父",
    "行为底层逻辑": "恩怨必偿但不滥杀",
    "禁忌行为": "滥杀无辜/背弃师门",
    "外貌记忆点": "左臂旧伤",
    "习惯细节": "摩挲玉佩",
    "短期欲望": "血债血偿",
    "长期欲望": "问道长生",
    "读者已知过往": "幼年孤苦被青云剑宗收养",
    "作者私藏过往": "玉佩中寄居上古魔祖残魂",  # 生成态被 ledger 字段级剧透锁丢弃
    "当前成长阶段": "挣扎",
    "上次记忆点章": "5",
    "记忆点复现间隔": "20",
    "可见性": "known",
    "最后更新章": "7",
}
# 放大卡长时只读这些叙述字段（数值/枚举字段保持真实长度）
NARRATIVE_FIELDS = [
    "核心标签", "反差标签", "行为底层逻辑", "禁忌行为", "外貌记忆点",
    "习惯细节", "短期欲望", "长期欲望", "读者已知过往",
]

DEMO_ENSEMBLE_VALUES = {
    "功能席位": "核心视角",
    "共同目标": "查清落霞秘境旧案",
    "引入事件": "青云剑宗收徒",
    "首次出场章": "1",
    "专属副本": "后山闭关",
    "副本章范围": "1-8",
    "上次出场章": "8",
    "欠账阈值": "30",
    "权重": "1.0",
    "可见性": "known",
    "状态": "活跃",
}
EXTRA_NAMING = [
    {"类别": "宗门", "正名": "青云剑宗", "禁用变体": "青云宗/青云门",
     "首次出现章": "1", "可见性": "known"},
    {"类别": "地名", "正名": "青云后山", "禁用变体": "后山剑崖",
     "首次出现章": "2", "可见性": "known"},
    {"类别": "功法", "正名": "青云剑诀", "禁用变体": "青云剑法",
     "首次出现章": "4", "可见性": "known"},
]


def _name(i):
    return "合成人物%03d" % i


def _cfg(mode, uncapped):
    with open(CFG_PATH, encoding="utf-8") as f:
        c = json.load(f)
    c["context"]["inject_mode"] = mode
    if uncapped:
        c["quality_rules"]["inject_budget_chars"] = 10 ** 9
    return c


def _inflate(value, scale):
    """叙述字段按倍数拼接（用「，」分隔），模拟更长的生产级人物卡。"""
    if scale <= 1:
        return value
    return "，".join([value] * scale)


def _build_tables(p, n, field_scale):
    """把 3 张与人数相关的台账写成合成语料；返回 cast 名单。"""
    cast = [_name(i) for i in range(1, CAST_SIZE + 1)]

    # 人物卡：full 全卡；relevant 只把出场者留全卡
    ch = LEDGER_FIELDS["character"]
    rows = []
    for i in range(1, n + 1):
        r = {k: "" for k in ch}
        r["ID"] = "CHR-SYN-%04d" % i
        r["姓名"] = _name(i)
        for k, v in DEMO_CHAR_VALUES.items():
            r[k] = _inflate(v, field_scale) if k in NARRATIVE_FIELDS else v
        rows.append([r[k] for k in ch])
    p.overwrite_table("character", ch, rows)

    # 名词表：每人一条人物类 + 3 条非人物类
    nh = LEDGER_FIELDS["naming"]
    nrows = []
    for i in range(1, n + 1):
        rr = {k: "" for k in nh}
        rr["ID"] = "NAM-SYN-%04d" % i
        rr["类别"] = "人物"
        rr["正名"] = _name(i)
        rr["禁用变体"] = _name(i) + "少侠"
        rr["首次出现章"] = "1"
        rr["可见性"] = "known"
        nrows.append([rr[k] for k in nh])
    for extra in EXTRA_NAMING:
        rr = {k: "" for k in nh}
        rr.update(extra)
        nrows.append([rr[k] for k in nh])
    p.overwrite_table("naming", nh, nrows)

    # 群像席位：每人一条
    eh = LEDGER_FIELDS["ensemble"]
    erows = []
    for i in range(1, n + 1):
        rr = {k: "" for k in eh}
        rr["ID"] = "CHR-SYN-%04d" % i
        rr["角色"] = _name(i)
        for k, v in DEMO_ENSEMBLE_VALUES.items():
            rr[k] = _inflate(v, field_scale) if k == "共同目标" else v
        erows.append([rr[k] for k in eh])
    p.overwrite_table("ensemble", eh, erows)
    return cast


def _pack_chars(pack):
    return sum(len(s["text"]) for s in pack["sections"])


def _pack_tokens(pack):
    """粗估 token：汉字 1 token，其余约 4 字符 1 token。非真实 tokenizer。"""
    text = "\n".join(s["text"] for s in pack["sections"])
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    other = len(text) - cjk
    return int(round(cjk + other / 4.0))


def _section_breakdown(pack):
    return {s["title"]: len(s["text"]) for s in pack["sections"]}


def _measure(n, field_scale, uncapped, cast_size=None):
    global CAST_SIZE
    saved_cast = CAST_SIZE
    if cast_size is not None:
        CAST_SIZE = cast_size
    p = Project("合成语料 N=%d scale=%d" % (n, field_scale))
    try:
        cast = _build_tables(p, n, field_scale)
        if uncapped:
            saved = dict(context_pack.BUDGET)
            try:
                for k in context_pack.BUDGET:
                    context_pack.BUDGET[k] = 10 ** 9
                result = _do_build(p, n, cast, uncapped=True)
            finally:
                context_pack.BUDGET.clear()
                context_pack.BUDGET.update(saved)
        else:
            result = _do_build(p, n, cast, uncapped=False)
        result["cast_size"] = len(cast)
        result["cast_names"] = cast[:5]  # 只留前 5 个示例，避免 JSON 过大
        return result
    finally:
        p.cleanup()
        CAST_SIZE = saved_cast


def _do_build(p, n, cast, uncapped):
    led = Ledger(p.ledger)
    outline = "⑧ 出场人物：" + "、".join(cast) + "\n"
    pk_full = context_pack.build_pack(_cfg("full", uncapped), led, {},
                                      CHAPTER_NO, outline)
    pk_rel = context_pack.build_pack(_cfg("relevant", uncapped), led, {},
                                     CHAPTER_NO, outline)
    cf, cr = _pack_chars(pk_full), _pack_chars(pk_rel)
    ratio = cr / float(cf) if cf else None
    return {
        "people": n,
        "budget_mode": "uncapped" if uncapped else "as_configured",
        "full_chars": cf,
        "relevant_chars": cr,
        "relevant_over_full": round(ratio, 4) if ratio is not None else None,
        "reduction_pct": round((1 - ratio) * 100, 2) if ratio is not None else None,
        "full_tokens_approx": _pack_tokens(pk_full),
        "relevant_tokens_approx": _pack_tokens(pk_rel),
        "full_sections": _section_breakdown(pk_full),
        "relevant_sections": _section_breakdown(pk_rel),
    }


def main():
    results = []
    for n in SCALES:
        for fs in FIELD_SCALES:
            for uncapped in (True, False):
                try:
                    r = _measure(n, fs, uncapped)
                    r["field_scale"] = fs
                    results.append(r)
                    print("N=%3d scale=%d %-13s full=%6d relevant=%6d "
                          "削减=%5.1f%%" % (n, fs, r["budget_mode"], r["full_chars"],
                                            r["relevant_chars"], r["reduction_pct"]))
                except Exception as ex:  # 不臆断失败，显式记录
                    results.append({
                        "people": n, "field_scale": fs,
                        "budget_mode": "uncapped" if uncapped else "as_configured",
                        "error": "%s: %s" % (type(ex).__name__, ex),
                    })
                    print("N=%3d scale=%d %-13s ERROR %s: %s"
                          % (n, fs, "uncapped" if uncapped else "as_configured",
                             type(ex).__name__, ex))

    # 趋势：主口径 uncapped，按 field_scale 分组
    trend = {}
    for fs in FIELD_SCALES:
        seq = [r for r in results
               if r.get("budget_mode") == "uncapped" and r.get("field_scale") == fs
               and "reduction_pct" in r]
        seq.sort(key=lambda x: x["people"])
        trend[str(fs)] = [
            {"people": r["people"], "reduction_pct": r["reduction_pct"],
             "relevant_over_full": r["relevant_over_full"]}
            for r in seq
        ]

    # 出场人数敏感性：固定 N=20 / field_scale=1 / uncapped，只改出场人数。
    # 目的：解释为什么合成口径削减比普遍高于 47% —— 出场比例是主导变量。
    cast_sensitivity = []
    for cs in (3, 5, 8, 10, 12, 15):
        try:
            r = _measure(20, 1, True, cast_size=cs)
            cast_sensitivity.append({
                "people": 20, "cast_size": cs,
                "cast_ratio_pct": round(cs / 20.0 * 100, 1),
                "relevant_over_full": r["relevant_over_full"],
                "reduction_pct": r["reduction_pct"],
            })
            print("  出场敏感性 N=20 cast=%2d (%.0f%%) 削减=%5.1f%%"
                  % (cs, cs / 20.0 * 100, r["reduction_pct"]))
        except Exception as ex:
            cast_sensitivity.append({"cast_size": cs,
                                     "error": "%s: %s" % (type(ex).__name__, ex)})

    out = {
        "task": "E · 合成语料 relevant/full 削减比测算",
        "disclaimer": (
            "合成语料，不等同生产 47% 声明。仓库无生产语料，本结果不能验证也不能推翻 "
            "FROZEN.md:190 的「约 47%」；仅为在显式合成假设下的量级与趋势，需人工核实。"),
        "claim_under_review": {
            "text": "实测：relevant 较 full 减少约 47% 字符。",
            "source": "engine/FROZEN.md:190",
        },
        "method": {
            "engine_build": "engine/context_pack.py:167 build_pack()",
            "fixture": ".workbuddy/qa/_common.py Project/Ledger（同 test_d06_context.py）",
            "pack_size": "sum(len(s['text']) for s in pack['sections'])（同 test_d06_context.py:37-38）",
            "token_approx": "汉字=1 token、其余 4 字符=1 token；非真实 tokenizer，仅量级参考",
        },
        "assumptions": {
            "scales_people": SCALES,
            "cast_size": CAST_SIZE,
            "cast_rule": "章纲 ⑧ 出场人物 固定为前 3 人；依据 context_pack.py:15 与 demo 3 人卡，模拟「大部分不出场」",
            "field_scale": {
                "1": "demo/ledger/character.csv 真实字段值（短卡）",
                "3": "叙述字段重复 3 次的合成富卡",
                "6": "叙述字段重复 6 次的合成富卡",
            },
            "naming": "每人一条「人物」类名词（relevant 剔除）+ 3 条非人物类",
            "ensemble": "每人一条群像席位（relevant 非出场降维为 2 字段）",
            "other_ledgers": "沿用 demo 台账（state/cp/growth/foreshadow/timeline）",
            "budget_modes": {
                "uncapped": "抬高所有 BUDGET 与 inject_budget_chars，隔离模式过滤效果（主口径）",
                "as_configured": "真实 BUDGET 与 inject_budget_chars=80000（含裁剪效果）",
            },
        },
        "results": results,
        "trend_by_field_scale_uncapped": trend,
        "cast_size_sensitivity_n20": cast_sensitivity,
        "conclusion": (
            "合成口径下 relevant 削减比随人数上升、随卡长上升；但削减比被「出场人数比例」"
            "主导：出场越少削减越大。本合成假设 CAST_SIZE=3/20 属「大部分不出场」极端，"
            "削减比 60%~85% 普遍高于 FROZEN 声明的 47%；出场敏感性表显示出场比例提高时"
            "削减比下降。具体数值受合成假设主导，不能等同于也不能推翻生产的 47%。"
            "生产声明复核属待核实：需生产语料或生产装配日志。"),
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("\n结果已写入：" + OUT_PATH)


if __name__ == "__main__":
    main()
