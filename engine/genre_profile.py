# -*- coding: utf-8 -*-
"""genre_profile.py — 四题材项目档案（零第三方依赖）

解决的问题：同一套 engine 要同时服务都市/武侠/东方玄幻/言情，但不能把某一题材的
境界词、节拍词、钩子习惯写进通用 config，否则要么死配置，要么跨题材污染。
本模块只产出**项目层数据**：<项目>/04_台账/genre_profile.json。

设计原则：
- 引擎只认 6 个功能位；题材用词通过 beat_vocabulary 覆盖，不进引擎常量。
- 每本书一个项目目录、一份台账、一份 genre_profile；四题材并行不共享状态。
- 项目规则（project_rules.json）比题材预设更具体：非空值优先，预设只兜底。
- 题材融合由项目自行声明；预设里的禁串只是 warning 候选，不做硬拦截。
"""
from __future__ import unicode_literals

import argparse
import json
import os
import sys

PROFILE_NAME = "genre_profile.json"
GENRES = ("都市", "武侠", "东方玄幻", "言情")

_PRESETS = {
    "都市": {
        "beat_vocabulary": {
            "情绪回报": ["打脸", "反杀", "翻盘", "扬眉吐气", "震惊"],
            "铺垫": ["伏笔", "暗线", "苗头", "异常", "巧合"],
            "群像": ["同事", "朋友", "对手", "团队", "圈子"],
            "成长": ["入职", "谈判", "立威", "创业", "抉择"],
            "转折": ["然而", "没想到", "突然", "反转", "暴露"],
            "日常": ["加班", "聚餐", "通勤", "约会", "聊天"],
        },
        "routing_rules": [
            {"when_contains": ["职场", "公司", "合同", "谈判", "融资", "董事会"], "activate": ["E5", "E6", "E7"]},
            {"when_contains": ["热搜", "舆论", "发布会", "采访", "直播"], "activate": ["E5", "E7"]},
            {"when_contains": ["分手", "告白", "暗恋", "暧昧", "偏爱"], "activate": ["E6", "E9"]},
        ],
        "style_targets": {
            "chapter_chars": [2200, 3200], "sentence_p50": 24, "clause_p50": 9,
            "paragraph_p50": 38, "dialogue_per_paragraph": 0.55,
            "hook_distribution": {"悬念": 35, "危机": 25, "反转": 20, "收束": 20},
        },
        "hook_signals": {"悬念": "？", "危机": "！", "反转": "竟然/居然", "期待": "……"},
        "slop_patterns": ["这一刻", "就在这时", "下一刻", "似乎", "隐隐", "心中一凛", "眼底闪过一丝"],
        "fusion_watch": ["武魂", "宗门", "内力", "剑气", "飞升"],
    },
    "武侠": {
        "beat_vocabulary": {
            "情绪回报": ["扬眉", "折服", "喝彩", "雪耻", "震慑"],
            "铺垫": ["暗流", "旧怨", "秘信", "伏杀", "线索"],
            "群像": ["门人", "长老", "镖师", "客栈众人", "江湖客"],
            "成长": ["练功", "破招", "悟剑", "疗伤", "守诺"],
            "转折": ["陡然", "骤然", "竟然", "忽见", "翻身"],
            "日常": ["赶路", "饮酒", "歇脚", "疗伤", "对弈"],
        },
        "routing_rules": [
            {"when_contains": ["江湖", "门派", "掌门", "镖局", "客栈", "武林"], "activate": ["E5", "E7"]},
            {"when_contains": ["内力", "经脉", "剑法", "掌法", "暗器", "轻功"], "activate": ["E2", "E4"]},
            {"when_contains": ["比武", "决战", "擂台", "复仇", "血债"], "activate": ["E2", "E7"]},
        ],
        "style_targets": {
            "chapter_chars": [2400, 3400], "sentence_p50": 28, "clause_p50": 10,
            "paragraph_p50": 44, "dialogue_per_paragraph": 0.45,
            "hook_distribution": {"危机": 35, "悬念": 25, "反转": 20, "收束": 20},
        },
        "hook_signals": {"悬念": "？", "危机": "！", "反转": "竟然/居然", "期待": "……"},
        "slop_patterns": ["只见", "但见", "此话一出", "众人皆惊", "心中暗道", "不由得", "顿时"],
        "fusion_watch": ["机甲", "系统", "热搜", "武魂", "灵石"],
    },
    "东方玄幻": {
        "beat_vocabulary": {
            "情绪回报": ["打脸", "碾压", "震惊", "突破", "臣服"],
            "铺垫": ["异象", "血脉", "古碑", "秘辛", "伏笔"],
            "群像": ["弟子", "长老", "天骄", "族人", "宗门"],
            "成长": ["修炼", "突破", "领悟", "觉醒", "炼体"],
            "转折": ["然而", "骤然", "竟然", "轰然", "忽而"],
            "日常": ["炼丹", "闭关", "讲武", "采药", "赴宴"],
        },
        "routing_rules": [
            {"when_contains": ["武魂", "宗门", "境界", "灵石", "丹药", "秘境"], "activate": ["E2", "E4", "E5"]},
            {"when_contains": ["血脉", "神殿", "天骄", "飞升", "古族"], "activate": ["E2", "E5"]},
            {"when_contains": ["突破", "晋级", "破境", "觉醒", "炼化"], "activate": ["E2", "E10"]},
        ],
        "style_targets": {
            "chapter_chars": [2500, 3600], "sentence_p50": 29, "clause_p50": 11,
            "paragraph_p50": 48, "dialogue_per_paragraph": 0.50,
            "hook_distribution": {"危机": 40, "悬念": 25, "反转": 20, "收束": 15},
        },
        "hook_signals": {"悬念": "？", "危机": "！", "反转": "竟然/居然", "期待": "……"},
        "slop_patterns": ["这一刻", "就在这时", "下一刻", "一股强大的气息", "眼中闪过", "赫然发现", "骤然间"],
        "fusion_watch": ["职场", "合同", "热搜", "客栈", "镖局"],
    },
    "言情": {
        "beat_vocabulary": {
            "情绪回报": ["心动", "脸红", "吃醋", "偏爱", "和解"],
            "铺垫": ["眼神", "沉默", "误会", "旧事", "细节"],
            "群像": ["闺蜜", "同事", "家人", "情敌", "朋友"],
            "成长": ["开口", "坦白", "选择", "放下", "并肩"],
            "转折": ["可是", "没想到", "忽然", "原来", "却"],
            "日常": ["吃饭", "散步", "加班", "送礼", "回家"],
        },
        "routing_rules": [
            {"when_contains": ["心动", "暧昧", "告白", "暗恋", "偏爱", "吃醋"], "activate": ["E6", "E9"]},
            {"when_contains": ["分手", "复合", "情敌", "婚礼", "订婚"], "activate": ["E9", "E10"]},
            {"when_contains": ["家庭", "父母", "现实", "异地", "选择"], "activate": ["E6", "E10"]},
        ],
        "style_targets": {
            "chapter_chars": [2200, 3200], "sentence_p50": 25, "clause_p50": 9,
            "paragraph_p50": 40, "dialogue_per_paragraph": 0.65,
            "hook_distribution": {"悬念": 30, "期待": 30, "危机": 20, "收束": 20},
        },
        "hook_signals": {"悬念": "？", "危机": "！", "反转": "竟然/居然", "期待": "……"},
        "slop_patterns": ["嘴角勾起", "眸光一闪", "心中一颤", "不由自主", "这一刻", "仿佛全世界", "温柔地"],
        "fusion_watch": ["武魂", "宗门", "内力", "剑气", "突破"],
    },
}


