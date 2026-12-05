# -*- coding: utf-8 -*-
r"""c122_determinism_sufficiency.py — C122 确定性充分性门禁（真实切换 server）

背景：C077 的测量在执行层无效。c077_determinism_gate.py 不管理 server 生命周期，
runtime_configs.old / new 的 server_args 只写进记录的 server_args_sha256 字段，
实际请求全部发往同一个已运行的 8080 进程。因此 old/new 必然逐字一致，
identical_rate_delta 恒为 0.0，而判据要求 >= 0.1 —— 数学上不可满足。

C122 的修正：真实按两组参数分别启动 / 终止 server 进程，各跑两遍 A/A：
    OLD server（C076 冻结参数） -> old_pass1 -> old_pass2 -> 终止
    NEW server（--no-cache-prompt --parallel 1 --seed 5000） -> new_pass1 -> new_pass2 -> 终止
再离线 compare。

判定口径（运行前冻结在判据内）：
    new_identical_rate >= 0.95          绝对确定性
    identical_rate_delta >= 0.0         NEW 不劣于 OLD（替代原 0.1 的死判据）
    new_critical <= 0
    其余安全门槛（api_error_rate_max / completion_rate / artifact_completeness /
    reasoning_nonempty_rate_max）与 C077 完全一致，不放宽。

本模块不改 prompt / bias / 主链 / 门禁 / 账单，不训练、不微调。
"""
from __future__ import unicode_literals

import argparse
import io
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import token_length_guide as tlg
import safe_url
import c077_determinism_gate as c077

CRITERIA = os.path.join(HERE, "c122_determinism_sufficiency_criteria.json")
PORT = 8080
HEALTH_WAIT_SEC = 240


class SwitchError(Exception):
    pass


def _criteria():
    return tlg.load_criteria(CRITERIA)


def _port_free(port=PORT):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1.0)
    try:
        return s.connect_ex(("127.0.0.1", int(port))) != 0
    finally:
        s.close()


def _health(url, timeout=3):
    try:
        with safe_url.safe_urlopen(urllib.request.Request(url), timeout=timeout) as r:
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
            return False, "server 提前退出 rc=%s；末次探测：%s" % (proc.returncode, last)
        ok, last = _health(url)
        if ok:
            return True, "ready in %.1fs" % (time.time() - t0)
        time.sleep(1.0)
    return False, "健康探测超时 %ds；末次：%s" % (wait_sec, last)


