# -*- coding: utf-8 -*-
"""C132-ITER：1B 探针 II —— 修装置后重测（循环抑制 + 跨字段 schema + V4 全量比对）。

C131 的裁决是 INVALID，原因是 V5 截断率 0.4545 > 0.20 使格式统计不可信。复盘
发现三处装置缺陷，且其中一处是自伤：

  ① 为求「纯贪心确定性」，把 `repeat_penalty` 由 ollama 默认的 1.1 设成 1.0 ——
     确定性来自 temperature=0/top_k=1，与 repeat_penalty 无关，等于主动关掉了
     仓库默认的循环抑制器。C131 的 45% 截断里，输出来回复述检查指令，正是循环。
  ② schema 只有字段与枚举，`status` 与 `findings` 条数的一致性没有任何语法强制，
     所以「自洽 0/33」是**装置没做这件事**，不是模型做不到。预检已证明：
     `anyOf` + `const` + `minItems/maxItems` 会被语法真正强制执行（P1/P2 实测
     把模型偏好压过了），而 `allOf` / `if/then` 被 API 接受却**静默不执行**（P4）。
  ③ V4 只抽 5 包重跑，C131 复算全量 66 条 sa256 后实际只有 63/66 一致，抽样门给假绿。

预算不动（512）：C131 已完成输出 eval_count 最大 239，512 已达其 2.1 倍，
SYS 契约最坏合规输出估约 180 token；截断者全部恰好撞 512，属无界循环而非预算不足。
预算是否另有作用，交给消融 {512,1024}×{1.0,1.1} 实测判定，不靠推测。

单变量仍是「输出约束方式」：A=跨字段 schema，B=无约束；循环抑制与预算是两臂共享常量。

用法：
  python c132_l1_probe.py --mode main       # 33 包 × 2 臂 + V4 全量重跑
  python c132_l1_probe.py --mode ablation   # 15 个曾截断包 × 4 格
  python c132_l1_probe.py --mode analyze
"""
from __future__ import unicode_literals

import argparse
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.request

import safe_url

HERE = os.path.dirname(os.path.abspath(__file__)) or "."
PACK_DIR = os.path.join("output", "c130_route_ab", "on", "质检任务")
C131_LOG = os.path.join("output", "c131_l1_probe", "run_log.json")
OUT_DIR = os.path.join("output", "c132_l1_probe2")
MODEL = "openbmb/minicpm5:latest"

SEVERITIES = ("critical", "warning", "info")
STATUSES = ("findings", "no_finding", "insufficient")

SYS = (
    "你是小说质检判定器。只输出一个 JSON 对象，不要输出任何解释文字。\n"
    "格式：{\"status\":\"findings|no_finding|insufficient\",\"findings\":[{\"severity\":"
    "\"critical|warning|info\",\"title\":\"...\",\"detail\":\"...\",\"evidence\":\"...\"}]}\n"
    "规则：\n"
    "1) status=findings 时 findings 必须非空；status=no_finding 或 insufficient 时 findings 必须为空数组。\n"
    "2) evidence 必须逐字复制【正文原句】或【台账行】（形如 文件名 行[ID]），"
    "不得改写、不得概括、不得引用本任务包的检查指令或格式说明。\n"
    "3) 证据不足、无法判定时用 status=insufficient，不要猜测。\n"
    "4) 最多输出 3 条 findings；每条 detail 不超过 60 字，evidence 不超过 40 字。\n"
)

ITEM = {
    "type": "object",
    "properties": {
        "severity": {"type": "string", "enum": list(SEVERITIES)},
        "title": {"type": "string"},
        "detail": {"type": "string"},
        "evidence": {"type": "string"},
    },
    "required": ["severity", "title", "detail", "evidence"],
}

# C132 核心装置：跨字段约束用 anyOf 双分支表达（预检 P3 证明被接受且生效）。
# 不用 allOf/if-then：预检 P4 显示 API 接受但静默不执行，比报错更危险。
SCHEMA = {
    "anyOf": [
        {"type": "object",
         "properties": {"status": {"type": "string", "const": "findings"},
                        "findings": {"type": "array", "minItems": 1, "maxItems": 3,
                                     "items": ITEM}},
         "required": ["status", "findings"]},
        {"type": "object",
         "properties": {"status": {"type": "string",
                                   "enum": ["no_finding", "insufficient"]},
                        "findings": {"type": "array", "maxItems": 0}},
         "required": ["status", "findings"]},
    ]
}

