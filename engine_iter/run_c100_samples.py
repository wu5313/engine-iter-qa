# -*- coding: utf-8 -*-
r"""C100 批量跑章：31—60 章（30 章）→ output/c100_expert_samples，逐章调 run_pipeline。

零依赖、离线（workbuddy 模式不调模型）。同 out 目录复用三路检索索引缓存。
逐章记录 rc / report 是否产出；全部完成后写 batch_manifest.json 供审计前置校验。
"""
from __future__ import unicode_literals

import io
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CRITERIA = os.path.join(HERE, "c100_expert_contribution_30ch_criteria.json")


def load_criteria():
    with io.open(CRITERIA, encoding="utf-8-sig") as f:
        return json.load(f)


def main():
    crit = load_criteria()
    sample = crit["sample"]
    chapters = sample["chapter_numbers"]
    src_tpl = sample["chapter_source"]
    ledger = os.path.join(HERE, sample["ledger_dir"])
    out_dir = os.path.join(HERE, sample["out_dir"])
    os.makedirs(out_dir, exist_ok=True)

    py = sys.executable
    rp = os.path.join(HERE, "run_pipeline.py")
    records = []
    t0 = time.time()
    for ch in chapters:
        chap = os.path.join(HERE, src_tpl % ch) if "%" in src_tpl else \
            os.path.join(HERE, "output", "c087_xuanhuan_corpus", "chapters",
                         "第%04d章.md" % ch)
        if not os.path.isfile(chap):
            records.append({"chapter": ch, "rc": -1, "report": False,
                            "error": "缺章节文件：%s" % chap})
            print("[c100] ch%02d 缺文件：%s" % (ch, chap), file=sys.stderr)
            continue
        cmd = [py, rp, "--chapter", chap, "--ledger-dir", ledger,
               "--chapter-no", str(ch), "--out", out_dir]
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, cwd=HERE)
            out, _ = p.communicate()
            rc = p.returncode
        except Exception as ex:
            records.append({"chapter": ch, "rc": -2, "report": False,
                            "error": "%s: %s" % (type(ex).__name__, ex)})
            continue
        report = os.path.join(out_dir, "report_C%03d.md" % ch)
        has_report = os.path.isfile(report)
        records.append({"chapter": ch, "rc": rc, "report": has_report})
        print("[c100] ch%02d rc=%d report=%s (%.1fs)" % (
            ch, rc, has_report, time.time() - t0))
        sys.stdout.flush()

    ok = sum(1 for r in records if r.get("report"))
    manifest = {
        "schema_version": "1.0", "change": "C100-ITER",
        "criteria_hash": crit["criteria_hash"],
        "chapters_requested": len(chapters), "chapters_with_report": ok,
        "complete": ok == len(chapters),
        "elapsed_sec": round(time.time() - t0, 1),
        "records": records,
    }
    mfp = os.path.join(out_dir, "batch_manifest.json")
    with io.open(mfp, "w", encoding="utf-8") as f:
        f.write(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print("[c100] DONE %d/%d reports complete=%s → %s" % (
        ok, len(chapters), manifest["complete"], mfp))


if __name__ == "__main__":
    main()
