# -*- coding: utf-8 -*-
"""C124-ITER：CI 可移植子集门禁（默认关闭，零行为变化）。

背景
----
engine_iter 全量套件里有 69 项断言的成立条件不是「引擎行为」，
而是「作者本机工作区的字节表示」：
冻结的 SHA256 常数是在一份 CRLF/LF 混合的工作区上算出来的
（例如 reliability_kill_drill.py 为 CRLF=208、prepare_uat.py 为 CRLF=0），
任何于异地机器（含 GitHub Actions 的 windows-latest）重新检出的副本
都无法复现该字节序列；另有 3 项直接断言 d:\\MoE-AI\\engine_iter 这个绝对路径，
1 项依赖被 .gitignore 排除的 _c0*_runtime 运行时资产。
这不是引擎缺陷，而是「内容哈希建在工作区字节表示上」的判据设计缺陷；
结构性整改（哈希归一化 + 全链重冻）属后续独立变更号，不在本变更内做。

本文件只做一件事：当且仅当显式设置环境变量 CI_PORTABLE_SUBSET=1 时，
把清单内这 69 项标记为 skip 并打印计数；不设该变量时（作者本机的权威
全量运行）本钩子立即返回，收集结果、用例集合、判定行为与 C124 之前完全一致。

纪律
----
1. 跳过项逐条登记在 c124_ci_portable_allowlist.json，必须带 category 与
   reason，category 只能取固定枚举（见下），不可由测试自己声明。
2. 跳过一律打印汇总，不静默；未命中（清单里的用例已不存在/改名）也打印，
   由 qa_c124.py 在本机侧断言一致性，避免清单腐烂后仍假装通过。
3. 本钩子不改变任何断言内容、不修改任何判据、不放宽任何业务门槛；
   它只是承认某些断言在异地机器上不具备成立条件。
"""
from __future__ import unicode_literals

import io
import json
import os

ALLOWED_CATEGORIES = (
    "eol_byte_repr",          # 冻结哈希依赖工作区换行字节表示
    "machine_abs_path",       # 断言作者本机绝对路径
    "runtime_asset_absent",   # 依赖被 .gitignore 排除的运行时资产
    "upstream_cascade",       # 上游不可移植断言失败导致的状态推演
)

# C124：控制台安全标签。CI（windows-latest）的 stdout 编码可能是 cp1252，
# 直接 print 中文会 UnicodeEncodeError 并让 pytest 以 INTERNALERROR 崩溃
# （本轮实测踩到）。故凡是会写到控制台的字符串一律只用 ASCII；
# 中文的完整理由保留在 c124_ci_portable_allowlist.json 里。
LABEL_ASCII = {
    "eol_byte_repr": "frozen sha256 depends on worktree EOL bytes",
    "machine_abs_path": "asserts author-machine absolute path",
    "runtime_asset_absent": "requires gitignored runtime asset",
    "upstream_cascade": "status derived from upstream non-portable failure",
}

HERE = os.path.dirname(os.path.abspath(__file__))
ALLOWLIST = os.path.join(HERE, "c124_ci_portable_allowlist.json")
ENV_FLAG = "CI_PORTABLE_SUBSET"


def _load_allowlist():
    with io.open(ALLOWLIST, encoding="utf-8") as f:
        data = json.load(f)
    by_node = {}
    bad = []
    for e in data.get("entries", []):
        cat = e.get("category")
        if cat not in ALLOWED_CATEGORIES or not e.get("reason"):
            bad.append(e.get("node_id"))
            continue
        by_node[e["node_id"].replace("\\", "/")] = e
    return by_node, bad


def pytest_collection_modifyitems(config, items):
    if os.environ.get(ENV_FLAG) != "1":
        return
    by_node, bad = _load_allowlist()
    if bad:
        raise SystemExit("[C124] illegal allowlist entries (bad category or empty reason): %s"
                         % ", ".join(str(b) for b in bad))

    counts = {}
    hit = set()
    for item in items:
        node = item.nodeid.replace("\\", "/")
        entry = by_node.get(node)
        if entry is None:
            continue
        hit.add(node)
        cat = entry["category"]
        counts[cat] = counts.get(cat, 0) + 1
        item.add_marker(_skip_marker(cat))

    missing = sorted(set(by_node) - hit)
    summary = ", ".join("%s=%d" % (k, counts[k]) for k in sorted(counts)) or "none"
    print("[C124] CI portable subset: allowlist=%d skipped=%d categories=%s"
          % (len(by_node), len(hit), summary))
    if missing:
        print("[C124] WARNING %d allowlist nodes not collected (renamed/removed/missing file): %s"
              % (len(missing), ", ".join(missing)))


def _skip_marker(category):
    import pytest
    return pytest.mark.skip(
        reason="[C124][%s] %s; see c124_ci_portable_allowlist.json"
               % (category, LABEL_ASCII[category]))
