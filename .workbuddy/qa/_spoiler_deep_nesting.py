# -*- coding: utf-8 -*-
"""任务 C：has_spoiler 深层嵌套结构审查（本地离线，只读 engine）

目标函数：engine/llm.py 的 has_spoiler(obj, depth=0)。
关键实现变更（本轮实现档）：改为显式栈迭代遍历，删除旧 `if depth > 6: return False`
护栏；键名先 str(k).strip().lower() 规范化后与 SPOILER_KEYS 比对；节点数超过
MAX_SPOILER_NODES 时 fail-closed 返回 True。depth 参数仅为兼容旧调用保留，不再截断。

覆盖：
1. 深度边界：1/3/6/7/8/10，容器类型 = dict / list / mixed（dict 与 list 交替）。
2. 递归溢出：超深结构（2000 层）是否触发 RecursionError。
3. 误判（false positive）：非剧透结构是否被误报。
4. 漏判（false negative）：深层 spoiler 是否被吞掉（新行为：任何深度均命中）。
5. 字段级剧透：DROP_FIELDS 私藏字段是否被 has_spoiler 识别（设计上不识别）。
6. 端到端：深层 hidden 数据注入 workbuddy_task 后横幅与 spoiler_files 登记。

约定：不修改 engine 源码；只 import 只读调用；结果落同目录 _spoiler_deep_nesting.json。
深度定义：n = 叶子 spoiler dict 上方的容器包装层数；叶子本身处于递归深度 n（0 层=根即叶子）。

注记：本脚本断言已按本轮实现档的新行为更新（旧版按 depth>6 漏报为期望，已废弃）。
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = r"D:\Workbuddy\写作库\engine"
if ENGINE not in sys.path:
    sys.path.insert(0, ENGINE)

from llm import has_spoiler, DROP_FIELDS, LLMClient, MAX_SPOILER_NODES  # noqa: E402

LEAF = {"可见性": "hidden"}
DEPTHS = [1, 3, 6, 7, 8, 10]


def wrap_dict(n, leaf=LEAF):
    """n 层 dict 包装：{"k": {...}}"""
    o = leaf
    for _ in range(n):
        o = {"k": o}
    return o


def wrap_list(n, leaf=LEAF):
    """n 层 list 包装：[[]]"""
    o = leaf
    for _ in range(n):
        o = [o]
    return o


def wrap_mixed(n, leaf=LEAF):
    """n 层混合包装：偶数层 dict、奇数层 list 交替。"""
    o = leaf
    for i in range(n):
        o = {"k": o} if i % 2 == 0 else [o]
    return o


def safe_call(obj):
    """返回 (结果, 异常类型或 None)。"""
    try:
        return has_spoiler(obj), None
    except Exception as exc:  # noqa: BLE001 - 审查脚本需捕获一切异常类型
        return None, "%s: %s" % (type(exc).__name__, exc)


def shape(obj, budget=6):
    """给出结构形状摘要，不序列化深层对象（避免 json.dumps 自身递归）。"""
    parts = []
    cur = obj
    for _ in range(budget):
        if isinstance(cur, dict):
            parts.append("dict")
            if not cur:
                break
            cur = next(iter(cur.values()))
        elif isinstance(cur, (list, tuple)):
            parts.append("list" if isinstance(cur, list) else "tuple")
            if not cur:
                break
            cur = cur[0]
        else:
            parts.append("leaf")
            break
    return "->".join(parts) + ("->..." if parts[-1] in ("dict", "list", "tuple") else "")


def main():
    report = {
        "meta": {
            "task": "C: has_spoiler 深层嵌套审查（新行为：无深度截断）",
            "mode": "本地离线，直接 import，只读 engine，不修改源码",
            "python": sys.version.split()[0],
            "target": "engine/llm.py has_spoiler(obj, depth=0)",
            "implementation": "显式栈迭代；键名 str(k).strip().lower() 规范化；"
                              "节点数 > MAX_SPOILER_NODES 时 fail-closed 返回 True；"
                              "旧 depth>6 护栏已删除，depth 仅兼容保留",
            "max_spoiler_nodes": MAX_SPOILER_NODES,
            "depth_definition": "n = 叶子 spoiler dict 上方的容器包装层数；叶子处于递归深度 n",
            "depths": DEPTHS,
            "assertion_basis": "按本轮实现档新行为断言：任何深度均命中 True；"
                               "旧版 depth>6 漏报为期望的断言已废弃",
        },
        "depth_probe": [],
        "recursion_safety": [],
        "false_positive": [],
        "false_negative": [],
        "field_level_leak": [],
    }

    # ---------- 1. 深度边界 ----------
    builders = [("dict", wrap_dict), ("list", wrap_list), ("mixed", wrap_mixed)]
    for kind, builder in builders:
        for d in DEPTHS:
            obj = builder(d)
            result, err = safe_call(obj)
            # 新行为：depth 不再截断，任何深度的 hidden 都应命中 True
            report["depth_probe"].append({
                "container": kind,
                "depth": d,
                "shape": shape(obj),
                "result": result,
                "exception": err,
                "design_expected": True,
                "match_design": (result is True) if err is None else False,
                "note": ("命中剧透" if result else "未命中（漏报，违反新行为）") if err is None
                        else "调用异常",
            })

    # ---------- 2. 递归溢出安全性 ----------
    for n in (100, 2000):
        obj = wrap_list(n)
        result, err = safe_call(obj)
        report["recursion_safety"].append({
            "depth": n,
            "result": result,
            "exception": err,
            "no_overflow": err is None,
            "note": "显式栈迭代无深度截断，超深结构不应触发 RecursionError；"
                    "hidden 应命中 True",
        })

    # ---------- 3. 误判（false positive） ----------
    fp_cases = [
        ("全 known", {"可见性": "known"}),
        ("meta 值", {"可见性": "meta"}),
        ("近似值 hiddenness", {"可见性": "hiddenness"}),
        ("布尔值", {"可见性": True}),
        ("列表值", {"可见性": ["hidden"]}),
        ("字符串注释含 hidden", {"备注": "可见性=hidden 的反派真身"}),
        ("普通业务数据", {"chapter": 8, "roles": ["甲", "乙"]}),
    ]
    for name, obj in fp_cases:
        result, err = safe_call(obj)
        report["false_positive"].append({
            "case": name, "result": result, "exception": err,
            "is_false_positive": (result is True),
            "note": "非剧透结构若返回 True 即为误判",
        })

    # ---------- 4a. 键/值匹配精度（浅层 depth=0） ----------
    match_cases = [
        ("中文键 可见性", {"可见性": "hidden"}),
        ("英文键 visibility", {"visibility": "hidden"}),
        ("大小写混合键 Visibility", {"Visibility": "hidden"}),
        ("键带尾空格 可见性 ", {"可见性 ": "hidden"}),
        ("结构化值 [hidden]", {"可见性": ["hidden"]}),
        ("值带空格 HIDDEN ", {"可见性": " HIDDEN "}),
    ]
    for name, obj in match_cases:
        result, err = safe_call(obj)
        report.setdefault("key_value_precision", []).append({
            "case": name, "depth": 0, "result": result, "exception": err,
            "note": "浅层测试；键名按 str(k).strip().lower() 规范化后匹配 SPOILER_KEYS，"
                    "值按 str(v).strip().lower()=='hidden' 判定；"
                    "结构化值 [hidden] 的字符串为 \"['hidden']\"，不匹配，属预期",
        })

    # ---------- 4b. 漏判（false negative） ----------
    fn_cases = [
        ("英文键深层(7)", 7, wrap_dict(7, {"visibility": "hidden"})),
        ("浅层明确 hidden + 深层 hidden", 7,
         {"可见性": "hidden", "deep": wrap_dict(7)}),
    ]
    for name, depth, obj in fn_cases:
        result, err = safe_call(obj)
        report["false_negative"].append({
            "case": name, "depth": depth, "result": result, "exception": err,
            "is_missed": (result is False),
            "note": ("浅层存在明确 hidden，短路命中（非漏判）" if name.startswith("浅层")
                     else ("命中" if result is True else "深层 spoiler 漏报，违反新行为")),
        })

    # ---------- 5. 字段级剧透泄漏 ----------
    # 设计上 has_spoiler 只认 可见性/visibility=hidden，不认 DROP_FIELDS。
    field_val = "私藏-反派真身-***"
    field_case = {"成长线": [{ "角色": "甲", "终点状态": field_val, "可见性": "known"}]}
    result, err = safe_call(field_case)
    report["field_level_leak"].append({
        "case": "DROP_FIELDS 终点状态（整行 known，无 hidden 标记）",
        "drop_fields": sorted(DROP_FIELDS),
        "result": result, "exception": err,
        "note": "设计上 has_spoiler 不判定字段级私藏；真正的剥离在产出侧 GENERATION_DROP",
    })
    deep_field = wrap_dict(7, {"终点状态": field_val, "可见性": "hidden"})
    result2, err2 = safe_call(deep_field)
    report["field_level_leak"].append({
        "case": "深层(7) hidden + 字段级私藏同现",
        "result": result2, "exception": err2,
        "note": "深层 hidden 应命中（字段级不判定属设计，非漏报）",
    })

    # ---------- 6. 端到端：深层 hidden 是否触发任务包警示横幅 ----------
    report["e2e_banner"] = []
    tmp = tempfile.mkdtemp(prefix="qa_spoiler_deep_")
    try:
        for depth in (3, 7):
            data = wrap_dict(depth, LEAF)
            client = LLMClient({"meta": {"mode": "workbuddy"}, "experts": {},
                                "model_tiers": {}}, out_dir=tmp)
            fp = client.workbuddy_task("E99", "测试专家", "检查 %s", data,
                                       "正文", {"chapter_no": 8})
            text = open(fp, encoding="utf-8").read()
            banner = "本包含剧透" in text
            report["e2e_banner"].append({
                "depth": depth,
                "banner_present": banner,
                "spoiler_files_count": len(client.spoiler_files),
                "note": ("d=3 应有横幅并登记" if depth == 3 else
                         "d=7 深层 hidden 仍命中 → 警示横幅存在、spoiler_files 非空（新行为）"),
            })
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ---------- 汇总：按新行为判定 ----------
    checks = []
    checks += [(f"depth_probe/{r['container']}/d{r['depth']}", r["match_design"])
               for r in report["depth_probe"]]
    checks += [(f"recursion_safety/d{r['depth']}",
                (r["result"] is True and r["no_overflow"]))
               for r in report["recursion_safety"]]
    checks += [(f"false_negative/{r['case']}", (r["result"] is True and not r["is_missed"]))
               for r in report["false_negative"]]
    checks += [(f"key_value_precision/{r['case']}",
                (r["result"] is True) if r["case"] != "结构化值 [hidden]" else (r["result"] is False))
               for r in report.get("key_value_precision", [])]
    checks += [(f"e2e_banner/d{r['depth']}",
                (r["banner_present"] and r["spoiler_files_count"] >= 1))
               for r in report["e2e_banner"]]
    n_pass = sum(1 for _, ok in checks if ok)
    report["summary"] = {
        "total_checks": len(checks),
        "passed": n_pass,
        "failed": len(checks) - n_pass,
        "all_pass": n_pass == len(checks),
        "failed_checks": [name for name, ok in checks if not ok],
    }

    out = os.path.join(HERE, "_spoiler_deep_nesting.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    # ---------- 控制台摘要 ----------
    print("=== 深度边界（dict/list/mixed × 1/3/6/7/8/10）===")
    for r in report["depth_probe"]:
        print("  %-5s d=%-2d result=%-5s match_design=%s exp=%s" % (
            r["container"], r["depth"], r["result"], r["match_design"], r["design_expected"]))
    print("=== 递归溢出 ===")
    for r in report["recursion_safety"]:
        print("  d=%-5d result=%-5s err=%s no_overflow=%s" % (
            r["depth"], r["result"], r["exception"], r["no_overflow"]))
    print("=== 误判 ===")
    for r in report["false_positive"]:
        print("  %-24s result=%-5s false_positive=%s" % (
            r["case"], r["result"], r["is_false_positive"]))
    print("=== 键/值匹配精度（浅层）===")
    for r in report["key_value_precision"]:
        print("  %-26s result=%s" % (r["case"], r["result"]))
    print("=== 漏判 ===")
    for r in report["false_negative"]:
        print("  %-30s d=%d result=%-5s missed=%s" % (
            r["case"], r["depth"], r["result"], r["is_missed"]))
    print("=== 字段级泄漏 ===")
    for r in report["field_level_leak"]:
        print("  %-40s result=%s" % (r["case"], r["result"]))
    print("=== 端到端任务包横幅 ===")
    for r in report["e2e_banner"]:
        print("  d=%-2d banner=%-5s spoiler_files=%d" % (
            r["depth"], r["banner_present"], r["spoiler_files_count"]))
    print("=== 汇总 ===", report["summary"])
    print("结果已写入:", out)
    return 0 if report["summary"]["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
