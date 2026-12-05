#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""性能回归门槛检查器（只读基线，不发起任何压测、不修改 engine）。

用法：
    python _perf_gate.py
    python _perf_gate.py --gate _perf_gate.json \
        --concurrency _concurrency_wide.json \
        --memory _memory_longrun.json \
        --out _perf_gate_result.json

输入：
    gate        阈值定义（scope 必须为 local_baseline_not_production_slo）
    concurrency 本地并发基线
    memory      本地 210 轮内存长稳基线

输出：
    out        每项 actual / threshold / pass / status / reason + 总 pass

状态三态：通过 / 不通过 / 待核实。字段缺失一律「待核实」，绝不默认通过。
退出码：0=全部通过；1=存在不通过；2=存在待核实且无不通过。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DEFAULT_GATE = HERE / "_perf_gate.json"
DEFAULT_CONCURRENCY = HERE / "_concurrency_wide.json"
DEFAULT_MEMORY = HERE / "_memory_longrun.json"
DEFAULT_OUT = HERE / "_perf_gate_result.json"

EXPECTED_SCOPE = "local_baseline_not_production_slo"
_MISSING = object()


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} 顶层不是 JSON object")
    return data


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_path(data: dict[str, Any], dotted: str) -> Any:
    """按点分路径取值；任一层缺失返回 _MISSING。支持 'a.b.0.c' 形式的列表下标。"""
    node: Any = data
    for part in dotted.split("."):
        if isinstance(node, dict):
            if part not in node:
                return _MISSING
            node = node[part]
        elif isinstance(node, list):
            if not part.lstrip("-").isdigit():
                return _MISSING
            idx = int(part)
            if idx < 0 or idx >= len(node):
                return _MISSING
            node = node[idx]
        else:
            return _MISSING
    return node


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def extract_actual(
    spec: dict[str, Any], sources: dict[str, dict[str, Any]]
) -> tuple[Any, str | None]:
    """返回 (actual, 缺失原因)。缺失原因非 None 时判为待核实。"""
    source = spec.get("source")
    if source not in sources:
        return None, f"未知数据源 source={source!r}，仅支持 {sorted(sources)}"

    data = sources[source]
    paths = spec.get("jsonpath")
    if isinstance(paths, str):
        paths = [paths]
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) for p in paths):
        return None, f"jsonpath 配置非法：{paths!r}"

    reduce_op = spec.get("reduce", "value")
    values: list[Any] = []
    missing: list[str] = []

    for path in paths:
        value = resolve_path(data, path)
        if value is _MISSING or value is None:
            missing.append(path)
        else:
            values.append((path, value))

    if missing:
        return None, f"{source} 中字段缺失：{', '.join(missing)}"

    if reduce_op == "value":
        if len(values) != 1:
            return None, f"reduce=value 要求恰好 1 个 jsonpath，实际 {len(values)} 个"
        actual = values[0][1]
    elif reduce_op == "max":
        if not all(is_number(v) for _, v in values):
            return None, f"reduce=max 要求全部为数值，实际 {values!r}"
        actual = max(v for _, v in values)
    elif reduce_op == "len":
        if len(values) != 1:
            return None, f"reduce=len 要求恰好 1 个 jsonpath，实际 {len(values)} 个"
        container = values[0][1]
        if not isinstance(container, (list, dict, str, tuple)):
            return None, f"reduce=len 的目标不可求长度：{values[0][0]!r}"
        actual = len(container)
    else:
        return None, f"未知 reduce 操作：{reduce_op!r}"

    if not is_number(actual):
        return None, f"解析结果不是数值：{actual!r}"
    if isinstance(actual, float) and (actual != actual or actual in (float("inf"), float("-inf"))):
        return None, f"解析结果非有限数值：{actual!r}"
    return actual, None


def compare(actual: float, op: str, threshold: float) -> tuple[bool, str]:
    if op == "<=":
        return actual <= threshold, "<="
    if op == ">=":
        return actual >= threshold, ">="
    if op == "==":
        return actual == threshold, "=="
    raise ValueError(f"未知比较操作 op={op!r}")


def format_number(value: float) -> str:
    if isinstance(value, int) or float(value).is_integer():
        return str(int(value))
    return f"{value:.6g}"