class ServerSession(object):
    """按一组 server_args 启动 / 等待就绪 / 终止一个 llama-server 进程。"""

    def __init__(self, criteria, config, log_dir):
        self.criteria = criteria
        self.config = config
        self.log_dir = log_dir
        rt = criteria["runtime"]
        self.binary = rt["server_binary"]
        self.model = rt["model_path"]
        cfg = criteria["runtime_configs"][config]
        self.args = list(cfg["server_args_locked"])
        self.cmd = [self.binary, "-m", self.model] + self.args
        self.health = rt.get("health_endpoint") or "http://127.0.0.1:8080/health"
        self.proc = None
        self.log_fp = os.path.join(log_dir, "c122_server_%s.log" % config)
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
            raise SwitchError("端口 %d 已被占用，拒绝在未知进程上做参数对比" % PORT)
        if not os.path.isfile(self.binary):
            raise SwitchError("缺 llama-server：%s" % self.binary)
        if not os.path.isfile(self.model):
            raise SwitchError("缺模型：%s" % self.model)
        os.makedirs(self.log_dir, exist_ok=True)
        self.record["started_at"] = tlg._now()
        log = io.open(self.log_fp, "wb")
        self._log = log
        self.proc = subprocess.Popen(
            self.cmd, cwd=HERE, stdout=log, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL)
        self.record["pid"] = self.proc.pid
        ok, detail = _wait_health(self.health, HEALTH_WAIT_SEC, self.proc)
        self.record["ready"] = bool(ok)
        self.record["ready_detail"] = detail
        if not ok:
            self.stop("health_failed")
            raise SwitchError("%s server 未就绪：%s（日志：%s）"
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
        # 等端口释放
        t0 = time.time()
        while time.time() - t0 < 20:
            if _port_free():
                break
            time.sleep(0.5)


def _out_dir(criteria):
    ac = criteria["artifact_contract"]
    return os.path.join(HERE, ac["dir"])


def _switch_log_fp(criteria):
    ac = criteria["artifact_contract"]
    return os.path.join(_out_dir(criteria),
                        ac["server_switch_log"].replace("<batch>",
                                                        criteria["batch_id"]))


def stage_preflight():
    """只在 OLD server 上做一次 tokenizer 隔离验证（不生成）。"""
    criteria = _criteria()
    out = _out_dir(criteria)
    os.makedirs(out, exist_ok=True)
    c077.verify_prerequisite(criteria)
    sess = ServerSession(criteria, "old", out)
    try:
        sess.start()
        obj = tlg.run_preflight(CRITERIA)
        print("[c122] preflight status=%s reason=%s" % (
            obj.get("status"), obj.get("reason")))
        if obj.get("status") != criteria["preflight_contract"]["status_pass"]:
            return 2
        return 0
    finally:
        sess.stop("preflight_done")
        print("[c122] old server: pid=%s ready=%s %s" % (
            sess.record["pid"], sess.record["ready"],
            sess.record["terminated_by"]))


def run_all(max_samples=0):
    criteria = _criteria()
    out = _out_dir(criteria)
    os.makedirs(out, exist_ok=True)
    switch = {"change_id": criteria.get("change_id"),
              "criteria_id": criteria["criteria_id"],
              "criteria_hash": criteria["criteria_hash"],
              "batch_id": criteria["batch_id"],
              "measurement_integrity": criteria.get("measurement_integrity"),
              "order": ["old_pass1", "old_pass2", "new_pass1", "new_pass2"],
              "sessions": [], "started_at": tlg._now(), "note":
              "C122 真实切换 server 进程；C077 未切换，故 delta 恒 0.0"}
    results = {}

    # --- OLD 组 ---
    sess = ServerSession(criteria, "old", out)
    sess.start()
    try:
        for p in (1, 2):
            r = c077.run_pass(criteria, "old", p, out, max_samples, False, CRITERIA)
            results["old_pass%d" % p] = r
            print("[c122] old_pass%d status=%s count=%s" % (
                p, r["status"], r.get("count")))
            if r["status"] != "MEASURED":
                raise SwitchError("old_pass%d 未测量：%s" % (p, r.get("reason")))
    finally:
        sess.stop("old_done")
        switch["sessions"].append(sess.record)
        print("[c122] old session closed pid=%s rc=%s" % (
            sess.record["pid"], sess.record["returncode"]))

    # --- NEW 组 ---
    sess = ServerSession(criteria, "new", out)
    sess.start()
    try:
        for p in (1, 2):
            r = c077.run_pass(criteria, "new", p, out, max_samples, False, CRITERIA)
            results["new_pass%d" % p] = r
            print("[c122] new_pass%d status=%s count=%s" % (
                p, r["status"], r.get("count")))
            if r["status"] != "MEASURED":
                raise SwitchError("new_pass%d 未测量：%s" % (p, r.get("reason")))
    finally:
        sess.stop("new_done")
        switch["sessions"].append(sess.record)
        print("[c122] new session closed pid=%s rc=%s" % (
            sess.record["pid"], sess.record["returncode"]))

    switch["finished_at"] = tlg._now()
    tlg._atomic_write_json(_switch_log_fp(criteria), switch)

    res = c077.compare(criteria, out, CRITERIA)
    print("[c122] compare status=%s reason=%s" % (
        res["status"], res.get("reason", "")))
    for k, v in (res.get("artifacts") or {}).items():
        print("  %s: %s" % (k, v))
    return 0 if res["status"] in ("PASS_CANDIDATE", "INEFFECTIVE",
                                  "INSUFFICIENT") else 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=("preflight", "run"), required=True)
    ap.add_argument("--max-samples", type=int, default=0)
    args = ap.parse_args()
    os.chdir(HERE)
    try:
        if args.stage == "preflight":
            sys.exit(stage_preflight())
        sys.exit(run_all(args.max_samples))
    except SwitchError as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)
    except tlg.GuideError as ex:
        print("判据/前置错误：%s" % ex, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
