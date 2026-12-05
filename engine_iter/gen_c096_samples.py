# -*- coding: utf-8 -*-
r"""gen_c096_samples.py — C096 显式两句样本固化器（一次性生成辅助）

把 WorkBuddy 会话模型按「显式两句模板」撰写的 16 段正文固化为
s096_samples.jsonl：每段 sentences=[s1,s2]，每句独立字段、以句末标点结尾、
内部无句末标点；text=s1+s2；计算 text_sha256。仅做「文本→结构化+哈希」，
不含测量或裁决逻辑；测量由 c096_sentence_force.py 独立完成。
"""
from __future__ import unicode_literals

import io
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "c096_sentence_force", "s096_samples.jsonl")


def measured_chars(text):
    return len(re.sub(r"[\s，。！？!?；;…、：:]+", "", text.split("\n")[0]))


# (sample_id, bucket, target_chars, anchor_ordinal, s1, s2)
SAMPLES = [
    # lt_p25 目标26（带 20-31）
    ("s01", "lt_p25", 26, 3,  "那句话砸下来，她整个人僵在原地。", "她拔高声音，把满腔怒火都倒了出来。"),
    ("s02", "lt_p25", 26, 8,  "眼泪擦干后，她强迫自己抬起头。", "日子还要继续，她反复这样劝慰自己。"),
    ("s03", "lt_p25", 26, 13, "几个人抱着肚子倒在地上呻吟。", "她偷笑一下，又在那道目光里收住。"),
    ("s04", "lt_p25", 26, 18, "回到餐厅，桌上摆着简单的三菜一汤。", "她夹起一筷子，味道比想象中好得多。"),
    # at_p25 目标29（带 23-34）
    ("s05", "at_p25", 29, 23, "厨房里她洗切翻炒，动作一气呵成。", "经她手做的饭菜有股特别的香气，让人记很久。"),
    ("s06", "at_p25", 29, 28, "婚讯传开后，街坊议论得沸沸扬扬。", "羡慕的有，酸话也有，阶层差距明摆着。"),
    ("s07", "at_p25", 29, 33, "他想追问细节，话到嘴边又咽了回去。", "论坛那几条留言是谁写的，仍是没解开的谜。"),
    ("s08", "at_p25", 29, 38, "危险一步步朝她逼近，呼吸都变急了。", "心口擂鼓似的跳，交握的手指越缠越紧。"),
    # at_p50 目标32（带 25-38）
    ("s09", "at_p50", 32, 3,  "他抬高嗓门，一句句数落她越了界。", "她先是一愣，接着红着眼反唇相讥回去。"),
    ("s10", "at_p50", 32, 8,  "她决定不再把自己困在悲伤里头。", "收拾好心情，认真把往后的日子一天天过下去。"),
    ("s11", "at_p50", 32, 13, "地上几人捂着肚子哀嚎不止。", "她藏住得意的神色，在那道视线里乖乖站稳。"),
    ("s12", "at_p50", 32, 18, "餐厅的饭菜卖相实在一般。", "他抱着好奇尝了一口，竟把整桌吃得分毫不剩。"),
    # at_p75 目标36（带 28-43）
    ("s13", "at_p75", 36, 23, "她在灶台前洗菜切菜炒菜，样样都利落。", "经她手出的饭菜总有股特别香气，他吃过一次便忘不掉。"),
    ("s14", "at_p75", 36, 28, "关于她结婚的传闻，已经传得满城风雨。", "有人说她攀上高枝，也有人诋毁她插足，字里全是阶层隔膜。"),
    ("s15", "at_p75", 36, 33, "他想问出事情的原委，却一点进展都没有。", "论坛上突然冒出来的那些维护留言，看样子也不是巧合。"),
    ("s16", "at_p75", 36, 38, "她很清楚危险正一寸寸朝自己逼近。", "心跳一下重过一下，他整个人压过来，交握的手指缠得几乎分不开。"),
]


def main():
    import token_length_guide as tlg
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    all_ok = True
    rows = []
    for sid, bucket, target, ordinal, s1, s2 in SAMPLES:
        # 结构自检（与判据契约一致）
        terms = ("。", "！", "？")
        assert s1.strip() and s2.strip(), sid
        assert s1.rstrip().endswith(terms) and s2.rstrip().endswith(terms), sid
        assert not any(t in s1.rstrip()[:-1] for t in terms), sid
        assert not any(t in s2.rstrip()[:-1] for t in terms), sid
        text = s1 + s2
        n = measured_chars(text)
        lo, hi = int(target * 0.8), int(target * 1.2)
        flag = "OK" if lo <= n <= hi else "OUT"
        if flag == "OUT":
            all_ok = False
        print("%s %-7s target=%d n=%d band=[%d,%d] %s" % (
            sid, bucket, target, n, lo, hi, flag))
        rows.append({
            "sample_id": sid, "bucket": bucket, "target_chars": target,
            "anchor_ordinal": ordinal, "sentences": [s1, s2], "text": text,
            "text_sha256": tlg._sha256_text(text),
        })
    if not all_ok:
        print("WARN: 存在 OUT 样本，请调整后重新固化")
    with io.open(OUT, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("samples_sha256=%s" % tlg._sha256_file(OUT))
    print("written=%s" % OUT)


if __name__ == "__main__":
    main()
