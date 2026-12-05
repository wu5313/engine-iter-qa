# -*- coding: utf-8 -*-
"""init_data.py — 缺数据任务的初始化闭环（C068-ITER，零依赖）

第一性原理：需要外部数据才能完成的任务，不能因缺数据而空转；但若把初始化
占位当作真实事实，会污染账本、门禁与生成上下文。因此采用两条硬约束：

1. **初始化产物只放 `<项目>/04_台账/_init/`，默认不参与任何全局或局部运行**。
   现有加载器（slop_profile/style_guard/release_gate/cv_criteria/platform_profile/
   ledger/temporal_kg）都按精确文件名读取 `04_台账/`，不递归子目录；本模块不
   改动任何加载器，隔离由"路径不重合"保证，并由专项回归证伪。
2. **导入按运行前写死的规则执行**：骨架生成时固化 `rules_hash`，导入时重算比对；
   数据不达标（如 slop AI 侧 <30 章）直接 fail-closed，不得事后改判据。

闭环判据：有初始化产物（bootstrap）、有导入入口（import）、有替换留痕
（init_import_log.jsonl）、有"未启用"显式提示（status）。

用法：
  python init_data.py bootstrap --project <项目根> [--item slop_profile] [--force]
  python init_data.py status    --project <项目根>
  python init_data.py import    --project <项目根> --item slop_profile \
        --source <真实数据.json> --confirm [--force]
  python init_data.py import    --project <项目根> --item webnovel_reference \
        --source <人类完本参考分布.json> --confirm
  python init_data.py isolation --project <项目根>
"""
from __future__ import unicode_literals

import argparse
import hashlib
import io
import json
import os
import sys
import tempfile
from datetime import datetime

INIT_DIR = "_init"
LOG_NAME = "init_import_log.jsonl"

