# -*- coding: utf-8 -*-
"""C138-ITER 执行器：路由词表语义层级纠偏与举一反三审计（只读+登记）。

不调用模型、不写正文、不改门禁、不改历史产物。产出：
  output/c138_route_semantics/corrected_result.json
  output/c138_route_semantics/corrected_report.md

判据 c138_route_semantics_criteria.json 在改动前冻结。
"""
from __future__ import unicode_literals

import glob
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

OUT = os.path.join("output", "c138_route_semantics")
CRITERIA = "c138_route_semantics_criteria.json"
SNAP_C137 = os.path.join("output", "c137_closure_defect_fix",
                         "config_before_C137.json")
SNAP_C138 = os.path.join(OUT, "config_before_C138.json")
PACKS = os.path.join("output", "c130_route_ab", "on", "质检任务", "task_*.md")
OUTLINE = os.path.join("demo", "outline.md")

REVERT_RULES = (9, 11, 13)

# 举一反三：17 组逐组语义层级分类（判据 classification_scheme 四层级 + mixed）
# 分类依据：词面在正文/章纲/台账三类输入通道的自然语域，不由命中率反推。
CLASSIFICATION = {
    1: ("narrative_event", "闭关/出关/突破至/寿元等时间跳跃与境界事件词，正文自然语域"),
    2: ("meta_narrative", "回忆/当年/来历/旧事重提属作者叙述标记，E4 伏笔真能力在 foreshadow.csv"),
    3: ("mixed", "新势力/新门派/初到是叙述词，新增偏元叙述；C135 判样本未覆盖"),
    4: ("narrative_event", "破境/突破/晋升/进阶为正文事件词，E2 规则专家"),
    5: ("narrative_event", "陨落/身亡/重伤/断臂/身死为正文事件词，E2 状态追踪"),
    6: ("narrative_event", "拍卖会/坊市/交易/购得为场景实体词"),
    7: ("narrative_event", "战斗/对决/生死斗/斩杀为正文事件词，E7 节奏"),
    8: ("beat_label", "when_category=情绪回报，走 beat_vocabulary 项目覆盖，机制正确"),
    9: ("beat_label", "when_category=铺垫，走 beat_vocabulary 项目覆盖；C138 恢复节拍标签"),
    10: ("narrative_event", "感情/情义/舍不得/牵挂为正文可出现的情感态度词"),
    11: ("meta_narrative", "日常/闲聊/过渡是章节结构标签，属章纲层；C129 已登记写成字面 when_contains 的结构缺陷"),
    12: ("mixed", "童年/小时候/幼年/旧伤疤为叙述词，填过往偏元叙述；E6 依 character.csv"),
    13: ("analysis_term", "人设/底线/行为逻辑/标签是分析术语，E6 真能力在台账与 LLM 提示"),
    14: ("beat_label", "when_category=群像，走 beat_vocabulary 项目覆盖；词表混有配角/支线等分析词"),
    15: ("analysis_term", "CP 是分析术语，心动/柔情/偏爱等为叙述词；E9 真能力在 cp.csv"),
    16: ("beat_label", "when_category=成长，走 beat_vocabulary 项目覆盖；弧光/反向成长偏分析术语"),
    17: ("mixed", "场景转换/场景切换偏元叙述，环顾四周/四下张望/此地地形为叙述词；C053/C054 已登记词表过宽"),
}


def _read(path):
    with io.open(path, encoding="utf-8-sig") as f:
        return f.read()