def profile_path(ledger_dir):
    return os.path.join(ledger_dir, PROFILE_NAME)


def presets():
    """返回可复制的预设字典（避免调用方改到模块常量）。"""
    import copy
    return copy.deepcopy(_PRESETS)


def build(genre, book_name=""):
    """按题材生成项目档案；未知题材返回空 dict（fail-closed，不猜）。"""
    if genre not in _PRESETS:
        return {}
    import copy
    cfg = copy.deepcopy(_PRESETS[genre])
    cfg.update({
        "name": book_name,
        "genre": genre,
        "_comment": "题材项目档案。由 genre_profile.py 生成；项目规则更具体时覆盖预设。"
                    "四题材并行必须使用四个项目目录，禁止共用台账。",
        "genre_fusion": {
            "declared": False,
            "allowed_with": [],
            "_note": "fusion_watch 只是候选提醒；声明融合后不阻断，只降低告警级别。",
        },
        "platform_guard": {
            "fanqie": {
                "ban": ["AI粗制滥造", "格式混乱", "结构失常", "空洞水文"],
                "watch": ["梗概式写文", "复述剧情提纲", "开篇结尾句式重复堆砌",
                          "模板化拼接", "流水账式叙事", "节奏拖沓", "词藻堆砌", "句式呆板"],
                "source": "fanqienovel.com/writer/zone/article/7642544663915675672",
            }
        },
    })
    return cfg


