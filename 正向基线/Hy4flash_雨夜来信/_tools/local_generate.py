# -*- coding: utf-8 -*-
r"""本地模型生成对标（C031，零依赖）。

继承 WorkBuddy 正向项目的章卡/设定/模板/规则，按 blind_protocol 白名单
构造输入，调用 Ollama /api/generate 生成指定章节；不做补丁、不重试。

用法：
  python local_generate.py --model qwen3:4b --chapters 1,7
  python local_generate.py --model qwen2.5:7b --chapters 1,7

输出：_data/generated/local_<model>/第NN章.md
日志：_data/compare/local_generate_<model>.json
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
DATA = os.path.join(BASE, "_data")
COMPARE = os.path.join(DATA, "compare")
CARDS = os.path.join(DATA, "cards")
URL = "http://127.0.0.1:11434/api/generate"

WHITELIST_TEXTS = [
    ("设定圣经", os.path.join(BASE, "01_设定", "01_设定圣经.md")),
    ("六卷总纲", os.path.join(BASE, "02_大纲", "01_六卷总纲.md")),
    ("卷纲第一卷", os.path.join(BASE, "02_大纲", "02_卷纲_第一卷.md")),
]
WHITELIST_CSV = ["character.csv", "project_rules.json", "genre_profile.json",
                 "foreshadow.csv", "state.csv", "timeline.csv"]
TEMPLATE = os.path.join(COMPARE, "frozen_generation_template.md")
LEDGER = os.path.join(BASE, "04_台账")


def _read(fp):
    with io.open(fp, encoding="utf-8-sig") as f:
        return f.read()


def _slim_template():
    """只保留 R1—R12 判定表与写作守则，剥离用途说明/复现命令等非规则文本。

    第一性原理：被测的是规则执行能力，模板的说明性内容与台账全表不参与判定，
    却要在 CPU 上做 prefill，属无收益开销。规则本体与章卡必须完整保留。
    """
    text = _read(TEMPLATE)
    start = text.find("## 硬约束 R1—R12")
    end = text.find("## 复现命令")
    core = text[start:end if end > start else None]
    return "## 硬约束 R1—R12" + core if start >= 0 else text


def _slim_characters(card):
    """章卡只带出场人物名；从人物表按姓名过滤，避免整表注入。"""
    import re as _re
    m = _re.search(r"出场人物\*\*[：:]\s*([^\n]+)", card)
    if not m:
        return ""
    names = [x.strip() for x in _re.split(r"[、,，]", m.group(1)) if x.strip()]
    fp = os.path.join(LEDGER, "character.csv")
    if not os.path.isfile(fp) or not names:
        return ""
    lines = _read(fp).splitlines()
    if not lines:
        return ""
    keep = [lines[0]] + [ln for ln in lines[1:] if any(n in ln for n in names)]
    return "\n".join(keep[:12])


def build_prompt(no):
    card_fp = os.path.join(CARDS, "第%02d章.md" % no)
    card = _read(card_fp)
    parts = [
        "以下是本书冻结的生成规则，必须逐条遵守：",
        _slim_template(),
        "=== 人物（仅本章出场）===\n" + (_slim_characters(card) or "见章卡"),
        "=== 第%d章章卡（写作目标）===\n%s" % (no, card),
        "=== 任务 ===\n"
        "按上述规则写出第%d章正文。第一行写 `# 第%d章 章节标题`，其余为正文。"
        "只输出正文，不要解释或元数据；不得出现英文；一段 2—3 句，"
        "对白附着在叙述句中，不要让一句对白单独成段。\n现在开始：" % (no, no),
    ]
    return "\n\n".join(parts)


def _call(model, prompt, timeout=1800):
    payload = json.dumps({
        "model": model, "prompt": prompt, "stream": False,
        # qwen3 思考会先消耗大量 token；短探测 100 token 全被思考吞掉导致空响应。
        # 实测 145 字用 904 eval token（含思考）；1500 字按 2800 留余量。
        "options": {"num_predict": 3200, "num_ctx": 16384},
    }).encode("utf-8")
    req = urllib.request.Request(
        URL, data=payload, headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    elapsed = round(time.time() - t0, 2)
    return data, elapsed


def _clean_response(text):
    s = (text or "").strip()
    # qwen3 thinking：去掉 <think>...</think>，只留正式输出
    if "<think>" in s:
        s = re.sub(r"<think>.*?</think>", "", s, flags=re.S).strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:markdown)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--chapters", required=True, help="逗号分隔，如 1,7")
    ap.add_argument("--timeout", type=int, default=240,
                    help="单章调用超时秒数；超时按 error 留痕，不静默丢弃")
    args = ap.parse_args()
    chapters = [int(x) for x in args.chapters.split(",") if x.strip()]
    tag = args.model.replace(":", "_").replace("/", "_")
    out_dir = os.path.join(DATA, "generated", "local_%s" % tag)
    os.makedirs(out_dir, exist_ok=True)

    log = os.path.join(COMPARE, "local_generate_%s.json" % tag)
    rows = []
    # 逐章原子落盘：上一轮网络中断使已生成的 C1 未被记录。
    # 失败也必须留痕，否则「超时」与「没跑」无法区分。
    def _flush():
        tmp = log + ".tmp"
        with io.open(tmp, "w", encoding="utf-8") as f:
            json.dump({"model": args.model, "chapters": chapters, "rows": rows},
                      f, ensure_ascii=False, indent=2)
        os.replace(tmp, log)

    for no in chapters:
        prompt = build_prompt(no)
        row = {"chapter": no, "model": args.model,
               "prompt_chars": len(prompt)}
        try:
            resp, elapsed = _call(args.model, prompt, timeout=args.timeout)
            content = _clean_response(resp.get("response", ""))
            row.update({
                "elapsed_sec": elapsed,
                "prompt_tokens": resp.get("prompt_eval_count", 0),
                "completion_tokens": resp.get("eval_count", 0),
                "chars_out": len(content),
                "status": "ok" if content else "empty_response",
            })
            if content:
                fp = os.path.join(out_dir, "第%02d章.md" % no)
                tmp = fp + ".tmp"
                with io.open(tmp, "w", encoding="utf-8") as f:
                    f.write(content + "\n")
                os.replace(tmp, fp)
                row["file"] = fp
        except Exception as ex:
            row.update({"status": "error", "error": str(ex)[:300]})
        rows.append(row)
        _flush()
        print("[gen] C%d %s %ss out=%s tok=%s" % (
            no, row["status"], row.get("elapsed_sec", "—"),
            row.get("chars_out", 0), row.get("completion_tokens", 0)),
            flush=True)
    print("[gen] %s" % log, flush=True)


if __name__ == "__main__":
    main()
