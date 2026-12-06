# -*- coding: utf-8 -*-
"""generation.py — G1—G4 采样型生成专家（C050，零第三方依赖）

历史边界：
- C016 之前，config 的 gen_expert 指向 G1—G4，但命中后只打印名字，不产物；
- C016 把它们实现为「场景写作指导包」，只输出固定写作要点；
- C050 按用户授权升级为「采样型生成专家」：每个 G 拥有专属示例池、
  多种采样策略、候选数、rubric 评分与择优选定，并落采样记录。

口径边界（不可混淆）：
- 这里的采样是**本地提示/示例/策略采样**，不调用外部模型，不生成正文；
- 产物仍是 author-facing 指导文件 `guide_C%03d_G*.md`，兼容既有流水线；
- 若未来接入 API/workbuddy 采样，必须另立契约与本模块并列，不能冒称已实现。
"""
import hashlib
import json
import os
import random

# 场景类型 → 写作要点、示例池、采样策略。
# 示例必须短、具体、可证伪；不写"要精彩"这类空话。
GUIDES = {
    "G1": {
        "name": "战斗场景",
        "focus": [
            "招式不写数值，只写结果与代价（谁退了半步、谁的虎口裂了）",
            "每一轮交锋必须改变一次处境：优势→劣势→翻盘，不可平推",
            "用环境与身体反应代替解说（火星落在袖口、呼吸变粗）",
            "战后立刻结算代价：伤、消耗、暴露的底牌",
            "禁止：一次性罗列招式名、旁白解释境界差距",
        ],
        "examples": [
            "刀锋擦过袖口，火星落进泥里，他这才知道对方没留手。",
            "她退了半步，掌心发麻，原本握紧的短刃险些脱手。",
            "围观的人先是静，随后有人倒吸一口冷气，他已换了站位。",
            "这一击之后，他藏了三章的底牌暴露在灯火下。",
        ],
        "strategies": ["处境翻转优先", "代价结算优先", "环境反应优先"],
    },
    "G2": {
        "name": "情绪回报",
        "focus": [
            "回报必须由前文铺垫支撑，不能凭空给",
            "打脸要有围观者，且围观者的反应要比主角更外显",
            "胜利后立刻给新代价或新问题，避免爽完就松",
            "主角的姿态要低：越不张扬，读者越爽",
            "禁止：主角自己说「我早就料到了」",
        ],
        "examples": [
            "账房先生手里的笔停住，四周人声一下子低了下去。",
            "他把证书推回去，只说一句：这账从头就错了。",
            "众人还没散去，门外已有人递来新的催款单。",
            "她低头整了整袖口，像没看见桌上那枚被退回的印。",
        ],
        "strategies": ["围观反应优先", "代价回扣优先", "低压姿态优先"],
    },
    "G3": {
        "name": "铺垫",
        "focus": [
            "埋设要具体到可回收的物件、台词或习惯动作",
            "埋设时不给解释，让读者以为是日常细节",
            "同一章最多埋两条，多了读者记不住",
            "记录到 foreshadow.csv：表层提示 + 计划回收章",
            "禁止：用「他不知道，这将改变一切」这类预告式旁白",
        ],
        "examples": [
            "她每次算完账，都会把铜钥匙在指腹转一圈。",
            "桌角留着半张旧契，日期被人用指甲刮花。",
            "那盏灯油只剩一指深，他却没有添。",
            "孩子问起旧牌，他只说：放着吧，别动。",
        ],
        "strategies": ["物件锚点优先", "习惯动作优先", "未解释细节优先"],
    },
    "G4": {
        "name": "过渡章",
        "focus": [
            "过渡章也必须有一件小事推进主线，不能纯抒情",
            "用日常细节承载人物关系变化（谁给谁留了饭）",
            "章末仍要留钩子，强度可低于高潮章但不能没有",
            "控制设定说明量：单次 ≤60 字，掰碎进对话",
            "禁止：整章回忆、整章赶路",
        ],
        "examples": [
            "她把热汤推到他面前，自己仍坐着没动。",
            "赶路只写了半页，笔锋就落在驿站门口那张告示上。",
            "孩子把灯芯拨短，屋里暗了一圈，他却笑了。",
            "临睡前，门外传来三下轻敲，和昨夜不同。",
        ],
        "strategies": ["关系微变优先", "主线小事优先", "章末钩子优先"],
    },
}


