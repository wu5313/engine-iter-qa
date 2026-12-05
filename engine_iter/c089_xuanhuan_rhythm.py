# -*- coding: utf-8 -*-
"""c089_xuanhuan_rhythm.py — 玄幻专用宽度判据重算（C089-ITER）。

运行前重冻：width_factor=0.95，cv_hard_absolute_floor=0.50。
复用 C088 的双源清洗/分档，但不改 C087/C088 判据与失败证据。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import c087_xuanhuan_corpus as c087
import c088_xuanhuan_dual_corpus as c088
import init_data
import sentence_rhythm_profile as srp
import token_length_guide as tlg
import webnovel_panel

DEFAULT_CRITERIA = os.path.join(HERE, "c089_xuanhuan_rhythm_criteria.json")
CORPUS_ITEM = "sentence_rhythm_by_chapter_type_corpus"
WEB_ITEM = "webnovel_reference"
TIER_LABELS = c087.TIER_LABELS


class C089Error(Exception):
    pass


def load_criteria(path=DEFAULT_CRITERIA):
    data = tlg.load_criteria(path)
    if data.get("change_id") != "C089-ITER":
        raise C089Error("判据变更号非法")
    if data["scope"]["target_project"] == data["scope"]["no_touch_project"]:
        raise C089Error("目标项目与禁触项目相同，拒绝运行")
    if data["imports"].get("rules_hash") != init_data.rules_hash(CORPUS_ITEM):
        raise C089Error("C089 规则哈希漂移")
    if not data["scope"].get("width_rule_genre_specific"):
        raise C089Error("未声明玄幻专用宽度判据")
    if float(data["sampling"].get("width_factor")) != 0.95:
        raise C089Error("C089 宽度因子必须是 0.95")
    if float(data["statistics"].get("cv_hard_absolute_floor")) != 0.50:
        raise C089Error("C089 CV 绝对硬下限必须是 0.50")
    if not all(x in data["scope"].get("supersedes", [])
               for x in ("C087-ITER", "C088-ITER")):
        raise C089Error("未声明承接 C087/C088 失败证据")
    return data


def tier_stats(rows, criteria):
    stats = c087.tier_stats(rows, criteria)
    floor = float(criteria["statistics"]["cv_hard_absolute_floor"])
    if stats["cv_hard_below"] + 1e-9 < floor:
        raise C089Error("CV 硬门槛 %s 低于绝对下限 %s" % (
            stats["cv_hard_below"], floor))
    return stats


def build_sources(criteria, chapters, classified, meta, verified):
    prod = criteria["products"]
    os.makedirs(prod["out_dir"], exist_ok=True)
    cleaned = os.path.join(prod["out_dir"], os.path.basename(prod["cleaned_corpus"]))
    with io.open(cleaned, "w", encoding="utf-8") as f:
        f.write("\n\n".join(
            "%s｜%s\n\n%s" % (c["book"], c["title"], c["body"]) for c in chapters))

    ref_path = prod["source_webnovel_reference"]
    webnovel_panel.build_reference(
        prod["chapter_dir"], ref_path,
        criteria["imports"]["webnovel_reference"]["genre"])
    with io.open(ref_path, encoding="utf-8-sig") as f:
        ref = json.load(f)
    ref["_verification"] = criteria["imports"]["webnovel_reference"]["verification"]
    c087._write_json(ref_path, ref)

    tiers = {}
    for tier, rows in classified.items():
        spec = tier_stats(rows, criteria)
        spec["label"] = TIER_LABELS[tier]
        tiers[tier] = spec
    rhythm = {
        "version": "1.0",
        "source": "从《遮天》与《绝世武神》两部人类完本东方玄幻语料按 "
                  "keyword_density_v1_dual 启发式重算；使用 C089 玄幻专用宽度 "
                  "0.95×P50 与 CV 绝对硬下限 0.50；标签未经人工逐章确认",
        "tiers": tiers,
        "_verification": criteria["imports"][CORPUS_ITEM]["verification"],
    }
    c087._write_json(prod["source_rhythm"], rhythm)
    report = {
        "criteria_hash": criteria["criteria_hash"],
        "rules_hash": criteria["imports"]["rules_hash"],
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "sources": [{"book": v["source"]["book"], "sha256": v["sha256"],
                     "size": v["size"]} for v in verified],
        "classification": meta,
        "tier_chapters": {k: v["sample_chapters"] for k, v in tiers.items()},
        "tier_stats": tiers,
        "hashes": {
            "webnovel_reference_source": c087._sha256_file(ref_path),
            "rhythm_source": c087._sha256_file(prod["source_rhythm"]),
            "cleaned_corpus": c087._sha256_file(cleaned),
        },
    }
    c087._write_json(prod["report"], report)
    return {"cleaned": cleaned, "report": prod["report"],
            "webnovel_reference": ref_path, "rhythm": prod["source_rhythm"]}


def run(criteria_path=DEFAULT_CRITERIA, dry_run=False):
    criteria = load_criteria(criteria_path)
    verified = c088.verify_sources(criteria)
    chapters = []
    for v in verified:
        chapters.extend(c088.clean_and_split_source(criteria, v["source"], v["text"]))
    written = c088.build_chapter_files(chapters, criteria)
    classified, meta = c087.classify(chapters, criteria)
    sources = build_sources(criteria, chapters, classified, meta, verified)
    manifest = {
        "criteria_hash": criteria["criteria_hash"],
        "sources": [{"book": v["source"]["book"], "sha256": v["sha256"]}
                    for v in verified],
        "chapter_files": len(written),
        "sources_built": sources,
        "dry_run": bool(dry_run),
    }
    c087._write_json(criteria["products"]["manifest"], manifest)
    result = {"manifest": criteria["products"]["manifest"],
              "report": sources["report"],
              "chapter_files": len(written),
              "tier_chapters": meta["eligible_chapters"]}
    if not dry_run:
        proj, led = c088.update_project(criteria)
        r1 = init_data.import_item(
            proj, WEB_ITEM, sources["webnovel_reference"], confirm=True,
            force=True, note="C089-ITER 玄幻双样本参考分布替换导入")
        r2 = init_data.import_item(
            proj, CORPUS_ITEM, sources["rhythm"], confirm=True,
            force=os.path.exists(init_data._formal_path(proj, CORPUS_ITEM)),
            note="C089-ITER 玄幻专用三档句长画像替换导入")
        result["imports"] = {"webnovel_reference": r1,
                             "sentence_rhythm_by_chapter_type_corpus": r2}
        result["status"] = [r for r in init_data.status(proj)
                            if r["item"] in (WEB_ITEM, CORPUS_ITEM)]
        result["isolation"] = init_data.isolation(proj)
        result["corpus_loader"] = bool(srp.load_corpus(led))
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--criteria", default=DEFAULT_CRITERIA)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    try:
        print(json.dumps(run(args.criteria, args.dry_run),
                         ensure_ascii=False, indent=2))
    except (C089Error, c087.C087Error, c088.C088Error, tlg.GuideError,
            ValueError, OSError) as exc:
        print("C089-ITER 失败：%s" % exc, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
