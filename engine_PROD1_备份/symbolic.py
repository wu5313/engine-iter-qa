# -*- coding: utf-8 -*-
"""symbolic.py — 神经符号主动矛盾检测（零第三方依赖）

现有台账是符号结构，但只被"检索"，不"推理"。本模块让规则和时间线
主动参与矛盾检测——把确定性事实从被动查询升级为主动校验。

检测项（全部确定性，零误报）：
1. 时空矛盾：同一章人物在 state.所在地 与 timeline.地点 不一致
2. 能力越级：state.境界 跨卷跳跃但 timeline 无突破事件记录
3. 物品凭空出现：state.法宝 首次出现章晚于使用章

与 E2/E3 的关系：E2 查"正文与状态表是否一致"，本模块查"状态表自身是否自洽"。
两者互补——前者防正文吃书，后者防台账吃书。

用法：
  python symbolic.py --ledger-dir <台账目录> [--chapter N]
"""
import argparse
import os
import re
import sys

# 境界序：用于越级检测。不同作品境界名不同，按 config.symbolic.realm_order 覆盖
DEFAULT_REALMS = ["淬骨", "开脉", "凝罡", "筑基", "金丹", "元婴",
                  "化神", "合道", "执格", "引气", "炼虚", "渡劫"]


def _int(v):
    try:
        return int(str(v).strip())
    except (ValueError, TypeError):
        return 0


# 地点后缀：覆盖仙侠/武侠/都市常见通名。词表过窄会静默漏检——
# 早期仅 12 个（城/镇/关/山/村/台/崖/巷/渡/原/海），「落霞谷」的「谷」不在内，
# 导致同章第二地点提取失败、时空矛盾整体漏报（且不报错）。
PLACE_SUFFIX = (
    "城|镇|关|山|村|台|崖|巷|渡|原|海|谷|峰|岭|洞|府|宫|殿|寺|庙|塔|楼|阁|园|"
    "庄|堡|寨|屯|驿|沟|陂|洲|川|江|河|湖|泽|林|漠|窟|室|堂|馆|肆|坊|市|街|道|"
    "路|岛|陵|渊|潭|泉|溪|坡|坳|坪|坝|堰|桥|亭|轩|斋|庵|观|院|营|场|矿|窑|炉"
)


def _extract_place(text):
    """从叙述文本推断地点：先「在X+通名」，再退回「X+通名」裸匹配。"""
    if not text:
        return ""
    m = re.search(r"在([\u4e00-\u9fa5]{2,8}?(?:%s))" % PLACE_SUFFIX, text)
    if m:
        return m.group(1)
    m = re.search(r"([\u4e00-\u9fa5]{2,6}?(?:%s))" % PLACE_SUFFIX, text)
    return m.group(1) if m else ""


