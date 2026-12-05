# -*- coding: utf-8 -*-
"""终检独立验证：深层 hidden 的 has_spoiler 判定 + workbuddy_task 端到端横幅。

本地离线，直接 import engine，不修改 engine 源码。结果落同目录 _impl_spoiler_e2e.json。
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

from llm import has_spoiler, LLMClient, MAX_SPOILER_NODES  # noqa: E402

LEAF = {"可见性": "hidden"}


def wrap(n, leaf=LEAF):
    """n 层 {"k": ...} 包装，叶子为 hidden dict。"""
    o = leaf
    for _ in range(n):
        o = {"k": o}
    return o


def main():
    report = {
        "meta": {
            "task": "终检独立验证：深层 hidden 判定 + workbuddy_task 横幅",
            "mode": "本地离线，直接 import，只读 engine，不修改源码",
            "python": sys.version.split()[0],
            "max_spoiler_nodes": MAX_SPOILER_NODES,
            "depth_definition": "n = 叶子 hidden dict 上方的容器包装层数",
        },
        "has_spoiler_deep": [],
        "e2e_workbuddy_task": [],
        "verdict": None,
    }

    # 1) 直接判定 7/10/2000 层 hidden（has_spoiler 为迭代遍历，2000 层不会触发 json 递归）
    all_true = True
    for n in (7, 10, 2000):
        obj = wrap(n)
        err = None
        try:
            result = has_spoiler(obj)
        except Exception as exc:  # noqa: BLE001
            result, err = None, "%s: %s" % (type(exc).__name__, exc)
        ok = (result is True and err is None)
        all_true = all_true and ok
        report["has_spoiler_deep"].append({
            "depth": n,
            "result": result,
            "exception": err,
            "expected": True,
            "pass": ok,
        })

    # 2) 端到端：深度 7 的 hidden 数据注入 workbuddy_task，观察横幅与 spoiler_files
    tmp = tempfile.mkdtemp(prefix="qa_impl_e2e_")
    try:
        for depth in (3, 7):
            data = wrap(depth, LEAF)
            client = LLMClient(
                {"meta": {"mode": "workbuddy"}, "experts": {}, "model_tiers": {}},
                out_dir=tmp,
            )
            fp = client.workbuddy_task("E99", "测试专家", "检查 %s", data, "正文",
                                       {"chapter_no": 8})
            with open(fp, encoding="utf-8") as fh:
                text = fh.read()
            banner = "本包含剧透" in text
            sf_count = len(client.spoiler_files)
            sf_has_fp = fp in client.spoiler_files
            ok = banner and sf_count == 1 and sf_has_fp
            all_true = all_true and ok
            report["e2e_workbuddy_task"].append({
                "depth": depth,
                "banner_present": banner,
                "spoiler_files_count": sf_count,
                "spoiler_files_contains_this_pack": sf_has_fp,
                "pack_path": os.path.relpath(fp, tmp),
                "expected_banner": True,
                "pass": ok,
            })
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    report["verdict"] = "通过" if all_true else "不通过"
    out = os.path.join(HERE, "_impl_spoiler_e2e.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print("verdict=", report["verdict"])
    for r in report["has_spoiler_deep"]:
        print("  has_spoiler d=%-4d result=%-5s err=%s pass=%s" % (
            r["depth"], r["result"], r["exception"], r["pass"]))
    for r in report["e2e_workbuddy_task"]:
        print("  e2e d=%-2d banner=%-5s spoiler_files=%d pass=%s" % (
            r["depth"], r["banner_present"], r["spoiler_files_count"], r["pass"]))
    print("结果已写入:", out)
    return 0 if all_true else 1


if __name__ == "__main__":
    sys.exit(main())
