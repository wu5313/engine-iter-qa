# -*- coding: utf-8 -*-
"""c087_xuanhuan_corpus.py — 从人类完本玄幻语料重算分档句长画像（C087-ITER）。

只做确定性文本统计与初始化导入：
1. 不调用模型、不改 R1—R15、不改门禁/账单；
2. 判据先冻结，按 criteria_hash 与 rules_hash 双重校验；
3. 三档标签是 keyword_density_v1 启发式，human_confirmed=false，不冒充人工标注；
4. 目标项目独立，绝不与言情项目 `雨夜来信` 共享台账。
"""
from __future__ import unicode_literals

import argparse
import hashlib
import io
import json
import os
import re
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import genre_profile
import init_data
import sentence_rhythm_profile as srp
import text_metrics as tm
import token_length_guide as tlg
import webnovel_panel

DEFAULT_CRITERIA = os.path.join(HERE, "c087_xuanhuan_corpus_criteria.json")
CORPUS_ITEM = "sentence_rhythm_by_chapter_type_corpus"
WEB_ITEM = "webnovel_reference"
TIER_LABELS = {
    "tension": "紧张 / 冲突 / 爽点",
    "normal": "常规叙事 / 推进",
    "atmosphere": "氛围 / 情绪 / 描写",
}


class C087Error(Exception):
    pass


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for buf in iter(lambda: f.read(1024 * 1024), b""):
            h.update(buf)
    return h.hexdigest()


def _write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with io.open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def load_criteria(path=DEFAULT_CRITERIA):
    data = tlg.load_criteria(path)
    if data.get("change_id") != "C087-ITER":
        raise C087Error("判据变更号非法")
    if data["scope"]["target_project"] == data["scope"]["no_touch_project"]:
        raise C087Error("目标项目与禁触项目相同，拒绝运行")
    if data["imports"].get("rules_hash") != init_data.rules_hash(CORPUS_ITEM):
        raise C087Error("C087 规则哈希漂移：init_data.RULES 与判据不一致")
    return data


def verify_source(criteria):
    src = criteria["source"]
    path = src["path"]
    if not os.path.isfile(path):
        raise C087Error("源语料不存在：%s" % path)
    size = os.path.getsize(path)
    if size != int(src["size_bytes"]):
        raise C087Error("源语料大小漂移：期望 %d，实际 %d" % (src["size_bytes"], size))
    digest = _sha256_file(path)
    if digest != src["sha256"]:
        raise C087Error("源语料 SHA256 漂移：%s" % digest)
    with io.open(path, encoding=src["encoding"]) as f:
        text = f.read()
    return {"path": path, "size": size, "sha256": digest, "text": text}


def clean_and_split(criteria, text):
    cfg = criteria["cleaning"]
    body = re.sub(r"<[^>]+>", " ", text or "")
    for old, new in cfg.get("entity_replacements", {}).items():
        body = body.replace(old, new)
    lines = body.splitlines()
    start = None
    pat = re.compile(cfg["chapter_title_regex"], re.M)
    for i, line in enumerate(lines):
        if pat.match(line.strip()):
            start = i
            break
    if start is None:
        raise C087Error("找不到首章标题，拒绝清洗后统计")
    body = "\n".join(lines[start:])
    parts = re.split(r"(?m)^(第[0-9]+章[^\n]*)", body)
    chapters = []
    for i in range(1, len(parts), 2):
        title = parts[i].strip()
        sub = parts[i + 1]
        for p in cfg.get("drop_patterns", []):
            sub = sub.replace(p, "")
        sub = sub.strip("\n")
        if not sub.strip():
            continue
        no = int(re.search(r"[0-9]+", title).group())
        chapters.append({"no": no, "title": title, "body": sub})
    chapters.sort(key=lambda c: c["no"])
    expected = int(criteria["source"]["chapter_count_expected"])
    if len(chapters) != expected:
        raise C087Error("切章数漂移：期望 %d，实际 %d" % (expected, len(chapters)))
    return chapters


def _sentence_lengths(body):
    return [len(srp._STRIP.sub("", part))
            for part in srp._SENT_SPLIT.split(body or "")
            if srp._STRIP.sub("", part)]


def _density(body, terms, n_sent):
    return sum(body.count(term) for term in terms) * 100.0 / max(n_sent, 1)