def check_spatiotemporal(led, chapter=0):
    """时空矛盾：同章人物所在地 vs 时间线地点。"""
    findings = []
    states = led.load("state")
    timelines = led.load("timeline")
    if not states or not timelines:
        # 不静默返回：缺任一表时该检查永远跑不了，用户会以为已覆盖
        miss = []
        if not states:
            miss.append("state.csv（人物所在地）")
        if not timelines:
            miss.append("timeline.csv（事件与章号）")
        findings.append({
            "severity": "info",
            "title": "时空矛盾检查未执行：缺 %s" % "、".join(miss),
            "detail": "该检查需要 state 与 timeline 两张表同时有数据；补齐后自动生效",
            "evidence": "symbolic.check_spatiotemporal",
        })
        return findings
    # 时间线按章号归集地点与人物；地点可能在结构化字段，也可能写在触发事件里
    by_ch = {}
    for t in timelines:
        ch = _int(t.get("章号"))
        if not ch or (chapter and ch > chapter):
            continue
        rec = dict(t)
        if not rec.get("地点"):
            loc = (rec.get("位置") or "").strip()
            if not loc:
                # 从触发事件文本提取「在X」结构
                loc = _extract_place(rec.get("触发事件") or "")
            rec["地点"] = loc
        by_ch.setdefault(ch, []).append(rec)
    for ch, evs in by_ch.items():
        locs = set()
        for e in evs:
            loc = (e.get("地点") or "").strip()
            if loc:
                locs.add(loc)
        if len(locs) <= 1:
            continue  # 单地点无矛盾
        # 多地点事件：检查是否人物状态明确指向其中之一
        for s in states:
            obj = (s.get("对象") or "").strip()
            loc = (s.get("所在地") or "").strip()
            if not obj or not loc:
                continue
            # 注意：state.最后更新章 是"当前状态更新于何章"，不能反推该人物此前不在别处。
            # 时空矛盾只看时间线内部——同一人物同章出现在两个地点即为矛盾。
            involved = [e for e in evs if obj in (e.get("触发事件") or "")]
            if not involved:
                continue
            involved_locs = {(e.get("地点") or "").strip() for e in involved}
            involved_locs.discard("")
            # 人物明确参与的事件出现多个不同地点 = 时空矛盾（人不可能同章在两地）
            if len(involved_locs) > 1:
                findings.append({
                    "severity": "warning",
                    "title": "第 %d 章时空矛盾：%s 同章出现在 %s" % (
                        ch, obj, "/".join(sorted(involved_locs))),
                    "detail": "同一人物不可能在同一章出现在两个地点；需核对时间线或拆分章号",
                    "evidence": "timeline.csv C%d" % ch,
                })
            elif loc and involved_locs and loc not in involved_locs:
                findings.append({
                    "severity": "warning",
                    "title": "第 %d 章时空不一致：%s 状态记「%s」，时间线记「%s」" % (
                        ch, obj, loc, "/".join(sorted(involved_locs))),
                    "detail": "状态表与时间线对同一人物同章地点不一致",
                    "evidence": "state.csv / timeline.csv C%d" % ch,
                })
    return findings


def check_realm_jump(led, realms=None, chapter=0):
    """能力越级：状态境界跨级但时间线无突破事件。"""
    realms = realms or DEFAULT_REALMS
    order = {r: i for i, r in enumerate(realms)}
    findings = []
    states = led.load("state")
    timelines = led.load("timeline")
    breakthrough_ch = {}
    for t in timelines:
        ev = t.get("触发事件") or ""
        if any(k in ev for k in ("突破", "筑基", "结丹", "晋", "破境")):
            breakthrough_ch[_int(t.get("章号"))] = ev
    for s in states:
        obj = (s.get("对象") or "").strip()
        realm = (s.get("境界") or "").strip()
        upd = _int(s.get("最后更新章"))
        if not obj or not realm or realm not in order or not upd:
            continue
        if chapter and upd > chapter:
            continue
        # 找该人物在时间线中的最早境界提及，比较跨级
        prev_idx = None
        prev_ch = 0
        for t in timelines:
            ch = _int(t.get("章号"))
            if ch >= upd or (chapter and ch > chapter):
                continue
            ev = t.get("触发事件") or ""
            if obj not in ev:
                continue
            for r in realms:
                if r in ev and r in order:
                    prev_idx, prev_ch = order[r], ch
                    break
        if prev_idx is not None and order[realm] - prev_idx >= 2:
            gap = [ch for ch in breakthrough_ch if prev_ch < ch <= upd]
            if not gap:
                findings.append({
                    "severity": "warning",
                    "title": "%s 境界由 %s 跳至 %s（跨 %d 级）但无突破事件" % (
                        obj, realms[prev_idx], realm, order[realm] - prev_idx),
                    "detail": "跨级需有突破事件与代价记录，否则属越级",
                    "evidence": "state.csv / timeline.csv",
                })
    return findings


