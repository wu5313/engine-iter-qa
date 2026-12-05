# -*- coding: utf-8 -*-
"""C119 回滚执行器：尽力恢复 C119 前的判据/脚本状态（零依赖）。

无 Git 快照可用；本脚本按 C119 的确定性变换做逆向：
  - safe_url.safe_urlopen -> urllib.request.urlopen，移除新增 import safe_url
  - retries 3 -> 0（仅 C119 判据锁定的 17 份）
  - ../ 路径 -> D:/MoE-AI/...；engine_iter 内部前缀 -> D:/MoE-AI/engine_iter/...
  - 重算 criteria_hash 并传播链式引用与内嵌原始文件哈希
"""
from __future__ import unicode_literals

import argparse
import copy
import hashlib
import json
import pathlib

import c119_refreeze as rf

ROOT = pathlib.Path(__file__).resolve().parent
RETRIES_FILES = {
    "c071_token_length_guide_criteria.json",
    "c072_output_format_diagnosis_criteria.json",
    "c073_nothink_diagnosis_criteria.json",
    "c074_nothink_length_guide_criteria.json",
    "c075_nothink_nobias_baseline_criteria.json",
    "c076_minicpm5_bias_ab_criteria.json",
    "c077_determinism_gate_criteria.json",
    "c078_prompt_ab_criteria.json",
    "c079_bias_ab_criteria.json",
    "c082_paragraph_bias_ab_criteria.json",
    "c084_qwen25_gate_criteria.json",
    "c083_nanbeige42_3b_criteria.json",
    "c085_qwen25_ab_criteria.json",
    "c094_anchor_prompt_criteria.json",
    "c093_profile_schema_fix_criteria.json",
    "c092_human_corpus_ab_criteria.json",
    "token_length_guide_criteria.json",
}
INTERNAL_PREFIXES = (
    "_c071_runtime/", "_c083_runtime/", "_c084_runtime/",
    "output/", "demo/", "uat/",
)


def rev_path(value):
    if not isinstance(value, str):
        return value
    if value.startswith("../"):
        return "D:/MoE-AI/" + value[3:]
    for prefix in INTERNAL_PREFIXES:
        if value.startswith(prefix):
            return "D:/MoE-AI/engine_iter/" + value
    return value


def reverse_obj(obj, name):
    changed = 0
    for parent, key, value in rf.walk(obj):
        if isinstance(value, str):
            new = rev_path(value)
            if new != value:
                parent[key] = new
                changed += 1
        if key == "retries" and value == 3 and name in RETRIES_FILES:
            parent[key] = 0
            changed += 1
    return changed


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    items = []
    for p in sorted(ROOT.glob("*_criteria.json")):
        raw = p.read_bytes()
        obj = json.loads(raw.decode("utf-8"))
        old_hash = obj.get("criteria_hash", "")
        changed = reverse_obj(obj, p.name)
        if "criteria_hash" in obj:
            obj["criteria_hash"] = rf.criteria_hash(obj)
        items.append({"path": p, "old_raw": rf.sha_bytes(raw),
                      "old_hash": old_hash, "obj": obj,
                      "semantic_changed": changed > 0})

    hmap = {it["old_hash"]: it["obj"].get("criteria_hash", it["old_hash"])
            for it in items if it["old_hash"]}
    for _ in range(12):
        n = 0
        for it in items:
            n += rf.propagate_hashes(it["obj"], hmap)
            if "criteria_hash" in it["obj"]:
                new = rf.criteria_hash(it["obj"])
                if new != it["obj"]["criteria_hash"]:
                    it["obj"]["criteria_hash"] = new
                    if it["old_hash"]:
                        hmap[it["old_hash"]] = new
        if n == 0:
            break

    updates = []
    for it in items:
        data = (json.dumps(it["obj"], ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        if it["semantic_changed"] and rf.sha_bytes(data) != it["old_raw"]:
            updates.append((it, data))
    raw_map = {it["old_raw"]: rf.sha_bytes(data) for it, data in updates}

    py_updates = []
    for p in sorted(ROOT.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        text = p.read_text(encoding="utf-8")
        new = text
        for old, fresh in raw_map.items():
            new = new.replace(old, fresh)
        if new != text:
            py_updates.append((p, new))

    urlopen_updates = []
    for rel in rf.URLOPEN_FILES:
        p = ROOT / rel
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8")
        new = text.replace("safe_url.safe_urlopen(", "urllib.request.urlopen(")
        if new != text:
            new = "\n".join(line for line in new.splitlines()
                            if line.strip() != "import safe_url")
            if text.endswith("\n"):
                new += "\n"
            urlopen_updates.append((p, new))

    print(json.dumps({
        "criteria_files_reverted": len(updates),
        "py_hash_constants_reverted": len(py_updates),
        "urlopen_files_reverted": len(urlopen_updates),
        "apply": bool(args.apply),
    }, ensure_ascii=False, indent=2))

    if args.apply:
        for it, data in updates:
            it["path"].write_bytes(data)
        for p, text in py_updates:
            p.write_text(text, encoding="utf-8")
        for p, text in urlopen_updates:
            p.write_text(text, encoding="utf-8")
        print("ROLLED_BACK")


if __name__ == "__main__":
    main()