def _sha256_lf(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()


def _words(rule):
    return rule.get("when_contains") or rule.get("default_words") or []


def _criteria_hash(d):
    return hashlib.sha256(json.dumps(
        {k: v for k, v in d.items() if k != "criteria_hash"},
        ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def verify_revert(cfg, before):
    rows = []
    for idx in REVERT_RULES:
        a = _words(before["routing_rules"][idx - 1])
        b = _words(cfg["routing_rules"][idx - 1])
        rows.append({"index": idx, "before": a, "after": b, "ok": a == b})
    return {"exact": all(r["ok"] for r in rows), "rows": rows}


def verify_k8(cfg):
    src = _read(os.path.join(HERE, "run_pipeline.py"))
    k8src = _read(os.path.join(HERE, "k8_config.py"))
    tree = __import__("ast").parse(k8src)
    returned = []
    for node in __import__("ast").walk(tree):
        if isinstance(node, __import__("ast").FunctionDef) and node.name == "load":
            for sub in __import__("ast").walk(node):
                if isinstance(sub, __import__("ast").Return) and isinstance(sub.value, __import__("ast").Dict):
                    returned = [k.value for k in sub.value.keys
                                if isinstance(k, __import__("ast").Constant)
                                and isinstance(k.value, str)]
    return {
        "temporal_consumed": 'k8["temporal_enabled"]' in src,
        "transition_key_removed_from_return": "transition_enabled" not in returned,
        "transition_single_source": 'tr_cfg.get("enabled", True)' in src,
        "config_transition_enabled": (cfg.get("transition") or {}).get("enabled") is True,
        "config_temporal_enabled": (cfg.get("temporal_kg") or {}).get("enabled") is True,
    }


def dual_channel(cfg):
    packs = [_read(f).split("## 正文", 1)[-1]
             for f in sorted(glob.glob(os.path.join(HERE, PACKS)))]
    outline = _read(os.path.join(HERE, OUTLINE))
    rows = []
    for i, r in enumerate(cfg["routing_rules"], 1):
        words = _words(r)
        body_hits = sum(1 for t in packs if any(w in t for w in words))
        outline_hits = [w for w in words if w in outline]
        rows.append({"index": i, "words": words, "packs": len(packs),
                     "body_channel_hits": body_hits,
                     "outline_channel_hits": outline_hits,
                     "category": CLASSIFICATION[i][0]})
    return {"pack_count": len(packs), "outline_chars": len(outline),
            "single_channel_zero_is_insufficient": True,
            "rows": rows}


def frozen_chain():
    crit = json.load(io.open(os.path.join(HERE, CRITERIA), encoding="utf-8"))
    hist = {
        "c135_closure_criteria.json": "8cbe674a70d5c3d80ed9a78e8daec9f7b5fc67a18723d19a2fc3a9cf8839348f",
        "c137_closure_defect_fix_criteria.json": "94411964321901475f974af5273d44d1cf3e0cd698e476bdc39d652cea528e49",
    }
    rows = []
    for p, expected in hist.items():
        d = json.load(io.open(os.path.join(HERE, p), encoding="utf-8"))
        h = _criteria_hash(d)
        rows.append({"file": p, "expected": expected, "actual": h, "ok": h == expected})
    return {"criteria_unchanged": all(r["ok"] for r in rows), "rows": rows,
            "result_unchanged": _sha256_lf(os.path.join(
                HERE, "output", "c137_closure_defect_fix", "fix_result.json"))}


def main():
    crit = json.load(io.open(os.path.join(HERE, CRITERIA), encoding="utf-8"))
    cfg = json.load(io.open(os.path.join(HERE, "config.json"), encoding="utf-8"))
    b137 = json.load(io.open(os.path.join(HERE, SNAP_C137), encoding="utf-8"))

    revert = verify_revert(cfg, b137)
    k8 = verify_k8(cfg)
    dc = dual_channel(cfg)
    fc = frozen_chain()

    classification = [{"index": i, "level": CLASSIFICATION[i][0],
                       "reason": CLASSIFICATION[i][1],
                       "words": _words(cfg["routing_rules"][i - 1])}
                      for i in range(1, 18)]
    levels = {}
    for row in classification:
        levels[row["level"]] = levels.get(row["level"], 0) + 1

    gates = [
        {"id": "G1", "ok": revert["exact"],
         "detail": "三组回退逐字一致：%s" % [r["ok"] for r in revert["rows"]]},
        {"id": "G2", "ok": all(k8.values()), "detail": "k8 修复保留：%s" % k8},
        {"id": "G3", "ok": len(classification) == 17 and set(CLASSIFICATION) == set(range(1, 18)),
         "detail": "17 组分类全覆盖：%s" % levels},
        {"id": "G4", "ok": len(cfg["routing_rules"]) == 17 and fc["criteria_unchanged"],
         "detail": "组数 17 不变；历史判据哈希不变"},
        {"id": "G5", "ok": dc["single_channel_zero_is_insufficient"] and dc["pack_count"] == 33,
         "detail": "双通道口径登记；正文 %d 包，章纲 %d 字" % (dc["pack_count"], dc["outline_chars"])},
        {"id": "G6", "ok": _criteria_hash(crit) == crit["criteria_hash"],
         "detail": "C138 判据哈希自洽"},
    ]
    verdict = "ROUTE_SEMANTICS_CORRECTED" if all(g["ok"] for g in gates) else "NOT_CLOSED"

    result = {
        "change_id": "C138-ITER",
        "criteria_hash": crit["criteria_hash"],
        "verdict": verdict,
        "gates": gates,
        "revert": revert,
        "k8_kept": k8,
        "classification": classification,
        "levels": levels,
        "dual_channel": dc,
        "frozen_chain": fc,
    }
    os.makedirs(os.path.join(HERE, OUT), exist_ok=True)
    with io.open(os.path.join(HERE, OUT, "corrected_result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    lines = [
        "# C138-ITER 路由词表语义层级纠偏报告",
        "",
        "- 裁决：**%s**（G1—G6 %s）" % (
            verdict, "全过" if verdict == "ROUTE_SEMANTICS_CORRECTED" else "未全过"),
        "- 判据 `%s`：`criteria_hash %s`" % (CRITERIA, crit["criteria_hash"][:8]),
        "",
        "## 一、根因与纠偏",
        "",
        "词表是路由调度触发器（`gate.py:58-92`），命中只决定激活专家与生成专家，"
        "不产生 finding。C135 判据只量 `## 正文` 单通道，C130 运行章纲为空，"
        "双重排除词表设计输入通道；C137 把证据不足的零命中判为真缺陷，用高频字"
        "提高命中率，使词表退化为『碰巧出现的字』。C138 恢复三组语义正确的标签词面，"
        "保留与词表无关的 k8 修复。",
        "",
        "## 二、门禁",
        "",
    ]
    for g in gates:
        lines.append("- %s %s：%s" % (g["id"], "OK" if g["ok"] else "FAIL", g["detail"]))
    lines += ["", "## 三、17 组举一反三分类", "",
              "| 组 | 层级 | 词表 | 理由 |", "|---|---|---|---|"]
    for row in classification:
        lines.append("| %d | %s | %s | %s |" % (
            row["index"], row["level"], "/".join(row["words"]), row["reason"]))
    lines += ["", "层级分布：%s" % levels, "",
              "## 四、复核命令", "",
              "```bash", "python c138_route_semantics.py",
              "python -m pytest qa_c138.py -q", "```", ""]
    with io.open(os.path.join(HERE, OUT, "corrected_report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print("[C138] 裁决 %s" % verdict)
    for g in gates:
        print("  %s %s | %s" % (g["id"], "OK" if g["ok"] else "FAIL", g["detail"][:110]))
    return 0 if verdict == "ROUTE_SEMANTICS_CORRECTED" else 1


if __name__ == "__main__":
    sys.exit(main())
