# -*- coding: utf-8 -*-
"""C135-ITER：四类闭环缺陷只读审计。

1. 有键无实现：config.json 的键是否存在真实代码消费点（复用 config_check 的 AST 口径）
2. 有实现无键：生产闭包内读的配置键是否在 config.json 声明（按接收器来源分类）
3. 规则空转：17 组路由规则结构校验 + 33 包语料零命中
4. 参数无法传递：CLI 参数实际消费 + k8_config.load() 输出键实际消费

**只读**：不改 config.json、不改规则、不改引擎、不回写正文。
门槛只约束「审计是否完整」，不约束「必须零缺陷」——否则会诱导伪造绿灯。
"""
from __future__ import unicode_literals

import argparse
import ast
import io
import json
import os
import re
import time

import config_check
import rules_loader

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join("output", "c135_closure_audit")
# 缺省读生产 config.json；C137 历史守卫重跑时可用 --config-snapshot 指向
# 改前快照，以复现 C135 冻结产物。缺省路径零行为变化。
CONFIG_PATH = "config.json"
# 判据 C.corpus 指定 C130 的 33 个质检任务包为语料。任务包同时含检查指令与
# 正文，若整包统计会让「场景切换」这类词从 E7 指令里假命中；因此只取
# 「## 正文」之后的正文段——这才是生产 Gate.route(outline, body) 的输入。
TASK_PACKS = os.path.join("output", "c130_route_ab", "on", "质检任务")
# 辅助口径：C100/C130 同批 30 章主文本，仅并列记录，不进判据门槛。
CHAPTERS = os.path.join("output", "c087_xuanhuan_corpus", "chapters")
CHAPTER_RANGE = range(31, 61)
CONFIG_RECEIVERS = {"cfg", "config", "base_cfg", "conf", "settings", "qr", "rep",
                    "rep_cfg", "qc", "semantic", "hybrid", "temporal", "transition",
                    "gen", "governance", "moe", "sched", "params"}
CONFIG_LOAD_FUNCS = {"merge_config", "load_config", "load"}
EXPERT_CODES = {"E%d" % i for i in range(1, 12)}
GEN_CODES = {"G%d" % i for i in range(1, 5)}


def _read(path):
    with io.open(path, encoding="utf-8-sig") as f:
        return f.read()


def _tree(path):
    return ast.parse(_read(path), filename=path)


def _production_closure():
    """run_pipeline 的生产传递闭包，排除实验脚本与测试。"""
    files = {}
    for fp in os.listdir(HERE):
        if fp.endswith(".py"):
            files[fp[:-3]] = fp
    seen, stack = set(), ["run_pipeline"]
    while stack:
        mod = stack.pop()
        if mod in seen or mod not in files:
            continue
        seen.add(mod)
        for node in ast.walk(_tree(os.path.join(HERE, files[mod]))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module.split(".")[0]]
            for dep in names:
                if dep in files and not dep.startswith(("qa_", "c0", "_", "run_c")):
                    stack.append(dep)
    return sorted(seen), files


def _config_keys():
    with io.open(os.path.join(HERE, CONFIG_PATH), encoding="utf-8") as f:
        cfg = json.load(f)
    declared = set()

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                declared.add(k)
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(cfg)
    return cfg, declared


def _config_evidence(node):
    """右值是否明显来自 config.json / merge_config / k8_config.load。

    只认**最外层调用**是配置加载器：start_run(..., config_path='config.json')
    把配置文件路径当普通参数传给运行清单生成器，其返回值不是配置对象——
    首版按任意子孙节点找 'config.json' 会把 sched 误判成配置接收器（v1 误判）。
    """
    if isinstance(node, ast.Call):
        fn = node.func
        name = fn.attr if isinstance(fn, ast.Attribute) else (
            fn.id if isinstance(fn, ast.Name) else "")
        if name in ("merge_config", "load_config"):
            return True
        if name == "load":
            return any(isinstance(a, ast.Constant) and isinstance(a.value, str)
                       and "config.json" in a.value for a in node.args)
        if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) \
                and fn.value.id == "k8_config" and name == "load":
            return True
        return False
    return any(isinstance(sub, ast.Constant) and isinstance(sub.value, str)
               and "config.json" in sub.value for sub in ast.walk(node))