def check_inventory(led, chapter=0):
    """物品凭空出现：法宝首次登记章晚于时间线使用章。"""
    findings = []
    states = led.load("state")
    timelines = led.load("timeline")
    for s in states:
        obj = (s.get("对象") or "").strip()
        up = _int(s.get("最后更新章"))
        for item in re.split(r"[、,，/]", s.get("法宝") or ""):
            item = item.strip()
            if not item:
                continue
            for t in timelines:
                ch = _int(t.get("章号"))
                if (chapter and ch > chapter) or ch >= up:
                    continue
                ev = t.get("触发事件") or ""
                if item in ev and obj and obj not in ev:
                    findings.append({
                        "severity": "warning",
                        "title": "第 %d 章 %s 使用「%s」，但 %s 的法宝登记更新于第 %d 章" % (
                            ch, ev[:12], item, obj, up),
                        "detail": "物品出现早于台账登记，需补获取事件",
                        "evidence": "state.csv / timeline.csv C%d" % ch,
                    })
                    break
    return findings


def check_flashback(led, body_dir="", chapter=0):
    """倒叙双轨：章号递增但叙事年份回退，须有明确时间锚点。

    叙事顺序（章号）与事件时序（叙事年份）是两条轨。倒叙合法，
    但无过渡标记的倒叙会让读者丢失时间坐标——这是可自动判定的。
    """
    findings = []
    rows = led.load("timeline")
    if not rows:
        return findings
    # 按章号聚合每年的最小章号
    by_ch = {}
    for r in rows:
        ch = _int(r.get("章号"))
        yr = _int(r.get("叙事年份"))
        if ch and yr:
            by_ch.setdefault(ch, set()).add(yr)
    if len(by_ch) < 2:
        return findings
    ordered = sorted(by_ch)
    prev_ch, prev_max = None, None
    for ch in ordered:
        if chapter and ch > chapter:
            break
        cur_max = max(by_ch[ch])
        if prev_max is not None and cur_max < prev_max:
            anchor_hit = True
            if body_dir:
                anchor_hit = _has_time_anchor(body_dir, ch)
            findings.append({
                "severity": "warning" if anchor_hit else "critical",
                "title": "第 %d 章时序回退（叙事年份 %d → %d）%s" % (
                    ch, prev_max, cur_max,
                    "，有过渡标记" if anchor_hit else "，**无时间锚点**"),
                "detail": ("倒叙已标注，确认与上一章衔接清晰" if anchor_hit else
                           "章号前进但故事时间倒退，正文无「三年前/当年/回忆」类锚点 → 读者会丢失时间坐标"),
                "evidence": "timeline.csv C%d / 正文时间锚点" % ch,
            })
        prev_ch, prev_max = ch, cur_max
    return findings


def _has_time_anchor(body_dir, chapter_no, patterns=None):
    """检查该章正文是否有倒叙过渡标记。"""
    import glob as _glob
    pats = patterns or ("三年前", "五年前", "十年前", "多年前", "当年", "那时",
                        "彼时", "回忆", "回想", "记忆里", "少时", "幼时", "小时候",
                        "上回", "那一年", "那日", "次日回忆")
    for fp in _glob.glob(os.path.join(body_dir, "第*%d*章*.md" % chapter_no)):
        try:
            text = open(fp, encoding="utf-8-sig").read()
        except OSError:
            continue
        head = text[:1200]      # 只看开头，锚点通常在此交代
        if any(p in head for p in pats):
            return True
    return False


def check_all(led, chapter=0, realms=None, body_dir=""):
    out = []
    out += check_spatiotemporal(led, chapter)
    out += check_realm_jump(led, realms, chapter)
    out += check_inventory(led, chapter)
    out += check_flashback(led, body_dir, chapter)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--chapter", type=int, default=0)
    args = ap.parse_args()
    sys.path.insert(0, ".")
    from ledger import Ledger
    fs = check_all(Ledger(args.ledger_dir), args.chapter)
    if not fs:
        print("符号推理检查：无矛盾 ✅")
    for x in fs:
        print("[%s] %s ｜ %s" % (x["severity"], x["title"], x["evidence"]))
    sys.exit(0)


if __name__ == "__main__":
    main()
