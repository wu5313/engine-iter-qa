# -*- coding: utf-8 -*-
r"""正向基线：章卡切片 → 引擎流水线 → 任务包清单与生成指标（零依赖）。

只操作本隔离项目目录；不读取任何逆向工程语料。
子命令：
  cards  切出 8 章章卡
  run    对 _data/generated/<variant> 下正文跑 run_pipeline，并汇总任务包
  metrics 统计生成正文的字数/句长/小句长/段长/对白密度/禁用表达
"""
from __future__ import unicode_literals

import argparse
import io
import json
import math
import os
import re
import subprocess
import sys

BASE = r"D:\MoE-AI\正向基线\Hy4flash_雨夜来信"
ENGINE = r"D:\MoE-AI\engine"
DATA = os.path.join(BASE, "_data")
CARDS = os.path.join(DATA, "cards")
GEN = os.path.join(DATA, "generated")
RUNS = os.path.join(DATA, "runs")
CHAPTERS = list(range(1, 9))
LEDGER = os.path.join(BASE, "04_台账")
CARD_FILE = os.path.join(BASE, "02_大纲", "03_章卡_第1-30章.md")
sys.path.insert(0, ENGINE)
from outline_slice import slice_chapter  # noqa: E402
from wordcount import count_chars  # noqa: E402

PUNCT = re.compile(r"[。！？，、；：“”‘’（）《》\s…—\-]")
SENT = re.compile(r"[。！？!?\n]+")
CLAUSE = re.compile(r"[，。！？!?；：\n]+")
BANNED = ("嘴角勾起", "眸光一闪", "心中一颤", "不由自主", "这一刻",
          "仿佛全世界", "温柔地", "就在这时", "紧接着", "下一刻",
          "终于明白", "说到底", "归根结底")


def _pct(values, p):
    if not values:
        return 0
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 2)


def cards():
    os.makedirs(CARDS, exist_ok=True)
    with io.open(CARD_FILE, encoding="utf-8-sig") as f:
        raw = f.read()
    for no in CHAPTERS:
        card, status = slice_chapter(raw, no)
        if status != "sliced":
            raise SystemExit("章卡缺失：第%d章（%s）" % (no, status))
        with io.open(os.path.join(CARDS, "第%02d章.md" % no), "w",
                     encoding="utf-8") as f:
            f.write(card)
    print("[cards] 已切出 %d 章：%s" % (len(CHAPTERS), CARDS))


def run_variant(variant):
    src = os.path.join(GEN, variant)
    if not os.path.isdir(src):
        raise SystemExit("生成目录不存在：%s" % src)
    out_root = os.path.join(RUNS, variant)
    os.makedirs(out_root, exist_ok=True)
    rows, task_files = [], []
    for no in CHAPTERS:
        body_fp = os.path.join(src, "第%02d章.md" % no)
        if not os.path.isfile(body_fp):
            raise SystemExit("缺生成正文：%s" % body_fp)
        card_fp = os.path.join(CARDS, "第%02d章.md" % no)
        out_dir = os.path.join(out_root, "ch%02d" % no)
        os.makedirs(out_dir, exist_ok=True)
        cmd = [sys.executable, os.path.join(ENGINE, "run_pipeline.py"),
               "--chapter", body_fp, "--outline", card_fp,
               "--chapter-no", str(no), "--ledger-dir", LEDGER,
               "--out", out_dir, "--pack-out"]
        print("[run] %s 第%d章" % (variant, no))
        rc = subprocess.call(cmd)
        task_dir = os.path.join(out_dir, "质检任务")
        found = []
        if os.path.isdir(task_dir):
            found = sorted(os.path.join(task_dir, fn) for fn in os.listdir(task_dir)
                           if fn.endswith(".md"))
        task_files.extend(found)
        rows.append({"chapter": no, "returncode": rc, "body": body_fp,
                     "card": card_fp, "out_dir": out_dir,
                     "task_count": len(found), "tasks": found})
    flat = os.path.join(out_root, "tasks_flat")
    os.makedirs(flat, exist_ok=True)
    names = []
    for fp in task_files:
        name = os.path.basename(fp)
        with io.open(fp, encoding="utf-8-sig") as f:
            text = f.read()
        with io.open(os.path.join(flat, name), "w", encoding="utf-8") as f2:
            f2.write(text)
        names.append(name)
    manifests = {
        "all": names,
        "af": [n for n in names if n.endswith("_AF.md")],
        "routed": [n for n in names if not n.endswith("_AF.md")],
    }
    for key, tasks in manifests.items():
        fp = os.path.join(out_root, "%s_manifest.json" % key)
        with io.open(fp, "w", encoding="utf-8") as f:
            json.dump({"variant": variant, "task_dir": flat,
                       "count": len(tasks), "tasks": tasks},
                      f, ensure_ascii=False, indent=2)
    with io.open(os.path.join(out_root, "run_manifest.json"), "w",
                 encoding="utf-8") as f:
        json.dump({"variant": variant, "rows": rows}, f,
                  ensure_ascii=False, indent=2)
    print("[run] %s 完成：%d 任务包（AF %d / 路由 %d）" % (
        variant, len(names), len(manifests["af"]), len(manifests["routed"])))


def metrics(variant):
    src = os.path.join(GEN, variant)
    rows = []
    for no in CHAPTERS:
        fp = os.path.join(src, "第%02d章.md" % no)
        if not os.path.isfile(fp):
            continue
        with io.open(fp, encoding="utf-8-sig") as f:
            text = f.read()
        body = re.sub(r"^#.*$", "", text, flags=re.M)
        chars = count_chars(body)
        sents = [PUNCT.sub("", s) for s in SENT.split(body)]
        clauses = [PUNCT.sub("", s) for s in CLAUSE.split(body)]
        paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
        rows.append({
            "chapter": no, "chars": chars,
            "sentence_p50": _pct([len(s) for s in sents if s], .5),
            "clause_p50": _pct([len(s) for s in clauses if s], .5),
            "paragraph_p50": _pct([len(PUNCT.sub("", p)) for p in paras], .5),
            "dialogue_pairs": body.count("“") // 2,
            "paragraphs": len(paras),
            "banned_hits": {w: body.count(w) for w in BANNED if w in body},
        })
    out = os.path.join(RUNS, variant, "gen_metrics.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with io.open(out, "w", encoding="utf-8") as f:
        json.dump({"variant": variant, "rows": rows}, f,
                  ensure_ascii=False, indent=2)
    print("[metrics]", out)
    for r in rows:
        print("C%d chars=%d sent=%s clause=%s para=%s dlg=%d banned=%s" % (
            r["chapter"], r["chars"], r["sentence_p50"], r["clause_p50"],
            r["paragraph_p50"], r["dialogue_pairs"], r["banned_hits"]))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("cards")
    p = sub.add_parser("run")
    p.add_argument("--variant", required=True)
    p = sub.add_parser("metrics")
    p.add_argument("--variant", required=True)
    args = ap.parse_args()
    if args.cmd == "cards":
        cards()
    elif args.cmd == "run":
        run_variant(args.variant)
    elif args.cmd == "metrics":
        metrics(args.variant)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