def classify(chapters, criteria):
    cfg = criteria["classification"]
    mine = int(criteria["sampling"]["min_sentences_per_chapter"])
    eligible = []
    for ch in chapters:
        lengths = _sentence_lengths(ch["body"])
        n = len(lengths)
        if n < mine:
            continue
        row = dict(ch)
        row["n_sent"] = n
        row["lengths"] = lengths
        row["action_density"] = _density(
            ch["body"], cfg["action_terms"], n)
        row["atmosphere_density"] = _density(
            ch["body"], cfg["atmosphere_terms"], n)
        eligible.append(row)
    if len(eligible) < int(criteria["sampling"]["min_chapters_per_tier"]) * 3:
        raise C087Error("合格章节不足：%d" % len(eligible))

    action_cut = tm.pct(
        [r["action_density"] for r in eligible], cfg["tension_quantile"])
    tension, rest = [], []
    for r in eligible:
        is_tension = (r["action_density"] >= action_cut and
                      (not cfg["tension_requires_action_gt_atmosphere"] or
                       r["action_density"] > r["atmosphere_density"]))
        (tension if is_tension else rest).append(r)

    atmos_cut = tm.pct(
        [r["atmosphere_density"] for r in rest], cfg["atmosphere_quantile"])
    atmosphere, normal = [], []
    for r in rest:
        is_atmos = (r["atmosphere_density"] >= atmos_cut and
                    (not cfg["atmosphere_requires_atmosphere_gt_action"] or
                     r["atmosphere_density"] > r["action_density"]))
        (atmosphere if is_atmos else normal).append(r)

    out = {"tension": tension, "atmosphere": atmosphere, "normal": normal}
    need = int(criteria["sampling"]["min_chapters_per_tier"])
    for tier, rows in out.items():
        if len(rows) < need:
            raise C087Error("分档 %s 样本章数 %d < %d" % (tier, len(rows), need))
    meta = {"action_cut": action_cut, "atmosphere_cut": atmos_cut,
            "eligible_chapters": len(eligible),
            "label_source": cfg["label_source"],
            "human_confirmed": cfg["human_confirmed"]}
    return out, meta


def tier_stats(rows, criteria):
    pooled = []
    for r in rows:
        pooled.extend(r["lengths"])
    p25 = tm.pct(pooled, .25)
    p50 = tm.pct(pooled, .5)
    p75 = tm.pct(pooled, .75)
    per_cv = [tm.cv(r["lengths"]) for r in rows]
    cfg = criteria["statistics"]
    target = [round(tm.pct(per_cv, cfg["cv_target_quantiles"][0]), 2),
              round(tm.pct(per_cv, cfg["cv_target_quantiles"][1]), 2)]
    warn = round(tm.pct(per_cv, cfg["cv_warn_below_p"]), 2)
    hard = round(tm.pct(per_cv, cfg["cv_hard_below_p"]), 2)
    factor = float(criteria["sampling"]["width_factor"])
    if (p75 - p25) + 1e-9 < factor * p50:
        raise C087Error("分位宽度不足：%.1f < %.1f" % (p75 - p25, factor * p50))
    if not (0 <= hard <= warn <= target[0] <= target[1] <= 1):
        raise C087Error("CV 门槛非法：hard=%s warn=%s target=%s" % (
            hard, warn, target))
    return {
        "p25": p25, "p50": p50, "p75": p75,
        "cv_target": target, "cv_warn_below": warn, "cv_hard_below": hard,
        "sample_chapters": len(rows), "sample_sentences": len(pooled),
        "label_source": criteria["classification"]["label_source"],
        "human_confirmed": criteria["classification"]["human_confirmed"],
        "per_chapter_cv_p50": round(tm.pct(per_cv, .5), 2),
    }


def build_chapter_files(chapters, criteria):
    out = criteria["products"]["chapter_dir"]
    os.makedirs(out, exist_ok=True)
    pattern = criteria["cleaning"]["chapter_file_pattern"]
    written = []
    for ch in chapters:
        fp = os.path.join(out, pattern % ch["no"])
        with io.open(fp, "w", encoding="utf-8") as f:
            f.write(ch["title"] + "\n\n" + ch["body"] + "\n")
        written.append(fp)
    return written


