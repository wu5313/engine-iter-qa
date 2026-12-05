# -*- coding: utf-8 -*-
"""2500 章全量回放：真实调用引擎确定性能力，输出边际度量。

被调用的引擎能力：
- Gate.route（门控路由，项目规则参与）
- build_experts + E1—E10.run（规则层；语义层生成任务包）
- wordcount.check_chapter（T6 第⑨项字数门禁）
- governance.check_against_node_protection（终局节点保护）
- Ledger.characters_in（实体链接覆盖）
- LLMClient（workbuddy 任务包落盘，语义层外包给会话大模型）

不调用的部分会在报告中显式标注（不得把没跑的能力写成跑了）。
"""
from __future__ import unicode_literals

import collections
import io
import json
import os
import sys
import time

ENGINE = r"D://MoE-AI//engine"
sys.path.insert(0, ENGINE)

from gate import Gate  # noqa: E402
from ledger import Ledger  # noqa: E402
from llm import LLMClient  # noqa: E402
from experts import build_experts  # noqa: E402
from wordcount import check_chapter  # noqa: E402
from outline_slice import slice_chapter  # noqa: E402
import governance  # noqa: E402
from rules_loader import merge_config  # noqa: E402

BASE = r"D:\Workbuddy\写作库\原著小说\绝世武神_逆向工程"
LEDGER_DIR = os.path.join(BASE, "04_台账")
BODY_DIR = os.path.join(BASE, "03_正文")
CARD_DIR = os.path.join(BASE, "02_大纲")
TASK_DIR = os.path.join(BASE, "_data", "replay_tasks_current_engine")
OUT = os.path.join(BASE, "_data", "replay_result_current_engine.json")
DETAIL = os.path.join(BASE, "_data", "replay_details_current_engine.jsonl")
CFG_PATH = os.path.join(ENGINE, "config.json")


def body_path(no):
    prefix = "第%04d章_" % no
    for fn in os.listdir(BODY_DIR):
        if fn.startswith(prefix) and fn.endswith(".md"):
            return os.path.join(BODY_DIR, fn)
    return None


