# -*- coding: utf-8 -*-
"""g_namespace.py — 三套 G 编号的只读消歧视图（C140-ITER，零第三方依赖）

问题：项目里同一个字母 G 被三套互不相干的系统复用——
  1. GE 生成专家（G1—G4，generation.py GUIDES / config.routing_rules.gen_expert）
  2. MG M14 治理关口（G1—G5，c127_five_gate_contract.json）
  3. VG 变更验收门（每个变更号从 G1 重新编号，判据 validity_gates）
另有 G8 从未作为编号出现，命中的 i7-1165G7 是 CPU 型号。

本模块只做「显示层消歧」：给每套编号一个必带前缀的规范写法，并动态从
权威源读取成员，证明三套边界。**不重命名任何生产标识符、不改历史工件、
不接入 run_pipeline 主链、不参与门禁/账单/正文。**
"""
import ast
import io
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
PREFIXES = ("GE", "MG", "VG")


def _read(path):
    with io.open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _load_json(path):
    return json.loads(_read(path))


def ge_members():
    """生成专家：GUIDES 键 ∪ 路由 gen_expert 取值，双源必须相等。"""
    tree = ast.parse(_read(os.path.join(HERE, "generation.py")))
    guides = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "GUIDES" and isinstance(node.value, ast.Dict):
                    guides = [k.value for k in node.value.keys
                              if isinstance(k, ast.Constant) and isinstance(k.value, str)]
    cfg = _load_json(os.path.join(HERE, "config.json"))
    bound = sorted({r.get("gen_expert") for r in cfg.get("routing_rules", [])
                    if r.get("gen_expert")})
    guides = sorted(guides)
    return {
        "source": "generation.py GUIDES ∪ config.routing_rules[].gen_expert",
        "guides_keys": guides,
        "routing_bindings": bound,
        "consistent": guides == bound,
        "members": [{"canonical": "GE" + g[1:], "legacy": g} for g in guides],
    }


def mg_members():
    """M14 治理关口：直接读冻结契约的 gates。只读，不改契约字节。"""
    contract = _load_json(os.path.join(HERE, "c127_five_gate_contract.json"))
    gates = contract.get("gates", [])
    return {
        "source": "c127_five_gate_contract.json gates[].id",
        "criteria_hash_in_contract": contract.get("criteria_hash", ""),
        "members": [{"canonical": "MG" + g["id"][1:], "legacy": g["id"],
                     "name": g.get("name", "")} for g in gates],
    }


def _gate_numbers(path):
    c = _load_json(path)
    # 历史判据字段名不统一：C135/C137 用 validity_gates，C139 用 gates。
    # 两者都读，才算真正覆盖三套；只认裸 G\d+，C140 自身已用 VG-C140-n 写法。
    raw = c.get("validity_gates") or c.get("gates") or {}
    if isinstance(raw, dict):
        keys = list(raw.keys())
    elif isinstance(raw, list):
        keys = [g.get("id", "") if isinstance(g, dict) else str(g) for g in raw]
    else:
        keys = []
    nums = []
    for k in keys:
        if isinstance(k, str) and k.upper().startswith("G") and k[1:].isdigit():
            nums.append(int(k[1:]))
    return sorted(nums)


def vg_members():
    """变更验收门：按变更号分别取判据的门序号，禁止跨判据混用。"""
    files = {
        "C135": "c135_chapter_rhythm_probe_criteria.json",
        "C137": "c137_closure_defect_fix_criteria.json",
        "C139": "c139_expert_generation_consistency_criteria.json",
        "C140": "c140_g_namespace_criteria.json",
    }
    out = {"source": "各变更号判据 validity_gates", "changes": [], "members": []}
    for cid, name in files.items():
        path = os.path.join(HERE, name)
        if not os.path.exists(path):
            continue
        nums = _gate_numbers(path)
        canonical = ["VG-%s-%d" % (cid, n) for n in nums]
        out["changes"].append({"change_id": cid, "file": name,
                               "count": len(nums), "max": max(nums) if nums else 0})
        out["members"].extend(canonical)
    return out


