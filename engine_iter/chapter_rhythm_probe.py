# -*- coding: utf-8 -*-
r"""chapter_rhythm_probe.py — 章级节奏模式探针（C135-ITER，零依赖、只读）。

第一性：R1—R15 与 CV/P25 只约束句长的**边缘分布**，对句子以什么顺序出现、
碎句是否连片、句首是否重复完全沉默。本探针只补这三处「分位数盲区」，
不重复 L0/L1/L3 已有能力，不升门禁、不接主链。

口径复用（不自造切句/分段）：
  * 句子长度：text_metrics.sentence_lengths(body, normalize=True)
  * 段落切分：release_gate.paragraphs(body)（与 R3/R4/R7 同口径）
  * 句首二字：slop_profile.SENT_SPLIT / PUNCT，与 _feature_map 逐字同构
  * 尺度常量：sentence_rhythm_profile.FRAGMENT_MAX / LONG_MIN（已冻结）

硬边界：
  1. 只读正文文件，只写独立观测工件；不改 findings/退出码/报告/台账/账单；
  2. 默认不接 run_pipeline，不在 config 增键；
  3. 不调用模型、不联网；
  4. 判据 hash 与冻结值不符即 fail-closed（exit 1），不静默降级。

用法：
  python chapter_rhythm_probe.py --criteria c135_chapter_rhythm_probe_criteria.json \
      --out output/c135_rhythm_probe
"""
from __future__ import unicode_literals

import argparse
import collections
import datetime
import hashlib
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import eol_hash  # noqa: E402
import slop_profile  # noqa: E402
import text_metrics  # noqa: E402
from release_gate import paragraphs  # noqa: E402

DEFAULT_CRITERIA = "c135_chapter_rhythm_probe_criteria.json"
EXPECTED_CRITERIA_HASH = (
    "20467990749575bfbd3fdca65a1d1809339383842917a36117ed4e40cedaae24")
EXPECTED_CRITERIA_SHA256_LF = (
    "93ce5f92cf0c93e6b6387add1711060ec6fc45c20ea2d4683dc3615055530d23")
EXCITED_BEATS = ("情绪回报", "情绪", "高潮", "爽点", "冲突")


class ProbeError(Exception):
    """判据或输入不满足前置条件时 fail-closed。"""


def compute_criteria_hash(data):
    d = dict(data or {})
    d.pop("criteria_hash", None)
    return hashlib.sha256(json.dumps(d, ensure_ascii=False, sort_keys=True,
                                     default=str).encode("utf-8")).hexdigest()


def load_criteria(path):
    if not os.path.isfile(path):
        raise ProbeError("缺判据文件：%s" % path)
    with io.open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    if data.get("status") != "locked_before_running":
        raise ProbeError("判据 status 非 locked_before_running")
    actual = compute_criteria_hash(data)
    if actual != EXPECTED_CRITERIA_HASH:
        raise ProbeError("判据 criteria_hash 漂移：%s != %s" % (
            actual, EXPECTED_CRITERIA_HASH))
    if eol_hash.sha256_lf(path) != EXPECTED_CRITERIA_SHA256_LF:
        raise ProbeError("判据文件 sha256_lf 漂移")
    return data


def read_text(path):
    for enc in ("utf-8-sig", "gb18030"):
        try:
            with open(path, encoding=enc) as f:
                return f.read()
        except UnicodeDecodeError:
            continue
    raise ProbeError("文件编码无法识别（需 UTF-8 或 GB18030）：%s" % path)


def _tier(length, short_max, long_min):
    if length <= short_max:
        return "short"
    if length >= long_min:
        return "long"
    return "mid"


def signal_s1(lengths, cfg):
    """连续同型句：最长同档连续段，超观测阈值即 flagged。"""
    s = cfg["S1_consecutive_same_tier"]
    lo, hi = s["tiers"]["short_max"], s["tiers"]["long_min"]
    threshold = s["observation_threshold"]
    tiers = [_tier(x, lo, hi) for x in lengths]
    best = 0
    cur = 0
    prev = None
    for t in tiers:
        cur = cur + 1 if t == prev else 1
        best = max(best, cur)
        prev = t
    return {"max_run": best, "threshold": threshold,
            "flagged": best >= threshold, "tier_counts": dict(
                collections.Counter(tiers))}


def _threshold_from_text(text, op, default):
    """判据中阈值以描述句给出时，按运算符抽取数值（判据仍是唯一真相源）。"""
    m = re.search(re.escape(op) + r"\s*([0-9]+(?:\.[0-9]+)?)", str(text or ""))
    return float(m.group(1)) if m else default


def signal_s2(body, cfg):
    """电报体连续性：连续碎句主导段的最大段数。"""
    s = cfg["S2_telegraph_paragraphs"]
    frag_max = _threshold_from_text(s["fragment_def"], "<=", 8)
    dominant = _threshold_from_text(s["fragment_dominant"], ">=", 0.5)
    threshold = s["observation_threshold"]
    paras = paragraphs(body)
    flags = []
    for p in paras:
        lens = text_metrics.sentence_lengths(p, normalize=True)
        if not lens:
            flags.append(False)
            continue
        rate = sum(1 for x in lens if x <= frag_max) / float(len(lens))
        flags.append(rate >= dominant)
    best = 0
    cur = 0
    for f in flags:
        cur = cur + 1 if f else 0
        best = max(best, cur)
    return {"max_consecutive_dominant": best, "threshold": threshold,
            "flagged": best >= threshold,
            "dominant_paragraphs": sum(1 for f in flags if f),
            "paragraph_count": len(paras)}


