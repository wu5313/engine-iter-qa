# -*- coding: utf-8 -*-
"""c088_xuanhuan_dual_corpus.py — 双玄幻完本语料重算分档画像（C088-ITER）。

承接 C087 宽度 fail-closed：加入《绝世武神》作第二样本，**不改宽度判据**。
只做确定性文本统计与初始化导入；不调用模型、不改 R1—R15/门禁/账单。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import c087_xuanhuan_corpus as c087
import genre_profile
import init_data
import sentence_rhythm_profile as srp
import text_metrics as tm
import token_length_guide as tlg
import webnovel_panel

DEFAULT_CRITERIA = os.path.join(HERE, "c088_xuanhuan_dual_corpus_criteria.json")
C087_CRITERIA = os.path.join(HERE, "c087_xuanhuan_corpus_criteria.json")
CORPUS_ITEM = "sentence_rhythm_by_chapter_type_corpus"
WEB_ITEM = "webnovel_reference"
TIER_LABELS = c087.TIER_LABELS


class C088Error(Exception):
    pass


def load_criteria(path=DEFAULT_CRITERIA):
    data = tlg.load_criteria(path)
    if data.get("change_id") != "C088-ITER":
        raise C088Error("判据变更号非法")
    if data["scope"]["target_project"] == data["scope"]["no_touch_project"]:
        raise C088Error("目标项目与禁触项目相同，拒绝运行")
    if data["imports"].get("rules_hash") != init_data.rules_hash(CORPUS_ITEM):
        raise C088Error("C088 规则哈希漂移")
    if not data["scope"].get("width_rule_unchanged_from_c087"):
        raise C088Error("未声明沿用 C087 宽度判据")
    old = tlg.load_criteria(C087_CRITERIA)
    if (data["sampling"]["width_factor"] != old["sampling"]["width_factor"]
            or data["sampling"]["min_sentences_per_chapter"] != old[
                "sampling"]["min_sentences_per_chapter"]
            or data["statistics"] != old["statistics"]):
        raise C088Error("C088 宽度/样本/统计口径与 C087 不一致，拒绝运行")
    return data


def verify_sources(criteria):
    out = []
    for src in criteria["sources"]:
        path = src["path"]
        if not os.path.isfile(path):
            raise C088Error("源语料不存在：%s" % path)
        size = os.path.getsize(path)
        if size != int(src["size_bytes"]):
            raise C088Error("%s 大小漂移" % src["book"])
        digest = c087._sha256_file(path)
        if digest != src["sha256"]:
            raise C088Error("%s SHA256 漂移：%s" % (src["book"], digest))
        with io.open(path, encoding=src["encoding"]) as f:
            text = f.read()
        out.append({"source": src, "text": text, "size": size, "sha256": digest})
    return out


def clean_and_split_source(criteria, src, text):
    cfg = criteria["cleaning"]
    body = re.sub(r"<[^>]+>", " ", text or "")
    for old, new in cfg.get("entity_replacements", {}).items():
        body = body.replace(old, new)
    lines = body.splitlines()
    flags = re.M if "M" in cfg.get("chapter_title_flags", "") else 0
    pat = re.compile(src["chapter_title_regex"], flags)
    start = None
    for i, line in enumerate(lines):
        if pat.match(line.strip()):
            start = i
            break
    if start is None:
        raise C088Error("%s 找不到首章标题" % src["book"])
    body = "\n".join(lines[start:])
    parts = re.split("(?m)^(" + src["chapter_title_regex"] + "[^\\n]*)", body)
    chapters = []
    for i in range(1, len(parts), 2):
        title = parts[i].strip()
        sub = parts[i + 1]
        for p in src.get("drop_patterns", []):
            sub = sub.replace(p, "")
        sub = sub.strip("\n")
        if not sub.strip():
            continue
        m = re.search(r"[0-9]+", title)
        if not m:
            continue
        chapters.append({"no": int(m.group()), "title": title, "body": sub,
                         "book": src["book"]})
    chapters.sort(key=lambda c: c["no"])
    expected = int(src["chapter_count_expected"])
    if len(chapters) != expected:
        raise C088Error("%s 切章数漂移：期望 %d，实际 %d" % (
            src["book"], expected, len(chapters)))
    return chapters


def build_chapter_files(chapters, criteria):
    out = criteria["products"]["chapter_dir"]
    os.makedirs(out, exist_ok=True)
    patterns = {s["book"]: s["chapter_file_pattern"] for s in criteria["sources"]}
    written = []
    for ch in chapters:
        fp = os.path.join(out, patterns[ch["book"]] % ch["no"])
        with io.open(fp, "w", encoding="utf-8") as f:
            f.write(ch["title"] + "\n\n" + ch["body"] + "\n")
        written.append(fp)
    return written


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
        spec = c087.tier_stats(rows, criteria)
        spec["label"] = TIER_LABELS[tier]
        tiers[tier] = spec
    rhythm = {
        "version": "1.0",
        "source": "从《遮天》与《绝世武神》两部人类完本东方玄幻语料按 "
                  "keyword_density_v1_dual 启发式重算；章节功能标签未经人工逐章确认",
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


def update_project(criteria):
    proj = criteria["scope"]["target_project"]
    led = init_data.ledger_dir(proj)
    os.makedirs(led, exist_ok=True)
    fp = os.path.join(led, "project.json")
    data = {}
    if os.path.isfile(fp):
        with io.open(fp, encoding="utf-8-sig") as f:
            data = json.load(f)
    data.update({"name": "玄幻双样本基线", "genre": "东方玄幻",
                 "note": "C088-ITER：《遮天》+《绝世武神》双样本；与言情项目隔离。"})
    c087._write_json(fp, data)
    genre_profile.init(led, "东方玄幻", "玄幻双样本基线")
    init_data.bootstrap(proj)
    return proj, led


def run(criteria_path=DEFAULT_CRITERIA, dry_run=False):
    criteria = load_criteria(criteria_path)
    verified = verify_sources(criteria)
    chapters = []
    for v in verified:
        chapters.extend(clean_and_split_source(criteria, v["source"], v["text"]))
    written = build_chapter_files(chapters, criteria)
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
        proj, led = update_project(criteria)
        r1 = init_data.import_item(
            proj, WEB_ITEM, sources["webnovel_reference"], confirm=True,
            force=True, note="C088-ITER 双玄幻语料参考分布替换导入")
        r2 = init_data.import_item(
            proj, CORPUS_ITEM, sources["rhythm"], confirm=True,
            force=os.path.exists(init_data._formal_path(proj, CORPUS_ITEM)),
            note="C088-ITER 双玄幻三档句长画像重算导入")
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
    except (C088Error, c087.C087Error, tlg.GuideError, ValueError, OSError) as exc:
        print("C088-ITER 失败：%s" % exc, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
