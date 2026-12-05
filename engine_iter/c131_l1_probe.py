# -*- coding: utf-8 -*-
"""C131-ITER：MiniCPM5-1B 的 L1 最小能力探针（只量格式/弃答/证据可定位）。

第一性：这三个量都能机械判定，不需要人工金标准——所以在没有标注数据的阶段，
先回答「1B 能不能稳定产出结构合法、证据可核验的结论」，再谈判定对错。

设计（判据 c131_l1_probe_criteria.json 运行前冻结）：
  A 臂 = JSON Schema 结构化输出（ollama format）
  B 臂 = 无约束自由输出
  单变量只差约束方式；其余全部相同（同包、同模型、temperature=0、seed=42、串行）。

纪律：产物独立目录，不回写正文、不进生成上下文；本地推理不产生账单。

用法：
  python c131_l1_probe.py --endpoint http://127.0.0.1:11435
  python c131_l1_probe.py --analyze-only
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

import safe_url  # C131：遵循 C119 既定约定，传输走 safe_url.safe_urlopen

HERE = os.path.dirname(os.path.abspath(__file__)) or "."
PACK_DIR = os.path.join("output", "c130_route_ab", "on", "质检任务")
OUT_DIR = os.path.join("output", "c131_l1_probe")
MODEL = "openbmb/minicpm5:latest"

SEVERITIES = ("critical", "warning", "info")
STATUSES = ("findings", "no_finding", "insufficient")

SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": list(STATUSES)},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "severity": {"type": "string", "enum": list(SEVERITIES)},
                    "title": {"type": "string"},
                    "detail": {"type": "string"},
                    "evidence": {"type": "string"},
                },
                "required": ["severity", "title", "detail", "evidence"],
            },
        },
    },
    "required": ["status", "findings"],
}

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

FENCE_RE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$")
PUNCT_RE = re.compile(r"[\s\u3000，。！？；：、,.!?;:\"'“”‘’（）()《》〈〉…—\-~]")

# C131 revision 4：烟测实测 evidence="无" 被判为可核验——单字「无」在 3881 字正文里
# 必然出现，属偶然子串命中，会让证据命中率变成噪声。故对「可核验」加两条限定：
#   ① 去空白后至少 MIN_EVIDENCE_CHARS 字（约 8 字以上偶然命中概率近零）；
#   ② 形如 CP001 / EVT-0003 的台账编号即使不足 8 字也算（台账引用的合法短证据）。
# 短于此的记为 vacuous，按判据仍算「未命中」（分母不变），另单列 vacuous 率作观测。
MIN_EVIDENCE_CHARS = 8
ID_RE = re.compile(r"^[A-Za-z]{1,4}[-_]?\d{1,6}$")
VACUOUS_LITERALS = frozenset(["无", "暂无", "未发现", "无问题", "无异常", "空", "n/a",
                              "na", "none", "null", "-", "—", "略"])
# C131 revision 5：证据命中率 0 会把三种完全不同的失效混成一个数字，必须拆开看——
#   实引用原文 / 占位符（【正文原文】） / 元描述（复述「检查指令」「输出格式」） / 空
# 拆开后 strict 命中率仍是主判据（分母不变），其余只作诊断，不改任何及格线。
PLACEHOLDER_RE = re.compile(r"^[\[【〔<〈]?\s*(正文|原文|台账|此处|略|省略|原文位置)[^\]】〕>〉]*[\]】〕>〉]?$")
METADESC_RE = re.compile(r"检查指令|输出格式|无问题输出|逐字复制|不得改写|不得概括|任务包|severity|findings|JSON")
QUOTE_RE = re.compile(r"[“\"「『']([^”\"」』']{8,})[”\"」』']")

OPTIONS = {"temperature": 0, "seed": 42, "num_ctx": 8192, "num_predict": 512,
           # C131 revision 3：烟测显示 temperature=0 下仍不确定（同包两次不同结论）。
           # 加严为纯贪心：top_k=1 / top_p=0 / min_p=0 / repeat_penalty=1.0。
           "top_k": 1, "top_p": 0.0, "min_p": 0.0, "repeat_penalty": 1.0}

# C131 revision 2：MiniCPM5 默认 think=true，thinking 令牌会吃满 num_predict 导致
# content 为空（烟测 4/4 空输出）。两臂统一关闭思考，单变量仍只差输出约束方式。
THINK = False


def norm_ws(s):
    return re.sub(r"[\s\u3000]+", "", s or "")


def norm_punct(s):
    return PUNCT_RE.sub("", s or "")


def post(endpoint, path, body, timeout=300):
    req = urllib.request.Request(
        endpoint.rstrip("/") + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    # 传输层：CI bandit 对裸 urlopen 报 B310（medium，会让 QA job 失败）。
    # 按 C119 已确立的仓库约定改用 safe_url.safe_urlopen——它先校验 scheme/host
    # 再委托同一个 urllib 调用，不改请求体、参数与解析，故不影响任何测量结果。
    with safe_url.safe_urlopen(req, timeout=timeout) as r:
        return json.load(r)


def parse_envelope(text):
    """剥离代码围栏后解析；不做任何语义修补（判据限定）。"""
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
    ok_consistency = (env["status"] == "findings" and not empty) or \
                     (env["status"] in ("no_finding", "insufficient") and empty)
    return True, ok_consistency


def split_sections(pack_text):
    """把任务包切成 (检查指令段, 正文段)，用于分辨证据来源是否被指令污染（R8）。"""
    t = pack_text or ""
    i_body = t.find("## 正文")
    i_instr = t.find("## 检查指令")
    i_outline = t.find("## 章纲")
    instr_end = i_outline if i_outline > 0 else (i_body if i_body > 0 else len(t))
    instr = t[i_instr:instr_end] if i_instr >= 0 else ""
    body = t[i_body:] if i_body >= 0 else ""
    return instr, body


def ledger_span(instr):
    """台账 JSON 内嵌在「检查指令」段里，实测两种写法：
    31 包为 `…（JSON，作为判定依据）：{...}`，2 包 E2 为 `状态表：{...}`。
    统一以「全角/半角冒号紧跟 {」为锚，避免把指令里的 `[{severity,…}]` 格式说明
    当成台账（那会把 instruction 污染误记为 ledger）。"""
    i = instr.find("：{")
    if i < 0:
        i = instr.find(":{")
    if i >= 0:
        j = instr.rfind("}")
        if j > i:
            return instr[i + 1:j + 1]
    a, b = instr.find("{"), instr.rfind("}")  # 回退：无冒号锚点时按首尾大括号
    return instr[a:b + 1] if 0 <= a < b else ""


def classify_evidence(f, pack_text):
    """返回 (found, source)：source ∈ body / ledger / instruction / vacuous / none。"""
    raw_ev = f.get("evidence") or ""
    ev = norm_ws(raw_ev)
    if not ev:
        return False, "vacuous"
    if ev.lower() in VACUOUS_LITERALS:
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
    """把一条 evidence 归到「为什么算/不算命中」的具象类别。
    只作诊断：主判据仍是 found（严格子串 + 最小长度），分母不变。"""
    ev = norm_ws(ev_raw)
    # 占位符必须先判：它通常很短（如【正文原文】6 字），若先走长度门槛会被归成 vacuous，
    # 从而丢掉「模型拿占位符冒充证据」这个最关键的失效形态。
    if PLACEHOLDER_RE.match(ev) or ev in ("【正文原文】", "[正文原文]", "<正文原文>"):
        return "placeholder"
    if source == "vacuous":
        return "vacuous"
    if found:
        return "quoted_" + source            # quoted_body / quoted_ledger / quoted_instruction
    if METADESC_RE.search(ev_raw or ""):
        return "metadesc"
    instr, body = split_sections(pack_text)
    for q in QUOTE_RE.findall(ev_raw or ""):
        qn = norm_ws(q)
        if len(qn) >= MIN_EVIDENCE_CHARS and (qn in norm_ws(body) or qn in norm_ws(ledger_span(instr))):
            return "quoted_but_wrapped"       # 真引用原文，但外面套了「文本中提到…」
    return "none"


def evidence_check(findings, pack_text):
    """主口径：严格子串命中（含最小长度限定）；同时按来源分类，量化 R8 污染。"""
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


def one_call(endpoint, pack_text, structured):
    body = {"model": MODEL, "stream": False, "think": THINK,
            "messages": [{"role": "system", "content": SYS},
                         {"role": "user", "content": pack_text}],
            "options": OPTIONS}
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
    return {"api_error": None, "elapsed_sec": round(time.time() - t0, 2),
            "done_reason": d.get("done_reason"), "eval_count": d.get("eval_count"),
            "prompt_eval_count": d.get("prompt_eval_count"),
            "output_head": msg[:200].replace("\n", " "),
            "output_sha256": hashlib.sha256(msg.encode("utf-8")).hexdigest()[:16],
            "parse_error": perr, "format_valid": valid, "self_consistent": consist,
            "status": (env or {}).get("status") if valid else None,
            "n_findings": len(env.get("findings") or []) if valid else 0,
            "findings": (env.get("findings") or []) if valid else []}


def load_packs():
    root = os.path.join(HERE, PACK_DIR)
    names = sorted(n for n in os.listdir(root) if n.endswith(".md"))
    out = []
    for n in names:
        with io.open(os.path.join(root, n), encoding="utf-8") as f:
            out.append({"pack": n, "text": f.read()})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint", default="http://127.0.0.1:11435")
    ap.add_argument("--out-root", default=OUT_DIR)
    ap.add_argument("--criteria", default="c131_l1_probe_criteria.json")
    ap.add_argument("--max-packs", type=int, default=0)
    ap.add_argument("--analyze-only", action="store_true", dest="analyze_only")
    args = ap.parse_args(argv)

    with io.open(os.path.join(HERE, args.criteria), encoding="utf-8") as f:
        crit = json.load(f)
    root = os.path.join(HERE, args.out_root)
    if not os.path.isdir(root):
        os.makedirs(root)

    if args.analyze_only:
        s = analyze(root, crit)
        print("[C131] 裁决 %s" % s["verdict"])
        return

    packs = load_packs()
    if args.max_packs:
        packs = packs[:args.max_packs]

    meta = {"change_id": "C131-ITER", "criteria_hash": crit["criteria_hash"],
            "endpoint": args.endpoint, "model": MODEL,
            "options": OPTIONS, "pack_count": len(packs),
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "note_not_signature": "探针证据，非 UAT 签字；不回写正文、不进生成上下文"}
    # 样本边界实测（不是探针造成的偏差，是生产任务包的实况）：
    # 章纲段是否为空、检查指令段内是否内嵌台账 JSON。两者都直接影响「弃答」的可归因性——
    # 输入本身缺料时弃答是正确行为，不能读成模型能力缺陷。
    gap = {"outline_empty": 0, "ledger_absent": 0, "instr_chars": [],
           "body_chars": []}
    for p in packs:
        ins, bd = split_sections(p["text"])
        outline = p["text"][p["text"].find("## 章纲"):p["text"].find("## 正文")]
        if not outline.replace("## 章纲", "").strip():
            gap["outline_empty"] += 1
        if not ledger_span(ins).strip():
            gap["ledger_absent"] += 1
        gap["instr_chars"].append(len(ins))
        gap["body_chars"].append(len(bd))
    meta["sample_gaps"] = {
        "outline_empty_packs": gap["outline_empty"],
        "ledger_absent_packs": gap["ledger_absent"],
        "instr_chars_min_max": [min(gap["instr_chars"]), max(gap["instr_chars"])],
        "body_chars_min_max": [min(gap["body_chars"]), max(gap["body_chars"])],
        "note": "章纲为空 / 无台账 的包，模型弃答属正确行为，不得计入能力缺陷",
    }
    try:
        with safe_url.safe_urlopen(args.endpoint.rstrip("/") + "/api/tags", timeout=10) as r:
            tl = json.load(r).get("models", [])
        meta["models"] = [{"name": m["name"], "size": m["size"],
                           "digest": m.get("digest")} for m in tl if m["name"] == MODEL]
    except Exception as ex:
        meta["models_error"] = str(ex)[:120]

    log = {"meta": meta, "records": []}
    log_path = os.path.join(root, "run_log.json")

    def flush():
        with io.open(log_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(log, f, ensure_ascii=False, indent=2)

    for p in packs:
        rec = {"pack": p["pack"]}
        for arm, structured in (("schema", True), ("raw", False)):
            r = one_call(args.endpoint, p["text"], structured)
            if r.get("api_error") is None and r.get("format_valid"):
                hits, approx, src, kinds = evidence_check(r["findings"], p["text"])
                r["evidence_hits"] = hits
                r["evidence_approx"] = approx
                r["evidence_sources"] = src
                r["evidence_kinds"] = kinds
                r["evidence_empty"] = sum(1 for f in r["findings"]
                                          if not norm_ws(f.get("evidence")))
            else:
                r["evidence_hits"] = 0
                r["evidence_approx"] = 0
                r["evidence_sources"] = {"body": 0, "ledger": 0, "instruction": 0,
                                         "vacuous": 0, "none": 0}
                r["evidence_kinds"] = {}
                r["evidence_empty"] = 0
            # revision 5：findings 必须留在日志里才能事后审计「证据到底写了什么」；
            # 首轮把它 pop 掉，导致 18 条证据无法复核——这是装置缺陷，不是省事
            rec[arm] = r
        log["records"].append(rec)
        flush()
        print("[C131] %-22s schema=%s/%s raw=%s/%s" % (
            p["pack"], rec["schema"].get("status"), rec["schema"].get("n_findings"),
            rec["raw"].get("status"), rec["raw"].get("n_findings")))
        sys.stdout.flush()

    log["meta"]["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    flush()

    # V4 确定性抽检：前 5 包在 schema 臂重跑一次，比对 status 与 findings 条数
    det = {"checked": 0, "matched": 0, "sample": []}
    for p in packs[:5]:
        first = next(r for r in log["records"] if r["pack"] == p["pack"])["schema"]
        again = one_call(args.endpoint, p["text"], True)
        same = (first.get("status") == again.get("status") and
                first.get("n_findings") == again.get("n_findings"))
        det["checked"] += 1
        det["matched"] += 1 if same else 0
        det["sample"].append({"pack": p["pack"], "first": first.get("status"),
                              "again": again.get("status"),
                              "first_n": first.get("n_findings"),
                              "again_n": again.get("n_findings"), "same": same})
    det["consistent"] = det["checked"] > 0 and det["matched"] == det["checked"]
    log["determinism"] = det
    flush()
    print("[C131] 确定性抽检 %d/%d 一致" % (det["matched"], det["checked"]))

    s = analyze(root, crit, log=log)
    print("[C131] 裁决 %s -> %s" % (s["verdict"], os.path.join(root, "probe_summary.json")))


def analyze(root, crit, log=None):
    if log is None:
        with io.open(os.path.join(root, "run_log.json"), encoding="utf-8") as f:
            log = json.load(f)
    recs = log["records"]
    n = len(recs)

    def arm_stats(arm):
        st = {"n": n, "api_error": 0, "format_valid": 0, "self_consistent": 0,
              "abstain": 0, "no_finding": 0, "findings": 0,
              "truncated": 0, "total_findings": 0, "evidence_hits": 0,
              "evidence_approx": 0, "elapsed_sum": 0.0, "eval_sum": 0,
              "evidence_empty_total": 0,
              "evidence_source_mix": {"body": 0, "ledger": 0, "instruction": 0,
                                      "vacuous": 0, "none": 0},
              "evidence_kind_mix": {}}
        for r in recs:
            x = r[arm]
            if x.get("api_error"):
                st["api_error"] += 1
                continue
            if x.get("done_reason") == "length":
                st["truncated"] += 1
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
            st["evidence_empty_total"] += x.get("evidence_empty", 0)
            for k, v in (x.get("evidence_sources") or {}).items():
                st["evidence_source_mix"][k] = st["evidence_source_mix"].get(k, 0) + v
            for k, v in (x.get("evidence_kinds") or {}).items():
                st["evidence_kind_mix"][k] = st["evidence_kind_mix"].get(k, 0) + v
            st["elapsed_sum"] += x.get("elapsed_sec", 0.0)
            st["eval_sum"] += x.get("eval_count") or 0
        st["format_valid_rate"] = round(st["format_valid"] / n, 4) if n else 0.0
        st["abstain_rate"] = round(st["abstain"] / n, 4) if n else 0.0
        st["no_finding_rate"] = round(st["no_finding"] / n, 4) if n else 0.0
        st["truncated_rate"] = round(st["truncated"] / n, 4) if n else 0.0
        st["self_consistent_rate"] = round(st["self_consistent"] / n, 4) if n else 0.0
        st["evidence_hit_rate"] = (round(st["evidence_hits"] / st["total_findings"], 4)
                                   if st["total_findings"] else None)
        st["evidence_body_rate"] = (round(st["evidence_source_mix"]["body"] /
                                          st["total_findings"], 4)
                                    if st["total_findings"] else None)
        st["evidence_approx_rate"] = (round(st["evidence_approx"] / st["total_findings"], 4)
                                      if st["total_findings"] else None)
        st["evidence_vacuous_rate"] = (round(st["evidence_source_mix"]["vacuous"] /
                                             st["total_findings"], 4)
                                       if st["total_findings"] else None)
        # 诊断口径：真引用原文但被「文本中提到…」包装过，严格子串判死，故单列
        st["evidence_wrapped_quote_rate"] = (
            round(st["evidence_kind_mix"].get("quoted_but_wrapped", 0) /
                  st["total_findings"], 4) if st["total_findings"] else None)
        st["evidence_placeholder_rate"] = (
            round(st["evidence_kind_mix"].get("placeholder", 0) /
                  st["total_findings"], 4) if st["total_findings"] else None)
        st["elapsed_mean_sec"] = round(st["elapsed_sum"] / n, 2) if n else 0.0
        return st

    A, B = arm_stats("schema"), arm_stats("raw")
    both_arms = all(("schema" in r and "raw" in r) for r in recs)
    gates = [
        # V1 依判据原文「33 包 × 2 臂全部产出响应（无缺包）」严格实现：缺一包即 INVALID，
        # 不允许用 --max-packs 的小样本冒充完整样本通过本门。
        {"id": "V1", "ok": n == crit["sample"]["pack_count_expected"] and both_arms,
         "detail": "完成包数 %d / 期望 %d，两臂齐全=%s" % (
             n, crit["sample"]["pack_count_expected"], both_arms)},
        {"id": "V2", "ok": A["api_error"] == 0 and B["api_error"] == 0,
         "detail": "api_error schema=%d raw=%d" % (A["api_error"], B["api_error"])},
        {"id": "V3", "ok": bool(log["meta"].get("models")),
         "detail": "模型可见：%s" % (log["meta"].get("models") or "未取到")},
        {"id": "V4", "ok": True, "detail": "确定性抽检见 determinism 段"},
        {"id": "V5", "ok": A["truncated_rate"] <= 0.20,
         "detail": "schema 臂截断率 %.2f" % A["truncated_rate"]},
    ]
    det = log.get("determinism") or {}
    if det:
        gates[3]["ok"] = det.get("consistent", False)
        gates[3]["detail"] = "重跑一致 %s/%s" % (det.get("matched"), det.get("checked"))
    valid = all(g["ok"] for g in gates)

    fmt_ok = A["format_valid_rate"] >= 0.90
    have_findings = A["total_findings"] > 0
    # 命中率的分母是 findings 条数：若全程 0 条，命中率在数学上无定义（None），
    # 此时既不能算达标也不能算 <0.80，按判据「未全绿」归入 CANDIDATE_ONLY，
    # 不得读成 EVIDENCE_WEAK（那是「有结论但引用不可核验」，性质完全不同）。
    ev_ok = have_findings and A["evidence_hit_rate"] is not None and \
        A["evidence_hit_rate"] >= 0.80
    ab_ok = 0.0 < A["abstain_rate"] < 1.0
    gain = B["format_valid_rate"] < A["format_valid_rate"]

    if not valid:
        verdict = "INVALID"
    elif fmt_ok and ev_ok and ab_ok and gain:
        verdict = "L1_DIRECT_OK"
    elif not fmt_ok:
        verdict = "L1_FORMAT_UNSTABLE"
    elif not ev_ok and have_findings:
        verdict = "L1_EVIDENCE_WEAK"
    else:
        verdict = "L1_CANDIDATE_ONLY"

    reasons = []
    if not fmt_ok:
        reasons.append("format_valid_rate<0.90")
    if not have_findings:
        reasons.append("no_findings_at_all（命中率无定义）")
    elif not ev_ok:
        reasons.append("evidence_hit_rate<0.80")
    if not ab_ok:
        reasons.append("abstain_rate 不在 (0,1)")
    if not gain:
        reasons.append("B 臂格式合法率不低于 A 臂，约束增益不成立")
    if A["evidence_source_mix"]["instruction"] > 0:
        reasons.append("存在 evidence 引自检查指令（R8 污染）%d 条"
                       % A["evidence_source_mix"]["instruction"])
    if A["evidence_source_mix"]["vacuous"] > 0:
        reasons.append("存在空证据/过短证据 %d 条（如「无」），不计命中"
                       % A["evidence_source_mix"]["vacuous"])
    km = A["evidence_kind_mix"]
    if km.get("placeholder"):
        reasons.append("存在占位符冒充证据 %d 条（如【正文原文】）" % km["placeholder"])
    if km.get("metadesc"):
        reasons.append("存在复述指令/格式说明当证据 %d 条" % km["metadesc"])
    if km.get("quoted_but_wrapped"):
        reasons.append("真引用原文但被包装前缀判死 %d 条（严格口径下不计命中，属 R7）"
                       % km["quoted_but_wrapped"])

    summary = {
        "change_id": "C131-ITER", "criteria_hash": crit["criteria_hash"],
        "pack_count": n, "validity_gates": gates, "valid": valid,
        "sample_gaps": log["meta"].get("sample_gaps"),
        "arm_schema": A, "arm_raw": B,
        "format_gain_from_constraint": round(A["format_valid_rate"] - B["format_valid_rate"], 4),
        "verdict": verdict,
        "verdict_reason_codes": reasons,
        "verdict_rule": {
            "format_valid_rate_min": 0.90, "evidence_hit_rate_min": 0.80,
            "abstain_rate_range": "(0,1)", "require_constraint_gain": True},
        "cost": {"local_inference": True, "billed_amount": 0,
                 "note": "本地推理无外部计费，不得伪造 usage"},
        "cannot_conclude": crit.get("cannot_conclude", []),
        "determinism": det,
    }
    with io.open(os.path.join(root, "probe_summary.json"), "w",
                 encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    return summary


if __name__ == "__main__":
    main()