def signal_s3(body, cfg):
    """句首二字重复率：max(openers)/sentences，与 slop_profile 同口径。"""
    s = cfg["S3_sentence_start_repetition"]
    threshold = s["observation_threshold"]
    chars = len(slop_profile.PUNCT.sub("", body or ""))
    sents = [x.strip() for x in slop_profile.SENT_SPLIT.split(body or "")
             if x.strip()]
    # 与 slop_profile._feature_map 的 openers 定义逐字一致
    openers = collections.Counter(x[:2] for x in sents if len(x) >= 4)
    n = len(sents)
    if not n:
        return {"opener_rate": 0.0, "flagged": False, "sentence_count": 0,
                "top_opener": "", "threshold": threshold, "note": "无句子"}
    top, cnt = (openers.most_common(1) or [("", 0)])[0]
    rate = round(cnt / float(n), 4)
    return {"opener_rate": rate, "flagged": rate >= threshold,
            "sentence_count": n, "top_opener": top, "top_count": cnt,
            "chars": chars, "threshold": threshold}


def probe_one(path, cfg, beat=""):
    body = read_text(path)
    lengths = text_metrics.sentence_lengths(body, normalize=True)
    if len(lengths) < 4:
        raise ProbeError("句子数 %d < 4，无法计算：%s" % (len(lengths), path))
    s1 = signal_s1(lengths, cfg["signals"])
    s2 = signal_s2(body, cfg["signals"])
    s3 = signal_s3(body, cfg["signals"])
    excited = any(b in (beat or "") for b in EXCITED_BEATS)
    if excited:
        # 情绪峰值的 S1/S2 豁免只影响标记，原始观测值照实保留
        for s in (s1, s2):
            s["emotion_peak_exempted"] = True
            s["flagged"] = False
    else:
        for s in (s1, s2):
            s["emotion_peak_exempted"] = False
    return {"chapter": os.path.basename(path), "beat": beat or "",
            "sentence_count": len(lengths), "S1": s1, "S2": s2, "S3": s3,
            "flagged_any": any(s["flagged"] for s in (s1, s2, s3))}


def build_report(rows, criteria_path, cfg):
    summary = {}
    for key in ("S1", "S2", "S3"):
        summary[key] = {
            "flagged_chapters": sum(1 for r in rows if r[key]["flagged"]),
            "total": len(rows),
        }
    body = {
        "version": "1.0",
        "change_id": "C135-ITER",
        "change": "chapter_rhythm_probe",
        "criteria": os.path.basename(criteria_path),
        "criteria_hash": cfg["criteria_hash"],
        "eol_policy": cfg.get("eol_policy", ""),
        "note": ("只读观测工件；不进 findings/报告/退出码/台账/账单；"
                 "观测阈值不是门禁门槛，升级须另起变更号"),
        "summary": summary,
        "chapters": rows,
    }
    return body


def write_json(path, obj):
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def resolve_chapters(criteria, base_dir):
    sample = criteria["sample"]
    src = sample["chapter_source"]
    tpl = re.sub(r"第00NN章", "第%04d章", src)
    paths = []
    for n in sample["chapter_numbers"]:
        p = tpl % n
        if not os.path.isabs(p):
            p = os.path.join(base_dir, p)
        if not os.path.isfile(p):
            raise ProbeError("样章缺失：%s" % p)
        paths.append(p)
    return paths


def main(argv=None):
    ap = argparse.ArgumentParser(description="章级节奏模式探针（只读诊断）")
    ap.add_argument("--criteria", default=DEFAULT_CRITERIA)
    ap.add_argument("--out", default=os.path.join(HERE, "output",
                                                  "c135_rhythm_probe"))
    ap.add_argument("--beat", default="",
                    help="可选节拍标注；情绪回报/情绪/高潮/爽点/冲突时豁免 S1/S2")
    ap.add_argument("--chapter", action="append", default=[],
                    help="单章文件，可重复；给出时覆盖判据样章列表")
    args = ap.parse_args(argv)
    try:
        criteria_path = args.criteria
        if not os.path.isabs(criteria_path):
            criteria_path = os.path.join(HERE, criteria_path)
        cfg = load_criteria(criteria_path)
        if args.chapter:
            paths = [os.path.abspath(p) if os.path.isabs(p)
                     else os.path.join(HERE, p) for p in args.chapter]
        else:
            paths = resolve_chapters(cfg, HERE)
        rows = [probe_one(p, cfg, args.beat) for p in paths]
    except ProbeError as ex:
        io.open(2, "w", encoding="utf-8", closefd=False).write(
            "[FAIL_CLOSED] %s\n" % ex)
        return 1
    report = build_report(rows, criteria_path, cfg)
    out_dir = args.out if os.path.isabs(args.out) else os.path.join(HERE, args.out)
    report["executed_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    fp = os.path.join(out_dir, "rhythm_probe.json")
    write_json(fp, report)
    io.open(1, "w", encoding="utf-8", closefd=False).write(
        "[章级节奏探针] %d 章 → %s\n" % (len(rows), fp))
    for key in ("S1", "S2", "S3"):
        d = report["summary"][key]
        io.open(1, "w", encoding="utf-8", closefd=False).write(
            "  %s 命中 %d/%d\n" % (key, d["flagged_chapters"], d["total"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
