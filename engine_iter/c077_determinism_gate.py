# -*- coding: utf-8 -*-
r"""c077_determinism_gate.py — C077 llama.cpp 推理确定性 A/A 门禁（零依赖）

目的：在 C076 发现同提示同种子仅 59.38% 逐字复现后，只改变 server_args，
比较 OLD（C076 冻结参数）与 NEW（--no-cache-prompt --parallel 1 --seed 5000）
在同提示、同种子、同模型、同 prompt、空 bias 下的 A/A 复现率。
判据、前置证据哈希与产物结构运行前锁定；漂移即 fail-closed。
本模块不改 prompt/bias、不接主链、不改门禁/账单、不训练、不微调。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import token_length_guide as tlg
import safe_url

DEFAULT_CRITERIA = os.path.join(HERE, "c077_determinism_gate_criteria.json")
STAGES = ("preflight", "new_pass1", "new_pass2", "old_pass1", "old_pass2",
          "compare", "full")
HEALTH_WAIT_SEC = 240


class GuideError(Exception):
    pass


def _sha256_text(text):
    return tlg._sha256_text(text)


def _sha256_file(path):
    return tlg._sha256_file(path)


def _sha256_obj(obj):
    return tlg._sha256_obj(obj)


def _now():
    return tlg._now()


def _atomic_write_json(fp, obj):
    return tlg._atomic_write_json(fp, obj)


def load_criteria(path=DEFAULT_CRITERIA):
    return tlg.load_criteria(path)


def _post_json(url, payload, timeout):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    try:
        with safe_url.safe_urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8")
    except Exception as ex:
        raise GuideError("%s 调用失败：%s: %s" % (url, type(ex).__name__, ex))
    try:
        return json.loads(raw)
    except ValueError as ex:
        raise GuideError("%s 返回非法 JSON：%s" % (url, ex))


def _seed_base(criteria):
    m = re.match(r"\s*(\d+)", str(criteria["runtime"].get("seed_rule") or ""))
    if not m:
        raise GuideError("seed_rule 缺少整数基数")
    return int(m.group(1))


def _message_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "".join(parts)
    return ""


def verify_prerequisite(criteria):
    pre = criteria["prerequisite"]
    fp = pre["report_path"]
    if not os.path.isfile(fp):
        raise GuideError("缺 C076 前置报告：%s" % fp)
    if _sha256_file(fp) != pre["report_sha256"]:
        raise GuideError("C076 前置报告 SHA256 漂移")
    with io.open(fp, encoding="utf-8-sig") as f:
        data = json.load(f)
    if data.get("criteria_id") != pre["required_criteria_id"]:
        raise GuideError("C076 前置报告 criteria_id 不匹配")
    if data.get("criteria_hash") != pre["required_criteria_hash"]:
        raise GuideError("C076 前置报告 criteria_hash 不匹配")
    if data.get("decision") != pre["required_decision"]:
        raise GuideError("C076 前置报告 decision 不匹配：%s" % data.get("decision"))
    if data.get("bias_schedule_sha256") != pre["required_bias_schedule_sha256"]:
        raise GuideError("C076 前置报告 bias_schedule_sha256 不匹配")
    if float(data.get("api_error_rate", 0.0)) < float(
            pre["required_api_error_rate_min"]):
        raise GuideError("C076 前置报告错误率异常")
    return data


def verify_preflight(criteria):
    expected = {
        "server_binary_sha256": criteria["runtime"]["server_sha256"],
        "model_sha256": criteria["runtime"]["model_sha256"],
        "model_size": int(criteria["runtime"]["model_expected_size"]),
    }
    return tlg.load_preflight(criteria, expected)


def server_args_sha256(criteria, config):
    if config not in criteria["runtime_configs"]:
        raise GuideError("未知 runtime_config：%s" % config)
    return _sha256_obj(criteria["runtime_configs"][config]["server_args_locked"])


def call_completion(criteria, prompt, max_tokens, seed):
    rt = criteria["runtime"]
    payload = {
        "model": rt["model"],
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": int(max_tokens),
        "temperature": rt["temperature"],
        "top_p": rt["top_p"],
        "seed": int(seed),
        "stop": list(rt["stop"]),
        "logit_bias": {},
        "stream": False,
        "chat_template_kwargs": dict(rt.get("chat_template_kwargs") or {}),
    }
    resp = _post_json(rt["endpoint"], payload, int(rt["timeout_sec"]))
    text = ""
    reasoning = ""
    choices = resp.get("choices") if isinstance(resp, dict) else None
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        msg = choices[0].get("message") or {}
        if isinstance(msg, dict):
            text = _message_text(msg.get("content"))
            for key in ("reasoning_content", "reasoning", "thinking"):
                if msg.get(key):
                    reasoning = _message_text(msg.get(key))
                    break
    usage = resp.get("usage") if isinstance(resp, dict) else {}
    usage = usage if isinstance(usage, dict) else {}
    return {
        "text": text,
        "reasoning": reasoning,
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "response_sha256": _sha256_obj(resp),
    }


def run_pass(criteria, config, pass_index, out_dir="", max_samples=0,
             dry_run=False, criteria_path=DEFAULT_CRITERIA):
    if config not in ("old", "new"):
        raise GuideError("config 必须为 old 或 new")
    if int(pass_index) not in (1, 2):
        raise GuideError("pass_index 必须为 1 或 2")
    ac = criteria["artifact_contract"]
    batch = criteria["batch_id"]
    out_dir = out_dir or os.path.join(HERE, ac["dir"])
    os.makedirs(out_dir, exist_ok=True)
    fp = os.path.join(out_dir, ac[config + "_pass" + str(pass_index)].replace(
        "<batch>", batch))
    try:
        verify_prerequisite(criteria)
        verify_preflight(criteria)
        profile = tlg.load_profile(criteria["inputs"]["profile_path"])
        cards = tlg.load_cards(criteria["inputs"]["cards_dir"],
                               criteria["inputs"]["card_min_files"])
        specs = tlg.build_specs(criteria, profile, cards)
        if max_samples:
            specs = specs[:int(max_samples)]
        args_sha = server_args_sha256(criteria, config)
    except Exception as ex:
        reason = "preflight_fail_closed: %s: %s" % (type(ex).__name__, ex)
        io.open(fp, "w", encoding="utf-8").close()
        return {"status": "NOT_RUN", "artifact": fp, "reason": reason,
                "count": 0}
    if dry_run:
        io.open(fp, "w", encoding="utf-8").close()
        return {"status": "NOT_RUN", "artifact": fp,
                "reason": "dry_run：未调用模型", "count": len(specs)}
    rows = []
    with io.open(fp, "w", encoding="utf-8") as rf:
        for si, spec in enumerate(specs):
            seed = _seed_base(criteria) + si
            row = {
                "sample_index": si, "bucket": spec["bucket"],
                "target_chars": spec["target_chars"],
                "prompt_sha256": _sha256_text(spec["prompt"]),
                "seed": seed, "pass_index": int(pass_index), "config": config,
                "server_args_sha256": args_sha,
                "text": "", "text_sha256": "", "reasoning": "",
                "reasoning_sha256": "", "measured_chars": None,
                "eval_count": None, "prompt_eval_count": None,
                "elapsed_sec": 0.0, "critical": [], "error": "",
                "response_sha256": "",
            }
            t0 = time.time()
            try:
                res = call_completion(criteria, spec["prompt"],
                                      spec["max_tokens"], seed)
                row["text"] = res["text"]
                row["text_sha256"] = _sha256_text(res["text"])
                row["reasoning"] = res["reasoning"]
                row["reasoning_sha256"] = _sha256_text(res["reasoning"])
                row["eval_count"] = res["completion_tokens"]
                row["prompt_eval_count"] = res["prompt_tokens"]
                row["response_sha256"] = res["response_sha256"]
                row["measured_chars"] = tlg._measured_chars(res["text"])
                row["critical"] = tlg._critical_for(
                    res["text"], criteria["inputs"]["profile_path"])
                if not res["text"].strip():
                    row["error"] = "empty_response"
            except Exception as ex:
                row["error"] = "%s: %s" % (type(ex).__name__, ex)
            row["elapsed_sec"] = round(time.time() - t0, 2)
            rows.append(row)
            rf.write(json.dumps(row, ensure_ascii=False) + "\n")
            rf.flush()
    return {"status": "MEASURED", "artifact": fp, "count": len(rows)}


def _load_rows(fp):
    if not os.path.isfile(fp):
        raise GuideError("缺 A/A 行文件：%s" % fp)
    with io.open(fp, encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    if not rows:
        raise GuideError("A/A 行文件为空：%s" % fp)
    return rows


def _aligned_pairs(rows1, rows2):
    key = lambda r: (r.get("sample_index"), r.get("bucket"),
                     r.get("target_chars"), r.get("seed"),
                     r.get("prompt_sha256"))
    d2 = {key(r): r for r in rows2}
    pairs = []
    for r1 in rows1:
        k = key(r1)
        if k in d2:
            pairs.append((r1, d2[k]))
    return pairs


def _pct(values, q):
    vals = sorted(v for v in values if isinstance(v, (int, float)))
    if not vals:
        return None
    k = (len(vals) - 1) * float(q)
    lo, hi = int(k), min(int(k) + 1, len(vals) - 1)
    return round(vals[lo] + (vals[hi] - vals[lo]) * (k - lo), 2)


def evaluate(criteria, by_config):
    out = {}
    aligned = {}
    for config in ("old", "new"):
        raw = by_config[config]
        if (isinstance(raw, (list, tuple)) and len(raw) == 2
                and isinstance(raw[0], list) and isinstance(raw[1], list)):
            pairs = _aligned_pairs(raw[0], raw[1])
        else:
            pairs = raw
        aligned[config] = pairs
        good = [(a, b) for a, b in pairs
                if not a.get("error") and not b.get("error")]
        identical = [(a, b) for a, b in good if a.get("text") == b.get("text")]
        sha_same = [(a, b) for a, b in good
                    if a.get("text_sha256") == b.get("text_sha256")]
        char_deltas = [abs(float(a["measured_chars"]) - float(b["measured_chars"]))
                       for a, b in good
                       if isinstance(a.get("measured_chars"), (int, float))
                       and isinstance(b.get("measured_chars"), (int, float))]
        eval_deltas = [abs(float(a["eval_count"]) - float(b["eval_count"]))
                       for a, b in good
                       if isinstance(a.get("eval_count"), (int, float))
                       and isinstance(b.get("eval_count"), (int, float))]
        out[config] = {
            "pairs": len(pairs),
            "identical_rate": round(len(identical) / float(len(pairs)), 4)
            if pairs else 0.0,
            "identical_text_sha256_rate": round(
                len(sha_same) / float(len(pairs)), 4) if pairs else 0.0,
            "mean_abs_chars_delta": round(
                sum(char_deltas) / float(len(char_deltas)), 2)
            if char_deltas else None,
            "mean_abs_eval_delta": round(
                sum(eval_deltas) / float(len(eval_deltas)), 2)
            if eval_deltas else None,
            "critical_pass2_minus_pass1": max(
                0, sum(len(b.get("critical") or []) for _, b in pairs)
                - sum(len(a.get("critical") or []) for a, _ in pairs)),
        }
    all_rows = []
    for pairs in aligned.values():
        for a, b in pairs:
            all_rows.extend([a, b])
    total = len(all_rows)
    out["sample_count"] = sum(len(p) for p in aligned.values())
    out["completion_rate"] = round(
        sum(1 for r in all_rows if r.get("text") and not r.get("error")) /
        float(total), 4) if total else 0.0
    out["api_error_rate"] = round(
        sum(1 for r in all_rows if r.get("error")) / float(total), 4
    ) if total else 0.0
    out["artifact_completeness"] = round(
        sum(1 for r in all_rows if r.get("text_sha256")) / float(total), 4
    ) if total else 0.0
    out["reasoning_nonempty_rate"] = round(
        sum(1 for r in all_rows if (r.get("reasoning") or "").strip()) /
        float(total), 4) if total else 0.0
    out["identical_rate_delta"] = round(
        out["new"]["identical_rate"] - out["old"]["identical_rate"], 4)
    out["new_critical"] = max(
        out["old"]["critical_pass2_minus_pass1"],
        out["new"]["critical_pass2_minus_pass1"])
    return out


def decide(metrics, criteria):
    pc = criteria["pass_conditions"]
    if metrics["sample_count"] < int(pc["min_pairs"]):
        return "INSUFFICIENT", "样本 %d < 锁定门槛 %d" % (
            metrics["sample_count"], pc["min_pairs"])
    if metrics["api_error_rate"] > float(pc["api_error_rate_max"]):
        return "ERROR", "API 错误率超过冻结门槛"
    if metrics["completion_rate"] < float(pc["completion_rate"]):
        return "ERROR", "完成率未达冻结门槛"
    if metrics["artifact_completeness"] < float(pc["artifact_completeness"]):
        return "ERROR", "产物完整率不足"
    if metrics["reasoning_nonempty_rate"] > float(pc["reasoning_nonempty_rate_max"]):
        return "INSUFFICIENT", "reasoning 非空率超门槛"
    ok = (metrics["new"]["identical_rate"] >= float(pc["new_identical_rate_min"])
          and metrics["identical_rate_delta"] >= float(
              pc["identical_rate_delta_min"])
          and metrics["new_critical"] <= int(pc["new_critical_max"]))
    return ("PASS_CANDIDATE", "确定性门禁全部满足") if ok else (
        "INEFFECTIVE", "确定性门禁未全部满足")


def _empty_report(criteria, decision, reason):
    pc = criteria["pass_conditions"]
    return {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "decision": decision, "batch_id": criteria["batch_id"],
        "sample_count": 0, "completion_rate": 0.0, "api_error_rate": 0.0,
        "artifact_completeness": 0.0, "reasoning_nonempty_rate": None,
        "old_identical_rate": None, "new_identical_rate": None,
        "identical_rate_delta": None,
        "old_identical_text_sha256_rate": None,
        "new_identical_text_sha256_rate": None,
        "old_mean_abs_chars_delta": None, "new_mean_abs_chars_delta": None,
        "old_eval_count_delta": None, "new_eval_count_delta": None,
        "new_critical": 0, "server_args_sha256": {
            "old": server_args_sha256(criteria, "old"),
            "new": server_args_sha256(criteria, "new")},
        "pass_conditions": pc, "reason": reason, "finished_at": _now(),
    }


def compare(criteria, out_dir="", criteria_path=DEFAULT_CRITERIA):
    ac = criteria["artifact_contract"]
    batch = criteria["batch_id"]
    out_dir = out_dir or os.path.join(HERE, ac["dir"])
    os.makedirs(out_dir, exist_ok=True)
    paths = {}
    for key in ("old_pass1", "old_pass2", "new_pass1", "new_pass2"):
        paths[key] = os.path.join(out_dir, ac[key].replace("<batch>", batch))
    report_fp = os.path.join(out_dir, ac["report"].replace("<batch>", batch))
    try:
        verify_prerequisite(criteria)
        preflight, pf_sha = verify_preflight(criteria)
    except Exception as ex:
        reason = "preflight_fail_closed: %s: %s" % (type(ex).__name__, ex)
        _atomic_write_json(report_fp, _empty_report(
            criteria, "NOT_RUN", reason))
        return {"status": "NOT_RUN", "reason": reason,
                "artifacts": dict(paths, report=report_fp)}
    try:
        old1 = _load_rows(paths["old_pass1"])
        old2 = _load_rows(paths["old_pass2"])
        new1 = _load_rows(paths["new_pass1"])
        new2 = _load_rows(paths["new_pass2"])
    except GuideError as ex:
        _atomic_write_json(report_fp, _empty_report(
            criteria, "NOT_RUN", str(ex)))
        return {"status": "NOT_RUN", "reason": str(ex),
                "artifacts": dict(paths, report=report_fp)}
    by_config = {"old": _aligned_pairs(old1, old2),
                 "new": _aligned_pairs(new1, new2)}
    metrics = evaluate(criteria, by_config)
    decision, reason = decide(metrics, criteria)
    report = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "decision": decision, "batch_id": criteria["batch_id"],
        "sample_count": metrics["sample_count"],
        "completion_rate": metrics["completion_rate"],
        "api_error_rate": metrics["api_error_rate"],
        "artifact_completeness": metrics["artifact_completeness"],
        "reasoning_nonempty_rate": metrics["reasoning_nonempty_rate"],
        "old_identical_rate": metrics["old"]["identical_rate"],
        "new_identical_rate": metrics["new"]["identical_rate"],
        "identical_rate_delta": metrics["identical_rate_delta"],
        "old_identical_text_sha256_rate": metrics["old"][
            "identical_text_sha256_rate"],
        "new_identical_text_sha256_rate": metrics["new"][
            "identical_text_sha256_rate"],
        "old_mean_abs_chars_delta": metrics["old"]["mean_abs_chars_delta"],
        "new_mean_abs_chars_delta": metrics["new"]["mean_abs_chars_delta"],
        "old_eval_count_delta": metrics["old"]["mean_abs_eval_delta"],
        "new_eval_count_delta": metrics["new"]["mean_abs_eval_delta"],
        "new_critical": metrics["new_critical"],
        "server_args_sha256": {
            "old": server_args_sha256(criteria, "old"),
            "new": server_args_sha256(criteria, "new")},
        "pass_conditions": criteria["pass_conditions"],
        "reason": reason, "finished_at": _now(),
    }
    report_fp = os.path.join(out_dir, ac["report"].replace("<batch>", batch))
    manifest_fp = os.path.join(out_dir, ac["manifest"].replace("<batch>", batch))
    manifest = {
        "schema_version": criteria["schema_version"],
        "criteria_id": criteria["criteria_id"],
        "criteria_hash": criteria["criteria_hash"],
        "batch_id": criteria["batch_id"], "status": decision,
        "locked_at": criteria["locked_at"],
        "endpoint": criteria["runtime"]["endpoint"],
        "model": criteria["runtime"]["model"],
        "profile_sha256": _sha256_file(criteria["inputs"]["profile_path"]),
        "cards_sha256": tlg.cards_sha256(tlg.load_cards(
            criteria["inputs"]["cards_dir"],
            criteria["inputs"]["card_min_files"])),
        "token_ids_sha256": preflight["resolved"]["sha256"],
        "server_sha256": criteria["runtime"]["server_sha256"],
        "model_sha256": criteria["runtime"]["model_sha256"],
        "preflight_sha256": pf_sha,
        "prerequisite_report_sha256": criteria["prerequisite"]["report_sha256"],
        "chat_template_kwargs_sha256": _sha256_obj(
            criteria["runtime"]["chat_template_kwargs"]),
        "sample_count": metrics["sample_count"],
        "server_args_sha256": report["server_args_sha256"],
        "artifacts": dict(paths, report=report_fp, manifest=manifest_fp),
        "reason": reason, "finished_at": _now(),
    }
    _atomic_write_json(report_fp, report)
    _atomic_write_json(manifest_fp, manifest)
    return {"status": decision, "reason": reason,
            "artifacts": manifest["artifacts"]}


class ServerSession(object):
    """C123：真实启停一个 llama-server 进程。

    C077 原实现不管理 server 生命周期，runtime_configs 的两组 server_args 只被写入
    记录的 server_args_sha256 字段，实际请求全部发往同一个已运行的 8080 进程，
    导致 old/new 必然同文本、identical_rate_delta 恒为 0.0 —— 属测量无效。
    本类按配置真实启动 / 等待就绪 / 终止，使两组参数在物理进程上分离。
    """

    def __init__(self, criteria, config, log_dir):
        self.criteria = criteria
        self.config = config
        rt = criteria["runtime"]
        cfg = criteria["runtime_configs"][config]
        self.binary = rt["server_binary"]
        self.model = rt["model_path"]
        self.args = list(cfg["server_args_locked"])
        self.cmd = [self.binary, "-m", self.model] + self.args
        self.health = rt.get("health_endpoint") or "http://127.0.0.1:8080/health"
        self.proc = None
        self.log_fp = os.path.join(log_dir, "c077_server_%s.log" % config)
        self.record = {
            "config": config,
            "label": cfg.get("label", ""),
            "server_args_locked": self.args,
            "command": " ".join(self.cmd),
            "pid": None,
            "started_at": None,
            "ready": False,
            "ready_detail": "",
            "log_path": self.log_fp,
            "terminated_by": None,
            "returncode": None,
        }

    def start(self):
        if not _port_free():
            raise GuideError("端口已被占用，拒绝在未知进程上做参数对比")
        if not os.path.isfile(self.binary):
            raise GuideError("缺 llama-server：%s" % self.binary)
        if not os.path.isfile(self.model):
            raise GuideError("缺模型：%s" % self.model)
        os.makedirs(os.path.dirname(self.log_fp) or ".", exist_ok=True)
        self.record["started_at"] = _now()
        self._log = io.open(self.log_fp, "wb")
        self.proc = subprocess.Popen(
            self.cmd, cwd=HERE, stdout=self._log, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL)
        self.record["pid"] = self.proc.pid
        ok, detail = _wait_health(self.health, HEALTH_WAIT_SEC, self.proc)
        self.record["ready"] = bool(ok)
        self.record["ready_detail"] = detail
        if not ok:
            self.stop("health_failed")
            raise GuideError("%s server 未就绪：%s（日志：%s）"
                             % (self.config, detail, self.log_fp))
        return self.record

    def stop(self, reason="completed"):
        if self.proc is None:
            return
        if self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=15)
                self.record["terminated_by"] = "terminate() %s" % reason
            except Exception:
                try:
                    self.proc.kill()
                    self.proc.wait(timeout=10)
                    self.record["terminated_by"] = "kill() %s" % reason
                except Exception as ex:
                    self.record["terminated_by"] = "kill_failed %s: %s" % (
                        reason, ex)
        self.record["returncode"] = self.proc.returncode
        try:
            self._log.close()
        except Exception:
            pass
        t0 = time.time()
        while time.time() - t0 < 20:
            if _port_free():
                break
            time.sleep(0.5)


def _port_free(port=8080):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1.0)
    try:
        return s.connect_ex(("127.0.0.1", int(port))) != 0
    finally:
        s.close()


def _health(url, timeout=3):
    try:
        with safe_url.safe_urlopen(urllib.request.Request(url),
                                   timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
        try:
            obj = json.loads(raw)
        except ValueError:
            return False, raw[:200]
        return str(obj.get("status", "")).lower() == "ok", raw[:200]
    except Exception as ex:
        return False, "%s: %s" % (type(ex).__name__, ex)


def _wait_health(url, wait_sec=HEALTH_WAIT_SEC, proc=None):
    t0 = time.time()
    last = ""
    while time.time() - t0 < wait_sec:
        if proc is not None and proc.poll() is not None:
            return False, "server 提前退出 rc=%s；末次探测：%s" % (
                proc.returncode, last)
        ok, last = _health(url)
        if ok:
            return True, "ready in %.1fs" % (time.time() - t0)
        time.sleep(1.0)
    return False, "健康探测超时 %ds；末次：%s" % (wait_sec, last)


def run_full(criteria, out_dir="", max_samples=0,
             criteria_path=DEFAULT_CRITERIA):
    """C123：真实切换两组 server，各跑两遍 A/A 后离线 compare。"""
    out_dir = out_dir or os.path.join(HERE, criteria["artifact_contract"]["dir"])
    os.makedirs(out_dir, exist_ok=True)
    batch = criteria["batch_id"]
    switch_fp = os.path.join(out_dir, "c077_server_switch_%s.json" % batch)
    switch = {"criteria_id": criteria["criteria_id"],
              "criteria_hash": criteria["criteria_hash"],
              "batch_id": batch,
              "order": ["old_pass1", "old_pass2", "new_pass1", "new_pass2"],
              "sessions": [], "started_at": _now(),
              "note": "C123 真实切换 server 进程；C077 原实现未切换，故 delta 恒 0.0"}
    for config in ("old", "new"):
        sess = ServerSession(criteria, config, out_dir)
        sess.start()
        try:
            for p in (1, 2):
                res = run_pass(criteria, config, p, out_dir, max_samples, False,
                               criteria_path)
                print("[c077] %s_pass%d status=%s count=%s" % (
                    config, p, res["status"], res.get("count")))
                if res["status"] != "MEASURED":
                    raise GuideError("%s_pass%d 未测量：%s" % (
                        config, p, res.get("reason")))
        finally:
            sess.stop("%s_done" % config)
            switch["sessions"].append(sess.record)
    switch["finished_at"] = _now()
    _atomic_write_json(switch_fp, switch)
    res = compare(criteria, out_dir, criteria_path)
    res["switch_log"] = switch_fp
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--criteria", default=DEFAULT_CRITERIA)
    ap.add_argument("--out", default="")
    ap.add_argument("--stage", choices=STAGES, required=True)
    ap.add_argument("--max-samples", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--batch", default="",
                    help="C123：覆盖 batch_id 以生成新批次产物，避免覆盖历史报告；"
                         "判据文件与 criteria_hash 不变")
    args = ap.parse_args()
    criteria = load_criteria(args.criteria)
    if args.batch:
        criteria["batch_id"] = args.batch
    try:
        if args.stage == "preflight":
            verify_prerequisite(criteria)
            obj = tlg.run_preflight(args.criteria)
            print("[c077] preflight=%s reason=%s" % (
                obj.get("status"), obj.get("reason")))
            return
        if args.stage == "compare":
            res = compare(criteria, args.out, args.criteria)
        elif args.stage == "full":
            res = run_full(criteria, args.out, args.max_samples, args.criteria)
        else:
            config, pass_index = args.stage.split("_pass")
            res = run_pass(criteria, config, int(pass_index), args.out,
                           args.max_samples, args.dry_run, args.criteria)
        print("[c077] stage=%s status=%s reason=%s" % (
            args.stage, res["status"], res.get("reason", "")))
        for k, v in (res.get("artifacts") or {}).items():
            print("  %s: %s" % (k, v))
        if res.get("artifact") and not res.get("artifacts"):
            print("  artifact: %s" % res["artifact"])
    except GuideError as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