def _key_uses(tree):
    """产出 (key, receiver, lineno, enclosing_scope)。"""
    parent = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent[child] = node
    out = []
    for node in ast.walk(tree):
        key = receiver = None
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr in ("get", "setdefault", "pop") and node.args \
                and isinstance(node.args[0], ast.Constant) \
                and isinstance(node.args[0].value, str):
            key = node.args[0].value
            recv = node.func.value
            receiver = recv.id if isinstance(recv, ast.Name) else None
        elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) \
                and isinstance(node.slice.value, str) and isinstance(node.value, ast.Name):
            key = node.slice.value
            receiver = node.value.id
        if key is None or receiver not in CONFIG_RECEIVERS:
            continue
        scope = node
        while scope in parent and not isinstance(
                scope, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Module)):
            scope = parent[scope]
        out.append((key, receiver, node.lineno, scope))
    return out


def audit_b_keys(closure, files, declared):
    rows = []
    # 运行时注入是跨模块的：rules_loader 往调用方传入的 cfg 写 _genre_profile /
    # _project_rules，run_pipeline 只读。首版只在本模块内找赋值，误判为缺陷（v1）。
    injected_global = set()
    for mod in closure:
        t = _tree(os.path.join(HERE, files[mod]))
        for node in ast.walk(t):
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Subscript) and isinstance(tgt.value, ast.Name) \
                            and tgt.value.id in CONFIG_RECEIVERS \
                            and isinstance(tgt.slice, ast.Constant) \
                            and isinstance(tgt.slice.value, str):
                        injected_global.add(tgt.slice.value)
    for mod in closure:
        fp = os.path.join(HERE, files[mod])
        tree = _tree(fp)
        param_names = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                param_names.update(a.arg for a in node.args.args)
        for key, recv, line, scope in _key_uses(tree):
            if key in declared:
                continue
            if key in injected_global:
                cls = "runtime_injected"
            else:
                evidence = False
                for node in ast.walk(scope):
                    if isinstance(node, ast.Assign):
                        for tgt in node.targets:
                            if isinstance(tgt, ast.Name) and tgt.id == recv \
                                    and _config_evidence(node.value):
                                evidence = True
                if evidence:
                    cls = "candidate_defect"
                else:
                    # 形参接收器若只是某工厂函数的返回值（如 genre_profile 的
                    # build(g) 题材档案），不是配置对象，不得记为 param_unresolved。
                    factory = False
                    for node in ast.walk(scope):
                        if isinstance(node, ast.Assign):
                            for tgt in node.targets:
                                if isinstance(tgt, ast.Name) and tgt.id == recv \
                                        and isinstance(node.value, ast.Call):
                                    fn = node.value.func
                                    fname = fn.id if isinstance(fn, ast.Name) else (
                                        fn.attr if isinstance(fn, ast.Attribute) else "")
                                    if fname in ("build", "load", "check", "probe_one"):
                                        factory = True
                    if factory:
                        cls = "non_config_object"
                    elif recv in param_names:
                        cls = "param_unresolved"
                    else:
                        cls = "non_config_object"
            rows.append({"key": key, "classification": cls,
                         "file": os.path.basename(fp), "line": line, "receiver": recv})
    return rows


def _config_key_lines(key):
    """config 中字面键所在行号（V5 证据位置要求）。"""
    fp = os.path.join(HERE, CONFIG_PATH)
    return [i for i, line in enumerate(_read(fp).splitlines(), 1)
            if '"%s"' % key in line]


