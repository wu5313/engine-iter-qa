# -*- coding: utf-8 -*-
"""whitelist_apply.py — 误报白名单的人工落地工具（零第三方依赖）

闭环链路：
    review_queue.transition(rejected, 理由) → false_positive_samples.csv
    → review_queue.whitelist_candidates() 候选（全部来源）→ 【人工显式点名】
    → config.repetition.whitelist → repetition.check_text/check_corpus 消费

第一性原理：白名单是「全局放行」，一旦写错会静默压制真发现。因此：
1. 不提供 --all / 自动全量落地；必须用 --phrase 逐条显式点名；
2. 短语必须出现在「已驳回且有理由」的样本候选中；工单状态在落地时
   重新核验，若被改回 confirmed/open，立刻拒绝；
3. 同一短语有多个来源时，任一个未驳回即拒绝（全局放行不能建立在局部证据上）；
4. 只改 config.repetition.whitelist 一个数组，文本级最小补丁，不改配置文件
   其余排版；写前后都做深度对比，除该数组外有任何差异即拒绝；
5. 原子替换 + 跨进程锁 + JSONL 审计，可人查、可回退。

用法：
  python whitelist_apply.py --queue <review_queue.csv> --config <config.json> \
      --phrase "有意复现的台词" [--phrase "..."] [--actor 姓名] [--dry-run]
"""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime

import repetition
import review_queue


class WhitelistError(Exception):
    """任何不满足人工确认/配置契约的情况都显式拒绝，不静默跳过。"""