def load(ledger_dir):
    """读取项目题材档案；不存在/损坏返回空 dict。"""
    if not ledger_dir:
        return {}
    fp = profile_path(ledger_dir)
    if not os.path.exists(fp):
        return {}
    try:
        with open(fp, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def init(ledger_dir, genre, book_name="", force=False):
    """写入项目题材档案；已存在且未 force 时不覆盖。返回 (路径, 是否创建)。"""
    if genre not in _PRESETS:
        raise ValueError("未知题材：%s（支持 %s）" % (genre, "、".join(GENRES)))
    fp = profile_path(ledger_dir)
    if os.path.exists(fp) and not force:
        return fp, False
    os.makedirs(ledger_dir, exist_ok=True)
    cfg = build(genre, book_name)
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return fp, True


def merge_profile_rules(cfg, profile):
    """把题材预设并入通用配置：项目规则优先，题材预设兜底。"""
    if not profile:
        return cfg
    beat = {}
    for cat in ("情绪回报", "铺垫", "群像", "成长", "转折", "日常"):
        words = [w for w in ((profile.get("beat_vocabulary") or {}).get(cat) or []) if w]
        if words:
            beat[cat] = words
    routes = [r for r in (profile.get("routing_rules") or []) if isinstance(r, dict)]
    cfg = dict(cfg or {})
    cfg["_genre_profile"] = {
        "genre": profile.get("genre", ""),
        "name": profile.get("name", ""),
        "beat_vocabulary": beat,
        "extra_routing_rules": routes,
        "style_targets": profile.get("style_targets") or {},
        "hook_signals": profile.get("hook_signals") or {},
    }
    return cfg


def check(profile):
    """校验题材档案，返回问题列表（空列表=通过）。"""
    errs = []
    if not profile:
        return ["genre_profile.json 缺失或无法解析"]
    if profile.get("genre") not in GENRES:
        errs.append("genre 必须是 %s 之一" % "、".join(GENRES))
    for cat in ("情绪回报", "铺垫", "群像", "成长", "转折", "日常"):
        if not ((profile.get("beat_vocabulary") or {}).get(cat)):
            errs.append("beat_vocabulary.%s 为空" % cat)
    if not (profile.get("routing_rules") or []):
        errs.append("routing_rules 为空")
    if not (profile.get("style_targets") or {}).get("sentence_p50"):
        errs.append("style_targets.sentence_p50 缺失")
    return errs


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("presets", help="列出四题材预设")
    p_init = sub.add_parser("init", help="写入项目题材档案")
    p_init.add_argument("--ledger-dir", required=True)
    p_init.add_argument("--genre", required=True, choices=GENRES)
    p_init.add_argument("--name", default="")
    p_init.add_argument("--force", action="store_true")
    p_chk = sub.add_parser("check", help="校验题材档案")
    p_chk.add_argument("--ledger-dir", required=True)
    args = ap.parse_args()
    if args.cmd == "presets":
        for g in GENRES:
            cfg = build(g)
            print("%s：路由 %d 组，句长目标 %s，钩子 %s" % (
                g, len(cfg["routing_rules"]),
                cfg["style_targets"]["sentence_p50"],
                "、".join(cfg["hook_signals"].keys())))
    elif args.cmd == "init":
        fp, created = init(args.ledger_dir, args.genre, args.name, args.force)
        print(("已创建" if created else "已存在未覆盖") + "：" + fp)
    elif args.cmd == "check":
        errs = check(load(args.ledger_dir))
        print("题材档案：" + ("通过" if not errs else "；".join(errs)))
        sys.exit(1 if errs else 0)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