# 预算 512：C131 已完成输出 eval_count 最大 239（2.1 倍余量）；最坏合规输出估约 180 token。
# repeat_penalty 1.1 / repeat_last_n 64 = ollama 默认值，C131 曾错误地设为 1.0。
OPTIONS = {"temperature": 0, "seed": 42, "num_ctx": 8192, "num_predict": 512,
           "top_k": 1, "top_p": 0.0, "min_p": 0.0,
           "repeat_penalty": 1.1, "repeat_last_n": 64}
THINK = False

FENCE_RE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$")
PUNCT_RE = re.compile(r"[\s\u3000，。！？；：、,.!?;:\"'“”‘’（）()《》〈〉…—\-~]")
PLACEHOLDER_RE = re.compile(r"^[\[【〔<〈]?\s*(正文|原文|台账|此处|略|省略|原文位置)[^\]】〕>〉]*[\]】〕>〉]?$")
METADESC_RE = re.compile(r"检查指令|输出格式|无问题输出|逐字复制|不得改写|不得概括|任务包|severity|findings|JSON")
QUOTE_RE = re.compile(r"[“\"「『']([^”\"」』']{8,})[”\"」』']")
MIN_EVIDENCE_CHARS = 8
ID_RE = re.compile(r"^[A-Za-z]{1,4}[-_]?\d{1,6}$")
VACUOUS_LITERALS = frozenset(["无", "暂无", "未发现", "无问题", "无异常", "空", "n/a",
                              "na", "none", "null", "-", "—", "略"])


def norm_ws(s):
    return re.sub(r"[\s\u3000]+", "", s or "")


def norm_punct(s):
    return PUNCT_RE.sub("", s or "")


