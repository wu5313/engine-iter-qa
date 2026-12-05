# -*- coding: utf-8 -*-
"""gate.py — 门控路由器（规则引擎，确定性可审计）
MoE 原则：路由本身不得用概率模型，否则"该触发没触发"成为新的不可见坑点。
输入：章纲文本 + 本章正文全文（字符包含匹配，成本与章长线性相关）→ 输出：专家激活清单
"""
import hashlib
import json
import os
import re

# 与 outline_slice 共用同一份章节标题规格：###/##/**粗体**/单 # 均可。
# 两套正则曾各写一份（gate 只认 ###），导致 ##/** 格式的前言污染路由。
from outline_slice import CHAPTER_HEAD_RE  # noqa: E402

CARD_CHAPTER_RE = CHAPTER_HEAD_RE


def strip_card_preamble(text):
    """剥离章卡前言/字段速查表，只保留章节正文。

    模板前言会举例「玄幻可写爽点、悬疑写反转」——若参与路由扫描，
    每个新项目都会因示例词误激活对应专家。模板与扫描器共用同一段文本，
    属共因失效，必须在扫描前隔离。
    """
    if not text:
        return ""
    m = CARD_CHAPTER_RE.search(text)
    return text[m.start():] if m else text


class Gate:
    def __init__(self, config_path, ledger_dir=None):
        with open(config_path, encoding="utf-8") as f:
            base = json.load(f)
        # 分层加载：通用规则 + 项目专有规则（本书语汇不得写进通用 config）
        try:
            from rules_loader import merge_config
            self.cfg = merge_config(base, ledger_dir)
        except ImportError:
            self.cfg = base

    def route(self, outline_text, body_head):
        """返回 (baseline, routed, gen_expert, hit_log, hit_baseline)。

        hit_log 记录命中规则组的明细，便于诊断「规则永不触发」：
        每条含 when_contains / source(outline|body|both) / activated。
        """
        outline_text = strip_card_preamble(outline_text or "")
        # 正文按全文路由：早期只扫前 500 字，后段出现「战斗/突破」时专家整章不跑。
        # 路由是纯字符串包含匹配，全文扫描成本可忽略；漏路由才是不可见坑点。
        body_head = body_head or ""
        text = outline_text + "\n" + body_head
        baseline = list(self.cfg.get("baseline_experts", []))
        routed = []
        hit_baseline = []
        gen = None
        hit_log = []
        for rule in self.cfg.get("routing_rules", []):
            keys = rule.get("when_contains", [])
            hit_out = [k for k in keys if k in outline_text]
            hit_body = [k for k in keys if k in body_head]
            if not hit_out and not hit_body:
                continue
            src = "both" if hit_out and hit_body else ("outline" if hit_out else "body")
            activated = []
            for e in rule.get("activate", []):
                if e in baseline:
                    if e not in hit_baseline:
                        hit_baseline.append(e)
                    activated.append(e)
                elif e not in routed:
                    routed.append(e)
                    activated.append(e)
            if rule.get("gen_expert") and not gen:
                gen = rule["gen_expert"]
                activated.append(rule["gen_expert"])
            entry = {"when_contains": keys, "source": src,
                     "hit": sorted(set(hit_out + hit_body), key=len, reverse=True)[:3],
                     "activated": activated}
            if rule.get("_category"):
                entry["category"] = rule["_category"]
                # 逐词标注来源：哪些来自本书词典、哪些来自通用默认
                proj_words = set(rule.get("_project_words") or [])
                from_proj = [k for k in entry["hit"] if k in proj_words]
                from_def = [k for k in entry["hit"] if k not in proj_words]
                entry["hit_from_project"] = from_proj
                entry["hit_from_default"] = from_def
                entry["hit_source_word"] = (
                    "本书词典" if from_proj and not from_def else
                    "通用默认" if from_def and not from_proj else "混合")
            hit_log.append(entry)
        return baseline, routed, gen, hit_log, hit_baseline

    def plan(self, outline_text, body_head, chapter_no=0, ledger_dir=""):
        """在 route() 之上产出可审计的调度计划，不改变 route() 契约。

        第一性：路由只回答「谁该跑」，调度还要回答「按什么顺序、依赖什么、
        超预算怎么降级、用什么 key 幂等」。调度信息必须与命中明细同源，
        否则会出现「路由说激活、调度没执行」的静默失效。
        """
        outline_text = strip_card_preamble(outline_text or "")
        body_head = body_head or ""
        baseline, routed, gen, hit_log, hit_baseline = self.route(
            outline_text, body_head)
        active = list(dict.fromkeys(baseline + routed))
        raw = json.dumps([int(chapter_no or 0), outline_text, body_head,
                          ledger_dir or ""], ensure_ascii=False, sort_keys=True)
        key = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        return {
            "chapter_no": int(chapter_no or 0),
            "experts": {
                "baseline": baseline,
                "routed": routed,
                "active": active,
                "hit_baseline": hit_baseline,
            },
            "generation": {"expert": gen or "", "hit": bool(gen)},
            "routing": {
                "hit_log": hit_log,
                "rule_count": len(hit_log),
                "hit_baseline": hit_baseline,
            },
            "inputs": {
                "outline_chars": len(outline_text),
                "body_chars": len(body_head),
                "ledger_dir": ledger_dir or "",
            },
            "order": ["preflight", "gate.plan", "context_pack", "experts",
                      "guards", "merge", "review_queue", "memory_sync", "snapshot"],
            "downgrade": ["retrieval", "soft_guard", "route_expert", "segment"],
            "fail_closed": ["台账编码错误", "正文或章卡缺失",
                            "字数门禁执行失败", "上下文硬保护段超限"],
            "key": key,
        }


if __name__ == "__main__":
    import sys
    cfg = os.path.join(os.path.dirname(__file__), "config.json")
    g = Gate(cfg)
    base, routed, gen, log, hit_base = g.route(
        "三年后主角出关，与叶孤鸿生死斗",
        "闭关三年，出关第一战。")
    print("基线:", base, "| 路由:", routed, "| 生成专家:", gen)
    print("命中基线的混合专家:", hit_base)
    print("命中规则:", log)
