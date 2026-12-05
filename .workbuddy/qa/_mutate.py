# -*- coding: utf-8 -*-
"""D14a-B：手工语义变异测试（零第三方依赖，因为环境无 mutmut/cosmic-ray）。

做法：
1. **复制** engine 到临时目录（绝不改原目录，只读原则）；
2. 逐个施加语义变异（把 > 改 >=、把 critical 改 warning、反转跳过条件……）；
3. 每个变异体跑扩展基线（d02 规则 + d18 P0 + d21 字数 E2E + d22 run_eval CLI + d23 契约），逐用例比对基线；
4. 判定口径——killed = 至少一个「基线通过」的用例在变异体上失败；
   survived = 全部基线通过用例仍通过（可能是等价变异体，也可能测试盲区）。

用法：python _mutate.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(QA))
ENGINE = os.environ.get("QA_ENGINE") or os.path.join(_ROOT, "engine")

# (编号, 文件, 原文, 变异后, 语义说明)
MUTANTS = [
    ("M01", "experts.py", "        if n > limit:", "        if n >= limit:",
     "E1 禁词阈值 > 改 >=：恰好等于上限也报（阈值边界失效）"),
    ("M02", "experts.py", '            if n > warn_par:',
     '            if n >= warn_par:',
     "E1 段落长度 > 改 >=：220 字也判超长"),
    ("M03", "experts.py", 'Finding("E2", "info", "状态追踪表为空"',
     'Finding("E2", "warning", "状态追踪表为空"',
     "E2 空表提示 info 降级为 warning（跳过不等于有问题）"),
    ("M04", "experts.py", "            if not hit_rows or not positions:\n                continue",
     "            if not hit_rows or len(positions) < 2:\n                continue",
     "E2 冲突判定加次数门槛：单次「双手」不再报（漏检）"),
    ("M05", "experts.py", "if base_year and y < base_year:",
     "if base_year and y <= base_year:",
     "E3 年份比较 < 改 <=：与台账同年也报回溯"),
    ("M06", "experts.py", r'm = re.search(r"(\d{3,4})\s*年出关", body)',
     r'm = re.search(r"(\d{4})\s*年出关", body)',
     "E3 只认出关年四位：三位纪年算术全部失效"),
    ("M07", "experts.py", "if cin and dur and cin + dur != cout:",
     "if cin and dur and cin + dur == cout:",
     "E3 算术判定取反：算对才报，算错放过"),
    ("M08", "experts.py", 'planted = [r for r in rows if _int(r.get("埋设章")) == n]',
     'planted = [r for r in rows if _int(r.get("埋设章")) != n]',
     "E4 埋设章判定取反：新钩子统计口径颠倒"),
    ("M09", "experts.py", 'scan_body = scan_body.replace(k, "")',
     "scan_body = body",
     "E5 抹除正名的步骤失效：正名被误判为禁用变体"),
    ("M10", "experts.py", "            if n < 2 and c not in explicit:",
     "            if n < 1 and c not in explicit:",
     "E5 表外专名阈值 2 改 1：偶然出现一次即告警（噪声）"),
    ("M11", "experts.py", "            if v in scan_body:", "            if v in body:",
     "E5 变体判定回到原文：正名子串误报"),
    ("M12", "repetition.py", "        if len(s) >= min_len:", "        if len(s) > min_len:",
     "章内重复句长度门槛 >= 改 >：恰好 12 字的重复被放过"),
    ("M13", "report.py", '    hold = any(f["severity"] == "critical" for f in findings)',
     '    hold = any(f["severity"] == "warning" for f in findings)',
     "拦截判定取错级别：critical 不再拦截"),
    ("M14", "outline_slice.py", "        if int(m.group(1)) != chapter_no:",
     "        if int(m.group(1)) == chapter_no:",
     "章卡切片章号比对取反：切出别的章"),
    ("M15", "context_pack.py", 'naming_rows = [r for r in naming_rows if r.get("类别") != "人物"]',
     'naming_rows = [r for r in naming_rows if r.get("类别") == "人物"]',
     "名词表去重取反：人物卡与名词表重复注入"),
    ("M16", "context_pack.py", "    if for_generation:", "    if True:",
     "剧透锁闸门恒真：检查态也产出生成本动态段"),
    ("M17", "ledger.py", '            if r.get("状态") == "已回收":',
     '            if r.get("状态") == "存活":',
     "E4 跳过条件错位：跳过存活行，已回收行反被报超期"),
    ("M18", "ledger.py", "            if plan and chapter_no - plan > 0:",
     "            if plan and chapter_no - plan >= 0:",
     "E4 超前判定 > 改 >=：计划章=当前章被升格为超期 critical"),
    ("M19", "wordcount.py", "    if hi and lo and hi < lo:",
     "    if hi and lo and hi > lo:",
     "字数非法区间判定取反：3000-2000 静默放行（fail-closed 失效）"),
    ("M20", "wordcount.py", "        if ratio < ratio_min:",
     "        if ratio > ratio_min:",
     "纯汉字占比判定取反：标点凑数不再拦截"),
    ("M21", "run_eval.py", "    task_dir = os.path.join(out_dir, TASK_SUBDIR)",
     "    task_dir = out_dir",
     "评测任务包退回顶层目录：剧透包与作者产物混放"),
]


def run_suite(engine_dir):
    env = dict(os.environ)
    env["QA_ENGINE"] = engine_dir
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    cp = subprocess.run([sys.executable, os.path.join(QA, "_run_one.py")],
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace", env=env, cwd=QA, timeout=600)
    line = [x for x in cp.stdout.splitlines() if x.startswith("{")]
    if not line:
        raise RuntimeError("子进程未输出结果：\n%s\n%s" % (cp.stdout[-2000:], cp.stderr[-2000:]))
    return json.loads(line[-1])


def apply_patch(root, fname, old, new):
    path = os.path.join(root, fname)
    with open(path, encoding="utf-8") as f:
        src = f.read()
    n = src.count(old)
    if n != 1:
        raise RuntimeError("变异点在 %s 出现 %d 次（需恰好 1 次）：%r" % (fname, n, old))
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(src.replace(old, new, 1))


def main():
    print("[baseline] 引擎：%s" % ENGINE)
    base = run_suite(ENGINE)
    base_ok = {k for k, v in base["tests"].items() if v == "pass"}
    print("[baseline] 用例 %d ｜ 通过 %d ｜ 已知失败 %d\n"
          % (base["n"], len(base_ok), base["n"] - len(base_ok)))

    rows, killed = [], 0
    for mid, fname, old, new, note in MUTANTS:
        tmp = tempfile.mkdtemp(prefix="qa_mut_%s_" % mid)
        copy = os.path.join(tmp, "engine")
        try:
            shutil.copytree(ENGINE, copy)
            apply_patch(copy, fname, old, new)
            got = run_suite(copy)
            broken = sorted(t.split(".", 1)[1] if "." in t else t
                            for t, v in got["tests"].items()
                            if v != "pass" and t in base_ok)
            residual = [t for t in base_ok if got["tests"].get(t, "pass") == "pass"]
            if broken:
                status = "KILLED"
                killed += 1
            else:
                status = "SURVIVED"
            rows.append({"id": mid, "file": fname, "note": note, "status": status,
                         "killed_by": broken[:4], "n_broken": len(broken),
                         "survivors": len(residual)})
            print("%-4s %-9s %-36s 杀死 %d 个用例  %s"
                  % (mid, status, note[:34], len(broken), ", ".join(broken[:2])))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    total = len(MUTANTS)
    print("\n变异体 %d ｜ 杀死 %d ｜ 存活 %d ｜ 杀死率 %.1f%%"
          % (total, killed, total - killed, 100.0 * killed / total))

    out = os.path.join(QA, "_mutation.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"baseline_passed": len(base_ok), "baseline_total": base["n"],
                   "mutants": rows,
                   "killed": killed, "total": total,
                   "kill_rate": round(100.0 * killed / total, 1)}, f,
                  ensure_ascii=False, indent=2)
    print("[out] %s" % out)


if __name__ == "__main__":
    main()