def audit_rules(cfg):
    rules = cfg.get("routing_rules") or []
    # 每组规则都有 activate；when_contains 在题材扩展组里缺省，不能作定位锚点。
    contains_lines = _config_key_lines("activate")
    # 生产实际用的是合并后的规则（题材层会扩充 default_words），不能用裸 config
    merged = rules_loader.merge_config(cfg, "demo/ledger")
    effective = merged.get("routing_rules") or rules
    structural = []
    for i, r in enumerate(rules, 1):
        words = [w for w in (r.get("when_contains") or r.get("default_words") or []) if w]
        cat = r.get("when_category")
        if not words and not cat:
            structural.append({"index": i, "problem": "既无 when_contains 也无 when_category"})
        for code in (r.get("activate") or []):
            if code not in EXPERT_CODES:
                structural.append({"index": i, "problem": "activate 非法编码 %s" % code})
        g = r.get("gen_expert")
        if g and g not in GEN_CODES:
            structural.append({"index": i, "problem": "gen_expert 非法编码 %s" % g})
        if cat and cat not in rules_loader.BEAT_CATEGORIES:
            structural.append({"index": i, "problem": "when_category 未声明 %s" % cat})

    # 主口径：判据指定的 33 个质检任务包，只取正文段。
    packs, packs_no_body = [], []
    pack_dir = os.path.join(HERE, TASK_PACKS)
    if os.path.isdir(pack_dir):
        for fp in sorted(os.listdir(pack_dir)):
            if not fp.endswith(".md"):
                continue
            text = _read(os.path.join(pack_dir, fp))
            marker = "## 正文"
            if marker not in text:
                packs_no_body.append(fp)
                continue
            packs.append({"file": fp, "text": text.split(marker, 1)[1]})
    # 辅助口径：30 章主文本，不进门槛，只用于解释任务包口径下的变化。
    chapters = []
    for no in CHAPTER_RANGE:
        fp = os.path.join(HERE, CHAPTERS, "第%04d章.md" % no)
        if os.path.isfile(fp):
            chapters.append(_read(fp))
    zero, hit = [], []
    for i, r in enumerate(effective, 1):
        words = [w for w in (r.get("when_contains") or r.get("default_words") or []) if w]
        n = sum(1 for p in packs if any(w in p["text"] for w in words))
        nc = sum(1 for t in chapters if any(w in t for w in words))
        row = {"index": i, "words": words, "packs_with_hit": n,
               "chapters_with_hit": nc, "category": r.get("when_category"),
               "evidence": "config.json:%d" % (
                   contains_lines[i - 1] if i <= len(contains_lines) else 0)}
        (hit if n else zero).append(row)
    beat = rules_loader.unconsumed_beat_categories(
        rules, {})  # 通用层：项目词表缺省
    return {"rule_count": len(rules), "effective_rule_count": len(effective),
            "structural_problems": structural,
            "corpus_source": TASK_PACKS.replace("\\", "/"),
            "packs_read": len(packs), "packs_without_body": packs_no_body,
            "chapters_read": len(chapters), "zero_hit": zero, "hit": hit,
            "unconsumed_beat_categories": beat,
            "empty_declared_configs": {
                "model_tiers": {k: v for k, v in (cfg.get("model_tiers") or {}).items()
                                if isinstance(v, (list, dict)) and not v},
                "model_router_backups": (cfg.get("model_router") or {}).get("backups")}}


def audit_cli():
    src = _read(os.path.join(HERE, "run_pipeline.py"))
    tree = ast.parse(src)
    declared = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "add_argument":
            for a in node.args:
                if isinstance(a, ast.Constant) and isinstance(a.value, str) \
                        and a.value.startswith("--"):
                    declared.append(a.value[2:].replace("-", "_"))
    used = set(re.findall(r"\bargs\.([A-Za-z_]\w*)", src))
    used.update(re.findall(r"getattr\(\s*args\s*,\s*['\"]([A-Za-z_]\w*)['\"]", src))
    return {"declared": sorted(set(declared)),
            "not_consumed": sorted(set(declared) - used),
            "consumed": sorted(set(declared) & used)}


