# -*- coding: utf-8 -*-
"""rules_loader.py — 通用规则与项目规则的分层合并（零第三方依赖）

解决的问题：通用 engine 曾把《灯下无谱》的专有词汇（换灯/塔主/格影/半牌等）
写进 config.json，换成其他题材后这些规则永不命中，成为死配置，
还让「路由组数」这个指标虚高，掩盖真实覆盖率。

分层原则：
- 通用层 `engine/config.json`：只放跨作品成立的经验（禁词、段落上限、通用路由词）
- 项目层 `<项目>/04_台账/project_rules.json`：本书专有语汇、题材绑定的冲突对、覆盖阈值

合并语义：
- routing_rules：追加（项目规则排在通用之后，命中顺序不影响激活集合）
- quality_rules 标量：项目优先
- ban_words / state_conflict_pairs：项目覆盖（整体替换，避免半合并造成歧义）
- baseline_experts：不允许项目覆盖（专家准入是引擎级决策，见 FROZEN 第二节）
"""
import copy
import json
import os
import sys

from genre_profile import load as load_genre_profile, merge_profile_rules

PROJECT_RULES_NAME = "project_rules.json"

# 允许项目层覆盖的键。不在表内的键一律忽略，防止误改引擎行为。
OVERRIDABLE = {
    "ban_words", "max_par_len", "foreshadow_due_window", "cp_due_window",
    "new_hook_per_reveal", "inject_budget_chars", "state_conflict_pairs",
    "min_sentence_chars", "warn_chapter_count", "ngram_size", "max_repeat_chapters",
    "whitelist", "exclude_phrases", "ban_words_density", "density_enforce",
    "density_note",
}


def project_rules_path(ledger_dir):
    return os.path.join(ledger_dir, PROJECT_RULES_NAME)


# 叙事节拍类别：跨题材成立的功能位。通用层给一套默认词（偏爽文），
# 项目层可用 beat_vocabulary 覆盖为自己的用词——引擎不绑定任何题材。
BEAT_CATEGORIES = ("情绪回报", "铺垫", "群像", "成长", "转折", "日常")


def expand_beat_rules(rules, beat_vocab):
    """把 when_category 形式的规则展开为具体关键词。

    - 通用规则写 {"when_category":"情绪回报","default_words":[...]}
    - 项目层 beat_vocabulary 提供 {类别: [本书用词]}，非空即**覆盖**该类默认词
    - 未声明时用默认词；声明后仍保留默认词会让悬疑书被「打脸」误路由到爽文专家，
      题材耦合就回来了（FROZEN 四题材互不干扰的基线要求）
    """
    out = []
    for r in rules:
        if not isinstance(r, dict):
            continue
        cat = r.get("when_category")
        if not cat:
            out.append(r)
            continue
        proj_words = [w for w in ((beat_vocab or {}).get(cat) or []) if w]
        words = proj_words if proj_words else list(r.get("default_words") or [])
        merged = {"when_contains": list(dict.fromkeys(w for w in words if w)),
                  "activate": r.get("activate", []),
                  "_category": cat,
                  "_project_words": proj_words}
        if r.get("gen_expert"):
            merged["gen_expert"] = r["gen_expert"]
        out.append(merged)
    return out


