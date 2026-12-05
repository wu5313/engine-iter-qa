# -*- coding: utf-8 -*-
r"""C056：从真实章卡 v3 机械投影 scenes.json（零伪造，只搬真实字段）。

第一性原理：C055 要「真实场景序列」，项目里已有真实章卡 v3。
只投影章卡中真实存在的字段；章卡未声明的状态字段一律留空，
不推断、不编造、不从正文反推。

投影契约（运行前锁定）：
- scene_id      = C{章:03d}-S{序号}   （章号+场景序号，机械生成）
- orientation   = "default"           （章卡无 action/introspection 显式声明，
                                         动作锚点只是数量不是类型 → 不推断）
- preconditions = []                  （章卡无真实来源 → 留空）
- postconditions= []                  （章卡无真实来源 → 留空）
- forbidden_states = 不许清单 + 节点保护 拆条（真实声明，整章级 → 投影到每场景）
- info_gain     = 「信息增量」原文（真实声明，整章级 → 投影到每场景）
- location      = 场景预算v3 的场景地点（真实声明，附加字段供人工核对）
- _source       = 章卡路径 + 投影规则版本（可追溯）

因此产生的 finding 必可回指章卡原文；若 transition.check 因空前置/空后置
而 0 命中，那是真实结论，不得通过补造状态数据制造事故。
"""
from __future__ import unicode_literals

import io
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(BASE))
CARDS = os.path.join(BASE, "_data", "cards")
OUT_DIR = os.path.join(BASE, "_data", "scenes_from_cards")
RULE_VERSION = "C056/1.0"

FIELD_RE = lambda key: re.compile(r"^- \*\*%s\*\*：(.+)$" % re.escape(key), re.M)
SPLIT_RE = re.compile(r"[；;]+")
SCENE_LOC_RE = re.compile(r"场景(\d+)：([^，,]+)")


def clean(s):
    return re.sub(r"\s+", "", s or "").strip(" 。；;")


def field(card, key):
    m = FIELD_RE(key).search(card)
    return m.group(1).strip() if m else ""


def project(card_text, chapter):
    forbidden = []
    for key in ("不许清单", "节点保护"):
        for part in SPLIT_RE.split(field(card_text, key)):
            v = clean(part)
            if v and v not in forbidden:
                forbidden.append(v)
    info_gain = clean(field(card_text, "信息增量"))
    budget = field(card_text, "场景预算v3")
    scenes = SCENE_LOC_RE.findall(budget)
    if not scenes:
        return None  # 无真实场景声明 → 不产出，fail-closed
    out = []
    for idx, loc in scenes:
        out.append({
            "scene_id": "C%03d-S%s" % (chapter, idx),
            "orientation": "default",
            "preconditions": [],
            "postconditions": [],
            "forbidden_states": list(forbidden),
            "info_gain": info_gain,
            "location": clean(loc),
        })
    return {"chapter": chapter, "scenes": out,
            "_source": {"card": "", "rule": RULE_VERSION,
                        "projected_fields": ["scene_id", "orientation",
                                             "forbidden_states", "info_gain",
                                             "location"],
                        "left_empty": ["preconditions", "postconditions"]}}


def main():
    if not os.path.isdir(CARDS):
        raise SystemExit("[fail-closed] 章卡目录缺失：%s" % CARDS)
    os.makedirs(OUT_DIR, exist_ok=True)
    made = []
    for n in range(1, 9):
        fp = os.path.join(CARDS, "第%02d章.md" % n)
        if not os.path.isfile(fp):
            continue
        card = io.open(fp, encoding="utf-8").read()
        doc = project(card, n)
        if doc is None:
            print("[skip] C%02d 无真实场景声明" % n)
            continue
        doc["_source"]["card"] = os.path.relpath(fp, ROOT)
        out_fp = os.path.join(OUT_DIR, "第%02d章.scenes.json" % n)
        with io.open(out_fp, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
        made.append(out_fp)
        print("[make] %s scenes=%d forbidden=%d info_gain=%d" % (
            os.path.basename(out_fp), len(doc["scenes"]),
            len(doc["scenes"][0]["forbidden_states"]),
            len(doc["scenes"][0]["info_gain"])))
    print("[out_dir]", OUT_DIR, "files", len(made))


if __name__ == "__main__":
    main()