def post(endpoint, path, body, timeout=300):
    req = urllib.request.Request(
        endpoint.rstrip("/") + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    with safe_url.safe_urlopen(req, timeout=timeout) as r:
        return json.load(r)


def detect_loop(text, max_p=200, min_repeats=3, cover=0.5):
    """检出周期型循环（LLM 卡住的典型形态）。返回 (period, repeats) 或 (None, None)。

    边界（必须随报告留痕）：只能检出「尾部出现 ≥3 次相同片段且覆盖 ≥50% 输出」的
    周期循环；非周期型的漫游复述检不出，属已登记残余风险。
    """
    n = len(text or "")
    if n < 60:
        return None, None
    best = (None, None)
    for p in range(1, min(max_p, n // min_repeats) + 1):
        seg = text[-p:]
        if len(norm_ws(seg)) < 8:
            continue
        cnt = text.count(seg)
        if cnt >= min_repeats and p * cnt >= cover * n:
            if best[0] is None or p < best[0]:
                best = (p, cnt)
    # 截断落在周期边界内时，尾部片段可能是半个周期：再按「倒数第二个片段」试一次
    if best[0] is None:
        for p in range(1, min(max_p, n // min_repeats) + 1):
            seg = text[-(2 * p):-p] if len(text) > 2 * p else ""
            if len(norm_ws(seg)) < 8:
                continue
            if text.endswith(seg) and text.count(seg) >= min_repeats:
                best = (p, text.count(seg))
                break
    return best


def parse_envelope(text):
    s = (text or "").strip()
    s = FENCE_RE.sub("", s).strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        return json.loads(s), None
    except Exception as ex:
        start, end = s.find("{"), s.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(s[start:end + 1]), None
            except Exception:
                pass
        return None, str(ex)[:120]


def validate(env):
    """返回 (format_valid, self_consistent)。"""
    if not isinstance(env, dict):
        return False, False
    if env.get("status") not in STATUSES:
        return False, False
    fs = env.get("findings")
    if not isinstance(fs, list):
        return False, False
    for it in fs:
        if not isinstance(it, dict):
            return False, False
        if it.get("severity") not in SEVERITIES:
            return False, False
        for k in ("title", "detail", "evidence"):
            if not isinstance(it.get(k), str) or not it[k].strip():
                return False, False
    empty = len(fs) == 0
    ok = (env["status"] == "findings" and not empty) or \
         (env["status"] in ("no_finding", "insufficient") and empty)
    return True, ok


def split_sections(pack_text):
    t = pack_text or ""
    i_body, i_instr, i_outline = t.find("## 正文"), t.find("## 检查指令"), t.find("## 章纲")
    instr_end = i_outline if i_outline > 0 else (i_body if i_body > 0 else len(t))
    instr = t[i_instr:instr_end] if i_instr >= 0 else ""
    body = t[i_body:] if i_body >= 0 else ""
    return instr, body


def ledger_span(instr):
    """台账 JSON 内嵌在指令段：31 包 `…（JSON，作为判定依据）：{}`、2 包 E2 `状态表：{}`。"""
    i = instr.find("：{")
    if i < 0:
        i = instr.find(":{")
    if i >= 0:
        j = instr.rfind("}")
        if j > i:
            return instr[i + 1:j + 1]
    a, b = instr.find("{"), instr.rfind("}")
    return instr[a:b + 1] if 0 <= a < b else ""


def classify_evidence(f, pack_text):
    raw_ev = f.get("evidence") or ""
    ev = norm_ws(raw_ev)
    if not ev or ev.lower() in VACUOUS_LITERALS:
        return False, "vacuous"
    if len(ev) < MIN_EVIDENCE_CHARS and not ID_RE.match(ev):
        return False, "vacuous"
    instr, body = split_sections(pack_text)
    if ev in norm_ws(body):
        return True, "body"
    if ev in norm_ws(ledger_span(instr)):
        return True, "ledger"
    if ev in norm_ws(instr):
        return True, "instruction"
    return False, "none"


def evidence_kind(ev_raw, found, source, pack_text):
    ev = norm_ws(ev_raw)
    if PLACEHOLDER_RE.match(ev) or ev in ("【正文原文】", "[正文原文]", "<正文原文>"):
        return "placeholder"
    if source == "vacuous":
        return "vacuous"
    if found:
        return "quoted_" + source
    if METADESC_RE.search(ev_raw or ""):
        return "metadesc"
    instr, body = split_sections(pack_text)
    for q in QUOTE_RE.findall(ev_raw or ""):
        qn = norm_ws(q)
        if len(qn) >= MIN_EVIDENCE_CHARS and (qn in norm_ws(body)
                                             or qn in norm_ws(ledger_span(instr))):
            return "quoted_but_wrapped"
    return "none"


def evidence_check(findings, pack_text):
    hits, approx = 0, 0
    src = {"body": 0, "ledger": 0, "instruction": 0, "vacuous": 0, "none": 0}
    kinds = {}
    for f in findings or []:
        found, source = classify_evidence(f, pack_text)
        if found:
            hits += 1
            approx += 1
        else:
            ev = norm_punct(f.get("evidence"))
            if ev and len(ev) >= MIN_EVIDENCE_CHARS and ev in norm_punct(pack_text):
                approx += 1
        src[source] += 1
        k = evidence_kind(f.get("evidence"), found, source, pack_text)
        kinds[k] = kinds.get(k, 0) + 1
    return hits, approx, src, kinds


def one_call(endpoint, pack_text, structured, options=None):
    body = {"model": MODEL, "stream": False, "think": THINK,
            "messages": [{"role": "system", "content": SYS},
                         {"role": "user", "content": pack_text}],
            "options": options or OPTIONS}
    if structured:
        body["format"] = SCHEMA
    t0 = time.time()
    try:
        d = post(endpoint, "/api/chat", body)
        err = None
    except Exception as ex:
        raw = getattr(ex, "read", lambda: b"")()
        return {"api_error": raw.decode("utf-8", "replace")[:200] or str(ex)[:200],
                "elapsed_sec": round(time.time() - t0, 2)}
    msg = (d.get("message") or {}).get("content", "") or ""
    env, perr = parse_envelope(msg)
    valid, consist = validate(env)
    per, cnt = detect_loop(msg)
    return {"api_error": None, "elapsed_sec": round(time.time() - t0, 2),
            "done_reason": d.get("done_reason"), "eval_count": d.get("eval_count"),
            "prompt_eval_count": d.get("prompt_eval_count"),
            "output_sha256": hashlib.sha256(msg.encode("utf-8")).hexdigest()[:16],
            "output_chars": len(msg),
            "loop_detected": per is not None, "loop_period": per, "loop_repeats": cnt,
            "parse_error": perr, "format_valid": valid, "self_consistent": consist,
            "status": (env or {}).get("status") if valid else None,
            "n_findings": len(env.get("findings") or []) if valid else 0,
            "output_head": msg[:240].replace("\n", " "),
            "findings": (env.get("findings") or []) if valid else []}


def load_packs(only=None):
    root = os.path.join(HERE, PACK_DIR)
    names = sorted(n for n in os.listdir(root) if n.endswith(".md"))
    out = []
    for n in names:
        if only is not None and n not in only:
            continue
        with io.open(os.path.join(root, n), encoding="utf-8") as f:
            out.append({"pack": n, "text": f.read()})
    return out


def c131_truncated_packs():
    """消融对象取 C131 实测截断的 15 包（A 臂），来源为已入库工件，不靠人工记忆。"""
    p = os.path.join(HERE, C131_LOG)
    d = json.load(io.open(p, encoding="utf-8"))
    return sorted(r["pack"] for r in d["records"]
                  if r["schema"].get("done_reason") == "length")


def _flush(path, log):
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(log, f, ensure_ascii=False, indent=2)


def _meta(crit, args, packs, tag):
    m = {"change_id": "C132-ITER", "criteria_hash": crit["criteria_hash"],
         "endpoint": args.endpoint, "model": MODEL, "options": OPTIONS,
         "schema_cross_field": "anyOf+const+minItems/maxItems（预检 P1/P2/P3 证明被强制执行）",
         "pack_count": len(packs), "tag": tag,
         "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
         "note_not_signature": "探针证据，非 UAT 签字；不回写正文、不进生成上下文"}
    gap = {"outline_empty": 0, "ledger_absent": 0}
    for p in packs:
        ins, _ = split_sections(p["text"])
        outline = p["text"][p["text"].find("## 章纲"):p["text"].find("## 正文")]
        if not outline.replace("## 章纲", "").strip():
            gap["outline_empty"] += 1
        if not ledger_span(ins).strip():
            gap["ledger_absent"] += 1
    m["sample_gaps"] = {"outline_empty_packs": gap["outline_empty"],
                        "ledger_absent_packs": gap["ledger_absent"],
                        "note": "章纲为空 / 无台账 的包，弃答属正确行为，不计入能力缺陷"}
    try:
        with safe_url.safe_urlopen(args.endpoint.rstrip("/") + "/api/tags", timeout=10) as r:
            tl = json.load(r).get("models", [])
        m["models"] = [{"name": x["name"], "size": x["size"], "digest": x.get("digest")}
                       for x in tl if x["name"] == MODEL]
    except Exception as ex:
        m["models_error"] = str(ex)[:120]
    return m


def run_main(endpoint, root, crit):
    packs = load_packs()
    log = {"meta": _meta(crit, argparse.Namespace(endpoint=endpoint), packs, "main"),
           "records": []}
    path = os.path.join(root, "run_log.json")
    for p in packs:
        rec = {"pack": p["pack"]}
        for arm, structured in (("schema", True), ("raw", False)):
            r = one_call(endpoint, p["text"], structured)
            if r.get("api_error") is None and r.get("format_valid"):
                hits, approx, src, kinds = evidence_check(r["findings"], p["text"])
                r.update({"evidence_hits": hits, "evidence_approx": approx,
                          "evidence_sources": src, "evidence_kinds": kinds})
            else:
                r.update({"evidence_hits": 0, "evidence_approx": 0,
                          "evidence_sources": {"body": 0, "ledger": 0, "instruction": 0,
                                               "vacuous": 0, "none": 0},
                          "evidence_kinds": {}})
            rec[arm] = r
        log["records"].append(rec)
        _flush(path, log)
        print("[C132] %-22s schema=%s/%s(%s) raw=%s/%s" % (
            p["pack"], rec["schema"].get("status"), rec["schema"].get("n_findings"),
            rec["schema"].get("done_reason"), rec["raw"].get("status"),
            rec["raw"].get("n_findings")))
        sys.stdout.flush()

    # V4 全量比对：33 包全部在 schema 臂重跑一次（C131 只抽 5 包，给过假绿）
    det = {"checked": 0, "matched_status_n": 0, "matched_sha": 0, "sample": []}
    for p in packs:
        first = next(r for r in log["records"] if r["pack"] == p["pack"])["schema"]
        again = one_call(endpoint, p["text"], True)
        ok = (first.get("status") == again.get("status") and
              first.get("n_findings") == again.get("n_findings"))
        ok_sha = first.get("output_sha256") == again.get("output_sha256")
        det["checked"] += 1
        det["matched_status_n"] += 1 if ok else 0
        det["matched_sha"] += 1 if ok_sha else 0
        if not ok:
            det["sample"].append({"pack": p["pack"], "first": first.get("status"),
                                  "again": again.get("status"),
                                  "first_n": first.get("n_findings"),
                                  "again_n": again.get("n_findings")})
    det["all_consistent"] = det["checked"] == len(packs) and \
        det["matched_status_n"] == det["checked"]
    log["determinism"] = det
    log["meta"]["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _flush(path, log)
    print("[C132] V4 全量比对：status+条数 %d/%d 一致，sha256 %d/%d 相同" % (
        det["matched_status_n"], det["checked"], det["matched_sha"], det["checked"]))
    return log


def run_ablation(endpoint, root, crit):
    """15 个曾截断包 × {512,1024}×{1.0,1.1}，A 臂单变量归因：截断到底由谁造成。"""
    names = c131_truncated_packs()
    packs = load_packs(only=set(names))
    assert len(packs) == len(names), "消融样本数与 C131 截断包数不符"
    cells = []
    for budget in (512, 1024):
        for rp in (1.0, 1.1):
            o = dict(OPTIONS)
            o["num_predict"] = budget
            o["repeat_penalty"] = rp
            cells.append(("b%d_rp%s" % (budget, str(rp).replace(".", "")), o))
    log = {"meta": _meta(crit, argparse.Namespace(endpoint=endpoint), packs, "ablation"),
           "cells": [c[0] for c in cells], "records": []}
    path = os.path.join(root, "ablation_log.json")
    for p in packs:
        rec = {"pack": p["pack"]}
        for name, opt in cells:
            r = one_call(endpoint, p["text"], True, options=opt)
            r.pop("findings", None)
            rec[name] = r
        log["records"].append(rec)
        _flush(path, log)
        print("[C132-ABL] %-22s %s" % (p["pack"], " ".join(
            "%s=%s/%s" % (c, rec[c].get("done_reason"), rec[c].get("loop_detected"))
            for c in log["cells"])))
        sys.stdout.flush()
    log["meta"]["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _flush(path, log)
    return log


def analyze(root, crit):
    path = os.path.join(root, "run_log.json")
    log = json.load(io.open(path, encoding="utf-8"))
    recs = log["records"]
    n = len(recs)

    def arm_stats(arm):
        st = {"n": n, "api_error": 0, "format_valid": 0, "self_consistent": 0,
              "abstain": 0, "no_finding": 0, "findings": 0, "truncated": 0,
              "looping": 0, "total_findings": 0, "evidence_hits": 0,
              "evidence_approx": 0, "elapsed_sum": 0.0, "eval_sum": 0,
              "evidence_source_mix": {"body": 0, "ledger": 0, "instruction": 0,
                                      "vacuous": 0, "none": 0},
              "evidence_kind_mix": {}, "loop_periods": []}
        for r in recs:
            x = r[arm]
            if x.get("api_error"):
                st["api_error"] += 1
                continue
            if x.get("done_reason") == "length":
                st["truncated"] += 1
            if x.get("loop_detected"):
                st["looping"] += 1
                st["loop_periods"].append(x.get("loop_period"))
            if x.get("format_valid"):
                st["format_valid"] += 1
                if x.get("self_consistent"):
                    st["self_consistent"] += 1
                s = x.get("status")
                if s == "insufficient":
                    st["abstain"] += 1
                elif s == "no_finding":
                    st["no_finding"] += 1
                elif s == "findings":
                    st["findings"] += 1
            st["total_findings"] += x.get("n_findings", 0)
            st["evidence_hits"] += x.get("evidence_hits", 0)
            st["evidence_approx"] += x.get("evidence_approx", 0)
            for k, v in (x.get("evidence_sources") or {}).items():
                st["evidence_source_mix"][k] = st["evidence_source_mix"].get(k, 0) + v
            for k, v in (x.get("evidence_kinds") or {}).items():
                st["evidence_kind_mix"][k] = st["evidence_kind_mix"].get(k, 0) + v
            st["elapsed_sum"] += x.get("elapsed_sec", 0.0)
            st["eval_sum"] += x.get("eval_count") or 0
        for k in ("format_valid", "self_consistent", "abstain", "no_finding",
                  "truncated", "looping"):
            st[k + "_rate"] = round(st[k] / n, 4) if n else 0.0
        tf = st["total_findings"]
        st["evidence_hit_rate"] = round(st["evidence_hits"] / tf, 4) if tf else None
        st["evidence_body_rate"] = (round(st["evidence_source_mix"]["body"] / tf, 4)
                                    if tf else None)
        st["evidence_approx_rate"] = (round(st["evidence_approx"] / tf, 4) if tf else None)
        st["evidence_vacuous_rate"] = (round(st["evidence_source_mix"]["vacuous"] / tf, 4)
                                       if tf else None)
        st["elapsed_mean_sec"] = round(st["elapsed_sum"] / n, 2) if n else 0.0
        return st

    A, B = arm_stats("schema"), arm_stats("raw")
    det = log.get("determinism") or {}
    both = all(("schema" in r and "raw" in r) for r in recs)
    gates = [
        {"id": "V1", "ok": n == crit["sample"]["pack_count_expected"] and both,
         "detail": "完成 %d/%d，两臂齐全=%s" % (n, crit["sample"]["pack_count_expected"], both)},
        {"id": "V2", "ok": A["api_error"] == 0 and B["api_error"] == 0,
         "detail": "api_error A=%d B=%d" % (A["api_error"], B["api_error"])},
        {"id": "V3", "ok": bool(log["meta"].get("models")),
         "detail": "模型：%s" % (log["meta"].get("models") or "未取到")},
        {"id": "V4", "ok": bool(det.get("all_consistent")),
         "detail": "全量 %s/%s 一致（status+条数），sha256 %s/%s" % (
             det.get("matched_status_n"), det.get("checked"),
             det.get("matched_sha"), det.get("checked"))},
        {"id": "V5", "ok": A["truncated_rate"] <= 0.20,
         "detail": "A 臂截断率 %.4f" % A["truncated_rate"]},
    ]
    valid = all(g["ok"] for g in gates)

    fmt_ok = A["format_valid_rate"] >= 0.90
    have = A["total_findings"] > 0
    ev_ok = have and A["evidence_hit_rate"] is not None and A["evidence_hit_rate"] >= 0.80
    ab_ok = 0.0 < A["abstain_rate"] < 1.0
    gain = B["format_valid_rate"] < A["format_valid_rate"]
    # 跨字段约束是否被语法真正强制：A 臂自洽率必须 = 1.0（否则只是模型自觉）
    enforced = A["self_consistent_rate"] == 1.0

    if not valid:
        verdict = "INVALID"
    elif fmt_ok and ev_ok and ab_ok and gain and enforced:
        verdict = "L1_DIRECT_OK"
    elif not fmt_ok:
        verdict = "L1_FORMAT_UNSTABLE"
    elif not ev_ok and have:
        verdict = "L1_EVIDENCE_WEAK"
    else:
        verdict = "L1_CANDIDATE_ONLY"

    reasons = []
    if not fmt_ok:
        reasons.append("format_valid_rate<0.90")
    if not have:
        reasons.append("no_findings_at_all（命中率无定义）")
    elif not ev_ok:
        reasons.append("evidence_hit_rate<0.80")
    if not ab_ok:
        reasons.append("abstain_rate 不在 (0,1)")
    if not gain:
        reasons.append("B 臂格式合法率不低于 A 臂")
    if not enforced:
        reasons.append("A 臂自洽率 %.4f ≠1.0，跨字段约束未被语法完全强制"
                       % A["self_consistent_rate"])
    if A["looping"]:
        reasons.append("检出周期循环 %d 包（A 臂）" % A["looping"])

    summary = {
        "change_id": "C132-ITER", "criteria_hash": crit["criteria_hash"],
        "pack_count": n, "validity_gates": gates, "valid": valid,
        "arm_schema": A, "arm_raw": B,
        "constraint_enforced": enforced,
        "verdict": verdict, "verdict_reason_codes": reasons,
        "format_gain_from_constraint": round(A["format_valid_rate"] - B["format_valid_rate"], 4),
        "verdict_rule": {"format_valid_rate_min": 0.90, "evidence_hit_rate_min": 0.80,
                         "abstain_rate_range": "(0,1)", "truncated_rate_max": 0.20,
                         "require_constraint_gain": True,
                         "require_cross_field_enforced": True},
        "sample_gaps": log["meta"].get("sample_gaps"),
        "determinism": det,
        "cost": {"local_inference": True, "billed_amount": 0,
                 "note": "本地推理无外部计费，不得伪造 usage"},
        "cannot_conclude": crit.get("cannot_conclude", []),
        "predicted_outcome": crit.get("predicted_outcome"),
    }
    with io.open(os.path.join(root, "probe_summary.json"), "w",
                 encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    return summary


def analyze_ablation(root):
    log = json.load(io.open(os.path.join(root, "ablation_log.json"), encoding="utf-8"))
    cells = log["cells"]
    out = {}
    for c in cells:
        n = len(log["records"])
        tr = sum(1 for r in log["records"] if r[c].get("done_reason") == "length")
        lp = sum(1 for r in log["records"] if r[c].get("loop_detected"))
        ev = sum(r[c].get("eval_count") or 0 for r in log["records"])
        t = sum(r[c].get("elapsed_sec") or 0 for r in log["records"])
        out[c] = {"n": n, "truncated": tr, "truncated_rate": round(tr / n, 4),
                  "looping": lp, "eval_sum": ev, "elapsed_sum": round(t, 1)}
    s = {"change_id": "C132-ITER", "cells": out,
         "reading": "对比 b512_rp10 与 b512_rp11 即「循环抑制」的边际；"
                    "b1024_rp10 与 b512_rp10 即「预算」的边际（若预算有效，"
                    "截断率应显著下降；若几乎不变，说明是循环而非预算）"}
    with io.open(os.path.join(root, "ablation_summary.json"), "w",
                 encoding="utf-8", newline="\n") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)
    return s


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="main",
                    choices=("main", "ablation", "analyze", "analyze-ablation"))
    ap.add_argument("--endpoint", default="http://127.0.0.1:11435")
    ap.add_argument("--out-root", default=OUT_DIR)
    ap.add_argument("--criteria", default="c132_l1_probe2_criteria.json")
    args = ap.parse_args(argv)

    crit = json.load(io.open(os.path.join(HERE, args.criteria), encoding="utf-8"))
    root = os.path.join(HERE, args.out_root)
    if not os.path.isdir(root):
        os.makedirs(root)

    if args.mode == "main":
        run_main(args.endpoint, root, crit)
        s = analyze(root, crit)
        print("[C132] 裁决 %s（%s）" % (s["verdict"], ", ".join(s["verdict_reason_codes"]) or "全项达标"))
    elif args.mode == "ablation":
        run_ablation(args.endpoint, root, crit)
        print("[C132] 消融 %s" % json.dumps(analyze_ablation(root)["cells"], ensure_ascii=False))
    elif args.mode == "analyze":
        s = analyze(root, crit)
        print("[C132] 裁决 %s" % s["verdict"])
    else:
        print("[C132] 消融读数 %s" % json.dumps(analyze_ablation(root)["cells"],
                                            ensure_ascii=False))


if __name__ == "__main__":
    main()
