# -*- coding: utf-8 -*-
"""run_pipeline.py — MoE 治理流水线 CLI 入口（调度器）

用法：
  python run_pipeline.py --chapter <正文路径> [--outline <章纲路径>] [--chapter-no N] [--pack-out]

流程（总纲 2.2 D5 → 2.3 C）：
  读章纲+正文 → 门控路由 → 基线+路由专家执行 → findings 合并 → 质检报告 → 拦截判定
退出码：0=通过；2=存在拦截项（critical）
"""
import argparse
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
    args = ap.parse_args()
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
    print("[路由] 基线 %s + 路由 %s → 激活专家 %s | 生成专家 %s" % (
        baseline, routed, active, gen or "无"))
    print("[路由] 命中规则组 %d 个" % len(hit_log))

    # 3) 专家执行（MoE 稀疏激活）
    ctx = {"body": body, "outline": outline, "chapter_no": args.chapter_no,
           "scenes_doc": scenes_doc, "transition_findings": transition_findings,
           "transition_findings_in_report": transition_in_report}
    findings = list(upstream_findings)
    for code in active:
        e = experts.get(code)
        if not e:
            continue
        # 混合专家分层：基线专家只有被路由词命中时才启用 LLM 语义层。
        # 必须同时看 hit_baseline——只查 routed 会让基线专家的语义层永不激活。
        run_ctx = dict(ctx)
        run_ctx["routed"] = code in routed or code in hit_baseline
        try:
            fs = e.run(run_ctx)
        except Exception as ex:
            fs = [{"expert": code, "severity": "warning", "title": "专家执行异常：%s" % ex,
                   "detail": "该专家降级，规则结论不受影响", "evidence": ""}]
        findings += [f if isinstance(f, dict) else f.to_dict() for f in fs]
    print("[专家] 激活 %d 个，产生发现 %d 条" % (len(active), len(findings)))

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

    # 4) 合并报告 + 拦截判定
    report_md, hold = merge(findings, args.chapter_no, hit_log, gen, llm.dry_run)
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

    incomplete = incomplete_from_findings(findings)
    if incomplete:
        print("[结论] [INCOMPLETE] 检测不完整，结论不可作为发布依据")
    else:
        print("[结论] %s" % ("[HOLD] 暂缓发布（存在拦截项）" if hold else "[OK] 通过"))
    sys.exit(exit_code(findings, incomplete=incomplete))


if __name__ == "__main__":
    main()
