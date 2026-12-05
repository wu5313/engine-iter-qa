# -*- coding: utf-8 -*-
"""c091_xuanhuan_import.py — 玄幻专用正式画像落盘（C091-ITER）。

复用 C090 已通过的统计源；新增 init_data 项锁 width=0.95、cv_hard>=0.45。
不改 C087—C090 判据与失败证据，不调用模型。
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

DEFAULT_CRITERIA = os.path.join(HERE, "c091_xuanhuan_import_criteria.json")
XUAN_ITEM = "sentence_rhythm_by_chapter_type_xuanhuan"
WEB_ITEM = "webnovel_reference"


class C091Error(Exception):
    pass


def load_criteria(path=DEFAULT_CRITERIA):
    data = tlg.load_criteria(path)
    if data.get("change_id") != "C091-ITER":
        raise C091Error("判据变更号非法")
    if data["scope"]["target_project"] == data["scope"]["no_touch_project"]:
        raise C091Error("目标项目与禁触项目相同，拒绝运行")
    if data["imports"].get("rules_hash") != init_data.rules_hash(XUAN_ITEM):
        raise C091Error("C091 规则哈希漂移")
    if data["imports"]["xuanhuan_item"]["name"] != XUAN_ITEM:
        raise C091Error("玄幻正式画像项名非法")
    for cid in ("C087-ITER", "C088-ITER", "C089-ITER", "C090-ITER"):
        if cid not in data["scope"].get("supersedes", []):
            raise C091Error("未声明承接 %s" % cid)
    return data


def verify_inputs(criteria):
    lock = criteria["locked_inputs"]
    out = {}
    for key, path_key, hash_key in (
            ("report", "c090_report", "c090_report_sha256"),
            ("webnovel_reference", "webnovel_reference_source",
             "webnovel_reference_source_sha256"),
            ("rhythm", "rhythm_source", "rhythm_source_sha256")):
        path = lock[path_key]
        if not os.path.isfile(path):
            raise C091Error("锁定输入不存在：%s" % path)
        digest = c087._sha256_file(path)
        if digest != lock[hash_key]:
            raise C091Error("%s SHA256 漂移：%s" % (key, digest))
        out[key] = {"path": path, "sha256": digest}
    return out


def run(criteria_path=DEFAULT_CRITERIA, dry_run=False):
    criteria = load_criteria(criteria_path)
    inputs = verify_inputs(criteria)
    proj, led = c088.update_project(criteria)
    result = {
        "criteria_hash": criteria["criteria_hash"],
        "rules_hash": criteria["imports"]["rules_hash"],
        "inputs": inputs,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "dry_run": bool(dry_run),
    }
    if not dry_run:
        r1 = init_data.import_item(
            proj, WEB_ITEM, inputs["webnovel_reference"]["path"], confirm=True,
            force=bool(criteria["imports"]["webnovel_reference"]["force_replace"]),
            note=criteria["imports"]["webnovel_reference"]["note"])
        r2 = init_data.import_item(
            proj, XUAN_ITEM, inputs["rhythm"]["path"], confirm=True,
            force=bool(criteria["imports"]["xuanhuan_item"]["force_replace"]),
            note=criteria["imports"]["xuanhuan_item"]["note"])
        formal = init_data._formal_path(proj, XUAN_ITEM)
        result["imports"] = {"webnovel_reference": r1, "xuanhuan_item": r2}
        result["status"] = [r for r in init_data.status(proj)
                            if r["item"] in (WEB_ITEM, XUAN_ITEM)]
        result["isolation"] = init_data.isolation(proj)
        result["formal_sha256"] = c087._sha256_file(formal)
        result["loaders"] = {
            "xuanhuan": bool(srp.load_xuanhuan(led)),
            "summary": bool(srp.load(led)),
            "corpus": bool(srp.load_corpus(led)),
        }
    report = criteria["products"]["report"]
    os.makedirs(os.path.dirname(report), exist_ok=True)
    with io.open(report, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    result["report"] = report
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--criteria", default=DEFAULT_CRITERIA)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    try:
        print(json.dumps(run(args.criteria, args.dry_run),
                         ensure_ascii=False, indent=2))
    except (C091Error, tlg.GuideError, ValueError, OSError) as exc:
        print("C091-ITER 失败：%s" % exc, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
