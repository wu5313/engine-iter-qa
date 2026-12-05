# -*- coding: utf-8 -*-
"""C119 链式重冻辅助：把下游判据的前置报告链接到新生成的上游报告。"""
from __future__ import unicode_literals

import argparse
import copy
import hashlib
import json
import pathlib

import c119_refreeze as rf

ROOT = pathlib.Path(__file__).resolve().parent


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(obj, path):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--downstream", required=True)
    ap.add_argument("--report", required=True)
    args = ap.parse_args()

    ds = ROOT / args.downstream
    report = ROOT / args.report
    obj = load(ds)
    rep = load(report)
    report_sha = hashlib.sha256(report.read_bytes()).hexdigest()
    report_rel = str(report.relative_to(ROOT)).replace("\\", "/")
    criteria_hash = rep.get("criteria_hash", "")

    old_path_values = []
    report_parent = pathlib.PurePosixPath(report_rel).parent
    for parent, key, value in rf.walk(obj):
        if (isinstance(key, str) and isinstance(value, str)
                and (key.endswith("_report_path") or key == "report_path")
                and pathlib.PurePosixPath(value).parent == report_parent):
            old_path_values.append((parent, key, value))

    if not old_path_values:
        raise SystemExit("downstream 中没有匹配的前置报告路径字段")

    prefixes = set()
    for parent, key, value in old_path_values:
        parent[key] = report_rel
        prefixes.add("prerequisite" if key == "report_path"
                     else key[:-len("_report_path")])

    # 找到所有包含 *_report_sha256 / *_criteria_hash 的 dict，按前缀更新。
    for parent, key, value in rf.walk(obj):
        if not isinstance(key, str):
            continue
        if key.endswith("_report_sha256"):
            prefix = key[:-len("_report_sha256")]
            if prefix in prefixes:
                parent[key] = report_sha
        if key.endswith("_criteria_hash"):
            prefix = key[:-len("_criteria_hash")]
            if prefix in prefixes:
                parent[key] = criteria_hash
        if key == "report_sha256" and "prerequisite" in prefixes:
            parent[key] = report_sha
        if key == "required_criteria_hash" and "prerequisite" in prefixes:
            parent[key] = criteria_hash

    if "criteria_hash" in obj:
        obj["criteria_hash"] = rf.criteria_hash(obj)

    old_hash = load(ds).get("criteria_hash", "")
    new_hash = obj.get("criteria_hash", old_hash)
    dump(obj, ds)

    # 传播新 criteria_hash 到其他判据的 64 位引用。
    if old_hash and old_hash != new_hash:
        for p in sorted(ROOT.glob("*_criteria.json")):
            if p == ds:
                continue
            o = load(p)
            changed = rf.propagate_hashes(o, {old_hash: new_hash})
            if changed and "criteria_hash" in o:
                o["criteria_hash"] = rf.criteria_hash(o)
                dump(o, p)

    print(json.dumps({
        "downstream": str(ds.relative_to(ROOT)),
        "report": report_rel,
        "report_sha256": report_sha,
        "criteria_hash": criteria_hash,
        "downstream_new_criteria_hash": new_hash,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