def card_path(no):
    lo = ((no - 1) // 10) * 10 + 1
    hi = lo + 9
    fp = os.path.join(CARD_DIR, "03_章卡_第%04d-%04d章.md" % (lo, hi))
    return fp if os.path.exists(fp) else None


def main():
    t0 = time.time()
    with io.open(CFG_PATH, encoding="utf-8") as f:
        base_cfg = json.load(f)
    cfg = merge_config(base_cfg, LEDGER_DIR)
    led = Ledger(LEDGER_DIR)
    llm = LLMClient(cfg, out_dir=TASK_DIR)
    experts = build_experts(cfg, led, llm)
    gate = Gate(CFG_PATH, LEDGER_DIR)

    by_expert = collections.Counter()
    by_severity = collections.Counter()
    by_title = collections.Counter()
    routed_counter = collections.Counter()
    route_source = collections.Counter()
    hit_words = collections.Counter()
    wc_status = collections.Counter()
    node_findings = 0
    entity_zero = 0
    chapter_rows = []
    detail_fh = io.open(DETAIL, "w", encoding="utf-8")

    for no in range(1, 2501):
        bp = body_path(no)
        cp = card_path(no)
        if not bp or not cp:
            # 静默跳过的典型坑：文件名契约漂移会让整批章"检查通过"却没跑。
            # 这里 fail-closed，不允许静默继续。
            raise RuntimeError("第%d章缺正文或章卡：body=%s card=%s" % (no, bp, cp))
        body = io.open(bp, encoding="utf-8-sig").read()
        raw_card = io.open(cp, encoding="utf-8-sig").read()
        outline, st = slice_chapter(raw_card, no)
        if st == "missing":
            chapter_rows.append({"no": no, "error": "章卡切片缺失"})
            continue

        baseline, routed, gen, hit_log, hit_baseline = gate.route(outline, body)
        active = list(dict.fromkeys(baseline + routed))
        for r in routed:
            routed_counter[r] += 1
        for h in hit_log:
            route_source[h.get("source", "unknown")] += 1
            for w in h.get("hit", []):
                hit_words[w] += 1

        findings = []
        for code in active:
            e = experts.get(code)
            if not e:
                continue
            ctx = {"body": body, "outline": outline, "chapter_no": no,
                   "routed": code in routed or code in hit_baseline}
            try:
                fs = e.run(ctx)
            except Exception as ex:
                fs = [{"expert": code, "severity": "warning",
                       "title": "专家执行异常：%s" % ex, "detail": "", "evidence": ""}]
            for x in fs:
                d = x if isinstance(x, dict) else x.to_dict()
                findings.append(d)
                by_expert[d.get("expert", "?")] += 1
                by_severity[d.get("severity", "?")] += 1
                by_title[d.get("title", "?").split("：")[0]] += 1

        wc = check_chapter(body, raw_card, no, cfg)
        for x in wc:
            findings.append(x)
            by_expert[x.get("expert", "WC")] += 1
            by_severity[x.get("severity", "?")] += 1
            by_title[x.get("title", "?").split("：")[0]] += 1
        wc_status["pass" if not wc else "fail"] += 1

        nodes = governance.check_against_node_protection(BASE, no, body)
        node_findings += len(nodes)

        chars = led.characters_in(body)
        if not chars:
            entity_zero += 1

        row = {"no": no, "active": active, "routed": routed, "gen": gen,
               "findings": len(findings), "critical": sum(
                   1 for x in findings if x.get("severity") == "critical"),
               "wc": len(wc), "nodes": len(nodes),
               "entities": len(chars), "chars": len(body.replace("\n", ""))}
        chapter_rows.append(row)
        detail_fh.write(json.dumps({"no": no, "findings": findings},
                                   ensure_ascii=False) + "\n")
        if no % 250 == 0:
            print("[replay] %d/2500  %.1fs" % (no, time.time() - t0))
    detail_fh.close()

    # 卡片恢复能力：从章卡能复原多少成品事实（边际信息损失）
    index_path = os.path.join(BASE, "_data", "corpus_index.json")
    index = json.load(io.open(index_path, encoding="utf-8"))
    card_recovery = {"hook_exact": 0, "opening_exact": 0, "chars_exact": 0}
    total_card_bytes = 0
    total_body_bytes = 0
    for no in range(1, 2501):
        cp = card_path(no)
        if not cp:
            continue
        text = io.open(cp, encoding="utf-8").read()
        seg = text.split("### 第 %d 章" % no)
        if len(seg) < 2:
            continue
        block = seg[1].split("### 第 ")[0]
        idx = index[no - 1]
        if idx.get("hook_tail", "")[:40] in block:
            card_recovery["hook_exact"] += 1
        if idx.get("chars") and ("字数分解**：%d 字" % idx["chars"]) in block:
            card_recovery["chars_exact"] += 1
        total_card_bytes += len(block.encode("utf-8"))
        total_body_bytes += idx["chars"]

    result = {
        "method": "全量确定性回放；语义检查以任务包落盘，不声称已回填",
        "engine_config_version": cfg["meta"]["version"],
        "project_rules_loaded": cfg.get("_project_rules", {}).get("loaded"),
        "chapters": len(chapter_rows),
        "errors": [r for r in chapter_rows if r.get("error")],
        "findings_total": sum(by_expert.values()),
        "by_expert": dict(by_expert),
        "by_severity": dict(by_severity),
        "by_title_top30": dict(by_title.most_common(30)),
        "routed_expert_chapters": dict(routed_counter),
        "route_source": dict(route_source),
        "hit_words_top30": dict(hit_words.most_common(30)),
        "wordcount": dict(wc_status),
        "node_protection_findings": node_findings,
        "chapters_without_recognized_entity": entity_zero,
        "critical_chapters": sum(1 for r in chapter_rows if r.get("critical", 0) > 0),
        "card_recovery": {
            "hook_exact_chapters": card_recovery["hook_exact"],
            "chars_exact_chapters": card_recovery["chars_exact"],
            "card_bytes": total_card_bytes,
            "body_chars": total_body_bytes,
            "compression_ratio": round(total_card_bytes / float(max(1, total_body_bytes)), 4),
        },
        "task_packages": {
            "count": sum(len(files) for _, _, files in os.walk(
                os.path.join(TASK_DIR, "质检任务"))) if os.path.isdir(
                    os.path.join(TASK_DIR, "质检任务")) else 0,
            "dir": TASK_DIR,
            "note": "workbuddy 模式：包已生成但未回填语义结论，不计入 findings",
        },
        "not_executed": [
            "语义专家结论回填（需会话大模型逐包执行）",
            "三路检索全量查询（样本章执行，见 retrieval_sample.json）",
            "伏笔到期统计（台账仅 candidate 状态，无标注不可判定）",
        ],
        "elapsed_seconds": round(time.time() - t0, 1),
    }
    with io.open(OUT, "w", encoding="utf-8") as f:
        f.write(json.dumps(result, ensure_ascii=False, indent=2))
    print("[done]", OUT)
    print(json.dumps({k: result[k] for k in
                      ("findings_total", "by_severity", "wordcount",
                       "critical_chapters", "elapsed_seconds")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
