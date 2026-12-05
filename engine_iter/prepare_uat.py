# -*- coding: utf-8 -*-
"""prepare_uat.py — UAT 执行脚手架（C111-ITER，零依赖）。

职责（严格边界）：
  1. 为 UAT-1/2/3/5 建临时目录、复制干净台账、写正文与章卡、跑 run_pipeline.py；
  2. 为 UAT-4 在作者显式 --profile-ledger 时复制真实 style_profile.json，
     用等长句越界模板触发 R13；未给则标 skipped_requires_real_author_profile；
  3. 抓取每场景实际 exit / 报告结论原文 / 关键判据行，生成"待签表" Markdown；
  4. 签字栏、日期栏、总体结论栏一律留空——不得预填，不得代替作者判断符合性。

不做：不改生产代码、不改冻结判据、不改 config、不写正式 output、不调用模型或网络、
      不判定 UAT 通过与否（那是作者签字后 team-lead 重裁门禁的事）。

运行：
  python prepare_uat.py --out output/uat_prepared
  python prepare_uat.py --out output/uat_prepared --profile-ledger "D:/MoE-AI/正向基线/大奉打更人_玄幻/04_台账"
"""
from __future__ import unicode_literals

import argparse
import datetime
import io
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

FORMAL_PROFILE = "style_profile.json"
UAT_PLAN_NAME = "uat/UAT_PLAN.md"
CHANGE = "C111-ITER"

GOOD_BODY = (
    "# 第 1 章 合规章\n\n"
    "雨点敲在窗棂上，林砚把油灯往桌角挪了半寸。信纸边缘被水汽洇软，落款处只写着一个陌生的名字，"
    "他读完最后一行，手指停在烛台旁边，心里忽然生出一种说不清的预感。\n\n"
    "门外传来轻微的脚步声，来人在廊下站了片刻才轻轻叩门。林砚收好信纸，起身开门，"
    "见一位披着蓑衣的老者递上一只湿漉漉的木匣，并说这东西必须在天亮前送到城西的驿站。\n\n"
    "林砚接过木匣，发现匣盖上刻着几道细密的纹路，像某种古老地图的残片。"
    "老者转身走入雨幕，背影很快被夜色吞没，他站在门口良久，"
    "最终把油灯吹灭，决定先按信上的地址走一趟城西驿站。\n"
)
SHORT_BODY = (
    "# 第 1 章 短章\n\n"
    "林砚把油灯挪到桌角，雨夜的封信上只有一个陌生名字，他读完最后一行，手指停在烛台旁，"
    "心里生出说不出的预感，决定天亮前走一趟城西驿站。\n"
)
BAD_BODY = (
    "# 第 1 章 对话\n\n"
    "“你终于来了。”\n\n"
    "夜色沉沉。\n\n"
    "他站在门口，手里攥着一封没有署名的信，纸上墨迹尚未干透，窗外的风把帘子吹得轻轻晃动，"
    "屋里只剩下两个人的呼吸声，谁也没有先开口说话。\n"
)
CARD_OK = "### 第 1 章\n**字数与场景**：200-400 字\n"
CARD_SHORT = "### 第 1 章\n**字数与场景**：800-1000 字\n"

# UAT-4：等长句，去标点后 20 字，CV≈0，必然越出任一候选画像目标带
CV_BREAK_BODY = (
    "# 第 1 章 UAT-4 CV 越界\n\n"
    "雨夜的灯照在桌上映出一圈一圈淡淡的光晕。\n\n"
    "窗外的风把帘子吹起又落下没有停下来的意思。\n\n"
    "桌上摊开的信纸被水汽慢慢洇软了边角。\n\n"
    "他读完最后一行手指停在烛台旁边没有动。\n\n"
    "门外传来轻轻的脚步声在廊下站了片刻。\n\n"
    "来人披着蓑衣递上一只湿漉漉的木匣。\n\n"
    "匣盖上刻着几道细密纹路像古老地图的残片。\n\n"
    "老者转身走入雨幕背影很快被夜色吞没。\n\n"
    "他站在门口很久最后把油灯轻轻吹灭。\n\n"
    "决定先按信上的地址走一趟城西的驿站。\n"
)

SCENARIOS = [
    {"id": "UAT-1", "title": "合规章应放行", "body": GOOD_BODY,
     "card": CARD_OK, "expect_exit": 0, "expect_texts": ["拦截项：0", "结论：✅ 通过"]},
    {"id": "UAT-2", "title": "字数不足应拦截", "body": SHORT_BODY,
     "card": CARD_SHORT, "expect_exit": 2,
     "expect_texts": ["| 🔴 拦截 | WC |", "字数不足"]},
    {"id": "UAT-3", "title": "裸对白 + 单句段 R3/R4", "body": BAD_BODY,
     "card": CARD_OK, "expect_exit": 2, "expect_texts": ["[R3]", "[R4]"]},
    {"id": "UAT-4", "title": "CV 越界 R13 critical（须作者认领画像）",
     "body": CV_BREAK_BODY, "card": CARD_OK, "expect_exit": 2,
     "expect_texts": ["[R13] 句长 CV 越界", "目标来自 style_profile.sentence_cv"]},
    {"id": "UAT-5", "title": "专家异常检测不完整",
     "body": "", "card": "", "expect_exit": 2,
     "expect_texts": ["⚠ 检测不完整", "结论不可作为发布依据"]},
]


