# -*- coding: utf-8 -*-
r"""玄幻项目配对章卡生成器（零依赖）。

单变量契约（继承 C041/C042）：对照卡与实验卡只允许差一行节奏指令。
判据不硬编码——从本项目 style_profile.sentence_cv 经 cv_criteria 读取，
这是 C044「CV 目标项目化」在真实新项目上的首次落地。
"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = r"D:\MoE-AI\engine"
sys.path.insert(0, ENGINE)

import cv_criteria as cc  # noqa: E402

LEDGER = os.path.join(BASE, "04_台账")
CARD = os.path.join(BASE, "_data", "cards", "第01章.md")
AB = os.path.join(BASE, "_data", "compare", "ab_rhythm")
PAIRS = 6
NEED_PAIRS = 4

# 大奉风格句长 p50=19.5、p25=11，短句门槛不能照搬言情的 12—16 字。
# 按本项目画像 p25=11 取 9—13 字短句，长句 28 字以上（按 p75=30 下调）。
RHYTHM = (
    "- **句长节奏**：不要把所有句子写成同一长度。每 3—5 句安排 1 个短句"
    "（9—13 字，例如一个动作、一个判断、一声吆喝），再安排 1 个长句"
    "（28 字以上，把一个动作连同感官、心理或环境一口气连起来写）。"
    "短句不要短于 9 字；长句与短句交替出现，不要连续多句都是 14—22 字的中等长度。"
    "对白也要长短交错。"
)

BASE_CARD = """### 第 1 章 狱中醒来

- **目标**：许七安在监牢中醒来，确认自己穿越到大奉王朝，并找到脱身的第一条线索。
- **冲突**：身负"坐下"类案件待审，狱友各怀心思；典吏随时可能提审，留给他的时间不足一个时辰。
- **信息增量**：大奉有仙侠与打更人体系；穿越身份为檄文案牵连者；狱中同关者有可被利用的口供线索。
- **情绪曲线**：懵→疑→定→蓄势
- **章末钩子**（悬念）：牢门外传来点名，第一个念出的竟是他自己的名字——而案卷上写的死期是今日。
- **字数与场景**：1400—1600 字（含标点，按引擎 count_chars 口径）；目标 1500；场景1：京兆府监牢，目标700字符｜动作锚点2｜对白2轮｜感官1；场景2：牢房通道，目标800字符｜动作锚点2｜对白2轮｜感官1。
- **场景预算v3**：总目标 1500 字符；场景1：京兆府监牢，目标700字符｜动作锚点2｜对白2轮｜感官1；场景2：牢房通道，目标800字符｜动作锚点2｜对白2轮｜感官1。
- **未结义务**：要求=查清自己为何入狱；截止=1；始于=1；可见性=known
- **反AI味约束**：禁用=嘴角勾起/眸光一闪/心中一颤；必含=动作、反应、证据；信息锚点=牢狱、案卷、打更人
- **出场人物**：许七安、狱友、典吏
- **不许清单**：不得提前揭示打更人组织的完整架构；不得让主角当场习得任何功法。
- **节点保护**：第 8 章之前不得出现地书碎片；不得让案卷真相在本章被解释清楚。
- **本场节拍**：铺垫
"""


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main():
    crit = cc.load(LEDGER)
    # 判据来源必须是项目画像，不得混入言情数值。
    if abs(crit["cv_target"] - 0.63) > 1e-9:
        raise SystemExit("[fail-closed] CV 目标非本项目画像值：%s"
                         % crit["cv_target"])
    control = BASE_CARD.rstrip("\r\n") + "\n"
    experiment = control + RHYTHM + "\n"
    if not experiment.startswith(control) or experiment[len(control):] != RHYTHM + "\n":
        raise SystemExit("[fail-closed] 实验卡不是对照卡加一行")

    os.makedirs(AB, exist_ok=True)
    os.makedirs(os.path.dirname(CARD), exist_ok=True)
    with io.open(CARD, "w", encoding="utf-8") as f:
        f.write(control)

    criteria = cc.snapshot(crit, {
        "pairs": PAIRS, "need_pairs": NEED_PAIRS,
        "char_range": [1400, 1600],
        "char_basis": "wordcount.count_chars（去空白、含标点）",
        "primary": "CV 靠近本项目画像目标带，不监控 CV 单调上升",
        "new_rules_allowed": 0,
        "diagnostic_only": ["IQR", "P50", "P75"],
        "note": "玄幻项目首轮；短句门槛按本项目 p25=11 定为 9—13 字，不套用言情 12—16。",
    })
    manifest = {
        "source_card": CARD,
        "genre": "玄幻",
        "target_work": "大奉打更人",
        "rhythm_line": RHYTHM,
        "criteria": criteria,
        "pairs": [],
    }
    for i in range(1, PAIRS + 1):
        d = os.path.join(AB, "pair%d" % i)
        os.makedirs(d, exist_ok=True)
        with io.open(os.path.join(d, "对照卡.md"), "w", encoding="utf-8") as f:
            f.write(control)
        with io.open(os.path.join(d, "实验卡.md"), "w", encoding="utf-8") as f:
            f.write(experiment)
        manifest["pairs"].append({
            "pair": i, "order": "对照→实验" if i % 2 else "实验→对照",
            "control_sha": sha(control), "experiment_sha": sha(experiment),
        })
    with io.open(os.path.join(AB, "cards_manifest.json"), "w",
                 encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("[make_cards] 对照/实验卡各 %d 份，唯一差异=1 行" % PAIRS)
    print("[criteria] %s" % cc.describe(crit))


if __name__ == "__main__":
    main()