def build_reason(
    spec: dict[str, Any], actual: float | None, passed: bool | None, missing_reason: str | None
) -> str:
    threshold = spec.get("threshold")
    op = spec.get("op", "<=")
    unit = spec.get("unit", "")
    if missing_reason is not None:
        return f"待核实：{missing_reason}；不得按默认通过处理，需补齐基线字段或修正 jsonpath 后重跑。"
    if passed is None:
        return "待核实：比较未能完成。"
    lhs, rhs = format_number(actual), format_number(threshold)
    who = f"{lhs} {op} {rhs}"
    if not passed:
        return f"不通过：实际 {who} {unit} 未满足门槛，超出基线允许范围。"
    if threshold == 0:
        return f"通过：实际 {who} {unit}，零容忍项达标。"
    margin = (threshold - actual) if op == "<=" else (actual - threshold)
    if actual:
        tail = f"（相对实测 +{margin / abs(actual) * 100:.1f}%）"
    else:
        tail = ""
    return f"通过：实际 {who} {unit}，距门槛余量 {format_number(margin)} {unit}{tail}。"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="本地性能基线回归门槛检查（不发起压测）")
    parser.add_argument("--gate", type=Path, default=DEFAULT_GATE, help="门槛参数 JSON")
    parser.add_argument("--concurrency", type=Path, default=DEFAULT_CONCURRENCY, help="并发基线 JSON")
    parser.add_argument("--memory", type=Path, default=DEFAULT_MEMORY, help="内存长稳基线 JSON")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="结果输出 JSON")
    args = parser.parse_args(argv)

    paths = {"gate": args.gate, "concurrency": args.concurrency, "memory": args.memory}
    for name, path in paths.items():
        if not path.is_file():
            raise FileNotFoundError(f"{name} 文件不存在：{path}")

    gate = load_json(args.gate)
    scope = gate.get("scope")
    if scope != EXPECTED_SCOPE:
        raise ValueError(
            f"门槛文件 scope={scope!r}，期望 {EXPECTED_SCOPE!r}；"
            "拒绝把本地基线伪装成生产 SLO"
        )

    sources = {
        "concurrency": load_json(args.concurrency),
        "memory": load_json(args.memory),
    }
    thresholds = gate.get("thresholds")
    if not isinstance(thresholds, list) or not thresholds:
        raise ValueError("门槛文件缺少非空 thresholds 列表")

    items: list[dict[str, Any]] = []
    for spec in thresholds:
        if not isinstance(spec, dict):
            raise ValueError(f"thresholds 条目不是 object：{spec!r}")
        threshold = spec.get("threshold")
        op = spec.get("op")
        if not is_number(threshold) or op not in ("<=", ">=", "=="):
            raise ValueError(f"门槛条目 {spec.get('id')!r} 的 threshold/op 非法")

        actual, missing_reason = extract_actual(spec, sources)
        if missing_reason is not None:
            status, passed = "待核实", False
        else:
            ok, _ = compare(actual, op, threshold)
            status, passed = ("通过" if ok else "不通过"), ok

        items.append(
            {
                "id": spec.get("id"),
                "description": spec.get("description"),
                "source": spec.get("source"),
                "jsonpath": spec.get("jsonpath"),
                "reduce": spec.get("reduce", "value"),
                "op": op,
                "threshold": threshold,
                "unit": spec.get("unit"),
                "actual": actual,
                "pass": passed,
                "status": status,
                "reason": build_reason(spec, actual, passed if missing_reason is None else None, missing_reason),
                "rationale": spec.get("rationale"),
            }
        )

    n_fail = sum(i["status"] == "不通过" for i in items)
    n_pending = sum(i["status"] == "待核实" for i in items)
    n_pass = sum(i["status"] == "通过" for i in items)
    if n_fail:
        overall_status = "不通过"
    elif n_pending:
        overall_status = "待核实"
    else:
        overall_status = "通过"

    result = {
        "meta": {
            "scope": EXPECTED_SCOPE,
            "label": "本地基线回归门槛结果，非生产 SLO；未在生产环境压测",
            "gate_file": args.gate.name,
            "concurrency_file": args.concurrency.name,
            "memory_file": args.memory.name,
            "input_sha256": {name: sha256(path) for name, path in paths.items()},
            "deterministic": True,
            "note": "结果不含时间戳；相同输入必得相同输出。字段缺失一律待核实，不默认通过。",
        },
        "items": items,
        "overall": {
            "pass": overall_status == "通过",
            "status": overall_status,
            "passed": n_pass,
            "failed": n_fail,
            "pending": n_pending,
            "total": len(items),
        },
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    print(f"[{overall_status}] {n_pass}/{len(items)} 通过，{n_fail} 不通过，{n_pending} 待核实")
    for item in items:
        print(f"  {item['status']}  {item['id']}: actual={item['actual']} {item['op']} {item['threshold']}")
    print(f"结果已写入：{args.out}")

    if n_fail:
        return 1
    if n_pending:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