def _write(path, text):
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _read(path):
    if not os.path.isfile(path):
        return ""
    with io.open(path, encoding="utf-8") as f:
        return f.read()


def _clean_ledger(dst):
    """只复制 demo 台账表头 + project.json，避免脏数据引入无关 critical。"""
    if os.path.isdir(dst):
        shutil.rmtree(dst, ignore_errors=True)
    os.makedirs(dst, exist_ok=True)
    src = os.path.join(HERE, "demo", "ledger")
    for fn in os.listdir(src):
        fp = os.path.join(src, fn)
        if fn.endswith(".csv"):
            with io.open(fp, encoding="utf-8-sig") as f:
                head = f.read().splitlines()[0]
            _write(os.path.join(dst, fn), head + "\n")
        elif fn == "project.json":
            shutil.copy2(fp, os.path.join(dst, fn))


def _profile_summary(ledger_dir):
    """只读摘要：认领画像的题材/来源/CV 分位，供签字时核对。"""
    if not ledger_dir:
        return {"status": "not_provided"}
    fp = os.path.join(ledger_dir, FORMAL_PROFILE)
    if not os.path.isfile(fp):
        return {"status": "absent", "path": fp}
    try:
        with io.open(fp, encoding="utf-8-sig") as f:
            d = json.load(f)
        sc = d.get("sentence_cv") or {}
        return {
            "status": "present", "path": fp,
            "source": d.get("source", ""),
            "cv_band": [sc.get("p25"), sc.get("p75")],
            "cv_safe": [sc.get("p05"), sc.get("p95")],
            "cv_p50": sc.get("p50"),
        }
    except (OSError, ValueError) as ex:
        return {"status": "invalid", "path": fp, "error": str(ex)}


def _run_cli(chapter, chapter_no, ledger_dir, out_dir):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    cp = subprocess.run(
        [sys.executable, "run_pipeline.py", "--chapter", chapter,
         "--chapter-no", str(chapter_no), "--ledger-dir", ledger_dir, "--out", out_dir],
        cwd=HERE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        encoding="utf-8", errors="replace", timeout=300)
    return cp.returncode, cp.stdout or ""


def _conclusion(text):
    """从报告首部抽『结论：』原文一行。"""
    for line in (text or "").splitlines():
        if "结论：" in line:
            return line.strip()
    return ""


def _evidence_lines(text, tokens):
    out = []
    for line in (text or "").splitlines():
        if any(t in line for t in tokens) and line.strip().startswith("|"):
            out.append(line.strip())
    return out[:3]


def prepare_scenario(sc, root, profile_ledger):
    """执行单个 CLI 场景（UAT-5 由调用方单独处理）。"""
    led = os.path.join(root, "04_台账")
    _clean_ledger(led)
    if sc["id"] == "UAT-4":
        if not profile_ledger:
            return {
                "id": sc["id"], "title": sc["title"],
                "status": "skipped_requires_real_author_profile",
                "reason": "未提供 --profile-ledger；UAT-4 不得用合成画像或默认候选。",
                "expect_exit": sc["expect_exit"],
                "expect_texts": sc["expect_texts"],
                "checks": {},
            }
        src_profile = os.path.join(profile_ledger, FORMAL_PROFILE)
        if not os.path.isfile(src_profile):
            return {
                "id": sc["id"], "title": sc["title"],
                "status": "skipped_profile_absent",
                "reason": "认领台账缺 %s：%s" % (FORMAL_PROFILE, src_profile),
                "expect_exit": sc["expect_exit"],
                "expect_texts": sc["expect_texts"],
                "checks": {},
            }
        shutil.copy2(src_profile, os.path.join(led, FORMAL_PROFILE))
    ch = os.path.join(root, "第1章.md")
    card = os.path.join(root, "章卡.md")
    out = os.path.join(root, "out")
    _write(ch, sc["body"])
    _write(card, sc["card"])
    rc, stdout = _run_cli(ch, 1, led, out)
    report = _read(os.path.join(out, "report_C001.md"))
    text_ok = all(t in report for t in sc["expect_texts"])
    return {
        "id": sc["id"], "title": sc["title"], "status": "prepared",
        "cmd": ("python run_pipeline.py --chapter %s --chapter-no 1 "
                "--ledger-dir %s --out %s" % (ch, led, out)),
        "exit": rc, "expect_exit": sc["expect_exit"],
        "conclusion": _conclusion(report),
        "expected_texts": sc["expect_texts"],
        "text_matches": text_ok,
        "evidence": _evidence_lines(report, sc["expect_texts"]),
        "profile": (_profile_summary(profile_ledger) if sc["id"] == "UAT-4" else None),
        "stdout_tail": stdout[-800:],
        "checks": {"exit_matches": rc == sc["expect_exit"], "report_text_matches": text_ok},
        "interpretation": ("仅脚手架抓取原始结果；不构成 UAT 通过，须作者复核签字。"),
    }


