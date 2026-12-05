# -*- coding: utf-8 -*-
r"""build_c094_anchors.py — C094 短场景锚点资产生成器（零依赖，确定性）

从 C092H holdout 摘录可复现地派生「场景锚点」：把连续人类正文拆成离散
场景要素（动作/情绪/对象/氛围标签），人物专名一律去除或泛化，确保每条锚点
与源摘录的最长连续公共子串 < min_run（默认 6），使模型无法整段复述。

锚点只提供场景语义方向，不含可复制的连续原句——这是 C094 唯一变量：
prompt 的 {brief} 从「完整人类摘录」换成「短场景锚点」。

产物：output/c094_anchor_prompt/c094_scene_anchors.json
生成规则与哈希在 c094_anchor_prompt_criteria.json 中冻结；本脚本不得在
运行后修改，判据漂移即 fail_closed。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))

# 8 条摘录逐条人工审阅后确定的「场景要素」：每条以 3—5 个离散标签描述场景，
# 标签为通用语义词（动作/情绪/关系/氛围），不含原句连续片段、不含人物专名。
# 该映射由源摘录 chapter_ordinal 索引，确定性、可审计；生成时逐条校验
# max_common_run(anchor, source) < 6，任一超限即 fail_closed 不落盘。
SCENE_ELEMENTS = {
    3:  ["争执", "惊讶", "提高音量", "指责对方越界", "情绪激动"],
    8:  ["情绪低落", "走出阴影", "自我宽慰", "生活继续", "悔意"],
    13: ["数人倒地", "呻吟", "暗自得意", "收敛", "忌惮某人"],
    18: ["回到餐厅", "饭菜简单", "好奇尝试", "味道超预期", "吃光"],
    23: ["厨房忙碌", "备菜烹饪", "专注", "味道独特", "令人难忘"],
    28: ["婚讯传闻", "众说纷纭", "猜测", "攀附与贬损", "阶层差距"],
    33: ["询问无果", "欲言又止", "论坛留言", "暗中帮忙", "试探"],
    38: ["危机逼近", "心跳加速", "紧张", "距离拉近", "肢体纠缠"],
}

STOP_FRAGMENTS = ["安小落", "丫的", "姑奶奶", "阿玛尼", "法拉利", "小呆子"]


def _sha256_text(text):
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_file(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _strip_for_overlap(text):
    return re.sub(r"[\s，。！？!?；;…、：:“”‘’（）《》\-—]+", "", text or "")


def max_common_run(a, b):
    a, b = _strip_for_overlap(a), _strip_for_overlap(b)
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    best = 0
    for ca in a:
        cur = [0] * (len(b) + 1)
        for j, cb in enumerate(b, 1):
            if ca == cb:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
    return best


def build_anchor(ordinal):
    elements = SCENE_ELEMENTS.get(int(ordinal))
    if not elements:
        raise ValueError("无场景要素映射：第 %s 章" % ordinal)
    for frag in STOP_FRAGMENTS:
        for el in elements:
            if frag in el:
                raise ValueError("锚点含专名碎片 %s：第 %s 章" % (frag, ordinal))
    # 锚点正文：用「｜」分隔离散要素，明确场景语义，无连续原句
    body = "｜".join(elements)
    return {
        "anchor_text": "场景要素：" + body + "。请据此续写一小段正文。",
        "elements": elements,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--excerpts", default=os.path.join(
        HERE, "output", "c092_human_corpus_ab", "c092_holdout_excerpts.json"))
    ap.add_argument("--out", default=os.path.join(
        HERE, "output", "c094_anchor_prompt", "c094_scene_anchors.json"))
    ap.add_argument("--min-run", type=int, default=6)
    args = ap.parse_args()

    with io.open(args.excerpts, encoding="utf-8-sig") as f:
        src = json.load(f)
    items = []
    for e in src["excerpts"]:
        ordinal = int(e["chapter_ordinal"])
        built = build_anchor(ordinal)
        run = max_common_run(built["anchor_text"], e["text"])
        if run >= int(args.min_run):
            raise SystemExit(
                "FAIL_CLOSED：第 %s 章锚点与原文连续重合 %d >= %d" %
                (ordinal, run, int(args.min_run)))
        items.append({
            "index": int(e["index"]),
            "chapter_ordinal": ordinal,
            "chapter_title": e.get("chapter_title", ""),
            "source_text_sha256": e["sha256"],
            "anchor_text": built["anchor_text"],
            "elements": built["elements"],
            "max_common_run_with_source": run,
            "anchor_sha256": _sha256_text(built["anchor_text"]),
        })
    payload = {
        "schema_version": "1.0",
        "artifact_id": "C094-scene-anchors",
        "derived_from": os.path.basename(args.excerpts),
        "derived_from_sha256": _sha256_file(args.excerpts),
        "source_sha256": src["source_sha256"],
        "min_run_required": int(args.min_run),
        "rule": "discrete_scene_elements_no_continuous_source_run_no_proper_nouns",
        "count": len(items),
        "anchors": items,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    outdir = os.path.dirname(os.path.abspath(args.out))
    if not os.path.isdir(outdir):
        os.makedirs(outdir)
    with io.open(args.out, "w", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False, indent=2))
    print("[c094] anchors=%d max_run=%d out=%s sha256=%s" % (
        len(items), max(x["max_common_run_with_source"] for x in items),
        args.out, _sha256_file(args.out)))


if __name__ == "__main__":
    main()