def audit_k8_keys(closure, files):
    """只认 k8_config.load() 返回值的真实键读取，带文件行号。

    首版按「任意 AST 节点出现同名字符串」判定，把 temporal_store（只在
    k8_config 自身自检里打印）误记为 transmitted（v2 假绿）。此处收紧为：
    变量必须由 k8_config.load() 赋值，且以 k8['key'] / k8.get('key') 读取。
    """
    tree = _tree(os.path.join(HERE, "k8_config.py"))
    keys = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "load":
            for sub in ast.walk(node):
                if isinstance(sub, ast.Return) and isinstance(sub.value, ast.Dict):
                    keys = [k.value for k in sub.value.keys
                            if isinstance(k, ast.Constant) and isinstance(k.value, str)]

    def is_k8_load(node):
        if not isinstance(node, ast.Call):
            return False
        fn = node.func
        return isinstance(fn, ast.Attribute) and fn.attr == "load" \
            and isinstance(fn.value, ast.Name) and fn.value.id == "k8_config"

    consumers = {k: [] for k in keys}
    load_vars = set()
    for mod in closure:
        if mod == "k8_config":
            continue
        fp = os.path.join(HERE, files[mod])
        t = _tree(fp)
        # 第一遍：找 load() 赋值目标变量名
        for node in ast.walk(t):
            if isinstance(node, ast.Assign) and is_k8_load(node.value):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        load_vars.add(tgt.id)
        # 第二遍：这些变量的键读取
        for node in ast.walk(t):
            key = None
            if isinstance(node, ast.Subscript) \
                    and isinstance(node.value, ast.Call) and is_k8_load(node.value) \
                    and isinstance(node.slice, ast.Constant) \
                    and isinstance(node.slice.value, str):
                # transition.py:124 直接对 load() 返回值取键，无中间变量。
                key = node.slice.value
            elif isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) \
                    and node.value.id in load_vars \
                    and isinstance(node.slice, ast.Constant) \
                    and isinstance(node.slice.value, str):
                key = node.slice.value
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                    and node.func.attr == "get" and node.args \
                    and isinstance(node.func.value, ast.Name) \
                    and node.func.value.id in load_vars \
                    and isinstance(node.args[0], ast.Constant) \
                    and isinstance(node.args[0].value, str):
                key = node.args[0].value
            if key in consumers:
                consumers[key].append("%s:%d" % (os.path.basename(fp), node.lineno))

    # product/version 是 meta 别名，只在 k8_config 自身命令行自检展示，
    # 与 config_check 的 META_KEYS 同性质，不计为「参数无法传递」缺陷。
    meta_keys = {"product", "version"}
    k8_src = _read(os.path.join(HERE, "k8_config.py")).splitlines()
    rows = []
    for k in keys:
        sites = sorted(set(consumers[k]))
        if k in meta_keys:
            cls = "meta_only"
        elif sites:
            cls = "transmitted"
        else:
            cls = "not_transmitted"
        defline = next((i for i, line in enumerate(k8_src, 1)
                        if '"%s"' % k in line), 0)
        rows.append({"key": k, "classification": cls, "consumers": sites,
                     "evidence": "k8_config.py:%d" % defline})
    return {"total": len(keys), "keys": rows,
            "load_variables": sorted(load_vars),
            "not_consumed": [r["key"] for r in rows if not r["consumers"]],
            "not_transmitted": [r["key"] for r in rows
                                if r["classification"] == "not_transmitted"]}