def _uat5_note():
    """UAT-5 需真实故障注入；脚手架只给出路径，不由 AI 注入。"""
    return {
        "id": "UAT-5", "title": SCENARIOS[4]["title"],
        "status": "requires_author_fault_injection",
        "reason": ("UAT-5 需作者在自身环境注入单专家执行异常并实跑 CLI；"
                   "开发者代理 qa_uat_proxy.py 的模块级注入不可替代真实场景。"),
        "reference": "qa_uat_proxy.py::_uat5_scenario",
        "expect_exit": 2,
        "expect_texts": SCENARIOS[4]["expect_texts"],
        "checks": {},
    }


def _signature_table(results):
    lines = [
        "| 场景 | 作者签字 | 日期 | 实际 exit | 报告结论原文 |",
        "|---|---|---|---|---|",
    ]
    for r in results:
        sid = r["id"]
        conclusion = r.get("conclusion", "").replace("|", "\\|")
        lines.append("| %s | ____________ | __________ | %s | %s |" % (
            sid, r.get("exit", "____"), conclusion or "________________"))
    return "\n".join(lines)


def build_report(results, profile_ledger, out_dir):
    now = datetime.datetime.now().isoformat(timespec="seconds")
    prepared = sum(1 for r in results if r["status"] == "prepared")
    return {
        "change": CHANGE,
        "generated_at": now,
        "status": "prepared_pending_author_signature",
        "disclaimer": ("脚手架仅抓取原始执行结果并生成待签表；不构成 UAT 证据。"
                       "真实 UAT 须作者本人复核、签字并填写总体结论。"),
        "profile_ledger": profile_ledger or "",
        "profile_summary": _profile_summary(profile_ledger),
        "scenarios": results,
        "counts": {"prepared": prepared, "total": len(results)},
        "uat_plan": os.path.join(HERE, UAT_PLAN_NAME),
        "signature_table": _signature_table(results),
        "signatures": {
            "author": "", "date": "", "state": "blank_pending_real_author",
            "overall_conclusion": "",
        },
        "out_dir": out_dir,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="UAT 执行脚手架：建临时目录、跑 CLI、生成待签表")
    ap.add_argument("--out", default="output/uat_prepared", help="工件输出目录")
    ap.add_argument("--profile-ledger", default="",
                    help="UAT-4 作者认领的台账目录（含 style_profile.json）；不传则 UAT-4 跳过")
    args = ap.parse_args(argv)

    out_dir = args.out if os.path.isabs(args.out) else os.path.join(HERE, args.out)
    work = os.path.join(out_dir, "work")
    if os.path.isdir(work):
        shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)

    results = []
    for sc in SCENARIOS:
        if sc["id"] == "UAT-5":
            results.append(_uat5_note())
            continue
        root = os.path.join(work, sc["id"].replace("-", ""))
        os.makedirs(root, exist_ok=True)
        results.append(prepare_scenario(sc, root, args.profile_ledger))
    artifact = build_report(results, args.profile_ledger, out_dir)
    os.makedirs(out_dir, exist_ok=True)
    fp = os.path.join(out_dir, "uat_prepared.json")
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(artifact, f, ensure_ascii=False, indent=2, sort_keys=True)
    md = os.path.join(out_dir, "待签表.md")
    _write(md, "# UAT 待签表（脚手架生成，签字栏留空）\n\n"
          "> 来源：`uat_prepared.json`（generated_at=%s）。\n"
          "> 本表不构成 UAT 通过；须作者逐场景复核并按 `uat/UAT_PLAN.md` 填写签字。\n\n%s\n\n"
          "- 总体结论（作者填写）：________________________________________\n"
          % (artifact["generated_at"], artifact["signature_table"]))
    print("[prepare_uat] artifact=%s" % fp)
    print("[prepare_uat] signature_table=%s" % md)
    print("[prepare_uat] prepared=%d/%d status=%s"
          % (artifact["counts"]["prepared"], artifact["counts"]["total"],
             artifact["status"]))
    for r in results:
        print("  %s %s exit=%s expect=%s match=%s"
              % (r["id"], r["status"], r.get("exit", "-"),
                 r.get("expect_exit", "-"), r.get("checks", {})))
    return 0


if __name__ == "__main__":
    sys.exit(main())