class CandidateList(list):
    """C139：保持 list 契约，同时携带 source_used 元信息。"""

    source_used = "builtin"


# C139-ITER：策略 → 场景关键词。用于 rubric 的「策略与章纲场景匹配度」，
# 必须是候选间可区分项：同章内不同候选选不同 strategy，命中数才会不同。
# 词表取正文/章纲可自然出现的表意词，不做语义判断，只做确定性子串计数。
STRATEGY_SCENE = {
    "G1": {
        "处境翻转优先": ("退", "劣势", "翻盘", "转机", "挡", "退开", "逼"),
        "代价结算优先": ("伤", "代价", "消耗", "底牌", "暴露", "血"),
        "环境反应优先": ("火", "袖", "尘", "风", "地面", "殿", "林"),
    },
    "G2": {
        "围观反应优先": ("众", "围", "人声", "脸色", "静", "倒吸"),
        "代价回扣优先": ("账", "催", "单", "新问题", "代价", "麻烦"),
        "低压姿态优先": ("低头", "只说", "不动", "推回", "没看", "袖口"),
    },
    "G3": {
        "物件锚点优先": ("钥匙", "契", "灯油", "牌", "物件", "半张", "玉"),
        "习惯动作优先": ("每次", "都会", "习惯", "转一圈", "拨", "放下"),
        "未解释细节优先": ("没说", "只说", "别动", "刮花", "没有添", "旧"),
    },
    "G4": {
        "关系微变优先": ("热汤", "推到", "留了", "没动", "笑", "坐"),
        "主线小事优先": ("告示", "半页", "驿站", "门外", "敲门", "章"),
        "章末钩子优先": ("敲门", "夜", "不同", "临睡", "忽然", "异样"),
    },
}


def _sampling_config(cfg):
    raw = ((cfg or {}).get("generation_sampling") or {})
    out = {
        "enabled": raw.get("enabled", True) is not False,
        "sample_count": 3,
        "seed": 20261203,
        "example_source": "builtin",
        "selection": "rubric",
    }
    try:
        out["sample_count"] = max(1, min(8, int(raw.get("sample_count", 3))))
    except (TypeError, ValueError):
        pass
    try:
        out["seed"] = int(raw.get("seed", 20261203))
    except (TypeError, ValueError):
        pass
    out["example_source"] = str(raw.get("example_source") or "builtin")
    out["selection"] = str(raw.get("selection") or "rubric")
    return out


def _stable_seed(cfg, gen_code, chapter_no):
    s = "%s|%s|%s|%s" % (
        _sampling_config(cfg)["seed"], gen_code, int(chapter_no or 0),
        _sampling_config(cfg)["example_source"])
    return int(hashlib.sha256(s.encode("utf-8")).hexdigest()[:8], 16)


def _pick(items, k, rng):
    """无放回抽样；k 超出池长时循环补齐，并显式记录重复。"""
    if not items:
        return []
    pool = list(items)
    rng.shuffle(pool)
    out = []
    for i in range(max(0, k)):
        out.append(pool[i % len(pool)])
    return out


def _rotate(items, n):
    if not items:
        return []
    n = n % len(items)
    return items[n:] + items[:n]


def _fit_examples(examples, context):
    """示例与本章语境贴合度：每条示例的 2 字汉字片段在上下文中的命中率。

    不同候选的 examples 组合不同，故同章内本项可区分；纯确定性子串计数，
    不调用模型、不评文学质量。
    """
    if not examples or not context:
        return 0.0
    total = hits = 0
    for ex in examples:
        grams = [ex[i:i + 2] for i in range(len(ex) - 1)
                 if "\u4e00" <= ex[i] <= "\u9fff" and "\u4e00" <= ex[i + 1] <= "\u9fff"]
        for g in grams:
            total += 1
            if g in context:
                hits += 1
    return round(hits * 1.0 / max(1, total), 3)


