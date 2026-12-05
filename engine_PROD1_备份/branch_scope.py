# -*- coding: utf-8 -*-
"""branch_scope.py — 剧情分支 ID 与缓存路径隔离（零第三方依赖）

解决的问题：尝试不同剧情走向时，A 分支的修改不应被 B 分支读到。
本模块只做两件事：①把 branch_id 写入项目身份文件；②把运行缓存落到分支目录。
它不复制台账、不合并分支、不自动改写正文——分支合并必须人工确认。
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime

MAIN = "main"
SCOPE_FILE = "branch_scope.json"
SAFE = re.compile(r"^[A-Za-z0-9_\-\u4e00-\u9fff]{1,40}$")


def _now():
    return datetime.now().isoformat(timespec="seconds")


def validate(branch_id):
    bid = str(branch_id or MAIN).strip()
    if not SAFE.match(bid):
        raise ValueError("分支 ID 不合法：%s（限中文/字母/数字/_-，1-40 字符）" % bid)
    return bid


def _project_files(project_root):
    root = os.path.abspath(project_root or ".")
    return [os.path.join(root, "project.json"),
            os.path.join(root, "04_台账", "project.json")]


def _scope_path(project_root):
    return os.path.join(os.path.abspath(project_root or "."), SCOPE_FILE)


def load(project_root):
    fp = _scope_path(project_root)
    if not os.path.exists(fp):
        return {"version": 1, "current": MAIN,
                "branches": {MAIN: {"parent": "", "chapter": 0,
                                    "status": "active", "created_at": ""}}}
    with open(fp, encoding="utf-8-sig") as f:
        data = json.load(f)
    data.setdefault("version", 1)
    data.setdefault("current", MAIN)
    data.setdefault("branches", {})
    data["branches"].setdefault(MAIN, {"parent": "", "chapter": 0,
                                       "status": "active", "created_at": ""})
    if data["current"] not in data["branches"]:
        raise ValueError("当前分支不存在：%s" % data["current"])
    return data


def save(project_root, data):
    root = os.path.abspath(project_root or ".")
    os.makedirs(root, exist_ok=True)
    fp = _scope_path(root)
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    # 双写项目身份文件：有的项目 project.json 在根，有的在 04_台账。
    touched = 0
    for pf in _project_files(root):
        if not os.path.exists(pf):
            continue
        with open(pf, encoding="utf-8-sig") as f:
            try:
                obj = json.load(f)
            except ValueError:
                obj = {}
        if not isinstance(obj, dict):
            obj = {}
        obj["branch_id"] = data["current"]
        with open(pf, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        touched += 1
    return fp, touched


def create(project_root, branch_id, parent="", chapter=0, note=""):
    bid = validate(branch_id)
    data = load(project_root)
    if bid in data["branches"]:
        raise ValueError("分支已存在：%s" % bid)
    parent_id = validate(parent) if parent else data["current"]
    if parent_id not in data["branches"]:
        raise ValueError("父分支不存在：%s" % parent_id)
    data["branches"][bid] = {
        "parent": parent_id,
        "chapter": int(chapter or 0),
        "status": "active",
        "created_at": _now(),
        "note": note or "",
    }
    data["current"] = bid
    save(project_root, data)
    return data["branches"][bid]


def switch(project_root, branch_id):
    bid = validate(branch_id)
    data = load(project_root)
    if bid not in data["branches"]:
        raise KeyError("分支不存在：%s" % bid)
    data["current"] = bid
    save(project_root, data)
    return bid


def current(project_root):
    return load(project_root)["current"]


def scope_dir(project_root, out_dir, branch_id=None):
    """返回缓存目录。main 保持原路径，非 main 落到 branches/<id>/。"""
    bid = validate(branch_id or current(project_root))
    base = os.path.abspath(out_dir or ".")
    if bid == MAIN:
        return base
    scoped = os.path.join(base, "branches", bid)
    os.makedirs(scoped, exist_ok=True)
    return scoped


def assert_scoped(project_root, path, branch_id=None):
    """拒绝读取不属于当前分支的缓存；main 不做限制以保既有行为。"""
    bid = validate(branch_id or current(project_root))
    if bid == MAIN:
        return path
    marker = os.path.join("branches", bid) + os.sep
    abs_path = os.path.abspath(path)
    if marker not in abs_path:
        raise ValueError("跨分支读取被拒绝：%s 不属于 %s" % (path, bid))
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["show", "create", "switch", "scope"])
    ap.add_argument("--project", required=True, help="项目根目录")
    ap.add_argument("--branch", default="")
    ap.add_argument("--parent", default="")
    ap.add_argument("--chapter", type=int, default=0)
    ap.add_argument("--out", default="", help="scope 命令的运行输出根目录")
    args = ap.parse_args()
    if args.action == "show":
        out = load(args.project)
    elif args.action == "create":
        out = create(args.project, args.branch, args.parent, args.chapter)
    elif args.action == "switch":
        out = {"current": switch(args.project, args.branch)}
    else:
        out = {"scope_dir": scope_dir(args.project, args.out, args.branch)}
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