# 运行前锁定规则：任何修改须另起变更号，且已生成骨架会因 rules_hash 不匹配拒绝导入。
RULES = {
    "arc": {
        "kind": "jsonl", "formal": "arc.jsonl", "skeleton": "arc.jsonl.init",
        "required_fields": ["角色", "阶段", "价值观", "动机", "关系状态"],
        "min_records": 1,
        "note": "弧线档案与错位事故样本；导入只供数据，不自动升级 E10 阻断",
    },
    "slop_profile": {
        "kind": "json", "formal": "slop_profile.json", "skeleton": "slop_profile.json.init",
        "required_sections": ["phrases", "openers", "closers", "metrics"],
        "min_ai_chapters": 30, "precheck_required": True,
        "note": "AI 侧 ≥30 章且预检 PASS（C066 D2）；导入不自动启用 AI 含量硬门",
    },
    "rhythm_template": {
        "kind": "json", "formal": "rhythm_template.json", "skeleton": "rhythm_template.json.init",
        "required_sections": ["genre", "tension_marks", "fingerprint"],
        "min_corpus_chapters": 30,
        "note": "黄金节奏模板；导入不改 C051 的 R13/R14/R15 判据",
    },
    "pack_registry": {
        "kind": "json", "formal": "pack_registry.json", "skeleton": "pack_registry.json.init",
        "required_sections": ["packs"],
        "pack_fields": ["id", "version", "compatible_engine"], "min_packs": 1,
        "note": "包注册与版本锁定；不做动态 import，不替代 genre_profile",
    },
    "economic_feedback": {
        "kind": "jsonl", "formal": "economic_feedback.jsonl",
        "skeleton": "economic_feedback.jsonl.init",
        "required_fields": ["chapter", "platform_status", "retention"], "min_records": 1,
        "note": "平台审核/留存数据；只记录关联，不推断因果",
    },
    "webnovel_reference": {
        "kind": "json", "formal": "webnovel_reference.json",
        "skeleton": "webnovel_reference.json.init",
        "required_sections": ["genre", "corpus", "count", "metrics", "rows"],
        "min_corpus_chapters": 30, "precheck_required": True,
        "required_row_fields": ["file", "chars", "sentence_p50", "paragraph_p50",
                                "dialogue_per_paragraph", "theme_per_10k",
                                "connector_per_10k", "emotion_per_10k",
                                "hook_signal", "complete"],
        "required_verification": {
            "human_authored": True, "source_type": "human_completed",
            "chapter_files_verified": True, "ai_generated_ratio": 0,
            "no_self_reference": True,
        },
        "note": "人类完本语料参考分布；AI 生成稿不得作参考，导入只供 quality_profile "
                "代理百分位，不改 R13/R14/R15",
    },
    "sentence_rhythm_by_chapter_type": {
        "kind": "json", "formal": "sentence_rhythm_by_chapter_type.json",
        "skeleton": "sentence_rhythm_by_chapter_type.json.init",
        "required_sections": ["version", "source", "tiers", "_verification"],
        "tier_names": ["tension", "normal", "atmosphere"],
        "required_tier_fields": ["p25", "p50", "p75", "cv_target",
                                 "cv_warn_below", "cv_hard_below"],
        "width_factor": 1.2, "precheck_required": True,
        "required_verification": {
            "user_asserted_real_data": True,
            "raw_corpus_available": False,
            "source_type": "user_provided_large_sample_summary",
        },
        "note": "章节功能分档句长基数；只作节奏评估与后续微调底座，默认不进 R1—R15，"
                "导入不等于启用门禁",
    },
    "sentence_rhythm_by_chapter_type_corpus": {
        "kind": "json", "formal": "sentence_rhythm_by_chapter_type_corpus.json",
        "skeleton": "sentence_rhythm_by_chapter_type_corpus.json.init",
        "required_sections": ["version", "source", "tiers", "_verification"],
        "tier_names": ["tension", "normal", "atmosphere"],
        "required_tier_fields": ["p25", "p50", "p75", "cv_target",
                                 "cv_warn_below", "cv_hard_below",
                                 "sample_chapters", "sample_sentences",
                                 "label_source", "human_confirmed"],
        "width_factor": 1.2, "precheck_required": True,
        "min_chapters_per_tier": 30,
        "required_verification": {
            "user_asserted_real_data": True,
            "raw_corpus_available": True,
            "source_type": "human_completed_corpus_recomputed",
            "human_authored": True,
            "chapter_files_verified": True,
        },
        "note": "从人类完本原始语料重算的分档句长画像；keyword_density 标签须视为启发式，"
                "默认不进 R1—R15、不改门禁，导入不等于启用",
    },
    "sentence_rhythm_by_chapter_type_xuanhuan": {
        "kind": "json", "formal": "sentence_rhythm_by_chapter_type_xuanhuan.json",
        "skeleton": "sentence_rhythm_by_chapter_type_xuanhuan.json.init",
        "required_sections": ["version", "source", "tiers", "_verification"],
        "tier_names": ["tension", "normal", "atmosphere"],
        "required_tier_fields": ["p25", "p50", "p75", "cv_target",
                                 "cv_warn_below", "cv_hard_below",
                                 "sample_chapters", "sample_sentences",
                                 "label_source", "human_confirmed"],
        "width_factor": 0.95, "cv_hard_absolute_floor": 0.45,
        "precheck_required": True, "min_chapters_per_tier": 30,
        "required_verification": {
            "user_asserted_real_data": True,
            "raw_corpus_available": True,
            "source_type": "human_completed_corpus_recomputed",
            "human_authored": True,
            "chapter_files_verified": True,
        },
        "note": "C091 玄幻专用分档句长画像；运行前冻结 width=0.95、cv_hard>=0.45，"
                "只作只读诊断，不进 R1—R15、不改门禁，导入不等于启用",
    },
}


def _now():
    return datetime.now().isoformat(timespec="seconds")