def _score(candidate, spec, ctx, gen_code=""):
    """C139 rubric：只评候选间可区分项，不假装评论文学质量。

    v1 的 focus_coverage/example_count/strategy_specific/no_placeholder 同章内
    恒定（实测四组三候选总分全 5.000），择优退化为恒选候选1——属空传递。
    v2 删除恒定项，改用「示例与本章语境贴合度」+「策略与章纲场景匹配度」，
    保留 cast_context/outline_context 作上下文注入标记（同章内不区分，不计入
    total 以免重新引入恒定分量，只在采样记录中展示）。
    """
    text = candidate["text"]
    body = ctx.get("body") or ""
    outline = ctx.get("outline") or ""
    context = body + "\n" + outline
    fit = _fit_examples(candidate["examples"], context)
    words = (STRATEGY_SCENE.get(gen_code) or {}).get(candidate["strategy"]) or ()
    strategy_hits = sum(1 for w in words if w in context)
    match = round(strategy_hits * 1.0 / max(1, len(words)), 3) if words else 0.0
    score = {
        "example_context_fit": fit,
        "strategy_scene_match": match,
        "cast_context": 1.0 if "[在场人物]" in text else 0.0,
        "outline_context": 1.0 if "本章章纲" in text else 0.0,
    }
    score["total"] = round(fit + match, 3)
    return score


def _candidate_text(spec, cand_no, strategy, focus, examples, cast_rows,
                    outline, body, chapter_no):
    lines = [
        "# 场景写作指导 · 第 %d 章 · 候选 %d · %s" % (
            chapter_no, cand_no, spec["name"]),
        "",
        "> 本包由采样型生成专家产出：示例池 + 策略 + 要点顺序均参与采样。",
        "> 它不是质检报告，也不是正文；写完须逐条对照并说明不适用项。",
        "",
        "## 采样策略",
        "",
        "- %s" % strategy,
        "",
        "## 写作要点（本次顺序）",
        "",
    ]
    lines += ["%d. %s" % (i, x) for i, x in enumerate(focus, 1)]
    lines += ["", "##  sampled examples（来自本书专属示例池）", ""]
    lines += ["- %s" % e for e in examples]
    if cast_rows:
        lines += ["", "## [在场人物]（来自台账，注意各自底线）", ""] + cast_rows
    if outline.strip():
        lines += ["", "## 本章章纲（照此推进，勿增设定）", "", outline.strip()[:2000]]
    if body.strip():
        lines += ["", "## 当前正文（供对照）", "", body.strip()[:1200]]
    lines += ["", "## 交付要求", "",
              "- 写完自查：上述要点逐条对照，未满足的在下一稿修正",
              "- 若本章确实不适用某条（如无战斗），在章末备注说明原因"]
    return "\n".join(lines)


def _example_pool(gen_code, led, source):
    """C139：按 example_source 取示例池。

    builtin → GUIDES 内置池；其他值 → ledger 目录 project_rules.json 的
    generation_examples[gen_code]，非空即覆盖；空/缺失回退 builtin。
    返回 (池, 实际来源)。不调用模型、不生成正文。
    """
    builtin = list((GUIDES.get(gen_code) or {}).get("examples") or [])
    if source == "builtin" or led is None:
        return builtin, "builtin"
    try:
        fp = os.path.join(str(getattr(led, "base", "") or ""), "project_rules.json")
        if not os.path.isfile(fp):
            return builtin, "builtin"
        with open(fp, encoding="utf-8") as f:
            data = json.load(f)
        pool = [x for x in ((data.get("generation_examples") or {}).get(gen_code) or []) if x]
        if pool:
            return pool, "project_rules.json"
    except (OSError, ValueError, TypeError):
        pass
    return builtin, "builtin"


