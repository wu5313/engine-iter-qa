# -*- coding: utf-8 -*-
"""C119-ITER 原地全量重冻执行器（零依赖）。

按运行前冻结的 c119_inplace_refreeze_criteria.json：
  1) 真正以 D:/ 开头的路径值改相对路径；
  2) retries=0 改 3；
  3) 重算 criteria_hash 并传播链式 64 位哈希引用；
  4) 传播脚本内嵌 EXPECTED_CRITERIA_SHA256；
  5) 14 个实验脚本裸 urlopen 改 safe_url.safe_urlopen（llm.py nosec 调用不动）。

默认 dry-run；--apply 才写盘。
"""
from __future__ import unicode_literals

import argparse
import copy
import hashlib
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent
CRITERIA = ROOT / "c119_inplace_refreeze_criteria.json"
EXPECTED_HASH = "73464c466c067bfd9f401fa8068c1de8656083d4314a994ca6becec127a571ea"
HEX64 = re.compile(r"^[0-9a-f]{64}$")
DRIVE_RE = re.compile(r"^D:/")

URLOPEN_RE = re.compile(r"urllib\.request\.urlopen\(")
URLOPEN_FILES = [
    "c072_output_format_diagnosis.py",
    "c073_nothink_diagnosis.py",
    "c074_nothink_length_guide.py",
    "c075_nothink_nobias_baseline.py",
    "c076_minicpm5_bias_ab.py",
    "c077_determinism_gate.py",
    "c078_prompt_ab.py",
    "c079_bias_ab.py",
    "c082_paragraph_bias_ab.py",
    "c092_human_corpus_ab.py",
    "c093_profile_schema_fix.py",
    "c094_anchor_prompt.py",
    "_install_minicpm5_ollama.py",
    "_c083_runtime/tools/download_nanbeige.py",
]


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def criteria_hash(obj):
    d = copy.deepcopy(obj)
    d.pop("criteria_hash", None)
    d.pop("superseded_by", None)
    return hashlib.sha256(
        json.dumps(d, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def rewrite_path(value):
    if not isinstance(value, str) or not DRIVE_RE.match(value):
        return value
    if value.startswith("D:/MoE-AI/engine_iter/"):
        return value[len("D:/MoE-AI/engine_iter/"):]
    if value.startswith("D:/MoE-AI/"):
        return "../" + value[len("D:/MoE-AI/"):]
    return value


def walk(obj, key=None):
    """递归生成器：(父对象, key, value)。"""
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            yield obj, k, v
            for item in walk(v, k):
                yield item
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield obj, i, v
            for item in walk(v, key):
                yield item


def base_rewrite(obj):
    changed = 0
    for parent, key, value in walk(obj):
        if isinstance(value, str) and DRIVE_RE.match(value):
            new = rewrite_path(value)
            if new != value:
                parent[key] = new
                changed += 1
        if key == "retries" and value == 0:
            parent[key] = 3
            changed += 1
    return changed


def propagate_hashes(obj, old_to_new):
    changed = 0
    for parent, key, value in walk(obj):
        if isinstance(value, str) and HEX64.match(value) and value in old_to_new:
            new = old_to_new[value]
            if new != value:
                parent[key] = new
                changed += 1
    return changed


def load_criteria():
    files = sorted(ROOT.glob("*_criteria.json"))
    data = []
    for p in files:
        raw = p.read_bytes()
        obj = json.loads(raw.decode("utf-8"))
        data.append({
            "path": p,
            "old_raw": sha_bytes(raw),
            "old_hash": obj.get("criteria_hash", ""),
            "obj": obj,
            "base_changed": 0,
        })
    return data


def run(apply):
    c = json.loads(CRITERIA.read_text(encoding="utf-8"))
    if sha_bytes(CRITERIA.read_bytes()) != EXPECTED_HASH:
        raise SystemExit("criteria_hash drift; abort")
    if c.get("status") != "locked_before_running":
        raise SystemExit("criteria not locked; abort")

    items = load_criteria()
    for it in items:
        it["base_changed"] = base_rewrite(it["obj"])
        it["semantic_changed"] = it["base_changed"] > 0
        if "criteria_hash" in it["obj"]:
            it["obj"]["criteria_hash"] = criteria_hash(it["obj"])

    old_to_new = {
        it["old_hash"]: it["obj"].get("criteria_hash", it["old_hash"])
        for it in items if it["old_hash"]
    }

    # 链式传播到稳定：每轮先替换旧哈希引用，再重算自身 criteria_hash。
    rounds = 0
    while rounds < 12:
        ref_changed = 0
        for it in items:
            changed = propagate_hashes(it["obj"], old_to_new)
            ref_changed += changed
            if changed:
                it["semantic_changed"] = True
            if "criteria_hash" in it["obj"]:
                new = criteria_hash(it["obj"])
                if new != it["obj"]["criteria_hash"]:
                    it["obj"]["criteria_hash"] = new
                    if it["old_hash"]:
                        old_to_new[it["old_hash"]] = new
        rounds += 1
        if ref_changed == 0:
            break

    updates = []
    for it in items:
        new_raw_bytes = (json.dumps(it["obj"], ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        new_raw = sha_bytes(new_raw_bytes)
        if it.get("semantic_changed") and new_raw != it["old_raw"]:
            updates.append((it, new_raw_bytes, new_raw))
    raw_map = {it["old_raw"]: new_raw for it, _, new_raw in updates}

    py_updates = []
    for p in sorted(ROOT.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        text = p.read_text(encoding="utf-8")
        new_text = text
        for old, new in raw_map.items():
            new_text = new_text.replace(old, new)
        if new_text != text:
            py_updates.append((p, new_text))

    urlopen_updates = []
    for rel in URLOPEN_FILES:
        p = ROOT / rel
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8")
        new_text = URLOPEN_RE.sub("safe_url.safe_urlopen(", text)
        if new_text != text and "import safe_url" not in new_text:
            lines = new_text.splitlines()
            insert = 0
            for i, line in enumerate(lines):
                if line.startswith("import ") or line.startswith("from "):
                    insert = i + 1
            lines.insert(insert, "import safe_url")
            new_text = "\n".join(lines) + ("\n" if text.endswith("\n") else "")
        if new_text != text:
            urlopen_updates.append((p, new_text))

    result = {
        "criteria_files_changed": len(updates),
        "base_field_changes": sum(it["base_changed"] for it in items),
        "hash_propagation_rounds": rounds,
        "py_hash_constants_changed": len(py_updates),
        "urlopen_files_changed": len(urlopen_updates),
        "old_to_new_criteria_hashes": len(old_to_new),
        "apply": bool(apply),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))

    if apply:
        for it, data, _ in updates:
            it["path"].write_bytes(data)
        for p, text in py_updates:
            p.write_text(text, encoding="utf-8")
        for p, text in urlopen_updates:
            p.write_text(text, encoding="utf-8")
        print("APPLIED")
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    run(args.apply)


if __name__ == "__main__":
    main()
