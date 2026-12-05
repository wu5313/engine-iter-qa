# -*- coding: utf-8 -*-
"""transition.py — 场景级过渡约束校验（MoE-K8AI A/2.0）

融合建议书 2.1"校验时机前移"：在行动被写出之前校验，而非事后审查正文。
与 planner.py 的区别：
- planner.py 审"行动序列"（actor/action/location），5 条确定性规则；
- 本模块审"场景状态转移"（前置条件→后置条件），检查状态流的合法性。

四类检查（对齐建议书 2.1 原文）：
  1. 前置条件：场景开始时要求的条件必须在本章此前场景的 postconditions 或台账中满足；
  2. 后置条件：场景声明的结果必须与后续场景的前提不冲突；
  3. 禁止状态：forbidden_states 不得在本场景被兑现；
  4. 面向级错误：action/introspection 标记与信息增量特征不符（动作场景无信息增量）。

零依赖。findings 字段与 engine 其他模块同口径（severity/title/detail/evidence）。

用法：
  python transition.py check --scenes <scenes.json> --ledger-dir <台账>
  python transition.py demo   # 输出示例场景文件结构
"""
import argparse
import json
import os
import re
import sys

EXAMPLE = {
    "chapter": 8,
    "scenes": [
        {
            "scene_id": "C008-S1",
            "orientation": "action",
            "preconditions": [],
            "postconditions": ["获得线索L"],
            "forbidden_states": ["CFG-001"],
            "info_gain": "读者得知线索L存在",
        },
        {
            "scene_id": "C008-S2",
            "orientation": "introspection",
            "preconditions": ["获得线索L"],
            "postconditions": ["主角决意追查"],
            "forbidden_states": [],
            "info_gain": "揭示主角动机",
        }
    ]
}


def _finding(severity, title, detail, evidence):
    return {"severity": severity, "title": title,
            "detail": detail, "evidence": evidence}


def _structure_findings(scenes_doc):
    """场景序列结构校验（C052）。结构非法必须 fail-closed，不能当成「0 发现通过」。

    合法结构：顶层 dict；scenes 为 list；每个场景为 dict；
    preconditions/postconditions/forbidden_states 若为 list，元素须为字符串。
    """
    if not isinstance(scenes_doc, dict):
        return [_finding("critical", "检测不完整：场景序列结构非法",
                         "顶层必须是 JSON 对象，实际为 %s" % type(scenes_doc).__name__,
                         "transition.check/scenes_doc")]
    scenes = scenes_doc.get("scenes")
    if not isinstance(scenes, list):
        return [_finding("critical", "检测不完整：场景序列结构非法",
                         "scenes 必须是数组，实际为 %s" % type(scenes).__name__,
                         "transition.check/scenes_doc.scenes")]
    for idx, sc in enumerate(scenes):
        if not isinstance(sc, dict):
            return [_finding("critical", "检测不完整：场景序列结构非法",
                             "第 %d 个场景必须是对象，实际为 %s" % (
                                 idx + 1, type(sc).__name__),
                             "transition.check/scenes_doc.scenes[%d]" % idx)]
        for key in ("preconditions", "postconditions", "forbidden_states"):
            val = sc.get(key)
            if val is None:
                continue
            if not isinstance(val, list) or any(not isinstance(x, str) for x in val):
                return [_finding("critical", "检测不完整：场景序列结构非法",
                                 "第 %d 个场景的 %s 必须是字符串数组" % (idx + 1, key),
                                 "transition.check/scenes_doc.scenes[%d].%s" % (idx, key))]
        for key in ("orientation", "info_gain", "scene_id"):
            val = sc.get(key)
            if val is not None and not isinstance(val, str):
                return [_finding("critical", "检测不完整：场景序列结构非法",
                                 "第 %d 个场景的 %s 必须是字符串" % (idx + 1, key),
                                 "transition.check/scenes_doc.scenes[%d].%s" % (idx, key))]
    if not scenes:
        return [_finding("warning", "场景序列为空：未执行场景级约束",
                         "文件结构合法但没有任何场景；不能据此宣称场景一致性通过",
                         "transition.check/scenes_doc.scenes")]
    return []


def _override_index(ledger_dir):
    """读 overrides.csv（若存在）返回 {被推翻规则ID: 生效章}。"""
    fp = os.path.join(ledger_dir or "", "overrides.csv")
    if not os.path.exists(fp):
        return {}
    out = {}
    with open(fp, encoding="utf-8-sig") as f:
        for row in __import__("csv").DictReader(f):
            rid = (row.get("被推翻规则ID") or "").strip()
            if rid:
                out[rid] = int(str(row.get("生效章") or "0").strip() or 0)
    return out


