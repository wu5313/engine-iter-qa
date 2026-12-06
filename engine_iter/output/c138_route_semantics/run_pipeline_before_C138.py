# -*- coding: utf-8 -*-
"""run_pipeline.py — MoE 治理流水线 CLI 入口（调度器）

用法：
  python run_pipeline.py --chapter <正文路径> [--outline <章纲路径>] [--chapter-no N] [--pack-out]
  python run_pipeline.py ... --fix                    # 显式后处理草稿（默认关闭，不改门禁）
  python run_pipeline.py ... --length-budget 1500     # 显式长度预算回放（默认关闭，不调用模型）

流程（总纲 2.2 D5 → 2.3 C）：
  读章纲+正文 → 门控路由 → 基线+路由专家执行 → findings 合并 → 质检报告 → 拦截判定
退出码：0=通过；2=存在拦截项（critical）
"""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from gate import Gate            # noqa: E402
from ledger import Ledger        # noqa: E402
from experts import build_experts  # noqa: E402
import llm as llm_mod            # noqa: E402  模块级账单入口
from llm import LLMClient        # noqa: E402
from report import merge, exit_code, incomplete_from_findings  # noqa: E402
from context_pack import build_pack, pack_to_text  # noqa: E402
from moe_scheduler import start_run, finish_run  # noqa: E402
import timeout_policy as _timeout_policy  # noqa: E402  C107-ITER/M4：三态超时回退
import trace_context as _trace  # noqa: E402  C107-ITER/M13：全链路 trace id


def read_text(path):
    """UTF-8（含 BOM）优先，GB18030 回退；仍失败给中文提示而非堆栈。"""
    for enc in ("utf-8-sig", "gb18030"):
        try:
            with open(path, encoding=enc) as f:
                text = f.read()
            if enc != "utf-8-sig":
                print("[编码] 文件 %s 非 UTF-8，已按 GB18030 读取（建议转码为 UTF-8）"
                      % os.path.basename(path))
            return text
        except UnicodeDecodeError:
            continue
    print("错误：文件编码无法识别（需 UTF-8 或 GB18030）：%s" % path)
    sys.exit(1)


def _project_root(path, depth=5):
    """从任意路径向上找项目根；找不到返回空串，调用方保留默认口径。"""
    cur = os.path.abspath(path)
    for _ in range(depth + 1):
        if os.path.exists(os.path.join(cur, "project.json")) or \
           os.path.exists(os.path.join(cur, "04_台账", "project.json")):
            return cur
        nxt = os.path.dirname(cur)
        if nxt == cur:
            break
        cur = nxt
    return ""


def _project_of(path, depth=3):
    """从任意路径向上找项目身份标识（支持 <项目>/project.json 与 <项目>/04_台账/project.json）。"""
    cur = os.path.abspath(path)
    for _ in range(depth + 1):
        for cand in (os.path.join(cur, "project.json"),
                     os.path.join(cur, "04_台账", "project.json")):
            if os.path.exists(cand):
                try:
                    import json as _j
                    with open(cand, encoding="utf-8") as _pf:
                        return _j.load(_pf).get("name", "")
                except (OSError, ValueError):
                    return ""
        nxt = os.path.dirname(cur)
        if nxt == cur:
            break
        cur = nxt
    return ""


# C069-ITER：显式工具模式的运行前锁定常量。二者都不进入 findings/报告/退出码，
# 只产出独立草稿与审计 JSON。锁定值来自 C042 联合清洗闭环与 C061/C062 解封纪律。
FIX_MAX_ROUNDS = 4
FIX_CRITICAL = ("R1", "R3", "R4", "R5", "R7")
FIX_STRUCTURAL = ("R3", "R4", "R7")

LENGTH_AB_CONTRACT = {
    "change": "C069-ITER",
    "status": "locked_not_evaluated",
    "basis": "沿用 C061/C062 运行前锁定与同变量对照纪律；本工具只产生 A 侧回放，不产生 B 侧生成稿",
    "A": "当前正文按确定性等字符分段回放（本工具产出）",
    "B": "候选生成稿；须由调用方显式提供，除生成器外所有变量与 A 相同",
    "hold_variables": ["chapter_no", "ledger_dir", "config_sha256",
                       "card_text_sha256", "target", "count_mode", "segments",
                       "tolerance", "alpha", "hard_max_ratio", "min_chunk"],
    "metrics": ["verdict.hit", "diagnostics.budget_stable",
                "diagnostics.remaining_monotone", "new_critical"],
    "pass_conditions_when_generator_added": [
        "同语料 >=30 包",
        "证据命中稳定 >=80% 且 evidence_total>0（沿用 C061/C062）",
        "弃答率 <=20%（沿用 C061）",
        "new_critical=0",
        "不污染账单，engine 冻结口径零改动",
    ],
    "decision": "当前为工具观测，不据此自动接入主链、不启用本地模型、不改门禁",
}


class ToolStageError(Exception):
    """显式工具阶段 fail-closed；只写失败审计，不改质检结论。"""


def _sha256_text(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _sha256_obj(obj):
    return _sha256_text(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                                   default=str))


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _atomic_write_text(fp, text):
    parent = os.path.dirname(os.path.abspath(fp))
    os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tool_", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, fp)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return fp