def audit_registry():
    fp = os.path.join(HERE, "output", "gate_confirmation",
                      "c125_diagnostic_wiring_status.json")
    if not os.path.exists(fp):
        return {"status": "not_available", "entries": 0, "guard_present": False}
    with io.open(fp, encoding="utf-8") as f:
        d = json.load(f)
    mods = d.get("modules") or []
    guard = _read(os.path.join(HERE, "qa_c125.py"))
    return {"status": "ok", "entries": len(mods),
            "wired_true": sum(1 for m in mods if m.get("wired_to_main_chain")),
            "guard_present": "wired_to_main_chain" in guard and "actual_wired" in guard,
            "guard_file": "qa_c125.py"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--criteria", default="c135_closure_criteria.json")
    ap.add_argument("--out-root", default=OUT_DIR)
    ap.add_argument("--config-snapshot", default=None,
                    help="只读历史 config 快照，供 C135 冻结产物复现；缺省用生产 config.json")
    args = ap.parse_args()
    global CONFIG_PATH
    if args.config_snapshot:
        CONFIG_PATH = args.config_snapshot
    with io.open(os.path.join(HERE, args.criteria), encoding="utf-8") as f:
        crit = json.load(f)
    cfg, declared = _config_keys()
    closure, files = _production_closure()
    config_rows = config_check.audit(HERE)
    a = {"total": len(config_rows),
         "consumed": sum(1 for r in config_rows if r["used"]),
         "dead": [r for r in config_rows if not r["used"]]}
    b = audit_b_keys(closure, files, declared)
    c = audit_rules(cfg)
    d_cli = audit_cli()
    d_k8 = audit_k8_keys(closure, files)
    reg = audit_registry()

    classes = ["runtime_injected", "non_config_object", "param_unresolved", "candidate_defect"]
    counts = {k: sum(1 for r in b if r["classification"] == k) for k in classes}
    # 判据 C.known_boundaries 只登记了三项：model_tiers 空配置、
    # when_category 无规则消费、arc_profile/economic_feedback 无数据。
    # 8 组 when_contains 零命中均不属其列，不得硬编码豁免任何一组。
    zero_not_known = list(c["zero_hit"])

    gates = [
        {"id": "V1", "ok": a["total"] > 0 and len(declared) > 0,
         "detail": "config 键 %d 个，已引用 %d，死参数 %d（如实记录）" % (
             a["total"], a["consumed"], len(a["dead"]))},
        {"id": "V2", "ok": sum(counts.values()) == len(b),
         "detail": "候选 %d = %s" % (len(b), counts)},
        {"id": "V3", "ok": c["rule_count"] == 17 and c["packs_read"] == 33
             and not c["packs_without_body"],
         "detail": "规则 %d 组，结构问题 %d，判据语料 %d/%d 包（辅助 %d 章），零命中 %d 组" % (
             c["rule_count"], len(c["structural_problems"]), c["packs_read"], 33,
             c["chapters_read"], len(c["zero_hit"]))},
        {"id": "V4", "ok": len(d_cli["declared"]) == 13 and d_k8["total"] > 0,
         "detail": "CLI %d 项，未消费 %d；k8 输出键 %d，未传递 %d（另有 %d 个元信息键不计）" % (
             len(d_cli["declared"]), len(d_cli["not_consumed"]),
             d_k8["total"], len(d_k8["not_transmitted"]),
             len(d_k8["not_consumed"]) - len(d_k8["not_transmitted"]))},
        {"id": "V5", "ok": all(r.get("line") for r in b) and
                      all(r.get("path") for r in a["dead"]),
         "detail": "B 类 %d 项带文件行号；A 类死参数 %d 项带路径" % (
             len(b), len(a["dead"]))},
    ]
    valid = all(g["ok"] for g in gates)
    if not valid:
        verdict = "AUDIT_INVALID"
    elif counts["candidate_defect"] == 0 and not c["structural_problems"] \
            and not zero_not_known and not a["dead"] and not d_cli["not_consumed"] \
            and not d_k8["not_transmitted"]:
        verdict = "PASS_CLOSED"
    else:
        verdict = "OPEN_DEFECT"

    result = {"change_id": "C135-ITER",
              "criteria_hash": crit["criteria_hash"],
              "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
              "scope_decision": crit["scope"]["decision"],
              "validity_gates": gates, "valid": valid, "verdict": verdict,
              "A_config_key_without_consumer": a,
              "B_consumer_key_without_config": {"rows": b, "counts": counts},
              "C_rules_idle": c, "C_zero_hit_not_known": zero_not_known,
              "D_cli": d_cli, "D_k8": d_k8, "D_registry": reg,
              "production_modules": closure,
              "cannot_conclude": crit["cannot_conclude"]}

    root = os.path.join(HERE, args.out_root)
    if not os.path.isdir(root):
        os.makedirs(root)
    with io.open(os.path.join(root, "audit_result.json"), "w",
                 encoding="utf-8", newline="\n") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print("[C135] 裁决 %s" % verdict)
    for g in gates:
        print("  %s %s ｜ %s" % (g["id"], "OK" if g["ok"] else "FAIL", g["detail"]))
    print("[C135] A 死参数 %d｜B 候选 %d（%s）｜C 零命中 %d（非已知 %d）｜D CLI 未消费 %d、k8 未消费 %d" % (
        len(a["dead"]), len(b), counts, len(c["zero_hit"]), len(zero_not_known),
        len(d_cli["not_consumed"]), len(d_k8["not_consumed"])))
    return result


if __name__ == "__main__":
    main()
