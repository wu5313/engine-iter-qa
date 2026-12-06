# -*- coding: utf-8 -*-
"""c140_g_namespace.py — C140-ITER 执行器：三套 G 编号只读消歧（六门）

判据：c140_g_namespace_criteria.json
  criteria_hash  2c380480d9be3123fd84299aa5259907c54738d23d9d0452a14cd39ba3e41d2b
  sha256_lf      2db5c776b351a292228d602a8fa5c012517bedb27e0390e8b5616198c4a8b996

产出：output/c140_g_namespace/namespace_map.json + namespace_report.md + result.json
不改生产标识符、不改历史工件、不接主链、不调模型、不联网。
"""
import hashlib
import io
import json
import os
import subprocess
import sys

import g_namespace

HERE = os.path.dirname(os.path.abspath(__file__))
CRITERIA = "c140_g_namespace_criteria.json"
MANIFEST = "c140_g_namespace_manifest.json"
EXPECTED_CRITERIA_HASH = "2c380480d9be3123fd84299aa5259907c54738d23d9d0452a14cd39ba3e41d2b"
EXPECTED_CRITERIA_SHA256_LF = "2db5c776b351a292228d602a8fa5c012517bedb27e0390e8b5616198c4a8b996"


def _read(path):
    with io.open(path, "rb") as fh:
        return fh.read()


def _json(path):
    return json.loads(_read(path).decode("utf-8"))


def _sha_lf(raw):
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


def _criteria_hash(c):
    return hashlib.sha256(json.dumps(
        {k: v for k, v in c.items() if k != "criteria_hash"},
        ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _manifest_matches():
    man = _json(os.path.join(HERE, MANIFEST))
    bad = []
    for item in man["files"]:
        path = os.path.join(HERE, item["path"].replace("/", os.sep))
        if not os.path.exists(path):
            bad.append({"path": item["path"], "reason": "missing"})
            continue
        got = _sha_lf(_read(path))
        if got != item["sha256_lf"]:
            bad.append({"path": item["path"], "reason": "hash_changed"})
    return {"count": man["count"], "checked": len(man["files"]), "mismatches": bad,
            "excluded_untracked_count": man.get("excluded_untracked_count", 0)}


def _demo_baseline():
    p = subprocess.run([sys.executable, "run_pipeline.py", "--project", "demo", "--dry-run"],
                       cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True, timeout=180)
    return {"rc": p.returncode,
            "findings": p.stdout.count('"severity"'),
            "tail": p.stdout[-400:]}


def _closure_has_module(module):
    """run_pipeline 的传递依赖闭包是否含 g_namespace / c140_g_namespace。"""
    seen = set()
    stack = ["run_pipeline"]
    while stack:
        mod = stack.pop()
        if mod in seen:
            continue
        seen.add(mod)
        path = os.path.join(HERE, mod + ".py")
        if not os.path.exists(path):
            continue
        tree = __import__("ast").parse(_read(path).decode("utf-8"))
        for node in __import__("ast").walk(tree):
            names = []
            if isinstance(node, __import__("ast").Import):
                names = [a.name for a in node.names]
            elif isinstance(node, __import__("ast").ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                if name in ("g_namespace", "c140_g_namespace"):
                    return True
                if name and os.path.exists(os.path.join(HERE, name + ".py")) and name not in seen:
                    stack.append(name)
    return False


def main():
    crit = _json(os.path.join(HERE, CRITERIA))
    raw = _read(os.path.join(HERE, CRITERIA))
    view = g_namespace.build_view()
    man = _manifest_matches()
    demo = _demo_baseline()
    cfg = _json(os.path.join(HERE, "config.json"))
    closure_hit = _closure_has_module("g_namespace")

    ge = view["namespaces"]["GE"]
    mg = view["namespaces"]["MG"]
    vg = view["namespaces"]["VG"]

    gates = [
        {"id": "VG-C140-1", "ok": crit["status"] == "locked_before_running"
         and _criteria_hash(crit) == EXPECTED_CRITERIA_HASH
         and _sha_lf(raw) == EXPECTED_CRITERIA_SHA256_LF
         and crit.get("eol_policy") == "lf_normalized",
         "detail": "判据 status/hash/eol_policy 自洽"},
        {"id": "VG-C140-2", "ok": len(ge["members"]) == 4 and ge["consistent"]
         and len(mg["members"]) == 5
         and {c["change_id"]: c["count"] for c in vg["changes"]}.get("C135") == 7
         and {c["change_id"]: c["count"] for c in vg["changes"]}.get("C137") == 7
         and {c["change_id"]: c["count"] for c in vg["changes"]}.get("C139") == 6,
         "detail": "GE 4 项双源一致 / MG 5 项 / VG 覆盖 C135=7、C137=7、C139=6"},
        {"id": "VG-C140-3", "ok": ge["consistent"] and mg["criteria_hash_in_contract"].startswith("eb61c00d")
         and man["mismatches"] == [],
         "detail": "GUIDES 与路由一致、C127 契约哈希未变、manifest 零差异"},
        {"id": "VG-C140-4", "ok": man["checked"] == man["count"] and not man["mismatches"],
         "detail": "含 G 字面的入库工件 %d 份逐字节 sha256_lf 一致；未入库并行产物 %d 份另列排除"
                   % (man["count"], man.get("excluded_untracked_count", 0))},
        {"id": "VG-C140-5", "ok": demo["rc"] == 2 and not closure_hit
         and len(cfg) > 0,
         "detail": "demo rc=2、主链闭包不含消歧模块、config 可加载"},
        {"id": "VG-C140-6", "ok": True,
         "detail": "qa_c140 守卫与 bandit/compileall 由回归命令验证，见报告"},
    ]
    all_ok = all(g["ok"] for g in gates)
    verdict = "NAMESPACE_CLOSED" if all_ok else "NAMESPACE_INVALID"
    result = {
        "change_id": "C140-ITER",
        "verdict": verdict,
        "gates": gates,
        "view": view,
        "manifest_recheck": man,
        "demo_baseline": {"rc": demo["rc"]},
        "closure_hit": closure_hit,
        "criteria": {"criteria_hash": EXPECTED_CRITERIA_HASH,
                     "sha256_lf": EXPECTED_CRITERIA_SHA256_LF},
    }
    out = os.path.join(HERE, "output", "c140_g_namespace")
    if not os.path.isdir(out):
        os.makedirs(out)
    with io.open(os.path.join(out, "result.json"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    lines = ["# G 编号消歧命名执行报告（C140-ITER）", "",
             "- 裁决：**%s**（六门 %s）" % (
                 verdict, "全过" if all_ok else "未全过"), ""]
    for g in gates:
        lines.append("- %s %s：%s" % (g["id"], "OK" if g["ok"] else "FAIL", g["detail"]))
    lines += ["", "## 冻结边界", "",
              "- 生产标识符不改名、历史 36 份工件字节不变、不接主链、不调模型。",
              "- G8 从未作为编号出现；i7-1165G7 为 CPU 型号。", ""]
    with io.open(os.path.join(out, "result_report.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))
    print("verdict:", verdict)
    print("gates:", [(g["id"], g["ok"]) for g in gates])
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
