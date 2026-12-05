# -*- coding: utf-8 -*-
"""config_check.py — 配置键有效性审计（零第三方依赖）

检查 config.json 里每个键是否真的被代码读取。设了但永不生效的参数
不会报错，只会静默失效——这是最难发现的缺陷类型。

判定方式：用 AST 收集「键位置」上的字符串常量（obj["key"]、obj.get("key")、
obj.setdefault("key")、obj.pop("key")），不把注释、文档字符串、错误文案里的
同名字样算作引用。旧版直接全源码搜引号字符串，注释里写一次键名就能把死参数
伪装成已使用，结论不可信。

局限：动态拼键（cfg.get(prefix + "_x")）会被判为疑似死参数，故仍输出「疑似」。
"""
import argparse
import ast
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# 允许存在的非代码读取键：元信息、预留位
ALLOW = {
    "meta.name", "meta.version", "meta.mode", "meta.desc",
    "meta.frozen_at", "meta.comment",
    "novel.name", "novel._comment", "novel.ledger_dir",
    "model_tiers._comment",
    "experts._comment", "context._comment", "governance._comment",
    "repetition._comment", "quality_rules._comment",
}

# 元信息键：写给人看，不要求代码消费
META_KEYS = {"note", "desc", "comment"}

# 整体读取的字典/列表：其内部键不按名访问，不应逐个判定
OPAQUE = {"ban_words", "ban_words_density", "state_conflict_pairs",
          "whitelist", "exclude_phrases"}


def flatten(d, path=""):
    """展开配置树，返回 [(规范化路径, 键名)]。

    列表内字典的键必须审计：routing_rules 的 when_contains/activate/gen_expert
    都藏在 list[dict] 里，旧版见到 list 就跳过，16 组路由规则整体漏审。
    """
    out = []
    if isinstance(d, dict):
        for k, v in d.items():
            p = "%s.%s" % (path, k) if path else k
            if k.startswith("_"):
                continue
            if k in OPAQUE:
                out.append((p, k))        # 整体作为一个键判定
            elif isinstance(v, dict):
                out += flatten(v, p)
            elif isinstance(v, list):
                out.append((p, k))        # 键本身要审计（when_contains/activate 是 list）
                out += flatten(v, p)      # list[dict] 的内层键也要审计
            else:
                out.append((p, k))
    elif isinstance(d, list):
        for v in d:
            if isinstance(v, (dict, list)):
                out += flatten(v, (path + "[]") if path else "[]")
    return out


def _docstring_literals(tree):
    """返回模块/类/函数文档字符串节点 id，避免把说明文字当成代码引用。"""
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef,
                             ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", [])
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                skip.add(id(body[0].value))
    return skip


def _key_positions(tree):
    """收集 {键名: [(行号, 引用形式), ...]}，只认真正的键位置。"""
    skip = _docstring_literals(tree)
    found = {}

    def add(key, line, kind):
        found.setdefault(key, []).append((line, kind))

    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript):
            # Python 3.8 的下标常量包在 ast.Index 里，3.9+ 直接是 ast.Constant
            idx = node.slice
            if hasattr(ast, "Index") and isinstance(idx, ast.Index):
                idx = idx.value
            if (isinstance(idx, ast.Constant) and isinstance(idx.value, str)
                    and id(idx) not in skip):
                add(idx.value, node.lineno, "subscript")
        if isinstance(node, ast.Call):
            fn = node.func
            attr = fn.attr if isinstance(fn, ast.Attribute) else ""
            if (attr in ("get", "setdefault", "pop") and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)
                    and id(node.args[0]) not in skip):
                add(node.args[0].value, node.args[0].lineno, attr)
    return found


def audit(base_dir=None):
    base = base_dir or HERE
    with open(os.path.join(base, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)

    sources = {}
    for fp in sorted(glob.glob(os.path.join(base, "*.py"))):
        with open(fp, encoding="utf-8-sig") as f:
            text = f.read()
        try:
            tree = ast.parse(text, filename=fp)
        except SyntaxError:
            continue                      # 语法错误交给 compileall 报，不在此伪装成死参数
        sources[os.path.basename(fp)] = _key_positions(tree)

    rows, seen = [], set()
    for path, key in flatten(cfg):
        if path in ALLOW or key in META_KEYS or path in seen:
            continue
        seen.add(path)
        where = []
        for fname, keys in sources.items():
            if key in keys:
                where.append("%s:%d" % (fname, keys[key][0][0]))
        rows.append({"path": path, "key": key, "used": bool(where),
                     "where": sorted(where)[:3]})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quiet", action="store_true", help="只列疑似死参数")
    args = ap.parse_args()
    rows = audit()
    dead = [r for r in rows if not r["used"]]
    print("配置键 %d 个 ｜ 已引用 %d ｜ 疑似死参数 %d" % (
        len(rows), len(rows) - len(dead), len(dead)))
    if not args.quiet:
        for r in rows:
            mark = "✓" if r["used"] else "✗"
            print("  %s %-42s %s" % (mark, r["path"], "、".join(r["where"]) or "（无引用）"))
    else:
        for r in dead:
            print("  ✗ %s" % r["path"])
    if dead:
        print("\n注意：动态拼键会被误判，需人工确认后再改；注释与文档字符串不计入引用。")
    sys.exit(1 if dead else 0)


if __name__ == "__main__":
    main()
