# -*- coding: utf-8 -*-
r"""节奏 A/B 判据单一真相源（C044，零依赖，不改 C030 冻结门禁）。

背景（C043）：C041/C042 把 `CV_TARGET=0.66`、`CV_SAFE=[0.55,0.78]` 写成
脚本常量，并与 cards_manifest 双重校验。跨题材实测证明 CV 是题材强变量：
言情 CV p50=0.66/0.68，玄幻《绝世武神》=0.77，安全带对玄幻只覆盖 53.8%。
把言情数值硬编码为通用判据会造成题材错配。

第一性原理：
1. 判据的**来源**应与 `style_profile.json` 一致（R5/R7 目标已从画像读取），
   CV 目标没有理由例外——画像字段 `sentence_cv` 已存在，此前仅供诊断。
2. 判据必须**运行前锁定**：每次实验从画像取当前值，立刻快照写入该次
   manifest；运行时校验脚本判据与快照一致，漂移 fail-closed。
   这样既项目化，又不破坏「运行前写死、不事后改判据」的纪律。
3. 画像缺失/字段非法不得静默回退到硬编码常量——那等于取消项目化。
4. `P25_BAND` 跨题材稳健（三部 p50=12.00—13.00），保留为通用默认值；
   `gain_min` 提高到 0.04，超过同题材跨作品差异上界（mean 差 0.033）。

历史脚本 `c041_paired_ab.py` / `c042_paired_ab.py` 与其 manifest 保持原样，
作为已裁决实验的记录，不被本模块追溯修改；本模块面向后续实验。
"""
from __future__ import unicode_literals

import io
import json
import os

PROFILE_NAME = "style_profile.json"
CRITERIA_SOURCE = "style_profile.sentence_cv"

# 默认值：P25 跨题材稳健；gain_min 超过同题材跨作品差异上界 0.033。
GAIN_MIN_DEFAULT = 0.04
P25_BAND_DEFAULT = (12.0, 16.0)
_QUANTILES = ("p05", "p25", "p50", "p75", "p95")


class CriteriaError(Exception):
    """fail-closed：画像缺失、字段非法或判据快照漂移。"""
    pass


def load(ledger_dir, gain_min=None, p25_band=None):
    """从项目画像读取 CV 判据；任何缺失/非法都抛 CriteriaError。

    返回可直接写入 manifest.criteria 的判据字典（不含内部路径字段）。
    """
    if not ledger_dir:
        raise CriteriaError("未提供台账目录，无法读取 %s" % PROFILE_NAME)
    fp = os.path.join(ledger_dir, PROFILE_NAME)
    if not os.path.isfile(fp):
        raise CriteriaError("画像缺失：%s（拒绝回退到硬编码常量）" % fp)
    try:
        with io.open(fp, encoding="utf-8-sig") as f:
            profile = json.load(f)
    except (OSError, ValueError) as ex:
        raise CriteriaError("画像解析失败：%s" % ex)
    if not isinstance(profile, dict):
        raise CriteriaError("画像不是 JSON 对象")

    sc = profile.get("sentence_cv")
    if not isinstance(sc, dict):
        raise CriteriaError("画像缺 sentence_cv，CV 判据未启用")
    vals = {}
    for key in _QUANTILES:
        raw = sc.get(key)
        try:
            vals[key] = float(raw)
        except (TypeError, ValueError):
            raise CriteriaError("sentence_cv.%s 非法：%r" % (key, raw))
        if not (0 < vals[key] < 2):
            raise CriteriaError("sentence_cv.%s 越界：%s" % (key, vals[key]))
    if not (vals["p05"] < vals["p25"] < vals["p50"] <
            vals["p75"] < vals["p95"]):
        raise CriteriaError("sentence_cv 分位非严格递增：%s" % vals)

    if gain_min is None:
        gain_min = GAIN_MIN_DEFAULT
    try:
        gain_min = float(gain_min)
    except (TypeError, ValueError):
        raise CriteriaError("gain_min 非法：%r" % gain_min)
    if not (0 < gain_min < 1):
        raise CriteriaError("gain_min 越界：%s" % gain_min)

    band = p25_band if p25_band is not None else P25_BAND_DEFAULT
    try:
        p_lo, p_hi = float(band[0]), float(band[1])
    except (TypeError, ValueError, IndexError):
        raise CriteriaError("p25_band 非法：%r" % band)
    if not (0 < p_lo < p_hi):
        raise CriteriaError("p25_band 越界：%s" % (band,))

    return {
        "source": CRITERIA_SOURCE,
        "profile_source": profile.get("source", ""),
        "cv_target": vals["p50"],
        "cv_band": [vals["p25"], vals["p75"]],
        "cv_safe": [vals["p05"], vals["p95"]],
        "cv_gain_min": gain_min,
        "p25_band": [p_lo, p_hi],
        "note": sc.get("_note", ""),
    }


def snapshot(criteria, base=None):
    """把当前判据快照写入 manifest.criteria；返回新 dict，不改入参。"""
    out = dict(base or {})
    for key in ("source", "profile_source", "cv_target", "cv_band",
                "cv_safe", "cv_gain_min", "p25_band", "note"):
        if key in criteria:
            out[key] = criteria[key]
    return out


def verify(manifest_criteria, criteria):
    """运行前校验：manifest 快照必须与当前判据一致；漂移抛 CriteriaError。"""
    if not isinstance(manifest_criteria, dict):
        raise CriteriaError("manifest 缺 criteria 对象")
    for key in ("cv_target", "cv_band", "cv_safe", "cv_gain_min", "p25_band"):
        want, got = criteria.get(key), manifest_criteria.get(key)
        if isinstance(want, list):
            ok = isinstance(got, list) and len(got) == len(want) and \
                all(abs(float(a) - float(b)) < 1e-9 for a, b in zip(want, got))
        else:
            try:
                ok = abs(float(want) - float(got)) < 1e-9
            except (TypeError, ValueError):
                ok = False
        if not ok:
            raise CriteriaError("判据漂移 %s：manifest=%r，画像=%r"
                                % (key, got, want))
    src = manifest_criteria.get("source")
    if src and src != criteria.get("source"):
        raise CriteriaError("判据来源漂移：manifest=%r，当前=%r"
                            % (src, criteria.get("source")))
    return True


def describe(criteria):
    """可读描述，防静默覆盖。"""
    return ("节奏判据：来源=%s | CV目标=%s | 带=%s | 安全=%s | "
            "gain_min=%s | P25带=%s"
            % (criteria.get("source"), criteria.get("cv_target"),
               criteria.get("cv_band"), criteria.get("cv_safe"),
               criteria.get("cv_gain_min"), criteria.get("p25_band")))


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--gain-min", type=float, default=None)
    args = ap.parse_args()
    crit = load(args.ledger_dir, gain_min=args.gain_min)
    print(describe(crit))


if __name__ == "__main__":
    main()