def build_view():
    ge = ge_members()
    mg = mg_members()
    vg = vg_members()
    legacy = {m["legacy"] for m in ge["members"] + mg["members"]}
    overlap = sorted({m["legacy"] for m in ge["members"]} &
                     {m["legacy"] for m in mg["members"]})
    return {
        "change_id": "C140-ITER",
        "purpose": "display-layer disambiguation only; no production rename",
        "namespaces": {
            "GE": {"full_name": "Generation Expert", "zh_name": "生成专家", **ge},
            "MG": {"full_name": "M14 Gate", "zh_name": "M14 治理关口", **mg},
            "VG": {"full_name": "Validity Gate", "zh_name": "变更验收门", **vg},
        },
        "ambiguity": {
            "same_legacy_label_across_namespaces": overlap,
            "note": "GE 与 MG 的 G1—G4 字面重叠，正是歧义根因；规范写法必须带前缀",
        },
        "g8_status": "never_a_namespace_id; i7-1165G7 is a CPU model",
        "hard_boundary": {
            "production_identifiers_renamed": False,
            "historical_artifacts_modified": False,
            "wired_to_main_chain": False,
        },
    }


def render_report(view):
    lines = [
        "# G 编号消歧命名视图（C140-ITER）",
        "",
        "三套编号互不继承；本视图为只读显示层，生产标识符与历史工件均未改动。",
        "",
        "## ① GE 生成专家",
        "",
        "- 权威源：%s" % view["namespaces"]["GE"]["source"],
        "- 双源一致：%s" % view["namespaces"]["GE"]["consistent"],
    ]
    for m in view["namespaces"]["GE"]["members"]:
        lines.append("- `%s`（旧写 `%s`）" % (m["canonical"], m["legacy"]))
    lines += ["", "## ② MG M14 治理关口", "",
              "- 权威源：%s" % view["namespaces"]["MG"]["source"]]
    for m in view["namespaces"]["MG"]["members"]:
        lines.append("- `%s`（旧写 `%s`，%s）" % (m["canonical"], m["legacy"], m["name"]))
    lines += ["", "## ③ VG 变更验收门", "",
              "- 权威源：%s" % view["namespaces"]["VG"]["source"], ""]
    for ch in view["namespaces"]["VG"]["changes"]:
        lines.append("- %s：%d 门（最大 G%d）" % (ch["change_id"], ch["count"], ch["max"]))
    lines += ["", "## 歧义与边界", "",
              "- 跨套重叠旧编号：%s" % ", ".join(view["ambiguity"]["same_legacy_label_across_namespaces"]),
              "- G8：%s" % view["g8_status"],
              "- 生产标识符改名：%s；历史工件改动：%s；接入主链：%s" % (
                  view["hard_boundary"]["production_identifiers_renamed"],
                  view["hard_boundary"]["historical_artifacts_modified"],
                  view["hard_boundary"]["wired_to_main_chain"]),
              "",
              "## 引用规范", "",
              "- 新写文档一律写 `GE1`—`GE4`、`MG1`—`MG5`、`VG-C139-5` 这类全前缀形式。",
              "- 引用历史原文保留原字面，但须就近标注所属命名空间。",
              "- 不回改任何历史章节、判据、报告或工件。",
              ""]
    return "\n".join(lines)


if __name__ == "__main__":
    view = build_view()
    out_dir = os.path.join(HERE, "output", "c140_g_namespace")
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    with io.open(os.path.join(out_dir, "namespace_map.json"), "w",
                 encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(view, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    with io.open(os.path.join(out_dir, "namespace_report.md"), "w",
                 encoding="utf-8", newline="\n") as fh:
        fh.write(render_report(view))
    print("written:", out_dir)