def _atomic_write_json(fp, obj):
    return _atomic_write_text(
        fp, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


class UAT5FaultInjectionError(Exception):
    """C120：UAT-5 真实 CLI 故障注入参数错误（非引擎异常，须 fail-closed）。"""


def _apply_uat5_fault(active, experts, fault_code):
    """C120-ITER：UAT-5 本人实跑 CLI 全链路的显式故障注入开关。

    默认（fault_code=None）时零行为变化。提供时仅让激活集中的指定专家 run()
    抛出可识别异常，从而走真实 failed_experts→route_exec_closure→incomplete→exit=2
    链路。注入仅限本次进程、不改变规则/阈值/路由/账单/正式台账。
    fail-closed：目标专家不在激活集或注册表缺失时显式报错，不得静默跳过。
    """
    if fault_code is None:
        return experts
    if fault_code not in active:
        raise UAT5FaultInjectionError(
            "UAT-5 注入目标 %s 不在本次激活集 %s；注入无效，拒绝静默跳过"
            % (fault_code, sorted(active)))
    if fault_code not in experts:
        raise UAT5FaultInjectionError(
            "UAT-5 注入目标 %s 不在专家注册表；拒绝用虚构专家注入" % fault_code)

    class _Faulty(object):
        def __init__(self, inner, code):
            self._inner = inner
            self._code = code

        def run(self, ctx):
            raise RuntimeError(
                "UAT-5 CLI 故障注入：专家 %s 模拟执行异常（C120 opt-in）" % self._code)

    patched = dict(experts)
    patched[fault_code] = _Faulty(experts[fault_code], fault_code)
    return patched


def _execute_active_experts(active, experts, ctx, routed, hit_baseline):
    """C101-ITER / P0-1：专家执行的独立回执，成功/失败必须分开记账。

    只有 e.run() 正常返回才写入 executed；抛异常写 failed 并产 critical finding，
    不得降级为 warning 后仍计入「已执行」。注册表缺失（e 为 None）不产回执，
    由 route_exec_closure.compare 的 missing 差集负责拦截。
    """
    executed, failed, out = [], [], []
    for code in active:
        e = experts.get(code)
        if not e:
            continue
        run_ctx = dict(ctx)
        run_ctx["routed"] = code in routed or code in hit_baseline
        try:
            fs = e.run(run_ctx)
        except Exception as ex:
            failed.append(code)
            out.append({"expert": code, "severity": "critical",
                        "title": "专家执行异常：%s" % ex,
                        "detail": "该专家执行失败，闭环不可信，结论不可作为发布依据",
                        "evidence": ""})
            print("[专家] %s 执行失败（已按 critical 上报）：%s" % (code, ex),
                  file=sys.stderr)
            continue
        # 成功回执：必须在 run() 之后，且与失败分支互斥
        executed.append(code)
        out += [f if isinstance(f, dict) else f.to_dict() for f in fs]
    return out, executed, failed


def _rule_titles(findings):
    out = set()
    for f in findings or []:
        if not isinstance(f, dict):
            continue
        title = str(f.get("title") or "").split("]")[0].strip("[")
        out.add(title or str(f.get("expert") or ""))
    return sorted(out)


def _effective_fix_cfg(cfg):
    """启用项锁定为 true，阈值沿用运行态配置，避免修复审计与主门禁口径漂移。

    C042 的四轮闭环与顺序仍锁定；但字数汉字比、节奏门禁等项目化判据必须
    与当前 cfg 一致，否则修复报告可能误报 after_critical=[]。
    """
    qr = (cfg or {}).get("quality_rules") or {}
    rg_cfg = dict(qr.get("release_gate") or {})
    wc_cfg = dict(qr.get("wordcount") or {})
    rg_cfg["enabled"] = True
    wc_cfg["enabled"] = True
    return {"quality_rules": {"release_gate": rg_cfg, "wordcount": wc_cfg}}


def _rules_for_fix(body, card_text, chapter_no, ledger_dir, cfg):
    """release_gate + wordcount 复核；cfg 必须与运行态主门禁同源。"""
    import release_gate as rg
    import wordcount as wc
    fs = list(rg.check(body, card_text, chapter_no, cfg, ledger_dir) or [])
    fs += list(wc.check_chapter(body, card_text, chapter_no, cfg) or [])
    return fs


def _gate_snapshot(findings, report_path, planned_exit):
    return {
        "baseline_findings_count": len(findings or []),
        "baseline_findings_sha256": _sha256_obj(findings or []),
        "baseline_report": os.path.basename(report_path),
        "baseline_report_sha256": (_sha256_file(report_path)
                                   if os.path.isfile(report_path) else ""),
        "baseline_exit_code": planned_exit,
        "findings_unchanged": True,
        "report_unchanged": True,
        "exit_code_unchanged": True,
    }


def _segments_for_budget(body, segments):
    """确定性等字符分段：只做回放观测，不生成、不训练、不调用模型。"""
    import length_decoder as ld
    text = re.sub(r"\s+", "", body or "")
    total = ld.count_chars(text)
    if total < segments:
        raise ToolStageError("正文仅 %d 字符，不足以分成 %d 段" % (total, segments))
    bounds = [int(round(i * total / float(segments))) for i in range(segments + 1)]
    out = [text[bounds[i]:bounds[i + 1]] for i in range(segments)]
    if any(not s for s in out) or sum(len(s) for s in out) != len(text):
        raise ToolStageError("等字符分段出现空段或覆盖不完整")
    return out


def _run_explicit_fix(out_dir, chapter_no, body, card_text, ledger_dir,
                      cfg, findings, report_path, planned_exit):
    """C069：显式 --fix 后处理。只写独立草稿与报告，绝不回写主链。"""
    import sentence_balance as sb
    import paragraph_balance as pb
    import wordcount as wc

    fix_cfg = _effective_fix_cfg(cfg)
    report = {
        "version": "1.0",
        "change": "C069-ITER",
        "mode": "explicit_postprocess",
        "enabled_by": "--fix",
        "chapter": chapter_no,
        "order": ["sentence_balance.rebalance_sentence",
                  "paragraph_balance.rebalance"],
        "max_rounds": FIX_MAX_ROUNDS,
        "cfg_sha256": _sha256_obj(fix_cfg),
        "input_sha256": _sha256_text(body),
        "han_before": wc.count_han(body),
        "gate": _gate_snapshot(findings, report_path, planned_exit),
        "status": "failed",
        "trace": [],
        "output": "",
        "reason": "",
        "notice": "草稿工具：原报告/findings/退出码均由原始正文决定；本阶段不调用模型、不回写台账",
    }
    cur = body
    try:
        before_rules = _rule_titles(_rules_for_fix(
            body, card_text, chapter_no, ledger_dir, fix_cfg))
        before_crit = [t for t in before_rules if t in FIX_CRITICAL]
        report["before_rules"] = before_rules
        report["before_critical"] = before_crit
        for rnd in range(1, FIX_MAX_ROUNDS + 1):
            s_body, s_changes = sb.rebalance_sentence(
                cur, ledger_dir, fix_cfg)
            p_body, p_changes = pb.rebalance(s_body, ledger_dir, fix_cfg)
            s_crit = set(_rule_titles(_rules_for_fix(
                s_body, card_text, chapter_no, ledger_dir,
                fix_cfg))) & set(FIX_CRITICAL)
            p_crit = set(_rule_titles(_rules_for_fix(
                p_body, card_text, chapter_no, ledger_dir,
                fix_cfg))) & set(FIX_CRITICAL)
            new_structural = sorted((p_crit - s_crit) & set(FIX_STRUCTURAL))
            if new_structural:
                raise ToolStageError(
                    "第%d轮段级修复新增结构违规：%s" % (rnd, new_structural))
            report["trace"].append({
                "round": rnd,
                "sentence_changes": len(s_changes),
                "paragraph_changes": len(p_changes),
                "critical": sorted(p_crit),
                "s50_before": round(sb._p50(cur), 2),
                "s50_after": round(sb._p50(p_body), 2),
            })
            cur = p_body
            if not p_crit:
                report["status"] = "ok"
                break
        else:
            report["status"] = "not_converged"
            report["reason"] = "联合修复 %d 轮后仍有 critical：%s" % (
                FIX_MAX_ROUNDS, report["trace"][-1]["critical"]
                if report["trace"] else [])

        if report["status"] == "ok":
            han_after = wc.count_han(cur)
            report["han_after"] = han_after
            if han_after != report["han_before"]:
                raise ToolStageError("汉字不守恒：%d → %d" % (
                    report["han_before"], han_after))
            after_rules = _rule_titles(_rules_for_fix(
                cur, card_text, chapter_no, ledger_dir, fix_cfg))
            after_crit = [t for t in after_rules if t in FIX_CRITICAL]
            report["after_rules"] = after_rules
            report["after_critical"] = after_crit
            if set(after_crit) - set(before_crit):
                raise ToolStageError("修复稿新增 critical：%s" % sorted(
                    set(after_crit) - set(before_crit)))
            fp = os.path.join(out_dir, "fix_C%03d.md" % chapter_no)
            _atomic_write_text(fp, cur)
            report["output"] = fp
            report["output_sha256"] = _sha256_text(cur)
    except Exception as ex:
        report["status"] = "failed"
        report["reason"] = "%s: %s" % (type(ex).__name__, ex)
        report["output"] = ""

    fp = _atomic_write_json(
        os.path.join(out_dir, "fix_report_C%03d.json" % chapter_no), report)
    if report["status"] == "ok":
        print("[显式修复] %s（原报告/findings/退出码未改）" %
              os.path.basename(report["output"]))
    else:
        print("[显式修复] 未产出草稿（%s：%s），主链结论不变；审计 %s" % (
            report["status"], report["reason"], os.path.basename(fp)),
            file=sys.stderr)


def _run_length_budget(out_dir, chapter_no, body, card_text, ledger_dir,
                       target, cfg, findings, report_path, planned_exit):
    """C069：显式 --length-budget 工具。只回放已有正文，不调用任何生成器。"""
    import length_decoder as ld

    artifact = {
        "version": "1.0",
        "change": "C069-ITER",
        "mode": "deterministic_replay",
        "enabled_by": "--length-budget <target>",
        "chapter": chapter_no,
        "status": "failed",
        "target": target,
        "source": {
            "body_sha256": _sha256_text(body),
            "card_text_sha256": _sha256_text(card_text),
            "ledger_dir": ledger_dir,
            "config_sha256": _sha256_obj(cfg),
        },
        "model": {"local_model_calls": 0, "generator": "none",
                  "note": "本工具只回放已有正文；不自动调用本地模型，也不生成新正文"},
        "gate": _gate_snapshot(findings, report_path, planned_exit),
        "ab_contract": dict(LENGTH_AB_CONTRACT),
        "reason": "",
    }
    try:
        params = dict(ld.DEFAULT_PARAMS)
        params["count_mode"] = "char"   # CLI 无后端 counter，禁止 token 冒充
        ctrl = ld.LengthController(target, params)
        artifact["params"] = params
        segments = _segments_for_budget(body, ctrl.segments)
        budgets = []
        for idx, seg in enumerate(segments):
            if ctrl.status != "running":
                break
            row = dict(ctrl.budget_for(idx))
            row["segment_sha256"] = _sha256_text(seg)
            row["segment_chars"] = ld.count_chars(seg)
            budgets.append(row)
            ctrl.observe(idx, seg)
        verdict = ctrl.verdict()
        observations = list(verdict["trace"])
        for idx in range(len(observations), ctrl.segments):
            budgets.append({"index": idx, "status": "not_requested",
                            "reason": "controller_status=%s" % ctrl.status})
            observations.append({"index": idx, "status": "not_observed",
                                 "reason": "controller_status=%s" % ctrl.status})
        artifact.update({
            "status": "observed",
            "segmentation": {"method": "equal_char_replay",
                             "segments_declared": ctrl.segments,
                             "segments_executed": len(verdict["trace"]),
                             "note": "等字符分段只用于观测；不是生成分段指令"},
            "budgets": budgets,
            "observations": observations,
            "verdict": verdict,
            "diagnostics": {"remaining_monotone": ctrl.remaining_monotone,
                            "budget_stable": ctrl.budget_stable},
            "count_mode_note": "count_mode=char；token 模式须注入后端 counter，CLI 显式拒绝",
        })
    except Exception as ex:
        artifact["reason"] = "%s: %s" % (type(ex).__name__, ex)

    fp = _atomic_write_json(
        os.path.join(out_dir, "length_budget_C%03d.json" % chapter_no), artifact)
    if artifact["status"] == "observed":
        print("[长度预算] %s（target=%d，回放 %d/%d 段；本地模型调用 0，门禁未改）" % (
            os.path.basename(fp), target,
            artifact["segmentation"]["segments_executed"],
            artifact["segmentation"]["segments_declared"]))
    else:
        print("[长度预算] 失败（%s），主链结论不变；审计 %s" % (
            artifact["reason"], os.path.basename(fp)), file=sys.stderr)


def _run_session_precision(out_dir, chapter_no, samples_path, cfg,
                           findings, report_path, planned_exit):
    """C097：显式 --session-precision 工具。只读回放已固化样本，不调用任何模型、
    不改 findings/报告文本/退出码/门禁，只产独立工件 session_precision_C*.json。

    判定逻辑复用 c096_sentence_force（C097 判据结构冻结自 C096），本函数只做主链
    接线与 gate 快照，确保「接入」而非「另造」。
    """
    artifact = {
        "version": "1.0",
        "change": "C097-ITER",
        "mode": "read_only_replay",
        "enabled_by": "--session-precision <samples.jsonl>",
        "chapter": chapter_no,
        "status": "failed",
        "source": {
            "samples_path": samples_path,
            "config_sha256": _sha256_obj(cfg),
        },
        "model": {"local_model_calls": 0, "generator": "none",
                  "note": "本工具只读回放已固化样本；不调用任何模型，不生成新正文"},
        "gate": _gate_snapshot(findings, report_path, planned_exit),
        "reason": "",
    }
    try:
        import session_precision as sp
        criteria = sp.load_criteria()
        artifact["criteria_hash"] = criteria["criteria_hash"]
        artifact["source"]["criteria_sha256"] = _sha256_file(sp.DEFAULT_CRITERIA)
        artifact["source"]["samples_sha256"] = _sha256_file(samples_path)
        # 运行前门禁：判据自洽 + C096 前置锁定 + 样本哈希/结构契约（不测量）
        artifact["preflight"] = sp.run_preflight(criteria_path=sp.DEFAULT_CRITERIA,
                                                 samples_path=samples_path)
        # 只读回放：判据→前置→样本结构强制→测量→判定
        art = sp.replay(criteria_path=sp.DEFAULT_CRITERIA, samples_path=samples_path)
        artifact.update({k: v for k, v in art.items() if k != "model"})
    except Exception as ex:
        artifact["status"] = "ERROR"
        artifact["reason"] = "%s: %s" % (type(ex).__name__, ex)

    fp = _atomic_write_json(
        os.path.join(out_dir, "session_precision_C%03d.json" % chapter_no), artifact)
    if artifact["status"] in ("PASS_CANDIDATE", "INEFFECTIVE"):
        print("[会话精度] %s（status=%s，本地模型调用 0，门禁未改）" % (
            os.path.basename(fp), artifact["status"]))
    else:
        print("[会话精度] 失败（%s），主链结论不变；审计 %s" % (
            artifact.get("reason", ""), os.path.basename(fp)), file=sys.stderr)
    return fp


def auto_retrieve(cfg, chapter_path, chapter_no, outline, body, ledger_dir, out_dir):
    """A/2.1 三路检索自动接线：写前组装前召回相关前文定位。

    自动生效原则：无正文目录、索引为空、模块异常都必须显式输出状态，
    绝不静默跳过——否则"能力没跑"会被当成"没有相关前文"。
    始终 chapter-safe（章号 < chapter_no），不会剧透。
    """
    try:
        import k8_config
        import hybrid_retrieval as hr
        import semantic_vector as sv
        k8 = k8_config.load()
        if not k8["hybrid_enabled"]:
            print("[三路检索] 未启用：config.hybrid_retrieval.enabled=false（不是检查通过）")
            return [], {"status": "disabled", "reason": "config.hybrid_retrieval.enabled=false"}
        body_dir = os.path.dirname(os.path.abspath(chapter_path))
        # 索引缓存到输出目录，避免每章重建；正文目录/文件数变化时失效
        cache_dir = os.path.join(out_dir, "_k8_index")
        os.makedirs(cache_dir, exist_ok=True)
        vec_path = os.path.join(cache_dir, "vector.json")
        bm_path = os.path.join(cache_dir, "bm25.json")
        md_files = [f for f in os.listdir(body_dir)
                    if f.endswith(".md") and re.search(r"第\d+章", f)]
        stamp_path = os.path.join(cache_dir, "stamp.json")
        stamp = {"count": len(md_files)}
        need_build = True
        if os.path.exists(stamp_path) and os.path.exists(vec_path) and os.path.exists(bm_path):
            try:
                with open(stamp_path, encoding="utf-8") as _sf:
                    need_build = json.load(_sf) != stamp
            except (OSError, ValueError):
                need_build = True
        if need_build:
            vec = sv.build_index(body_dir)
            with open(vec_path, "w", encoding="utf-8") as f:
                json.dump(vec, f, ensure_ascii=False)
            bm = hr.build_bm25(body_dir)
            with open(bm_path, "w", encoding="utf-8") as f:
                json.dump(bm, f, ensure_ascii=False)
            with open(stamp_path, "w", encoding="utf-8") as f:
                json.dump(stamp, f, ensure_ascii=False)
            if len(md_files) == 0:
                # 0 章不能说"已建"——那是静默失效的口径。显式标注未启用。
                print("[三路检索] 未启用：正文目录无「第N章」命名文件（%s）" % body_dir)
            else:
                print("[三路检索] 索引已建（%d 章正文）" % len(md_files))
        else:
            print("[三路检索] 复用缓存索引（%d 章）" % len(md_files))

        with open(vec_path, encoding="utf-8") as _vf:
            vec = json.load(_vf)
        with open(bm_path, encoding="utf-8") as _bf:
            bm = json.load(_bf)
        kg_path = os.path.join(ledger_dir, k8["temporal_store"])
        # C137 DEF-C135-04：temporal_kg.enabled 此前无任何消费点，设 false 不生效。
        # true 时保留原路径逐字不变；false 时显式说明未启用并跳过图谱路，
        # 不把「没查」伪装成「无相关前文」（与 hybrid_retrieval 的 graph_route_skipped 同口径）。
        if not k8["temporal_enabled"]:
            print("[三路检索] 时序图谱路未启用：config.temporal_kg.enabled=false（不是检查通过）")
            kg_path = None
        # 查询词：章纲优先；无章纲则用正文前 800 字（与任务包口径一致）
        query = (outline or body[:800] or "").strip()
        if not query:
            print("[三路检索] 未执行：章纲与正文均为空（不是检查通过）")
            return [], {"status": "empty_query", "reason": "章纲与正文均为空"}
        intent = hr.detect_intent(query)
        hits, meta = hr.hybrid_query(
            bm, vec, query, chapter=chapter_no, intent=intent,
            kg_path=kg_path if os.path.exists(kg_path) else None,
            top=k8["hybrid_top_k"], rrf_k=k8["hybrid_rrf_k"],
            weights=k8["hybrid_route_weights"].get(intent),
            chapter_safe=True)
        meta["status"] = "ok"
        print("[三路检索] 意图=%s 命中=%s 图谱=%s 章安全=开(<%d)" % (
            intent, meta["route_counts"], meta["graph_status"], chapter_no))
        return hits, meta
    except (ImportError, OSError, ValueError, TypeError) as ex:
        # fail-closed：检索异常必须显式上报，不静默降级
        print("[三路检索] 失败（已显式上报，不静默跳过）：%s" % ex)
        return [], {"status": "error", "reason": str(ex)}


def main():
    with open(os.path.join(HERE, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    novel_ledger = (cfg.get("novel") or {}).get("ledger_dir")
    # 未配置时不回落到旧项目台账——那会把别书的人物卡/状态带进新书（双向污染）。
    # 演示/回归须显式传 --ledger-dir demo/ledger。
    default_ledger = os.path.join(HERE, novel_ledger) if novel_ledger else ""
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", required=True, help="本章正文 md 路径")
    ap.add_argument("--outline", help="本章章纲 md 路径（可选，路由特征来源）")
    ap.add_argument("--chapter-no", type=int, default=1)
    ap.add_argument("--ledger-dir", default=default_ledger,
                    help="台账目录。未配置 config.novel.ledger_dir 时必填——"
                         "禁止隐式复用其他项目台账")
    ap.add_argument("--out", default=None, help="报告输出目录（默认 engine/output）")
    ap.add_argument("--pack-out", action="store_true", help="同时输出 T13 上下文包")
    ap.add_argument("--scenes", help="场景序列 JSON（C050 主链接入 transition.py；未提供时显式标注未执行）")
    ap.add_argument("--sync-ledger", action="store_true",
                    help="质检通过后回写台账（最后更新章/记忆点章/伏笔回收）")
    ap.add_argument("--fix", action="store_true",
                    help="显式后处理：句级→段级→复核，只产出 fix_C*.md 与 fix_report_C*.json；"
                         "默认关闭，不改原报告/findings/退出码")
    ap.add_argument("--length-budget", type=int, default=None, metavar="TARGET",
                    help="显式长度预算工具：按目标字符数产出 length_budget_C*.json；"
                         "默认关闭，只回放已有正文，不调用模型、不改门禁")
    ap.add_argument("--session-precision", default=None, metavar="SAMPLES_JSONL",
                    help="C097 显式会话精度工具：只读回放已固化两句样本，产出 "
                         "session_precision_C*.json；默认关闭，样本须与判据锁定哈希一致，"
                         "不调用模型、不回写原稿、不改门禁")
    ap.add_argument("--uat5-fault-expert", default=None, metavar="EXPERT_CODE",
                    help="C120 UAT-5 显式故障注入：仅本人实跑验收时使用。使指定专家在"
                         "真实 CLI 进程内抛出执行异常，验证『检测不完整』判据（exit=2）；"
                         "默认关闭，不改规则/路由/门禁/账单，不替代本人签字")
    ap.add_argument("--route-off", action="store_true", dest="route_off",
                    help="C130 路由 ON/OFF 单变量对照的 OFF 臂：压回基线专家集、不产生成"
                         "指导包，并在输出目录落 route_off_C*.json 记录『本应激活谁』；"
                         "默认关闭，缺省命令行行为与 C129 完全一致，不改规则与专家逻辑")
    args = ap.parse_args()
    if args.length_budget is not None and args.length_budget <= 0:
        print("错误：--length-budget 必须是正整数目标字符数，实际 %s" % args.length_budget)
        sys.exit(1)
    chapter_path = args.chapter
    # 入参预检：路径/编码/输出位置错误必须给可操作中文提示，不向终端泄漏 traceback。
    if not os.path.isfile(chapter_path):
        print("错误：正文路径不存在或不是文件：%s。请检查路径，或使用绝对路径。" % chapter_path)
        sys.exit(1)
    if args.out and os.path.exists(args.out) and not os.path.isdir(args.out):
        print("错误：输出路径不是目录：%s。请改用目录路径。" % args.out)
        sys.exit(1)
    if not args.ledger_dir:
        print("[ERROR] 未指定台账目录。新书请先用 init_project.py 初始化，"
              "再用 --ledger-dir <项目>/04_台账 指定；演示用 --ledger-dir demo/ledger。")
        sys.exit(1)

    # C107-ITER / M13：主链开始处启动 trace。trace_id 只写入工件，不进 findings/报告/退出码。
    _trace_id = _trace.start_trace(args.chapter_no)

    body = read_text(args.chapter)
    outline = ""
    if args.outline:
        if not os.path.exists(args.outline):
            print("[章纲] 指定章纲不存在，已忽略：%s" % args.outline)
        else:
            raw = read_text(args.outline)
            # 章卡实际是「10 章一写」甚至整册一个文件。整份传进来会让路由扫到
            # 其他章的关键词、上下文包注入全部章纲。写作粒度与引入粒度分开处理：
            # 写作保持批量，引入按章切片。
            from outline_slice import slice_chapter, available_chapters, explain
            outline, st = slice_chapter(raw, args.chapter_no)
            msg = explain(st, args.chapter_no, args.outline, available_chapters(raw))
            if msg:
                print("[章纲] " + msg)
            if st == "missing":
                sys.exit(1)
            elif st == "sliced":
                print("[章纲] 已从整册章卡切出第 %d 章（%d 字）" % (
                    args.chapter_no, len(outline)))

    # 1) 三层记忆组件初始化
    try:
        led = Ledger(args.ledger_dir)
    except FileNotFoundError as ex:
        print("[ERROR] %s" % ex)
        sys.exit(1)
    bad_ledger = led.encoding_problem()
    if bad_ledger:
        print("[编码] 台账文件非 UTF-8：%s。已拒绝运行；请转码为 UTF-8 后重试"
              "（禁止静默按 GBK 读取）。" % bad_ledger)
        sys.exit(1)
    # 防污染校验：台账若有身份标识且与正文所属项目不符，拒绝运行。
    # 用「向上找 project.json」比对项目身份，而不是看书名是否出现在路径里——
    # 后者会把「正文与台账同项目但目录名不含书名」误报为跨项目。
    pid = led.project_id()
    corpus = _project_of(chapter_path)
    if pid:
        name = pid.get("name", "")
        if corpus and name and corpus != name:
            print("[WARN] 台账属《%s》，正文属《%s》——疑似跨项目复用台账。" % (name, corpus))
            print("  请改用本项目 04_台账，或确认后忽略。")
    elif not corpus:
        print("[WARN] 台账目录无身份标识（project.json），且正文未能归属到任何项目。")
        print("  新项目请运行 init_project.py 初始化；否则可能误用其他项目的台账数据。")
    # 分层加载规则：通用层 + 本书专有规则（项目级 project_rules.json）
    try:
        from rules_loader import merge_config, describe_merge
        cfg = merge_config(cfg, args.ledger_dir)
        print("[规则] %s" % describe_merge(cfg))
    except ImportError:
        pass

    out_dir = args.out or os.path.join(HERE, "output")
    project_root = _project_root(args.chapter) or \
        os.path.dirname(os.path.abspath(args.ledger_dir))
    # 0.5) MoE 调度总线：只登记计划/预算/幂等，不执行专家、不改正文。
    # 调度失败必须显式上报；默认预算不阻断，超限时生成 critical finding。
    sched_findings = []
    sched = {"status": "error", "plan": None}
    try:
        sched = start_run(args.chapter_no, outline, body, args.ledger_dir,
                          out_dir, cfg=cfg, config_path=os.path.join(HERE, "config.json"),
                          project_root=project_root)
        plan = sched.get("plan") or {}
        print("[调度] %s | 基线 %s + 路由 %s | 预算 %s | 幂等 %s" % (
            sched.get("status"),
            plan.get("experts", {}).get("baseline", []),
            plan.get("experts", {}).get("routed", []),
            "超限" if (sched.get("budget") or {}).get("over") else "正常",
            plan.get("key", "")))
        if sched.get("status") == "blocked":
            sched_findings.append({
                "expert": "SCHED", "severity": "critical",
                "title": "调度前置阻断：%s" % (sched.get("plan") or {}).get("key", ""),
                "detail": "上下文或成本代理阈值超限，结论不可作为发布依据",
                "evidence": "moe_scheduler.start_run"})
    except Exception as ex:
        sched_findings.append({
            "expert": "SCHED", "severity": "critical",
            "title": "检测不完整：MoE 调度总线执行失败",
            "detail": str(ex), "evidence": "moe_scheduler.start_run"})
        print("[调度] 失败（已按 critical 上报）：%s" % ex)

    # C107-ITER / M4：三态超时回退仅观测/回放。默认关闭时 apply 直接 noop，
    # 不写工件、不打印、不改 findings/报告/退出码；开启且超时才落盘回退计划。
    if sched.get("status") in ("new", "resume", "duplicate"):
        try:
            _manifest_fp = (sched.get("paths") or {}).get("manifest") or \
                os.path.join(out_dir, "run_manifest.json")
            _timeout_policy.apply(
                os.path.dirname(_manifest_fp) or out_dir, args.chapter_no,
                sched.get("status"), record=(sched.get("manifest") or {}),
                cfg=cfg, trace_id=_trace_id)
        except Exception:
            # 观测层失败只静默降级；不得把超时策略故障升为 critical。
            pass

    # 成本账本目录必须与调度器同源：非 main 分支下 start_run 把账本写入
    # <out>/branches/<id>/，若账单仍写未 scope 的 <out>/，预算检查与
    # dashboard（读 scope 后路径）都看不到代理账，属路径分裂。
    cost_out_dir = os.path.dirname(
        (sched.get("paths") or {}).get("cost") or
        os.path.join(out_dir, "cost_ledger.csv"))

    # 0.6) 场景级过渡约束主链接入（C050）：没有 --scenes 时显式说明未执行，
    # 不把「没查」伪装成「没有场景问题」。结果直接进入 findings，避免依赖 E11 是否路由。
    upstream_findings = list(sched_findings)
    scenes_doc = None
    transition_findings = []
    transition_in_report = False
    tr_cfg = (cfg.get("transition") or {})
    if tr_cfg.get("enabled", True) is False:
        print("[场景约束] 未启用：config.transition.enabled=false")
    elif not args.scenes:
        print("[场景约束] 未执行：未提供 --scenes（不是检查通过）")
    elif not os.path.isfile(args.scenes):
        msg = "场景序列文件不存在：%s" % args.scenes
        upstream_findings.append({
            "expert": "TR", "severity": "critical",
            "title": "检测不完整：场景级过渡约束未执行",
            "detail": msg, "evidence": "transition.check/--scenes"})
        print("[场景约束] 失败（已按 critical 上报）：%s" % msg, file=sys.stderr)
    else:
        try:
            with open(args.scenes, encoding="utf-8-sig") as f:
                scenes_doc = json.load(f)
            import transition as _transition
            transition_findings = [
                dict(x) for x in _transition.check(
                    scenes_doc, args.ledger_dir, args.chapter_no,
                    block_on_forbidden=tr_cfg.get("block_on_forbidden"))
                if isinstance(x, dict)]
            for x in transition_findings:
                x.setdefault("expert", "TR")
                upstream_findings.append(x)
            transition_in_report = True
            print("[场景约束] 已执行：%d 条发现（block_on_forbidden=%s）" % (
                len(transition_findings), tr_cfg.get("block_on_forbidden", True)))
        except (ImportError, OSError, ValueError, TypeError) as ex:
            upstream_findings.append({
                "expert": "TR", "severity": "critical",
                "title": "检测不完整：场景级过渡约束执行失败",
                "detail": str(ex), "evidence": "transition.check/--scenes"})
            print("[场景约束] 失败（已按 critical 上报）：%s" % ex, file=sys.stderr)

    llm = LLMClient(cfg, out_dir=out_dir, cost_out_dir=cost_out_dir)
    experts = build_experts(cfg, led, llm)

    # 2) 门控路由（与调度计划同源；调度失败时回退原 route()，行为不变）
    plan = (sched.get("plan") or {}) if isinstance(sched, dict) else {}
    if plan.get("experts"):
        baseline = plan["experts"].get("baseline", [])
        routed = plan["experts"].get("routed", [])
        hit_baseline = plan["experts"].get("hit_baseline", [])
        gen = plan.get("generation", {}).get("expert") or None
        hit_log = plan.get("routing", {}).get("hit_log", [])
    else:
        gate = Gate(os.path.join(HERE, "config.json"), args.ledger_dir)
        baseline, routed, gen, hit_log, hit_baseline = gate.route(outline, body)
    active = list(dict.fromkeys(baseline + routed))
    # C130-ITER：路由 ON/OFF 单变量对照的 OFF 臂（opt-in，缺省不进入本分支）。
    # 只把 routed 压空、gen 置空，routing_rules 与专家逻辑一字不改；hit_log 原样保留
    # 并落 route_off_C*.json，「本应激活谁」是自变量确被施加的客观证据（C077 教训：
    # 不证明自变量生效就下结论等于没做实验）。
    if getattr(args, "route_off", False):
        _atomic_write_json(
            os.path.join(out_dir, "route_off_C%03d.json" % args.chapter_no),
            {"change_id": "C130-ITER", "chapter": args.chapter_no, "route_off": True,
             "baseline": list(baseline), "would_route": list(routed), "would_gen": gen,
             "active": list(baseline), "hit_log_rule_count": len(hit_log),
             "note_not_production_default": "对照实验用 opt-in 开关；缺省不开时本文件不产生"})
        routed, gen = [], None
        active = list(dict.fromkeys(baseline))
    print("[路由] 基线 %s + 路由 %s → 激活专家 %s | 生成专家 %s" % (
        baseline, routed, active, gen or "无"))
    print("[路由] 命中规则组 %d 个" % len(hit_log))

    # 3) 专家执行（MoE 稀疏激活）
    ctx = {"body": body, "outline": outline, "chapter_no": args.chapter_no,
           "scenes_doc": scenes_doc, "transition_findings": transition_findings,
           "transition_findings_in_report": transition_in_report}
    findings = list(upstream_findings)
    # C120-ITER / UAT-5：默认关闭；仅本人实跑时按显式开关注入单专家异常。
    # 目标不在激活集时 fail-closed（非 0、非静默通过），由 argparse 层错误提示。
    try:
        experts = _apply_uat5_fault(active, experts, args.uat5_fault_expert)
    except UAT5FaultInjectionError as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(1)
    # C101-ITER / P0-1：executed/failed 来自专家执行独立回执，不再提前记账。
    expert_findings, executed_experts, failed_experts = _execute_active_experts(
        active, experts, ctx, routed, hit_baseline)
    findings += expert_findings
    print("[专家] 激活 %d 个，成功 %d 个，失败 %d 个，产生发现 %d 条" % (
        len(active), len(executed_experts), len(failed_experts), len(findings)))
    # C120-ITER：仅显式注入时写审计工件，证明真实 CLI 进程内注入且非签字。
    if args.uat5_fault_expert is not None:
        _atomic_write_json(
            os.path.join(out_dir, "uat5_fault_injection_C%03d.json" % args.chapter_no),
            {"change_id": "C120-ITER", "injected_expert": args.uat5_fault_expert,
             "active_experts": list(active), "failed_experts": list(failed_experts),
             "real_cli_process": True, "trace_id": _trace.current_trace(),
             "note_not_signature": "客观工艺证据；UAT 符合性须作者本人在 uat/UAT_CLI_RUNBOOK.md 签字"})

    # C098 ④ / C101-ITER P0-1：路由激活→执行闭环差集。声明激活但未成功执行
    # （注册表缺失或 run() 抛异常）都是 MoE 静默失效，必须 critical 拦截。
    try:
        import route_exec_closure as rec
        closure = rec.compare(active, executed_experts, failed=failed_experts)
        _cfp = _atomic_write_json(
            os.path.join(out_dir, "route_exec_closure_C%03d.json" % args.chapter_no),
            {"version": "1.0", "change": "C101-ITER", "chapter": args.chapter_no,
             "trace_id": _trace.current_trace(), **closure})
        if not closure["ok"]:
            upstream_findings.append({
                "expert": "SCHED", "severity": "critical",
                "title": "路由执行闭环失败：%s" % closure["reason"],
                "detail": "声明激活的专家存在未成功执行/越权执行，结论不可作为发布依据",
                "evidence": os.path.basename(_cfp)})
            findings.insert(0, upstream_findings[-1])
            print("[闭环] 失败（%s），已按 critical 上报" % closure["reason"], file=sys.stderr)
        else:
            print("[闭环] %s → %s" % (closure["reason"], os.path.basename(_cfp)))
    except Exception as ex:
        # 闭环检查自身失败也必须 fail-closed，不得静默跳过
        findings.insert(0, {"expert": "SCHED", "severity": "critical",
                            "title": "检测不完整：路由执行闭环检查失败",
                            "detail": str(ex), "evidence": "route_exec_closure.compare"})
        print("[闭环] 检查失败（已按 critical 上报）：%s" % ex, file=sys.stderr)

    # 3.2) 生成指导包：G1—G4 原先只是 config 里的空引用，从不产出任何东西。
    # 现按命中场景生成「本书专属写作要点」，与质检报告并列。
    if gen:
        try:
            from generation import build_guide, describe as gen_describe
            gp = build_guide(gen, led,
                             {"body": body, "outline": outline},
                             args.out or os.path.join(HERE, "output"),
                             args.chapter_no,
                             cast=[r.get("姓名") for r in led.characters_in(body)],
                             cfg=cfg)
            print("[生成专家] %s" % gen_describe(cfg))
            if gp:
                print("[生成指导] %s → %s" % (gen, os.path.basename(gp)))
        except (ImportError, OSError, ValueError) as ex:
            print("[生成指导] 跳过：%s" % ex)

    # 3.4) 字数门禁：T6 第⑨项「字数分解」从存在性检查升级为数值断言。
    # 与节点保护同层独立接入，不改专家注册表/路由（避免影响既有 8 发现基线）。
    card_text = ""
    try:
        from wordcount import check_chapter, describe
        base_for_card = _project_root(args.chapter) or \
            os.path.dirname(os.path.dirname(os.path.abspath(args.chapter)))
        card_text = ""
        # 与 preflight 的事前章卡扫描同口径：递归全项目找「*章卡*.md」，
        # 不再只看 02_大纲——章卡放项目根时 governance 能查、字数门禁却静默禁用
        # 是同型绕过（D2 复评条件）。
        for root, dirs, files in os.walk(base_for_card):
            dirs[:] = [d for d in dirs if d not in ("质检任务", "output", ".git")]
            for fn in files:
                if "章卡" in fn and fn.endswith(".md"):
                    with open(os.path.join(root, fn), encoding="utf-8-sig") as _cf:
                        card_text += _cf.read()
        # 无章卡文件 = 该项目尚未采用 T6 字数分解体系，属「功能未启用」，
        # 不是「检查失败」也不是质检发现——只提示不进报告，保持 demo 基线不变。
        # 有章卡但缺本章预算才走 fail-closed critical。
        if not card_text.strip():
            wc_fs = []
            print("[字数门禁] 未启用（项目无章卡文件，非检查失败）")
        else:
            wc_fs = check_chapter(body, card_text, args.chapter_no, cfg)
            if wc_fs:
                findings += wc_fs
                print("[字数门禁] %d 条：%s" % (len(wc_fs), describe(cfg)))
            else:
                # 有章卡且实际执行、0 违规时必须显式上报「已执行」，否则用户无法
                # 区分「检查通过」与「静默没跑」——同型静默失效，只加可观测性不改判定。
                print("[字数门禁] 已执行：本章字数合规（0 条违规）：%s" % describe(cfg))
    except (ImportError, OSError, ValueError, TypeError) as ex:
        # fail-closed：字数检查本身崩了也要显式报出，不得静默跳过
        findings.append({"expert": "WC", "severity": "critical",
                         "title": "检测不完整：字数门禁模块执行失败",
                         "detail": str(ex), "evidence": "wordcount.check_chapter"})
        print("[字数门禁] 失败（已按 critical 上报，不放行）：%s" % ex)

    # 3.41) 章 brief 哈希冻结校验（C067-ITER / B2）：只有项目登记过 brief 才检查。
    # 未登记不制造 finding；hash 不一致按 warning 上报，供人工走更正记录。
    if card_text.strip():
        try:
            import brief_freeze as _bf
            _bf_state = _bf.check(card_text, args.chapter_no, args.ledger_dir)
            if _bf_state["status"] == "mismatch":
                findings.append({
                    "expert": "BF", "severity": "warning",
                    "title": "章卡与冻结哈希不一致",
                    "detail": "登记 hash=%s，当前 hash=%s；请用 brief_freeze.correct 追加更正记录"
                              % (_bf_state["expected"], _bf_state["hash"]),
                    "evidence": "brief_registry.jsonl"})
            print("[章卡冻结] %s" % _bf_state["status"])
        except (ImportError, OSError, ValueError, TypeError) as ex:
            print("[章卡冻结] 未执行（显式上报）：%s" % ex, file=sys.stderr)

    # 3.42) 场景类型差异化指导（C067-ITER / B3）：只在章卡显式标注时产出。
    if card_text.strip():
        try:
            import scene_budget as _sb
            _st = _sb.classify_scenes(
                _sb.parse_card(card_text, args.chapter_no, args.ledger_dir).get("scenes"))
            _sg = _sb.write_guidance(out_dir, args.chapter_no, _st)
            print("[场景类型] %s" % (
                ("已落 %s（结构/火花）" % os.path.basename(_sg)) if _sg
                else "未标注结构/火花（不是检查通过，按结构兜底）"))
        except (ImportError, OSError, ValueError, TypeError) as ex:
            print("[场景类型] 未执行（显式上报）：%s" % ex, file=sys.stderr)

    # 3.45) 风格守卫：句长/小句长偏离成品分布、章末钩子信号缺失只报 warning。
    # 目标值来自项目台账里的逆向指纹；没有指纹就显式 info，不静默跳过。
    try:
        from style_guard import check as style_check, describe as style_describe
        sg_cfg = (cfg.get("quality_rules") or {}).get("style_guard") or {}
        sg_fs = style_check(body, card_text, args.chapter_no, cfg, args.ledger_dir)
        if sg_fs:
            findings += sg_fs
            print("[风格守卫] %d 条：%s" % (len(sg_fs), style_describe(sg_cfg)))
    except (ImportError, OSError, ValueError, TypeError) as ex:
        findings.append({"expert": "SG", "severity": "critical",
                         "title": "检测不完整：风格守卫执行失败",
                         "detail": str(ex), "evidence": "style_guard.check"})
        print("[风格守卫] 失败（已按 critical 上报）：%s" % ex)

    # 3.46) AI味守卫：Antislop 降级 profile + 番茄低质口径 + StoryScope/WebNovelBench 任务包。
    # 画像缺失只 stderr；不进报告、不落语义任务包，以免破坏 demo 基线或泄露 demo 章纲。
    try:
        import slop_profile as _slop
        from ai_flavor_guard import (check as af_check, describe as af_describe,
                                     write_semantic_task as af_task)
        af_cfg = (cfg.get("quality_rules") or {}).get("ai_flavor_guard") or {}
        af_fs = af_check(body, cfg, args.ledger_dir, args.chapter_no, card_text)
        if af_fs:
            findings += af_fs
            print("[AI味守卫] %d 条：%s" % (len(af_fs), af_describe(af_cfg)))
        if af_cfg.get("semantic_task") and _slop.load(args.ledger_dir):
            genre = (cfg.get("_genre_profile") or {}).get("genre", "")
            out_root = args.out or os.path.join(HERE, "output")
            task_fp = af_task(out_root, args.chapter_no, body, card_text,
                              args.ledger_dir, genre)
            if task_fp:
                print("[AI味守卫] 语义任务包：%s" % os.path.basename(task_fp))
                try:
                    llm_mod.record_workbuddy_input(
                        task_fp, cfg, args.chapter_no,
                        module="workbuddy.af", note="expert=AF")
                except Exception as ex:
                    print("[账单] AF任务包输入记账失败（显式上报）：%s" % ex,
                          file=sys.stderr)
    except (ImportError, OSError, ValueError, TypeError) as ex:
        findings.append({"expert": "AF", "severity": "critical",
                         "title": "检测不完整：AI味守卫执行失败",
                         "detail": str(ex), "evidence": "ai_flavor_guard.check"})
        print("[AI味守卫] 失败（已按 critical 上报）：%s" % ex)

    # 3.46b) 平台档案观察（C067-ITER / B5）：只展示阈值状态，不启用硬门。
    try:
        import platform_profile as _pp
        _pp_data = _pp.load(args.ledger_dir)
        print("[平台合规] %s" % _pp.describe(_pp_data))
    except (ImportError, OSError, ValueError, TypeError) as ex:
        print("[平台合规] 未执行（显式上报）：%s" % ex, file=sys.stderr)

    # 3.47) 发布前强制门禁（C030）：把 C029 真盲测实测失败的量化规则升为 critical。
    # R1 字数已由 3.4 的 wordcount 门禁承担，此处只做 R3/R4/R5/R7，不重复产出 finding。
    # 目标值取项目风格画像，画像缺失按既有「功能未启用」先例显式 stderr，不伪造 critical。
    try:
        from release_gate import check as rg_check, describe as rg_describe
        rg_cfg = (cfg.get("quality_rules") or {}).get("release_gate") or {}
        rg_fs = rg_check(body, card_text, args.chapter_no, cfg, args.ledger_dir)
        if rg_fs:
            findings += rg_fs
            print("[发布门禁] %d 条：%s" % (len(rg_fs), rg_describe(rg_cfg)))
        else:
            print("[发布门禁] 通过：%s" % rg_describe(rg_cfg))
    except (ImportError, OSError, ValueError, TypeError) as ex:
        findings.append({"expert": "RG", "severity": "critical",
                         "title": "检测不完整：发布前强制门禁执行失败",
                         "detail": str(ex), "evidence": "release_gate.check"})
        print("[发布门禁] 失败（已按 critical 上报）：%s" % ex)

    # 3.5) 节点保护：用总案/卷纲自动提取的终局节点比对本章正文。
    # 早期版本只提取清单而从不比对，属「该参与而实际未参与」。
    try:
        from governance import check_against_node_protection, extract_node_protection
        base = os.path.dirname(os.path.dirname(os.path.abspath(args.chapter)))
        nodes = extract_node_protection(base)
        node_fs = check_against_node_protection(base, args.chapter_no, body)
        if node_fs:
            findings += node_fs
            print("[节点保护] %d 条终局节点提前出现" % len(node_fs))
        elif not nodes:
            print("[节点保护] 未启用：未从总案/卷纲提取到终局节点（不是检查通过）")
        else:
            print("[节点保护] 已执行：%d 个终局节点，本章未发现提前兑现" % len(nodes))
    except (ImportError, OSError, ValueError) as ex:
        # fail-closed：与字数门禁/风格守卫/AI味守卫/发布门禁同口径。
        # 节点保护是终局剧透门禁，模块异常时静默跳过会让「提前兑现终局节点」
        # 的章节被放行——能力没跑不能当成「没有相关节点」。
        findings.append({"expert": "NP", "severity": "critical",
                         "title": "检测不完整：节点保护执行失败",
                         "detail": str(ex), "evidence": "governance.check_against_node_protection"})
        print("[节点保护] 失败（已按 critical 上报，不放行）：%s" % ex)

    # 3.6) 三路检索自动接线：写前召回相关前文定位（A/2.1）。
    # 不依赖 --pack-out 开关——"自动生效"意味着每次章级运行都执行，
    # 这样检索状态总在终端可见；注入上下文包则在第 5 步完成。
    retrieval_hits, retrieval_meta = auto_retrieve(
        cfg, args.chapter, args.chapter_no, outline, body,
        args.ledger_dir, out_dir=args.out or os.path.join(HERE, "output"))

    # 3.7) 草稿态隔离（C067-ITER / B7）：先前 HOLD 章的检索命中不得注入生成上下文。
    try:
        import draft_state as _ds
        retrieval_hits, _dropped = _ds.filter_hits(
            retrieval_hits, args.out or os.path.join(HERE, "output"))
        print("[草稿态] %s；本次过滤命中 %d 条" % (
            _ds.describe(args.out or os.path.join(HERE, "output")), len(_dropped)))
    except (ImportError, OSError, ValueError, TypeError) as ex:
        print("[草稿态] 未执行（显式上报）：%s" % ex, file=sys.stderr)

    # 4) 合并报告 + 拦截判定
    # C101-ITER / P0-4：分母取声明激活清单（含零发现专家），不再从 findings 反推。
    report_md, hold = merge(findings, args.chapter_no, hit_log, gen, llm.dry_run,
                            active_experts=active)
    os.makedirs(out_dir, exist_ok=True)
    rep_path = os.path.join(out_dir, "report_C%03d.md" % args.chapter_no)
    # 报告原子落盘：读者（人工/下游）不会看到写了一半的质检结论。
    fd, _tmp = tempfile.mkstemp(prefix=".report_", suffix=".tmp", dir=out_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as _rf:
            _rf.write(report_md)
        os.replace(_tmp, rep_path)
    finally:
        if os.path.exists(_tmp):
            os.remove(_tmp)
    print("[报告] %s" % rep_path)

    # C107-ITER / M13：报告侧 trace 侧车工件。report.md 文本本体一行不改。
    try:
        _m = re.search(r"发现总数[：:]\s*(\d+)\s*[｜|]\s*拦截项[：:]\s*(\d+)",
                       report_md)
        _trace.write_report_artifact(
            out_dir, args.chapter_no, rep_path,
            findings=int(_m.group(1)) if _m else len(findings),
            blocks=int(_m.group(2)) if _m else 0,
            trace_id=_trace_id)
    except Exception as ex:
        print("[trace] 侧车工件写入失败（显式上报，不影响门禁）：%s" % ex,
              file=sys.stderr)

    # 4.1) 统一质量画像（C067-ITER / B1）：只聚合已有指标，不新增判定。
    # 观测层失败只 stderr 上报，绝不改变 findings 或退出码。
    try:
        import quality_profile as _qp
        _qp_data = _qp.collect(body, card_text, args.chapter_no,
                               args.ledger_dir, out_dir, findings, hold, cfg)
        _qp_fp = _qp.write(out_dir, _qp_data)
        print("[质量画像] %s（bench=%s / tension=%s，只读聚合）" % (
            os.path.basename(_qp_fp), _qp_data["bench_percentile"]["status"],
            _qp_data["tension"]["status"]))
    except (ImportError, OSError, ValueError, TypeError) as ex:
        print("[质量画像] 跳过（显式上报，不影响门禁）：%s" % ex, file=sys.stderr)

    # 4.2) 调度收口：finding 转审校工单，运行清单落 done。hold 只表示发布暂缓，
    # 不表示流水线失败——报告仍应产出，便于人工复核。
    if isinstance(sched, dict) and sched.get("status") != "disabled":
        try:
            fin = finish_run(args.chapter_no, out_dir, findings, hold=hold,
                             cfg=cfg, outputs={"report": rep_path},
                             project_root=project_root)
            print("[调度] 收口完成：新增工单 %d，未闭环 %d%s" % (
                fin.get("issues_added", 0), fin.get("review", {}).get("open", 0),
                "（积压告警）" if fin.get("review_backlog_alert") else ""))
        except Exception as ex:
            print("[调度] 收口失败（显式上报）：%s" % ex)

    # 4.3) WorkBuddy 回填账单：只扫 <out>/质检任务/*.result.md，按 hash 幂等。
    # 记账失败只 stderr 上报，不改变质检结论——账单是观测能力，不是发布门禁。
    try:
        wb_bill = llm_mod.record_workbuddy_results(
            out_dir, cfg, args.chapter_no, cost_out_dir=cost_out_dir)
        if wb_bill.get("recorded"):
            print("[账单] WorkBuddy 回填输出 %d 条（proxy）" % wb_bill["recorded"])
    except Exception as ex:
        print("[账单] WorkBuddy 回填记账失败（显式上报）：%s" % ex, file=sys.stderr)

    # 4.5) 台账自动回写（可选）：只写确定性可推导的字段，未过审不回写
    if args.sync_ledger:
        try:
            from ledger_sync import plan_updates, apply_updates
            changes = plan_updates(led, body, args.chapter_no, has_critical=hold)
            if hold:
                print("[台账] 本章存在拦截项，跳过回写（草稿不应污染台账）")
            elif changes:
                n, rej, why = apply_updates(led, changes)
                print("[台账] 回写 %d 项：" % n)
                for w in why:
                    print("   拒绝：%s" % w)
                for c in changes:
                    print("   %s.%s %s → %s（%s）" % (
                        c["name"] or c["id"], c["field"], c["old"] or "空",
                        c["new"], c["reason"][:20]))
            else:
                print("[台账] 无需回写")
        except (ImportError, OSError, ValueError) as ex:
            print("[台账] 回写跳过：%s" % ex)
    else:
        print("[台账] 未执行：未提供 --sync-ledger（本章未回写台账）")

    # 5) T13 上下文包（可选：为下一章生成准备）
    if args.pack_out:
        paths = {"summaries": args.ledger_dir,
                 "body_dir": os.path.dirname(os.path.abspath(args.chapter))}
        # 从正文所在项目推导全书纲/卷纲/摘要目录，避免上下文包静默缺半。
        proj_base = os.path.dirname(os.path.dirname(os.path.abspath(args.chapter)))
        bg = os.path.join(proj_base, "00_创作总案.md")
        if os.path.exists(bg):
            paths["bg"] = bg
        else:
            print("[上下文包] 未找到全书纲：%s（该书节留空）" % bg)
        outline_dir = os.path.join(proj_base, "02_大纲")
        if os.path.isdir(outline_dir):
            import glob as _glob
            vols = sorted(_glob.glob(os.path.join(outline_dir, "0[12]_*.md")))
            if vols:
                paths["vol"] = vols[0]
            else:
                print("[上下文包] 未找到卷纲/总纲（%s）" % outline_dir)
        summary_dir = os.path.join(proj_base, "05_复盘", "摘要")
        if os.path.isdir(summary_dir):
            paths["summaries"] = summary_dir
        # body_scan_chars=0 表示扫全文；上游不得先截成 500 字，否则该配置恒不生效。
        pack = build_pack(cfg, led, paths, args.chapter_no + 1, outline, body=body,
                          retrieval_hits=retrieval_hits,
                          retrieval_meta=retrieval_meta)
        pk_path = os.path.join(out_dir, "contextpack_C%03d.md" % (args.chapter_no + 1))
        with open(pk_path, "w", encoding="utf-8") as _pf:
            _pf.write(pack_to_text(pack))
        print("[上下文包] %s（%d 节）" % (pk_path, len(pack["sections"])))
    else:
        print("[上下文包] 未执行：未提供 --pack-out（不是生成失败）")

    # 剧透工作流提示：任务包内含 hidden 台账数据时，当场提醒不要与写正文共用上下文。
    # 若输出目录落在项目内部，扫描项目会连带看到质检任务目录，一并提示排除。
    spoil = getattr(llm, "spoiler_files", None) or []
    if spoil:
        out_root = args.out or os.path.join(HERE, "output")
        print()
        print("[剧透提示] %d 个任务包含 hidden 台账数据（结局/真身/成长终点等）：" % len(spoil))
        for p_ in spoil:
            try:
                print("   %s" % os.path.relpath(p_, out_root))
            except ValueError:
                print("   %s" % p_)
        print("   撰写正文时请勿与本会话共用上下文——任务包给检查者看，不是写作素材。")
        proj = _project_of(chapter_path)
        out_abs = os.path.abspath(out_root)
        proj_dir = os.path.dirname(os.path.abspath(chapter_path))
        while proj_dir and proj_dir != os.path.dirname(proj_dir):
            if os.path.exists(os.path.join(proj_dir, "project.json")) or \
               os.path.exists(os.path.join(proj_dir, "04_台账", "project.json")):
                break
            proj_dir = os.path.dirname(proj_dir)
        if proj and out_abs.startswith(proj_dir):
            print("   注意：输出目录位于项目内，扫描项目时请排除「%s」目录。" % "质检任务")

    # C101-ITER / P0-4：与 merge() 同口径，active 声明清单为分母。
    incomplete = incomplete_from_findings(findings, active_experts=active)
    planned_exit = exit_code(findings, incomplete=incomplete)
    # C069/C097 工具阶段一律放在主结论之后：本阶段无论成功/失败都不得改变 findings、
    # 报告文本或退出码。--length-budget 回放原始 body；--session-precision 只读回放
    # 已固化两句样本；--fix 只产独立草稿。三者均为显式、默认关闭、不改门禁。
    if args.length_budget is not None:
        _run_length_budget(out_dir, args.chapter_no, body, card_text,
                           args.ledger_dir, args.length_budget, cfg,
                           findings, rep_path, planned_exit)
    else:
        print("[长度预算] 未执行：未提供 --length-budget（默认关闭，不是检查通过）")
    if args.session_precision:
        _run_session_precision(out_dir, args.chapter_no, args.session_precision,
                               cfg, findings, rep_path, planned_exit)
    else:
        print("[会话精度] 未执行：未提供 --session-precision（默认关闭，不是检查通过）")
    if args.fix:
        _run_explicit_fix(out_dir, args.chapter_no, body, card_text,
                          args.ledger_dir, cfg, findings, rep_path, planned_exit)
    else:
        print("[显式修复] 未执行：未提供 --fix（默认关闭，盲测原稿不被改写）")
    if incomplete:
        print("[结论] [INCOMPLETE] 检测不完整，结论不可作为发布依据")
    else:
        print("[结论] %s" % ("[HOLD] 暂缓发布（存在拦截项）" if hold else "[OK] 通过"))
    sys.exit(planned_exit)


if __name__ == "__main__":
    main()
