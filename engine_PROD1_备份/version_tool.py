# -*- coding: utf-8 -*-
"""version_tool.py — 文件快照 / diff / 回退（零第三方依赖）

解决的问题：改坏了能回退，且能区分「哪处是原设定、哪处是后改的」。
纯标准库 difflib 实现，不依赖 git，不自动提交——所有动作由人显式触发。

与 git 的分工：git 管整个项目仓库；本模块管**单章/单台账**的轻量快照，
适合「只改第 40—44 章」这类外科手术式回退，且不需要作者建立 git 习惯。

命令：
  python version_tool.py snapshot --file <路径> --label <说明>
  python version_tool.py list --file <路径>
  python version_tool.py diff --file <路径> --a <版本名> --b <版本名>
  python version_tool.py rollback --file <路径> --to <版本名>

快照存放：<项目>/.versions/<文件名>/<序号>_<label>.txt
"""
import argparse
import difflib
import os
import re
import shutil
import sys
from datetime import datetime

STAMP = re.compile(r"^(\d+)_(.+)\.txt$")


def _version_dir(fp):
    """快照目录：文件同级的 .versions/<文件名>/"""
    return os.path.join(os.path.dirname(os.path.abspath(fp)),
                        ".versions", os.path.basename(fp))


def _read(fp):
    with open(fp, encoding="utf-8") as f:
        return f.read()


def _safe_label(label):
    return re.sub(r'[\\/:*?"<>|]', "_", str(label or "manual"))[:40]


def snapshot(fp, label="manual"):
    """存一份快照，返回版本名。"""
    if not os.path.exists(fp):
        raise FileNotFoundError(fp)
    d = _version_dir(fp)
    os.makedirs(d, exist_ok=True)
    existing = [STAMP.match(x) for x in os.listdir(d)]
    nums = [int(m.group(1)) for m in existing if m]
    n = max(nums) + 1 if nums else 1
    name = "%03d_%s.txt" % (n, _safe_label(label))
    shutil.copy2(fp, os.path.join(d, name))
    return name[:-4]


def list_versions(fp):
    d = _version_dir(fp)
    if not os.path.isdir(d):
        return []
    out = []
    for x in sorted(os.listdir(d)):
        m = STAMP.match(x)
        if m:
            out.append((int(m.group(1)), x[:-4],
                        datetime.fromtimestamp(os.path.getmtime(os.path.join(d, x)))
                        .strftime("%Y-%m-%d %H:%M")))
    return out


def _version_path(fp, name):
    candidate = os.path.join(_version_dir(fp), name + ".txt")
    if os.path.exists(candidate):
        return candidate
    # 允许只给序号
    for x in os.listdir(_version_dir(fp)):
        if x.startswith(name + "_") and x.endswith(".txt"):
            return os.path.join(_version_dir(fp), x)
    return None


def diff(fp, a, b):
    """返回 unified diff 文本。"""
    pa, pb = _version_path(fp, a), _version_path(fp, b)
    if not pa or not pb:
        return "[错误] 版本不存在：%s / %s" % (a, b)
    return "".join(difflib.unified_diff(
        _read(pa).splitlines(True), _read(pb).splitlines(True),
        fromfile=a, tofile=b))


def diff_working(fp, a):
    """当前工作文件 vs 某版本。"""
    pa = _version_path(fp, a)
    if not pa:
        return "[错误] 版本不存在：%s" % a
    return "".join(difflib.unified_diff(
        _read(pa).splitlines(True), _read(fp).splitlines(True),
        fromfile=a, tofile="当前"))


def rollback(fp, to):
    """回退：先把当前状态另存为快照，再覆盖。返回新快照名。"""
    safety = snapshot(fp, "回退前自动备份")
    pa = _version_path(fp, to)
    if not pa:
        return None, "[错误] 版本不存在：%s" % to
    shutil.copy2(pa, fp)
    return safety, "已回退到 %s；当前状态已存为 %s" % (to, safety)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["snapshot", "list", "diff", "rollback"])
    ap.add_argument("--file", required=True)
    ap.add_argument("--label", default="manual")
    ap.add_argument("--a", help="diff 的旧版本")
    ap.add_argument("--b", help="diff 的新版本；省略则与当前工作文件比")
    ap.add_argument("--to", help="rollback 的目标版本")
    args = ap.parse_args()
    fp = args.file

    if args.action == "snapshot":
        print("已存快照：%s" % snapshot(fp, args.label))
    elif args.action == "list":
        vs = list_versions(fp)
        if not vs:
            print("无快照")
        for n, name, ts in vs:
            print("  %s  %s" % (name, ts))
    elif args.action == "diff":
        if not args.a:
            ap.error("diff 需要 --a")
        print(diff(fp, args.a, args.b) if args.b else diff_working(fp, args.a))
    elif args.action == "rollback":
        if not args.to:
            ap.error("rollback 需要 --to")
        safety, msg = rollback(fp, args.to)
        print(msg)
        sys.exit(0 if safety else 1)


if __name__ == "__main__":
    main()