def build_sources(criteria, chapters, classified, meta):
    prod = criteria["products"]
    out_dir = prod["out_dir"]
    os.makedirs(out_dir, exist_ok=True)
    cleaned = os.path.join(out_dir, os.path.basename(prod["cleaned_corpus"]))
    with io.open(cleaned, "w", encoding="utf-8") as f:
        f.write("\n\n".join(c["title"] + "\n\n" + c["body"] for c in chapters))

    ref_path = prod["source_webnovel_reference"]
    webnovel_panel.build_reference(prod["chapter_dir"], ref_path,
                                   criteria["imports"]["webnovel_reference"]["genre"])
    with io.open(ref_path, encoding="utf-8-sig") as f:
        ref = json.load(f)
    ref["_verification"] = criteria["imports"]["webnovel_reference"]["verification"]
    _write_json(ref_path, ref)

    tiers = {}
    for tier, rows in classified.items():
        spec = tier_stats(rows, criteria)
        spec["label"] = TIER_LABELS[tier]
        tiers[tier] = spec
    rhythm = {
        "version": "1.0",
        "source": "从 %s（%s，%s）原始完本语料按 keyword_density_v1 启发式重算；"
                  "章节功能标签未经人工逐章确认" % (
                      criteria["source"]["book"], criteria["source"]["author"],
                      criteria["scope"]["genre"]),
        "tiers": tiers,
        "_verification": criteria["imports"][
            "sentence_rhythm_by_chapter_type_corpus"]["verification"],
    }
    _write_json(prod["source_rhythm"], rhythm)

    report = {
        "criteria_hash": criteria["criteria_hash"],
        "rules_hash": criteria["imports"]["rules_hash"],
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "classification": meta,
        "tier_chapters": {k: v["sample_chapters"] for k, v in tiers.items()},
        "tier_stats": tiers,
        "hashes": {
            "webnovel_reference_source": _sha256_file(ref_path),
            "rhythm_source": _sha256_file(prod["source_rhythm"]),
            "cleaned_corpus": _sha256_file(cleaned),
        },
    }
    _write_json(prod["report"], report)
    return {"cleaned": cleaned, "report": prod["report"],
            "webnovel_reference": ref_path, "rhythm": prod["source_rhythm"]}


def create_project(criteria):
    proj = criteria["scope"]["target_project"]
    led = init_data.ledger_dir(proj)
    os.makedirs(led, exist_ok=True)
    fp = os.path.join(led, "project.json")
    if not os.path.isfile(fp):
        _write_json(fp, {
            "name": "遮天",
            "created": datetime.now().isoformat(timespec="seconds"),
            "genre": "东方玄幻",
            "note": "C087-ITER 独立玄幻基线；与言情项目台账隔离，禁止共用数据。",
        })
    genre_profile.init(led, "东方玄幻", "遮天")
    init_data.bootstrap(proj)
    return proj, led


def run(criteria_path=DEFAULT_CRITERIA, dry_run=False):
    criteria = load_criteria(criteria_path)
    src = verify_source(criteria)
    chapters = clean_and_split(criteria, src["text"])
    written = build_chapter_files(chapters, criteria)
    classified, meta = classify(chapters, criteria)
    sources = build_sources(criteria, chapters, classified, meta)
    manifest = {
        "criteria_hash": criteria["criteria_hash"],
        "source_sha256": src["sha256"],
        "source_size": src["size"],
        "chapter_files": len(written),
        "chapter_dir": criteria["products"]["chapter_dir"],
        "sources": sources,
        "dry_run": bool(dry_run),
    }
    _write_json(criteria["products"]["manifest"], manifest)
    result = {"manifest": criteria["products"]["manifest"],
              "report": sources["report"],
              "chapter_files": len(written),
              "tier_chapters": meta["eligible_chapters"]}
    if not dry_run:
        proj, led = create_project(criteria)
        r1 = init_data.import_item(
            proj, WEB_ITEM, sources["webnovel_reference"], confirm=True,
            note="C087-ITER 遮天玄幻人类完本语料导入")
        r2 = init_data.import_item(
            proj, CORPUS_ITEM, sources["rhythm"], confirm=True,
            note="C087-ITER 玄幻三档句长画像重算导入")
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
        result = run(args.criteria, args.dry_run)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (C087Error, tlg.GuideError, ValueError, OSError) as exc:
        print("C087-ITER 失败：%s" % exc, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
