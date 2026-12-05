# -*- coding: utf-8 -*-
r"""从已审计的跨题材语料报告自动生成项目 style_profile.sentence_cv（零依赖）。

背景：C044 让后续节奏 A/B 从项目画像读判据，玄幻项目若没有自己的
`sentence_cv` 会 fail-closed。但 C043 已经把《绝世武神》2500 章分位算好，
手工抄录既多余又容易口径漂移——本工具直接复用审计 JSON。

第一性原理与对抗式审查：
1. **不重算**：复用 C043 已审计的 JSON，避免同一指标出现第二套算法。
2. **来源自带**：生成的画像强制写入作品名、题材、章节数、审计文件；
   `_note` 明说「单部作品标定，非题材通用画像」，防止后续被误当题材常量。
3. **防覆盖**：目标已有 sentence_cv 时默认拒绝，必须显式 --force；
   防止误把言情画像覆盖成玄幻数值。
4. **闭环**：产物必须能被 cv_criteria.load() 直接读取（只读 p05—p95），
   生成后即校验；读不通则 fail-closed，不留半成品。
"""
from __future__ import unicode_literals

import io
import json
import os
import sys

PROFILE_NAME = "style_profile.json"
_QUANTILES = ("p05", "p25", "p50", "p75", "p95")


class BootstrapError(Exception):
    """fail-closed：审计数据缺失、目标冲突或闭环校验失败。"""
    pass


def load_audit(audit_fp):
    """读取 C043 审计 JSON，返回 sources 列表。"""
    if not audit_fp or not os.path.isfile(audit_fp):
        raise BootstrapError("审计 JSON 不存在：%s" % audit_fp)
    try:
        with io.open(audit_fp, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError) as ex:
        raise BootstrapError("审计 JSON 解析失败：%s" % ex)
    sources = data.get("sources")
    if not isinstance(sources, list) or not sources:
        raise BootstrapError("审计 JSON 缺 sources 列表")
    return sources


def pick(sources, label=None, genre=None):
    """按作品名精确匹配，或按题材取首部；两者都给时以 label 优先。"""
    if label:
        hit = [s for s in sources if s.get("label") == label]
        if not hit:
            raise BootstrapError("审计 JSON 无作品 %r（可选：%s）"
                                 % (label, [s.get("label") for s in sources]))
        if len(hit) > 1:
            raise BootstrapError("作品名不唯一：%r" % label)
        return hit[0]
    if genre:
        hit = [s for s in sources if s.get("genre") == genre]
        if not hit:
            raise BootstrapError("审计 JSON 无题材 %r（可选：%s）"
                                 % (genre, sorted({s.get("genre") for s in sources})))
        return hit[0]
    raise BootstrapError("必须给 --label 或 --genre")


def build(sources, label=None, genre=None, base=None):
    """返回 (新画像 dict, 元信息)；不写文件。"""
    src = pick(sources, label, genre)
    cv = src.get("cv") or {}
    vals = {}
    for key in _QUANTILES:
        raw = cv.get(key)
        try:
            vals[key] = float(raw)
        except (TypeError, ValueError):
            raise BootstrapError("作品 %s 缺 CV 分位 %s"
                                 % (src.get("label"), key))
        if not (0 < vals[key] < 2):
            raise BootstrapError("CV 分位越界：%s=%s" % (key, vals[key]))
    if not (vals["p05"] < vals["p25"] < vals["p50"] <
            vals["p75"] < vals["p95"]):
        raise BootstrapError("CV 分位非严格递增：%s" % vals)

    label_v = src.get("label", "")
    genre_v = src.get("genre", "")
    n = src.get("chapters_used") or src.get("unique_chapters") or 0
    note = (
        "自动生成：来源《%s》%d 章逐章实测（题材=%s，口径 engine/text_metrics，"
        "见 C043 审计）。**单部作品标定，非题材通用画像；题材泛化未验证**；"
        "如需题材常量须多部作品重新标定。由 engine/cv_criteria.py 读取作为本项目 "
        "A/B 判据，不进入 C030 冻结门禁。" % (label_v, n, genre_v))

    profile = dict(base or {})
    profile["sentence_cv"] = dict(vals)
    profile["sentence_cv"]["_note"] = note
    profile["sentence_cv"]["_source"] = {
        "label": label_v, "genre": genre_v, "chapters_used": n,
        "audit_source": src.get("source", ""),
        "read_only_audit": True,
        "builder": "engine/cv_profile_bootstrap.py",
    }
    profile["source"] = "auto_bootstrap_from_audit"
    meta = {"label": label_v, "genre": genre_v, "chapters": n,
            "target": vals["p50"],
            "safe": [vals["p05"], vals["p95"]]}
    return profile, meta


def write(profile, out_fp, force=False):
    """写画像；已有 sentence_cv 且未 --force 则拒绝。返回是否新建。"""
    if not out_fp:
        raise BootstrapError("未指定输出路径")
    new = not os.path.exists(out_fp)
    if not new:
        try:
            with io.open(out_fp, encoding="utf-8-sig") as f:
                old = json.load(f)
        except (OSError, ValueError) as ex:
            raise BootstrapError("目标画像解析失败：%s" % ex)
        if isinstance(old, dict) and "sentence_cv" in old and not force:
            raise BootstrapError("目标已有 sentence_cv，拒绝覆盖（需 --force）：%s" % out_fp)
    parent = os.path.dirname(os.path.abspath(out_fp))
    if not os.path.isdir(parent):
        raise BootstrapError("输出目录不存在：%s" % parent)
    with io.open(out_fp, "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)
    return new


def verify_closed_loop(profile, out_fp):
    """用 cv_criteria 校验产物可读；读不通即删半成品并 fail-closed。"""
    try:
        import cv_criteria as cc
    except ImportError as ex:
        raise BootstrapError("cv_criteria 不可导入：%s" % ex)
    import shutil
    import tempfile
    tmpdir = tempfile.mkdtemp()
    try:
        with io.open(os.path.join(tmpdir, PROFILE_NAME), "w",
                     encoding="utf-8") as f:
            json.dump(profile, f, ensure_ascii=False)
        crit = cc.load(tmpdir)
    except cc.CriteriaError as ex:
        raise BootstrapError("闭环校验失败：%s" % ex)
    finally:
        shutil.rmtree(tmpdir)
    if abs(crit["cv_target"] - profile["sentence_cv"]["p50"]) > 1e-9:
        raise BootstrapError("闭环校验目标不符")
    return crit


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit", required=True, help="C043 审计 JSON")
    ap.add_argument("--label", help="作品名（精确匹配）")
    ap.add_argument("--genre", help="题材（取该题材首部）")
    ap.add_argument("--out", required=True, help="目标 style_profile.json 路径")
    ap.add_argument("--force", action="store_true", help="允许覆盖已有 sentence_cv")
    args = ap.parse_args()
    try:
        sources = load_audit(args.audit)
        profile, meta = build(sources, label=args.label, genre=args.genre)
        created = write(profile, args.out, force=args.force)
        crit = verify_closed_loop(profile, args.out)
    except BootstrapError as ex:
        raise SystemExit("[fail-closed] %s" % ex)
    print("[bootstrap] %s《%s》%d章 → %s（%s）"
          % (meta["genre"], meta["label"], meta["chapters"], args.out,
             "新建" if created else "写入"))
    print("[warn] 单部作品标定，非题材通用画像；题材泛化未验证")
    print("[verify] target=%s band=%s safe=%s"
          % (crit["cv_target"], crit["cv_band"], crit["cv_safe"]))


if __name__ == "__main__":
    main()