def load_project_rules(ledger_dir):
    """读取项目规则；不存在返回空 dict（不报错——不是所有项目都需要）。"""
    if not ledger_dir:
        return {}
    fp = project_rules_path(ledger_dir)
    if not os.path.exists(fp):
        return {}
    try:
        with open(fp, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def unconsumed_beat_categories(rules, beat_vocab):
    """返回「项目层声明了本书用词、但没有任何规则消费」的节拍类别。

    C129：BEAT_CATEGORIES 声明 6 个类别，而通用 config 只给 4 个写了
    when_category 规则（情绪回报/铺垫/群像/成长）；「日常」被写成字面
    when_contains（规则 #10），「转折」则完全无规则。项目层据此在
    beat_vocabulary 里为这两类填词，会被静默忽略——正是 E3 注释里批评的
    「配置说一套、实现做一套」，只是发生在词表层。

    本函数只做检测，不改任何规则；供 merge_config 输出显式告警。
    """
    used = {r.get("when_category") for r in (rules or [])
            if isinstance(r, dict) and r.get("when_category")}
    declared = {k for k, v in (beat_vocab or {}).items()
                if isinstance(v, (list, tuple)) and [w for w in v if w]}
    return sorted(declared - used)


def merge_config(base_cfg, ledger_dir):
    """返回合并后的配置副本。不改动入参。"""
    cfg = copy.deepcopy(base_cfg)
    proj = load_project_rules(ledger_dir)
    genre = load_genre_profile(ledger_dir)

    # 题材层位于通用层与项目规则之间：项目显式值优先，题材预设兜底。
    if genre:
        proj = copy.deepcopy(proj)
        beat = {}
        for cat in BEAT_CATEGORIES:
            pv = [w for w in ((proj.get("beat_vocabulary") or {}).get(cat) or []) if w]
            gv = [w for w in ((genre.get("beat_vocabulary") or {}).get(cat) or []) if w]
            beat[cat] = pv or gv
        proj["beat_vocabulary"] = beat
        genre_routes = [r for r in (genre.get("routing_rules") or [])
                        if isinstance(r, dict) and r.get("when_contains")]
        proj_routes = [r for r in (proj.get("routing_rules") or [])
                       if isinstance(r, dict)]
        proj["routing_rules"] = genre_routes + proj_routes

    if not proj and not genre:
        # 无项目规则时仍需展开 when_category（用通用默认词），否则该类规则失效
        cfg["routing_rules"] = expand_beat_rules(cfg.get("routing_rules") or [], {})
        cfg["_project_rules"] = {"loaded": False, "path": project_rules_path(ledger_dir) if ledger_dir else ""}
        return cfg

    # 1. 路由规则追加（先展开 when_category 形式，再合并项目词）
    beat_vocab = proj.get("beat_vocabulary") or {}
    cfg["routing_rules"] = expand_beat_rules(
        cfg.get("routing_rules") or [], beat_vocab)
    # C129：声明了词却无规则消费 → 显式告警，不让它静默失效
    _unc = unconsumed_beat_categories(cfg["routing_rules"], beat_vocab)
    if _unc:
        sys.stderr.write(
            "[rules_loader] 警告：beat_vocabulary 中以下类别无任何路由规则消费，"
            "已填用词不会生效：%s（通用 config 仅对 情绪回报/铺垫/群像/成长 写了 "
            "when_category 规则）\n" % "、".join(_unc))
    cfg["_unconsumed_beat_categories"] = _unc
    extra = proj.get("routing_rules") or []
    if isinstance(extra, list) and extra:
        cfg["routing_rules"] = list(cfg["routing_rules"]) + [
            r for r in expand_beat_rules(extra, beat_vocab)
            if r.get("when_contains")]

    # 2. 质量规则按白名单覆盖
    qr = cfg.setdefault("quality_rules", {})
    pq = proj.get("quality_rules") or {}
    applied, ignored = [], []
    for k, v in pq.items():
        if k.startswith("_"):
            continue
        if k in OVERRIDABLE:
            qr[k] = v
            applied.append(k)
        else:
            ignored.append(k)

    # 3. 重复检测段（项目可覆盖白名单等）
    pr = proj.get("repetition") or {}
    rep = cfg.setdefault("repetition", {})
    for k, v in pr.items():
        if k.startswith("_"):
            continue
        if k in OVERRIDABLE:
            rep[k] = v
            applied.append("repetition." + k)
        else:
            ignored.append("repetition." + k)

    cfg["_project_rules"] = {
        "loaded": True,
        "path": project_rules_path(ledger_dir),
        "name": proj.get("name", "") or (genre or {}).get("name", ""),
        "genre": (genre or {}).get("genre", ""),
        "routing_added": len(extra) if isinstance(extra, list) else 0,
        "applied": applied,
        "ignored": ignored,
    }
    if genre:
        cfg = merge_profile_rules(cfg, genre)
        # 暴露合并后的有效节拍词（项目覆盖题材预设），供生成/守卫侧消费。
        gp = cfg.setdefault("_genre_profile", {})
        gp["beat_vocabulary"] = dict(beat_vocab)
    return cfg


def describe_merge(cfg):
    """一行摘要，供 CLI 打印。"""
    info = cfg.get("_project_rules") or {}
    if not info.get("loaded"):
        return "项目规则：未加载（使用通用层）"
    return "项目规则：已加载《%s》｜ 题材 %s ｜ 追加路由 %d 组 ｜ 覆盖 %d 项%s" % (
        info.get("name") or "未命名",
        info.get("genre") or "未标注",
        info.get("routing_added", 0),
        len(info.get("applied") or []),
        ("｜ 忽略 " + "、".join(info["ignored"])) if info.get("ignored") else "",
    )


def write_template(ledger_dir, book_name=""):
    """为项目生成规则模板（init_project 调用）。不覆盖已有文件。"""
    fp = project_rules_path(ledger_dir)
    if os.path.exists(fp):
        return fp, False
    os.makedirs(ledger_dir, exist_ok=True)
    tpl = {
        "name": book_name,
        "_comment": "本书专用规则。通用引擎不含任何作品专有词汇，本书语汇在这里登记。"
                    "① beat_vocabulary：本场节拍的本书用词，非空即覆盖引擎默认（偏玄幻爽文），不填才用默认。"
                    "② routing_rules：本书专有情节追加路由，格式 "
                    "[{\"when_contains\":[\"换灯\",\"候灯\"],\"activate\":[\"E5\"]}]。"
                    "③ quality_rules：仅覆盖白名单键（见 rules_loader.OVERRIDABLE）。"
                    "留空即用通用层，不会造成路由组数虚高。",
        "beat_vocabulary": {
            "_说明": "本场节拍的本书用词。键是跨题材功能位，值是本书叫法。"
                     "不填则用引擎默认词（偏玄幻爽文）；填了就优先用你的词。",
            "情绪回报": [],
            "铺垫": [],
            "群像": [],
            "成长": [],
            "转折": [],
            "日常": [],
        },
        "routing_rules": [],
        "quality_rules": {
            "_说明": "仅覆盖以下键：ban_words / max_par_len / foreshadow_due_window / "
                     "cp_due_window / state_conflict_pairs / inject_budget_chars 等",
            "state_conflict_pairs": [],
        },
        "repetition": {
            "_说明": "本书核心台词白名单，受 max_repeat_chapters 约束",
            "whitelist": [],
        },
    }
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(tpl, f, ensure_ascii=False, indent=2)
    return fp, True


if __name__ == "__main__":
    import sys
    if "-h" in sys.argv[1:] or "--help" in sys.argv[1:]:
        print("用法：python rules_loader.py [台账目录]")
        print("打印通用层 config.json 与项目层 project_rules.json 的合并结果及路由组数；不传台账目录则只显示通用层。")
        sys.exit(0)
    ledger = sys.argv[1] if len(sys.argv) > 1 else ""
    base = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                       "config.json"), encoding="utf-8"))
    merged = merge_config(base, ledger)
    print(describe_merge(merged))
    print("通用路由 %d 组 → 合并后 %d 组" % (
        len(base.get("routing_rules", [])), len(merged.get("routing_rules", []))))