def rules_hash(name):
    if name not in RULES:
        raise ValueError("未知初始化项：%s" % name)
    payload = json.dumps(RULES[name], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def ledger_dir(project_root):
    return os.path.join(project_root or "", "04_台账")


def init_dir(project_root):
    return os.path.join(ledger_dir(project_root), INIT_DIR)


def _skeleton_path(project_root, name):
    return os.path.join(init_dir(project_root), RULES[name]["skeleton"])


def _formal_path(project_root, name):
    return os.path.join(ledger_dir(project_root), RULES[name]["formal"])


def _empty_data(name):
    rule = RULES[name]
    if rule["kind"] == "jsonl":
        return {"rows": []}
    if name == "rhythm_template":
        return {"genre": "", "tension_marks": [], "fingerprint": {}, "_verification": {}}
    if name == "pack_registry":
        return {"packs": []}
    if name == "webnovel_reference":
        return {"genre": "", "corpus": "", "count": 0, "metrics": {},
                "rows": [], "_verification": {}}
    if name in ("sentence_rhythm_by_chapter_type",
                "sentence_rhythm_by_chapter_type_corpus",
                "sentence_rhythm_by_chapter_type_xuanhuan"):
        return {"version": "", "source": "", "tiers": {}, "_verification": {}}
    return {"phrases": [], "openers": [], "closers": [], "metrics": {},
            "_verification": {}}


def bootstrap(project_root, name="", force=False):
    if not project_root:
        raise ValueError("必须指定项目根")
    names = [name] if name else sorted(RULES)
    for n in names:
        if n not in RULES:
            raise ValueError("未知初始化项：%s" % n)
    d = init_dir(project_root)
    os.makedirs(d, exist_ok=True)
    written = []
    for n in names:
        fp = _skeleton_path(project_root, n)
        if os.path.exists(fp) and not force:
            continue
        doc = {"_meta": {"kind": "initialization", "status": "not_enabled",
                         "item": n, "rules_hash": rules_hash(n),
                         "rules": RULES[n], "created_at": _now(),
                         "notice": "初始化占位；默认不参与全局或局部运行，"
                                   "导入须显式动作并留痕"},
               "data": _empty_data(n)}
        with io.open(fp, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
        written.append(fp)
    return written


def load_skeleton(project_root, name):
    fp = _skeleton_path(project_root, name)
    if not os.path.isfile(fp):
        return None
    try:
        with io.open(fp, encoding="utf-8-sig") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def import_log(project_root):
    fp = os.path.join(ledger_dir(project_root), LOG_NAME)
    rows = []
    if not os.path.isfile(fp):
        return rows
    with io.open(fp, encoding="utf-8-sig") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict):
                rows.append(r)
    return rows


def _read_source(path):
    if not os.path.isfile(path):
        raise ValueError("源文件不存在：%s" % path)
    with io.open(path, encoding="utf-8-sig") as f:
        text = f.read()
    if path.lower().endswith(".jsonl"):
        rows = []
        for line in text.splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if not isinstance(r, dict):
                raise ValueError("jsonl 每行必须是对象：%s" % path)
            rows.append(r)
        return {"rows": rows}
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("源文件必须是 JSON 对象：%s" % path)
    return data


def _hash_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def validate(project_root, name, data):
    """按骨架固化的规则校验；任一不满足即 fail-closed。"""
    sk = load_skeleton(project_root, name)
    if not sk:
        raise ValueError("缺初始化骨架：%s；先运行 bootstrap" % name)
    meta = sk.get("_meta") or {}
    if meta.get("status") != "not_enabled" or meta.get("kind") != "initialization":
        raise ValueError("骨架状态非法：%s" % name)
    if meta.get("rules_hash") != rules_hash(name):
        raise ValueError("初始化判据被改动（rules_hash 不匹配），拒绝导入；须另起变更号")
    rule = RULES[name]
    errs = []
    verified = data.get("_verification") or {}
    if not isinstance(verified, dict):
        verified = {}
    if rule.get("precheck_required") and verified.get("precheck_pass") is not True:
        errs.append("缺预检通过标记（_verification.precheck_pass=true）")
    for key in ("min_ai_chapters", "min_corpus_chapters"):
        if key in rule:
            need = int(rule[key])
            got = int(verified.get("ai_chapter_count" if key == "min_ai_chapters"
                                   else "corpus_chapters") or 0)
            if got < need:
                errs.append("%s=%d，低于锁定门槛 %d" % (
                    "AI 章数" if key == "min_ai_chapters" else "语料章数", got, need))
    for key, expected in rule.get("required_verification", {}).items():
        got = verified.get(key)
        if isinstance(expected, (int, float)) and not isinstance(expected, bool):
            ok = (isinstance(got, (int, float)) and not isinstance(got, bool)
                  and abs(float(got) - float(expected)) < 1e-9)
        else:
            ok = type(got) is type(expected) and got == expected
        if not ok:
            errs.append("预检字段 %s 非法：期望 %r，实际 %r" % (key, expected, got))
    if rule["kind"] == "jsonl":
        rows = data.get("rows") or []
        if not isinstance(rows, list) or len(rows) < int(rule.get("min_records", 1)):
            errs.append("记录数不足 %d" % int(rule.get("min_records", 1)))
        else:
            for i, row in enumerate(rows):
                for field in rule.get("required_fields", []):
                    if field not in row or row[field] in (None, ""):
                        errs.append("第%d行缺字段 %s" % (i + 1, field))
    else:
        for section in rule.get("required_sections", []):
            if section not in data:
                errs.append("缺字段 %s" % section)
        if name == "pack_registry":
            packs = data.get("packs") or []
            if not isinstance(packs, list) or len(packs) < int(rule.get("min_packs", 1)):
                errs.append("包数量不足 %d" % int(rule.get("min_packs", 1)))
            else:
                for i, pack in enumerate(packs):
                    for field in rule.get("pack_fields", []):
                        if field not in pack or pack[field] in (None, ""):
                            errs.append("第%d个包缺字段 %s" % (i + 1, field))
        if name == "webnovel_reference":
            rows = data.get("rows") or []
            need = int(rule.get("min_corpus_chapters", 30))
            if not isinstance(rows, list) or len(rows) < need:
                errs.append("参考语料记录数不足 %d" % need)
            else:
                try:
                    declared = int(data.get("count") or 0)
                except (TypeError, ValueError):
                    declared = -1
                if declared != len(rows):
                    errs.append("count=%s 与 rows=%d 不一致" % (declared, len(rows)))
                metrics = data.get("metrics") or {}
                if not isinstance(metrics, dict):
                    metrics = {}
                for i, row in enumerate(rows):
                    if not isinstance(row, dict):
                        errs.append("第%d行不是对象" % (i + 1))
                        continue
                    for field in rule.get("required_row_fields", []):
                        if field not in row or row[field] in (None, ""):
                            errs.append("第%d行缺字段 %s" % (i + 1, field))
                for field in rule.get("required_row_fields", []):
                    if field == "file":
                        continue
                    arr = metrics.get(field)
                    if not isinstance(arr, list) or len(arr) != len(rows):
                        errs.append("metrics.%s 缺失或长度不等于语料章数" % field)
    if name in ("sentence_rhythm_by_chapter_type",
                "sentence_rhythm_by_chapter_type_corpus",
                "sentence_rhythm_by_chapter_type_xuanhuan"):
        tiers = data.get("tiers") or {}
        if not isinstance(tiers, dict):
            errs.append("tiers 必须是对象")
        else:
            factor = float(rule.get("width_factor", 1.2))
            for tier in rule.get("tier_names", []):
                obj = tiers.get(tier)
                if not isinstance(obj, dict):
                    errs.append("缺分档 %s" % tier)
                    continue
                for field in rule.get("required_tier_fields", []):
                    if field not in obj or obj[field] in (None, ""):
                        errs.append("分档 %s 缺字段 %s" % (tier, field))
                if any("分档 %s 缺字段" % tier in e for e in errs):
                    continue
                try:
                    p25, p50, p75 = (float(obj["p25"]), float(obj["p50"]),
                                     float(obj["p75"]))
                except (TypeError, ValueError):
                    errs.append("分档 %s 的 P25/P50/P75 必须为数值" % tier)
                    continue
                if not (p25 < p50 < p75):
                    errs.append("分档 %s 必须满足 P25 < P50 < P75" % tier)
                if (p75 - p25) + 1e-9 < factor * p50:
                    errs.append("分档 %s 宽度不足：%.1f < %.1f" % (
                        tier, p75 - p25, factor * p50))
                cv = obj.get("cv_target")
                if (not isinstance(cv, list) or len(cv) != 2
                        or not all(isinstance(x, (int, float)) for x in cv)
                        or not (0 <= cv[0] <= cv[1] <= 1)):
                    errs.append("分档 %s 的 cv_target 非法" % tier)
                else:
                    warn = obj.get("cv_warn_below")
                    hard = obj.get("cv_hard_below")
                    if not isinstance(warn, (int, float)) or not isinstance(
                            hard, (int, float)):
                        errs.append("分档 %s 的 CV 门槛非法" % tier)
                    elif not (0 <= hard <= warn <= cv[0]):
                        errs.append("分档 %s 必须满足 hard <= warn <= cv_target 下限" % tier)
                    if "cv_hard_absolute_floor" in rule:
                        floor = float(rule["cv_hard_absolute_floor"])
                        if isinstance(hard, (int, float)) and hard < floor:
                            errs.append("分档 %s CV 硬值 %.2f 低于绝对下限 %.2f" % (
                                tier, hard, floor))
                if name in ("sentence_rhythm_by_chapter_type_corpus",
                            "sentence_rhythm_by_chapter_type_xuanhuan"):
                    need = int(rule.get("min_chapters_per_tier", 30))
                    try:
                        got = int(obj.get("sample_chapters") or 0)
                    except (TypeError, ValueError):
                        got = 0
                    if got < need:
                        errs.append("分档 %s 样本章数=%d，低于锁定门槛 %d" % (
                            tier, got, need))
    return errs


def _atomic_write(fp, text):
    parent = os.path.dirname(os.path.abspath(fp))
    os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".init_", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, fp)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def import_item(project_root, name, source, confirm=False, force=False, note=""):
    if confirm is not True:
        raise ValueError("导入必须显式 --confirm，拒绝隐式启用初始化数据")
    if name not in RULES:
        raise ValueError("未知初始化项：%s" % name)
    data = _read_source(source)
    errs = validate(project_root, name, data)
    if errs:
        raise ValueError("按锁定判据拒绝导入：%s" % "；".join(errs))
    fp = _formal_path(project_root, name)
    src_hash = _hash_file(source)
    prior = [r for r in import_log(project_root)
             if r.get("item") == name and r.get("source_sha256") == src_hash]
    if prior and os.path.exists(fp):
        return {"status": "unchanged", "formal": fp, "source_sha256": src_hash}
    if os.path.exists(fp) and not force:
        raise ValueError("正式数据已存在：%s；覆盖须显式 --force" % fp)
    if RULES[name]["kind"] == "jsonl":
        text = "\n".join(json.dumps(r, ensure_ascii=False)
                         for r in (data.get("rows") or [])) + "\n"
    else:
        text = json.dumps(data, ensure_ascii=False, indent=2)
    _atomic_write(fp, text)
    log_fp = os.path.join(ledger_dir(project_root), LOG_NAME)
    with io.open(log_fp, "a", encoding="utf-8") as f:
        f.write(json.dumps({"item": name, "source": os.path.abspath(source),
                            "source_sha256": src_hash,
                            "rules_hash": rules_hash(name),
                            "formal": os.path.basename(fp),
                            "note": note or "", "at": _now()},
                           ensure_ascii=False) + "\n")
    return {"status": "imported", "formal": fp, "source_sha256": src_hash}