def sample_candidates(gen_code, led, ctx, out_dir, chapter_no=0, cast=None, cfg=None):
    """产出全部候选与评分；不写文件，便于单测与上层审计。"""
    spec = GUIDES.get(gen_code)
    if not spec:
        return []
    sc = _sampling_config(cfg)
    pool, source_used = _example_pool(gen_code, led, sc["example_source"])
    rng = random.Random(_stable_seed(cfg, gen_code, chapter_no))
    cast_rows = []
    if cast and led is not None:
        names = set(cast)
        for r in led.load("character"):
            if r.get("姓名") in names:
                cast_rows.append("- **%s**：%s｜底线：%s" % (
                    r.get("姓名", ""), r.get("核心标签", "") or "（未填）",
                    r.get("禁忌行为", "") or "（未填）"))
    outline = (ctx or {}).get("outline") or ""
    body = (ctx or {}).get("body") or ""
    candidates = CandidateList()
    k = max(1, min(3, len(pool)))
    for i in range(sc["sample_count"]):
        strategy = spec["strategies"][i % len(spec["strategies"])]
        examples = _pick(pool, k, rng)
        focus = _rotate(spec["focus"], i)
        text = _candidate_text(spec, i + 1, strategy, focus, examples,
                               cast_rows, outline, body, chapter_no)
        cand = {"candidate": i + 1, "strategy": strategy, "examples": examples,
                "focus": focus, "text": text}
        cand["score"] = _score(cand, spec, ctx or {}, gen_code)
        candidates.append(cand)
    # 兼容：仍返回 list（build_guide 与既有守卫按 list 消费），
    # source_used 以属性附加，便于采样记录标注实际来源。
    setattr(candidates, "source_used", source_used)
    return candidates


def build_guide(gen_code, led, ctx, out_dir, chapter_no=0, cast=None, cfg=None):
    """生成并落盘采样型指导包，返回主文件路径；未定义 gen_code 返回空串。"""
    spec = GUIDES.get(gen_code)
    if not spec:
        return ""
    candidates = sample_candidates(gen_code, led, ctx, out_dir,
                                   chapter_no=chapter_no, cast=cast, cfg=cfg)
    if not candidates:
        return ""
    sc = _sampling_config(cfg)
    if not sc["enabled"]:
        selected = candidates[0]
    elif sc["selection"] == "first":
        selected = candidates[0]
    else:
        selected = max(candidates, key=lambda c: (c["score"]["total"], -c["candidate"]))

    os.makedirs(out_dir, exist_ok=True)
    fp = os.path.join(out_dir, "guide_C%03d_%s.md" % (chapter_no, gen_code))
    with open(fp, "w", encoding="utf-8") as f:
        f.write(selected["text"])
        f.write("\n\n## 采样记录\n\n")
        f.write("| 候选 | 策略 | 总分 | 示例贴合 | 策略匹配 | 在场人物 | 章纲 |\n")
        f.write("|---:|---|---:|---:|---:|---:|---:|\n")
        for c in candidates:
            s = c["score"]
            f.write("| %d | %s | %.3f | %.3f | %.3f | %.1f | %.1f |\n" % (
                c["candidate"], c["strategy"], s["total"],
                s["example_context_fit"], s["strategy_scene_match"],
                s["cast_context"], s["outline_context"]))
        tie = len({c["score"]["total"] for c in candidates}) == 1
        f.write("\n- 选定：候选 %d（selection=%s）\n" % (
            selected["candidate"], sc["selection"]))
        if tie:
            f.write("- 同分提示：全部候选总分相同，选定由候选序号兜底（非质量择优）。\n")
        f.write("- 示例源：%s\n" % getattr(candidates, "source_used", "builtin"))
        f.write("- 口径：本地示例/策略采样，不调用外部模型，不生成正文。\n")

    sample_fp = os.path.join(
        out_dir, "guide_C%03d_%s.samples.json" % (chapter_no, gen_code))
    with open(sample_fp, "w", encoding="utf-8") as f:
        json.dump({"gen": gen_code, "chapter_no": chapter_no,
                   "sampling": sc, "source_used": getattr(candidates, "source_used", "builtin"),
                   "candidates": candidates,
                   "selected": selected["candidate"]},
                  f, ensure_ascii=False, indent=2)
    return fp


def describe(cfg=None):
    sc = _sampling_config(cfg)
    return ("生成专家采样：enabled=%s | sample_count=%d | seed=%s | "
            "example_source=%s | selection=%s（本地示例/策略采样，不调用模型）"
            % (sc["enabled"], sc["sample_count"], sc["seed"],
               sc["example_source"], sc["selection"]))


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--gen", choices=sorted(GUIDES), required=True)
    ap.add_argument("--chapter-no", type=int, default=1)
    ap.add_argument("--out", default=".")
    args = ap.parse_args()
    fp = build_guide(args.gen, None, {}, args.out, args.chapter_no)
    print(fp or "[fail-closed] 未定义生成专家：%s" % args.gen)


if __name__ == "__main__":
    main()
