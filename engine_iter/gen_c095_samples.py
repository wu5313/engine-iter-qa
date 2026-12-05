# -*- coding: utf-8 -*-
r"""gen_c095_samples.py — C095 会话模型样本文本固化器（一次性生成辅助）

把 WorkBuddy 会话模型在对话中撰写的 16 段正文固化为 s095_samples.jsonl 并
计算 text_sha256。仅做「文本→结构化+哈希」，不含任何测量或裁决逻辑；测量由
c095_session_model.py 独立完成（裁判/运动员分离）。

每段 2 句，以 C094 场景锚点为语义依据，字数贴近所属目标桶。
"""
from __future__ import unicode_literals

import io
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "c095_session_model", "s095_samples.jsonl")


def measured_chars(text):
    return len(re.sub(r"[\s，。！？!?；;…、：:]+", "", text.split("\n")[0]))


# (sample_id, bucket, target_chars, anchor_ordinal, text)
SAMPLES = [
    # lt_p25 目标26（带 21-31）
    ("s01", "lt_p25", 26, 3,  "她被那句突如其来的重话惊住，声音不由自主抬高了八度。"),
    ("s02", "lt_p25", 26, 8,  "她默默擦干眼泪，告诉自己日子总得一天天过下去。"),
    ("s03", "lt_p25", 26, 13, "地上几人抱腹倒地呻吟，她抿嘴偷笑又赶紧收敛站好。"),
    ("s04", "lt_p25", 26, 18, "回到一楼餐厅，她好奇地夹起一口菜尝，味道出乎意料地好。"),
    # at_p25 目标29（带 24-34）
    ("s05", "at_p25", 29, 23, "她在灶台前忙个不停，切菜翻炒一气呵成，那味道让人难忘。"),
    ("s06", "at_p25", 29, 28, "婚讯传开后议论纷纷，有人羡慕有人酸，阶层差距摆在那里。"),
    ("s07", "at_p25", 29, 33, "他想追问又咽了回去，论坛那些留言到底是谁写的仍是个谜。"),
    ("s08", "at_p25", 29, 38, "危险一步步逼近，她的心擂鼓般狂跳，手指与对方交缠得更紧。"),
    # at_p50 目标32（带 26-38）
    ("s09", "at_p50", 32, 3,  "他拔高音量指责她越了界，她愣在原地，随即红着眼反唇相讥。"),
    ("s10", "at_p50", 32, 8,  "她决定不再沉溺悲伤，重新收拾心情，认真把往后的生活过下去。"),
    ("s11", "at_p50", 32, 13, "地上几人捂腹哀嚎，她藏起得意的笑，在那道目光里乖乖站好。"),
    ("s12", "at_p50", 32, 18, "餐厅的饭菜卖相普通，他怀着好奇尝了一口，竟把整桌吃得分毫未剩。"),
    # at_p75 目标36（带 29-43）
    ("s13", "at_p75", 36, 23, "她在厨房里洗切炒样样利落，经她手出来的饭菜总有股特别香气，他吃过一次便再也忘不掉。"),
    ("s14", "at_p75", 36, 28, "关于她结婚的传闻满天飞，有人说她攀了高枝有人诋毁她插足，议论里尽是阶层间的隔膜。"),
    ("s15", "at_p75", 36, 33, "他想从他嘴里问出原委却毫无进展，论坛突然冒出的那些维护留言，怕也不是什么巧合。"),
    ("s16", "at_p75", 36, 38, "她清楚危险正朝自己逼近，心跳一下重过一下，他整个人压过来，交握的手指越缠越死。"),
]


def main():
    import token_length_guide as tlg
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    rows = []
    for sid, bucket, target, ordinal, text in SAMPLES:
        n = measured_chars(text)
        lo, hi = int(target * 0.8), int(target * 1.2)
        flag = "OK" if lo <= n <= hi else "OUT"
        print("%s %-7s target=%d n=%d band=[%d,%d] %s" % (
            sid, bucket, target, n, lo, hi, flag))
        rows.append({
            "sample_id": sid, "bucket": bucket, "target_chars": target,
            "anchor_ordinal": ordinal, "text": text,
            "text_sha256": tlg._sha256_text(text),
        })
    with io.open(OUT, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("samples_sha256=%s" % tlg._sha256_file(OUT))
    print("written=%s" % OUT)


if __name__ == "__main__":
    main()