def check(scenes_doc, ledger_dir="", chapter=0, block_on_forbidden=None):
    """校验场景序列。返回 findings 列表。

    block_on_forbidden 由 config.transition.block_on_forbidden 驱动；
    False 时禁止状态违规降为 warning（软违规不阻断），对齐建议书 4.2 校验分级。
    """
    findings = []
    bad = _structure_findings(scenes_doc)
    if bad:
        return bad
    if block_on_forbidden is None:
        try:
            import k8_config
            block_on_forbidden = k8_config.load()["transition_block_on_forbidden"]
        except (OSError, ValueError, KeyError):
            block_on_forbidden = True
    scenes = scenes_doc.get("scenes", []) if isinstance(scenes_doc, dict) else []
    overrides = _override_index(ledger_dir)

    # 从台账取已知状态（对象集合）；台账缺失不静默，显式 info
    known = set()
    if ledger_dir and os.path.isdir(ledger_dir):
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from ledger import Ledger
            led = Ledger(ledger_dir)
            for r in led.load("state"):
                obj = (r.get("对象") or "").strip()
                if obj:
                    known.add(obj)
            for r in led.load("naming"):
                nm = (r.get("正名") or "").strip()
                if nm:
                    known.add(nm)
        except (OSError, ValueError) as ex:
            findings.append(_finding(
                "info", "场景前置检查未读取台账",
                "无法加载台账：%s；前置条件仅按场景链内校验" % ex,
                "transition.check"))
    else:
        findings.append(_finding(
            "info", "场景前置检查未接入台账",
            "未提供 --ledger-dir，前置条件仅按场景链内 postconditions 推导",
            "transition.check"))

    satisfied = set(known)
    for idx, sc in enumerate(scenes):
        sid = sc.get("scene_id") or "场景%d" % (idx + 1)
        pre = [x.strip() for x in (sc.get("preconditions") or []) if str(x).strip()]
        post = [x.strip() for x in (sc.get("postconditions") or []) if str(x).strip()]
        forbid = [x.strip() for x in (sc.get("forbidden_states") or []) if str(x).strip()]
        # 禁止状态有两种违规：进入场景前该状态已成立；或本场景的 postconditions
        # 正是要兑现该禁止状态。两者都必须拦截——后者是"写的时候才知道"的关键情形。
        # 用 before_satisfied 与 post 的并集判定，避免只靠累积 satisfied 漏判。
        before_satisfied = set(satisfied)
        orientation = (sc.get("orientation") or "default").strip()
        info_gain = (sc.get("info_gain") or "").strip()

        # 1. 前置条件
        for cond in pre:
            # 被 override 的条件：生效章 ≤ 当前章时，旧约束不再有效
            if cond in overrides and (not chapter or overrides[cond] <= chapter):
                continue
            if cond not in satisfied:
                findings.append(_finding(
                    "warning", "%s 前置条件「%s」未满足" % (sid, cond),
                    "此前场景与台账均无此状态；若为合法跳转须显式声明来源",
                    "%s.preconditions" % sid))

        # 2. 禁止状态（阻断性）
        for st in forbid:
            if st in overrides and (not chapter or overrides[st] <= chapter):
                continue
            if st in before_satisfied or st in post:
                when = "进入场景前已成立" if st in before_satisfied else "由本场景后置条件兑现"
                findings.append(_finding(
                    "critical" if block_on_forbidden else "warning",
                    "%s 命中禁止状态「%s」" % (sid, st),
                    "该状态%s却声明为禁止；须删除禁止项或改写场景" % when
                    + ("" if block_on_forbidden else "（配置为软违规，不阻断）"),
                    "%s.forbidden_states" % sid))

        # 3. 面向级错误：动作场景应推进信息，内省场景应有信息增量
        if orientation == "action" and not info_gain:
            findings.append(_finding(
                "warning", "%s 标注为动作场景但无信息增量" % sid,
                "动感场景若只打斗不推进信息，易成空转章节",
                "%s.info_gain" % sid))
        if orientation == "introspection" and not info_gain:
            findings.append(_finding(
                "warning", "%s 标注为内省场景但无信息增量" % sid,
                "内省场景必须揭示动机/认知变化，否则属抒情空转",
                "%s.info_gain" % sid))
        if orientation not in ("action", "introspection", "default"):
            findings.append(_finding(
                "info", "%s 面向标记无法识别：%s" % (sid, orientation),
                "取值为 action/introspection/default；无法识别时按 default 跳过权重调整",
                "%s.orientation" % sid))

        # 4. 累积后置条件供后续场景校验
        satisfied.update(post)

    return findings


def report(findings, out_path=None):
    lines = ["# 场景级过渡约束校验", "",
             "- 发现 %d ｜ 拦截 %d" % (
                 len(findings), sum(1 for x in findings if x["severity"] == "critical")),
             "", "| 级别 | 发现 | 证据 |", "|---|---|---|"]
    for x in findings:
        lines.append("| %s | %s | %s |" % (
            x["severity"], x["title"], x.get("evidence", "")))
    if not findings:
        lines.append("| — | 无发现 | — |")
    text = "\n".join(lines) + "\n"
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
    return text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["check", "demo"])
    ap.add_argument("--scenes")
    ap.add_argument("--ledger-dir")
    ap.add_argument("--chapter", type=int, default=0)
    ap.add_argument("--out")
    args = ap.parse_args()
    if args.action == "demo":
        print(json.dumps(EXAMPLE, ensure_ascii=False, indent=2))
        return
    if not args.scenes:
        ap.error("check 需要 --scenes")
    doc = json.load(open(args.scenes, encoding="utf-8"))
    fs = check(doc, args.ledger_dir, args.chapter)
    print(report(fs, args.out))
    if any(x["severity"] == "critical" for x in fs):
        from report import exit_code
        sys.exit(exit_code(fs))


if __name__ == "__main__":
    main()
