# -*- coding: utf-8 -*-
r"""C030 本地模型生成侧双口径准入检查（零依赖，fail-closed）。

判据来自 C029 真盲测：仅靠模板文档不能一次成型（0/8），必须由机械执行器强制。
因此本地模型生成稿必须同时通过两套独立口径：

  口径一（项目层）：template_checker.py 的 R1—R12
  口径二（引擎层）：run_pipeline.py（含 wordcount R1 + release_gate R3/R4/R5/R7）

用法：
  python local_model_gate.py --variant <生成稿目录名>

输入 _data/generated/<variant>/第01—08章.md；
输出 _data/compare/local_model_gate_<variant>.md/.json。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
DATA = os.path.join(BASE, "_data")
COMPARE = os.path.join(DATA, "compare")
GEN = os.path.join(DATA, "generated")
RUNS = os.path.join(DATA, "runs")
CHAPTERS = list(range(1, 9))


def _read(fp):
    if not os.path.isfile(fp):
        raise SystemExit("[fail-closed] 缺文件：%s" % fp)
    with io.open(fp, encoding="utf-8-sig") as f:
        return f.read()


def _engine_gate(variant):
    """逐章读引擎报告；缺章/缺结论按 fail-closed 计为失败而非静默通过。"""
    rows = []
    for no in CHAPTERS:
        fp = os.path.join(RUNS, variant, "ch%02d" % no,
                          "report_C%03d.md" % no)
        if not os.path.isfile(fp):
            rows.append({"chapter": no, "ok": False, "verdict": "缺报告",
                         "findings": None, "blocked": None})
            continue
        text = _read(fp)
        m = re.search(r"发现总数[：:]\s*(\d+)\s*[｜|]\s*拦截项[：:]\s*(\d+)"
                      r"\s*[｜|]\s*结论[：:]\s*(\S+)", text)
        if not m:
            rows.append({"chapter": no, "ok": False, "verdict": "结论行解析失败",
                         "findings": None, "blocked": None})
            continue
        findings, blocked, verdict = int(m.group(1)), int(m.group(2)), m.group(3)
        rows.append({"chapter": no, "ok": verdict == "✅" and blocked == 0,
                     "verdict": verdict, "findings": findings, "blocked": blocked})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", required=True,
                    help="_data/generated/ 下的生成稿目录名")
    args = ap.parse_args()
    variant = args.variant
    src = os.path.join(GEN, variant)
    if not os.path.isdir(src):
        raise SystemExit("[fail-closed] 生成目录不存在：%s" % src)
    missing = [n for n in CHAPTERS
               if not os.path.isfile(os.path.join(src, "第%02d章.md" % n))]
    if missing:
        raise SystemExit("[fail-closed] 生成稿缺章：%s" % missing)

    # 口径一：模板 checker（输出隔离，不覆盖 C028/C029 结果）
    suffix = "_%s" % variant
    cmd1 = [sys.executable, os.path.join(HERE, "template_checker.py"),
            "--variant", variant, "--out-suffix", suffix]
    rc1 = subprocess.call(cmd1)
    if rc1 != 0:
        raise SystemExit("[fail-closed] 模板口径执行失败 rc=%d" % rc1)
    tpl = json.loads(_read(os.path.join(COMPARE, "template_check%s.json" % suffix)))
    if tpl.get("variant") != variant:
        raise SystemExit("[fail-closed] 模板口径检查对象不符：%s" % tpl.get("variant"))

    # 口径二：引擎门禁
    cmd2 = [sys.executable, os.path.join(HERE, "forward_baseline.py"),
            "run", "--variant", variant]
    rc2 = subprocess.call(cmd2)
    if rc2 != 0:
        raise SystemExit("[fail-closed] 引擎口径执行失败 rc=%d" % rc2)
    eng = _engine_gate(variant)

    tpl_pass = tpl["full_compliance_chapters"]
    eng_pass = sum(1 for r in eng if r["ok"])
    if tpl_pass == 8 and eng_pass == 8:
        tier = "默认通道"
        note = "双口径全通过，可进入语义回填门禁"
    elif tpl_pass >= 6 and eng_pass >= 6:
        tier = "备用通道"
        note = "双口径均达到 6/8，仅限离线复核，不作默认发布依据"
    else:
        tier = "拒绝"
        note = "任一口径低于 6/8；C029 已证模板文档不足以一次成型，须补机械回路"

    out = {
        "variant": variant,
        "template_checker": {
            "full_compliance": tpl_pass,
            "avg_compliance": tpl["avg_compliance"],
            "rule_pass_count": tpl["rule_pass_count"],
        },
        "engine_gate": {"pass": eng_pass, "rows": eng},
        "decision": {"tier": tier, "note": note},
    }
    fp_json = os.path.join(COMPARE, "local_model_gate_%s.json" % variant)
    with io.open(fp_json, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    lines = [
        "# 本地模型生成侧双口径准入（%s）" % variant,
        "",
        "- 口径一 模板 R1—R12 全合规：%d/8（平均 %.1f%%）" % (
            tpl_pass, tpl["avg_compliance"] * 100),
        "- 口径二 引擎门禁零拦截：%d/8" % eng_pass,
        "- 裁决：**%s** — %s" % (tier, note),
        "",
        "| 章 | 模板口径 | 引擎口径 | 拦截项 | 发现数 |",
        "|---:|---|---|---:|---:|",
    ]
    by_ch = {r["chapter"]: r for r in eng}
    passed = {r["chapter"] for r in tpl["rows"] if not r["failed"]}
    for no in CHAPTERS:
        e = by_ch[no]
        lines.append("| %d | %s | %s | %s | %s |" % (
            no, "OK" if no in passed else "FAIL",
            "OK" if e["ok"] else e["verdict"],
            e["blocked"] if e["blocked"] is not None else "—",
            e["findings"] if e["findings"] is not None else "—"))
    lines.extend(["", "判据来源：`_data/compare/c029_verdict.md`（一次成型 0/8，"
                  "机械回路不可省）；协议：`blind_protocol.md`。"])
    fp_md = os.path.join(COMPARE, "local_model_gate_%s.md" % variant)
    with io.open(fp_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print("[gate] %s 模板 %d/8 引擎 %d/8 → %s" % (
        variant, tpl_pass, eng_pass, tier))
    print("[gate] %s" % fp_md)


if __name__ == "__main__":
    main()