def status(project_root):
    out = []
    logs = import_log(project_root)
    for name in sorted(RULES):
        sk = load_skeleton(project_root, name)
        out.append({"item": name,
                    "skeleton": "present" if sk else "absent",
                    "status": (sk or {}).get("_meta", {}).get("status", "not_initialized"),
                    "formal": "present" if os.path.exists(_formal_path(project_root, name))
                              else "absent",
                    "imports": sum(1 for r in logs if r.get("item") == name),
                    "enabled_by_import": any(r.get("item") == name for r in logs)})
    return out


def isolation(project_root):
    """静态证明：骨架目录与所有正式加载路径不重合，且未导入时正式路径不存在。"""
    d = init_dir(project_root)
    skeletons = sorted(os.listdir(d)) if os.path.isdir(d) else []
    formal = [(n, os.path.basename(_formal_path(project_root, n)))
              for n in sorted(RULES)]
    formal_names = set(x[1] for x in formal)
    overlap = [s for s in skeletons if s in formal_names]
    absent = [n for n, _ in formal if not os.path.exists(_formal_path(project_root, n))]
    return {"init_dir": d, "skeletons": skeletons, "overlap": overlap,
            "formal_absent": absent, "isolated": not overlap,
            "note": "路径不重合只证明加载器不会按精确文件名读到骨架；"
                    "行为隔离另由 qa_init_closure 回归证明"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["bootstrap", "status", "import", "isolation"])
    ap.add_argument("--project", required=True)
    ap.add_argument("--item", default="")
    ap.add_argument("--source", default="")
    ap.add_argument("--confirm", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--note", default="")
    args = ap.parse_args()
    try:
        if args.action == "bootstrap":
            rows = bootstrap(args.project, args.item, args.force)
            print("初始化骨架：%d 个（未启用，不参与运行）" % len(rows))
            for fp in rows:
                print("  %s" % fp)
        elif args.action == "status":
            for row in status(args.project):
                print("%-18s skeleton=%-7s status=%-12s formal=%-7s imports=%d" % (
                    row["item"], row["skeleton"], row["status"], row["formal"],
                    row["imports"]))
        elif args.action == "isolation":
            print(json.dumps(isolation(args.project), ensure_ascii=False, indent=2))
        else:
            if not args.item or not args.source:
                ap.error("import 需要 --item 与 --source")
            res = import_item(args.project, args.item, args.source,
                              args.confirm, args.force, args.note)
            print("导入：%s → %s" % (res["status"], res["formal"]))
    except (OSError, ValueError) as ex:
        print("错误：%s" % ex, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