MAX_PHRASE_CHARS = 24


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _load_config(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            text = f.read()
        cfg = json.loads(text)
    except (OSError, ValueError) as ex:
        raise WhitelistError("配置读取/解析失败：%s（%s）" % (path, ex))
    if not isinstance(cfg, dict) or not isinstance(cfg.get("repetition"), dict):
        raise WhitelistError("配置缺少 repetition 对象：%s" % path)
    wl = cfg["repetition"].get("whitelist")
    if not isinstance(wl, list) or any(not isinstance(x, str) for x in wl):
        raise WhitelistError("repetition.whitelist 必须是字符串数组：%s" % path)
    return cfg, text, wl


def _array_span(text, key="whitelist"):
    """定位唯一的 `"whitelist": [...]` 数组，返回 [ 与 ] 的下标。

    JSON 文本里扫描而非 json.dumps 重写：整份配置重排会产生几百行无关 diff，
    人工审计无法确认「只改了白名单」。键出现次数不为 1 即 fail-closed。
    """
    pat = re.compile(r'"%s"\s*:\s*\[' % re.escape(key))
    hits = list(pat.finditer(text))
    if len(hits) != 1:
        raise WhitelistError("配置中 %s 数组出现 %d 次（要求恰好 1 次）"
                             % (key, len(hits)))
    start = hits[0].end() - 1
    depth = 0
    in_str = False
    escaped = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return start, i
    raise WhitelistError("配置中 %s 数组未闭合" % key)


def _patch(text, phrases, key="whitelist"):
    start, end = _array_span(text, key)
    inner = text[start + 1:end]
    quoted = [json.dumps(p, ensure_ascii=False) for p in phrases]
    if not inner.strip():
        new_inner = " " + ", ".join(quoted) + " "
    else:
        tail = re.search(r"(\s*)$", inner).group(1)
        body = inner[:len(inner) - len(tail)].rstrip()
        if not body:
            raise WhitelistError("白名单数组内容异常，拒绝补丁")
        indent = tail.split("\n")[-1] if "\n" in tail else "  "
        joined = "," + "".join("\n" + indent + q for q in quoted)
        new_inner = body + joined + tail
    return text[:start + 1] + new_inner + text[end:]


def _canon(phrase):
    """与 repetition.check_text 同口径：去标点后精确匹配句子。

    误报样本里的短语来自引号文案，常带逗号/顿号；直接落地会永远匹配不上
    已去标点的句子——这是典型的契约破裂，故在落地前统一归一化。
    """
    return re.sub(repetition.PUNCT, "", phrase).strip()


def _normalize_phrases(phrases):
    if not phrases:
        raise WhitelistError("至少显式指定一条 --phrase；不提供全量自动落地")
    out = []
    for p in phrases:
        if not isinstance(p, str):
            raise WhitelistError("--phrase 必须是字符串")
        raw = p.strip()
        if not raw or len(raw) > MAX_PHRASE_CHARS or any(ord(c) < 32 for c in raw):
            raise WhitelistError("非法短语（空/超长/含控制字符）：%r" % p)
        p = _canon(raw)
        if not p:
            raise WhitelistError("短语归一化后为空：%r" % raw)
        if p not in out:
            out.append(p)
    return out


def _evidence(queue_path, phrases):
    """逐条校验人工驳回证据；返回可审计的 sources。"""
    rows = review_queue.issues(queue_path)
    by_id = {str(r.get("issue_id", "")): r for r in rows}
    candidates = review_queue.whitelist_candidates(queue_path)
    sources = []
    for phrase in phrases:
        hits = [c for c in candidates
                if _canon(str(c.get("phrase", ""))) == phrase]
        if not hits:
            raise WhitelistError(
                "短语不在误报候选中：%s（须先 rejected 并写理由）" % phrase)
        decisions = []
        raws = []
        for c in hits:
            iid = str(c.get("issue_id", ""))
            row = by_id.get(iid)
            if not row or row.get("status") != "rejected":
                raise WhitelistError(
                    "短语 %s 的来源工单 %s 当前非 rejected，拒绝落地" % (phrase, iid))
            decision = str(row.get("decision") or "").strip()
            if not decision:
                raise WhitelistError("来源工单 %s 无驳回理由，拒绝落地" % iid)
            decisions.append({"issue_id": iid, "decision": decision})
            if c.get("phrase") not in raws:
                raws.append(c.get("phrase"))
        # 全局放行不能只凭「有驳回样本」：若同一短语还被确认为真问题，拒绝。
        conflicts = []
        for row in rows:
            if str(row.get("status", "")) == "rejected":
                continue
            text = " ".join([row.get("title", ""), row.get("finding", "")])
            if any(_canon(p) == phrase
                   for p in review_queue.extract_phrases(text)):
                conflicts.append(str(row.get("issue_id", "")))
        if conflicts:
            raise WhitelistError(
                "短语 %s 仍被工单 %s 判定为真问题，拒绝全局放行"
                % (phrase, ",".join(conflicts)))
        sources.append({"phrase": phrase, "raw_candidates": raws,
                        "sources": decisions})
    return sources


def _verify_only_whitelist(before, after, expected):
    """深度对比：除 repetition.whitelist 外任何变化即拒绝。"""
    a = json.loads(json.dumps(before))
    b = json.loads(json.dumps(after))
    a["repetition"]["whitelist"] = []
    b["repetition"]["whitelist"] = []
    if a != b:
        raise WhitelistError("补丁造成白名单以外的配置变化，拒绝写入")
    if after["repetition"]["whitelist"] != expected:
        raise WhitelistError("补丁后白名单与预期不一致，拒绝写入")


def apply(config_path, queue_path, phrases, audit_path=None, actor="",
          dry_run=False):
    """把人工确认的误报候选落地为白名单；返回结构化结果。"""
    phrases = _normalize_phrases(phrases)
    sources = _evidence(queue_path, phrases)
    cfg, _text, wl = _load_config(config_path)
    missing = [p for p in phrases if p not in wl]
    result = {
        "config": os.path.abspath(config_path),
        "queue": os.path.abspath(queue_path),
        "requested": phrases,
        "applied": [],
        "skipped": [p for p in phrases if p in wl],
        "sources": [s for s in sources if s["phrase"] in missing],
        "dry_run": bool(dry_run),
        "audit": None,
    }
    if not missing:
        return result
    if dry_run:
        result["applied"] = missing
        return result

    from ledger import file_lock
    base = os.path.dirname(os.path.abspath(config_path)) or "."
    audit = audit_path or os.path.join(base, "whitelist_audit.jsonl")
    with file_lock(base, "whitelist_apply.lock"):
        cfg, text, wl = _load_config(config_path)
        missing = [p for p in phrases if p not in wl]
        if not missing:
            result["applied"] = []
            result["skipped"] = phrases
            return result
        sha_before = _sha(config_path)
        new_text = _patch(text, missing)
        try:
            new_cfg = json.loads(new_text)
        except ValueError as ex:
            raise WhitelistError("补丁后配置不是合法 JSON：%s" % ex)
        expected = wl + missing
        _verify_only_whitelist(cfg, new_cfg, expected)
        fd, tmp = tempfile.mkstemp(prefix=".whitelist_", suffix=".tmp", dir=base)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
                f.write(new_text)
            os.replace(tmp, config_path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        record = {
            "at": _now(),
            "actor": actor or "",
            "config": os.path.abspath(config_path),
            "queue": os.path.abspath(queue_path),
            "phrases": missing,
            "sources": [s for s in sources if s["phrase"] in missing],
            "config_sha256_before": sha_before,
            "config_sha256_after": _sha(config_path),
        }
        parent = os.path.dirname(os.path.abspath(audit))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(audit, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        result["applied"] = missing
        result["skipped"] = [p for p in phrases if p not in missing]
        result["sources"] = [s for s in sources if s["phrase"] in missing]
        result["audit"] = os.path.abspath(audit)
    return result


def main():
    ap = argparse.ArgumentParser(description="人工确认的误报候选落地为重复检测白名单")
    ap.add_argument("--queue", required=True, help="review_queue.csv 路径")
    ap.add_argument("--config", required=True, help="config.json 路径")
    ap.add_argument("--phrase", action="append", default=[], help="显式点名的短语，可重复")
    ap.add_argument("--audit", default=None, help="审计 JSONL 路径（默认配置同目录）")
    ap.add_argument("--actor", default="", help="操作人（写入审计，不用于自动批准）")
    ap.add_argument("--dry-run", action="store_true", help="只输出计划，不写盘")
    args = ap.parse_args()
    try:
        out = apply(args.config, args.queue, args.phrase, args.audit,
                    args.actor, args.dry_run)
    except WhitelistError as ex:
        print("[fail-closed] %s" % ex, file=sys.stderr)
        return 2
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
