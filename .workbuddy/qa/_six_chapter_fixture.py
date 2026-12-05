# -*- coding: utf-8 -*-
"""任务 D：替代六章（113—118）退出码契约夹具（白樾 / 系统·验收级）

重要声明（不可跳过）：
  仓库中不存在 FROZEN.md:274 声明的「113—118 六章」原著正文与章卡
  （原著小说/灯下无谱_长篇 目录已被删除，见 memory/2026-12-01.md:27）。
  本脚本构造的六章正文/章卡为【本地合成替代夹具】，编号沿用 113—118、
  格式沿用 engine/demo，仅用于验证 CLI 的退出码契约（0=通过 / 1=警告或入参异常 / 2=拦截）。
  这些合成文本【不是原语料】，不得据其内容判定原著是否符合需求。

约束：本地离线、不安装依赖、不修改 engine 源码；所有产物落本目录及其子目录。
运行：python _six_chapter_fixture.py
结果：_six_chapter_rc.json
"""
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = r"D:\Workbuddy\写作库\engine"
ROOT = os.path.join(HERE, "_six_chapter_fixture")
BASE = os.path.join(ROOT, "base")
SCEN = os.path.join(ROOT, "scenarios")
RESULT = os.path.join(HERE, "_six_chapter_rc.json")

TABLE_HEADERS = {
    "foreshadow": "编号,表层提示,谜底,可见性,埋设章,提点章,计划回收章,实际回收章,关联设定,状态",
    "state": "ID,对象,境界,伤势,法宝,灵石,所在地,人脉变化,可见性,最后更新章",
    "naming": "ID,类别,正名,禁用变体,首次出现章,可见性",
    "timeline": "ID,叙事年份,主角修龄,触发事件,章号,可见性",
    "character": "ID,姓名,席位等级,核心标签,反差标签,行为底层逻辑,禁忌行为,外貌记忆点,习惯细节,短期欲望,长期欲望,读者已知过往,作者私藏过往,当前成长阶段,上次记忆点章,记忆点复现间隔,可见性,最后更新章",
    "growth": "ID,角色,成长类型,起点状态,触发事件,触发章,挣扎章,改变章,沉淀章,终点状态,当前阶段,阶段序号,不可逆点,可见性,状态",
    "ensemble": "ID,角色,功能席位,共同目标,引入事件,首次出场章,专属副本,副本章范围,上次出场章,欠账阈值,权重,可见性,状态",
    "cp": "关系编号,角色A,角色B,CP类型,关系类型,天然冲突,致命吸引,互补点,当前阶段,阶段序号,下一阶段标志,允许下一阶段章,偏爱证据,可见性,状态",
}

# 六章合成正文（避开 ban_words / 重复句 / 路由词 / 终局词；段落均 <220 字）
BODIES = {
    113: """# 第 0113 章 起手式

天刚亮，沈砚已站在院中。他把木剑从架上取下，比划昨日学到的起手式。

院墙外传来鸟鸣，青石地面还带着夜里的凉意。他收剑，去井边打水。

师傅说过，基础练习不能省。沈砚记着这句话，每天都是第一个起身。

早饭是粥和咸菜。他吃完，把碗筷放回原处，又回到院中。
""",
    114: """# 第 0114 章 赶集

沈砚下山办事，走过青石铺的街。摊贩们大声吆喝，街面很热闹。

街角有卖笔墨的铺子，他进去买了一沓纸。掌柜是个瘦削的老人，收了钱，又多塞给他一张。沈砚道谢，把纸收进包袱。

回程时天色转暗，他在桥下避了一会儿雨。雨停后，鞋底沾了泥，他没有急着赶路，沿着河慢慢走回去。
""",
    115: """# 第 0115 章 雨后

雨后的院子格外安静。沈砚提着木剑，站在槐树下。

他想起师傅的话，剑要稳，心要定。手腕一沉，木剑划出一道弧线。槐树叶上的水珠被震落，滴在青石上。

沈砚没有停，又练了几十遍。直到手臂发酸，他才收剑。树影已经移到墙根。
""",
    116: """# 第 0116 章 灯下

夜里，沈砚在灯下翻那沓纸。纸上记着师傅讲过的要领，字写得歪歪扭扭。

他把不懂的地方圈出来，打算明日请教。油灯烧到半夜，灯芯结了灯花。沈砚挑亮灯芯，继续看。

窗外虫鸣不断，屋里只有纸页翻动的声音。不知过了多久，他趴在桌上睡着了。
""",
    117: """# 第 0117 章 送信

沈砚替师傅送信到邻村。小路两边是稻田，稻穗已经泛黄。

村口有棵老树，树下坐着几个乘凉的乡人。他问清了住址，沿路找过去。收信的是个中年人，接过信，连声道谢。

沈砚摆摆手，转身往回走。来时的路已经熟悉，他走得很快，中午前便回了山门。
""",
    118: """# 第 0118 章 夜雨

入夜后下起雨来。沈砚坐在窗边，听雨点打在瓦上。

白日里练剑的手臂还有些酸，他揉了揉，没有在意。桌上摊着那沓纸，写满了字。雨声渐渐密了。

沈砚起身关窗，又把油灯往里挪了挪。他躺下时，雨还没有停。这一夜他睡得很沉。
""",
}

HOOKS = ["悬念", "危机", "期待", "悬念", "危机", "期待"]
TITLES = {113: "起手式", 114: "赶集", 115: "雨后", 116: "灯下", 117: "送信", 118: "夜雨"}


def w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return path


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def engine_snapshot():
    out = {}
    for fn in ("FROZEN.md", "run_pipeline.py", "preflight.py", "config.json",
               "experts.py", "governance.py", "report.py", "ledger.py", "gate.py"):
        p = os.path.join(ENGINE, fn)
        if os.path.exists(p):
            out[fn] = {"mtime": os.path.getmtime(p), "sha256": sha(p)}
    return out


def write_ledger(led_dir, name="合成替代-六章夹具"):
    os.makedirs(led_dir, exist_ok=True)
    for t, header in TABLE_HEADERS.items():
        w(os.path.join(led_dir, t + ".csv"), header + "\n")
    w(os.path.join(led_dir, "project.json"), json.dumps(
        {"name": name, "note": "本地合成替代夹具，非原著语料；仅用于退出码契约验证",
         "created": "2026-12-01"}, ensure_ascii=False, indent=2))


def write_card(path):
    tpl = "# 合成替代章卡（第113至第118章）\n\n> 版本 v1.0\n\n"
    tpl += "> 全部为本地合成，非原著语料；仅用于退出码契约验证。\n\n"
    tpl += "## 章卡字段速查\n\n| 项 | 说明 |\n|---|---|\n\n"
    for i, no in enumerate(range(113, 119)):
        tpl += "### 第 %d 章 %s\n\n" % (no, TITLES[no])
        tpl += "① 目标：沈砚按当日安排行事\n"
        tpl += "② 冲突：日常小事\n"
        tpl += "③ 回报：平静\n"
        tpl += "④ 章末钩子（%s）：明日安排\n" % HOOKS[i]
        tpl += "⑤ 信息量：交代一处场景\n"
        tpl += "⑥ 情绪曲线：平→稳→收\n"
        tpl += "⑦ 场景：院中与途中\n"
        tpl += "⑧ 出场人物：沈砚\n"
        tpl += "⑨ 字数分解：院中 300 字\n"
        tpl += "⑩ 不许清单：不引入新设定\n"
        tpl += "⑪ 节点保护：无\n\n"
    return w(path, tpl)


def build_base():
    if os.path.exists(ROOT):
        shutil.rmtree(ROOT)
    os.makedirs(SCEN, exist_ok=True)
    w(os.path.join(BASE, "project.json"), json.dumps(
        {"name": "合成替代-六章夹具"}, ensure_ascii=False))
    # L0 总案：含一条卷末节点（供“节点保护拦截”场景复现），清样正文不得出现该短语
    w(os.path.join(BASE, "00_创作总案.md"),
      "# 合成替代项目 创作总案\n\n> 版本 v1.0\n\n"
      "## 一句话故事\n\n少年沈砚的日常。\n\n"
      "## 不可动的地基\n\n卷一末，为护同伴而死。\n")
    w(os.path.join(BASE, "01_设定", "01_设定圣经.md"),
      "# 设定圣经\n\n> 版本 v1.0\n\n## 世界规则\n\n平凡小镇，无灵气。\n")
    w(os.path.join(BASE, "02_大纲", "01_六卷总纲.md"),
      "# 六卷总纲\n\n> 版本 v1.0\n\n## 主线因果链\n\n"
      "| 节点ID | 卷 | 事件 | 起因 | 冲突 | 结果 | 不可逆改变 |\n"
      "|---|---|---|---|---|---|---|\n"
      "| N-01 | 1 | 晨起 | 天亮 | 无 | 起身 | 无 |\n\n")
    w(os.path.join(BASE, "02_大纲", "02_卷纲_第一卷.md"),
      "# 卷一 卷纲\n\n> 版本 v1.0\n\n本卷一句话：日常。\n\n"
      "卷首状态：沈砚平凡少年\n\n卷末状态：沈砚依旧平凡\n\n章范围 113—118\n")
    write_card(os.path.join(BASE, "02_大纲", "03_章卡_第113-118章.md"))
    for no, body in BODIES.items():
        w(os.path.join(BASE, "03_正文", "第%04d章.md" % no), body)
    write_ledger(os.path.join(BASE, "04_台账"))
    return BASE


def clone(name):
    dst = os.path.join(SCEN, name)
    shutil.copytree(BASE, dst)
    return dst


def cli(script, args, env_extra=None):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if env_extra:
        env.update(env_extra)
    cp = subprocess.run(
        [sys.executable, os.path.join(ENGINE, script)] + [str(a) for a in args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, cwd=ENGINE, timeout=180)
    return cp.returncode, cp.stdout, cp.stderr


def out_of(name):
    p = os.path.join(SCEN, name, "_out")
    os.makedirs(p, exist_ok=True)
    return p


def run_pipeline(chapter, no, led, tag, extra=()):
    out = out_of(tag)
    args = ["--chapter", chapter, "--outline", os.path.join(BASE, "02_大纲", "03_章卡_第113-118章.md"),
            "--chapter-no", str(no), "--ledger-dir", led, "--out", out] + list(extra)
    rc, so, se = cli("run_pipeline.py", args)
    return rc, so, se, out


def key_lines(text, n=6):
    keep = [ln for ln in (text or "").splitlines()
            if any(k in ln for k in ("[结论]", "[HOLD]", "[OK]", "[INCOMPLETE]",
                                     "[节点保护]", "[报告]", "[ERROR]", "[编码]", "[章纲]", "结论："))]
    return keep[-n:] if keep else (text or "").splitlines()[-n:]


SCENARIOS = []


def add(sid, tool, desc, expect, rc, so, se, evidence, cmd):
    SCENARIOS.append({
        "id": sid, "tool": tool, "desc": desc,
        "expect_rc": expect, "actual_rc": rc,
        "pass": (rc == expect),
        "key_stdout": key_lines(so),
        "stderr_tail": (se or "").strip().splitlines()[-3:],
        "evidence": evidence, "cmd": cmd,
    })


def main():
    before = engine_snapshot()
    build_base()
    card = os.path.join(BASE, "02_大纲", "03_章卡_第113-118章.md")
    led = os.path.join(BASE, "04_台账")

    # ---- A. 六章清样：期望全部 rc=0（对应 FROZEN:274「113—118 退出码全 0，零拦截」）----
    for no in range(113, 119):
        ch = os.path.join(BASE, "03_正文", "第%04d章.md" % no)
        rc, so, se, out = run_pipeline(ch, no, led, "clean_%d" % no)
        add("RP-CLEAN-%d" % no, "run_pipeline.py",
            "合成第%d章清样（无拦截）" % no, 0, rc, so, se,
            os.path.join(out, "report_C%03d.md" % no),
            "run_pipeline.py --chapter 第%04d章 --chapter-no %d --ledger-dir <clean> --out <tmp>" % (no, no))

    # ---- B. 含 critical：期望 rc=2 ----
    # B1 节点保护（终局节点提前出现）
    p = clone("crit_node")
    ch = w(os.path.join(p, "03_正文", "第0113章.md"),
           "# 第 0113 章\n\n沈砚记得师傅说过，卷一末要为护同伴而死，那是个沉重的约定。\n")
    rc, so, se, out = run_pipeline(ch, 113, os.path.join(p, "04_台账"), "crit_node")
    add("RP-CRIT-NODE", "run_pipeline.py", "正文出现卷末终局节点（governance 节点保护）", 2, rc, so, se,
        os.path.join(out, "report_C113.md"), "run_pipeline.py --chapter <body 含『为护同伴而死』> --chapter-no 113")

    # B2 章内完全重复句（repetition → E1 critical）
    p = clone("crit_repeat")
    ch = w(os.path.join(p, "03_正文", "第0114章.md"),
           "# 第 0114 章\n\n沈砚每天清晨都在院中练剑。\n\n沈砚每天清晨都在院中练剑。\n\n他坚持了很久。\n")
    rc, so, se, out = run_pipeline(ch, 114, os.path.join(p, "04_台账"), "crit_repeat")
    add("RP-CRIT-REPEAT", "run_pipeline.py", "同章完全重复句≥12字（E1/repetition）", 2, rc, so, se,
        os.path.join(out, "report_C114.md"), "run_pipeline.py --chapter <body 含重复句> --chapter-no 114")

    # B3 状态矛盾（state 左臂断 + 正文『沈砚双手』→ E2 critical）
    p = clone("crit_state")
    ledc = os.path.join(p, "04_台账")
    w(os.path.join(ledc, "state.csv"),
      TABLE_HEADERS["state"] + "\nCHR-0001,沈砚,淬体,左臂断,,,,,known,113\n")
    ch = w(os.path.join(p, "03_正文", "第0115章.md"),
           "# 第 0115 章\n\n沈砚双手握剑站在院中，动作很稳。\n")
    rc, so, se, out = run_pipeline(ch, 115, ledc, "crit_state")
    add("RP-CRIT-STATE", "run_pipeline.py", "台账左臂断×正文双手（E2 状态矛盾）", 2, rc, so, se,
        os.path.join(out, "report_C115.md"), "run_pipeline.py --chapter <body 含『沈砚双手』> --ledger-dir <state 左臂断>")

    # B4 伏笔超期（计划回收章 100 < 113 → E4 critical）
    p = clone("crit_foreshadow")
    ledc = os.path.join(p, "04_台账")
    # 列序：编号,表层提示,谜底,可见性,埋设章,提点章,计划回收章,实际回收章,关联设定,状态
    # 计划回收章=100 → 第116章时 116-100=16>0 → 超期 critical
    w(os.path.join(ledc, "foreshadow.csv"),
      TABLE_HEADERS["foreshadow"] + "\nF900,旧物来历,合成谜底,known,90,,100,,,存活\n")
    ch = os.path.join(BASE, "03_正文", "第0116章.md")
    rc, so, se, out = run_pipeline(ch, 116, ledc, "crit_foreshadow")
    add("RP-CRIT-FORESHADOW", "run_pipeline.py", "伏笔计划回收章100、当前116（E4 超期）", 2, rc, so, se,
        os.path.join(out, "report_C116.md"), "run_pipeline.py --chapter 第0116章 --chapter-no 116 --ledger-dir <foreshadow 超期>")

    # ---- C. 缺章 / 配置异常：期望 rc=1 ----
    # C1 正文文件不存在
    out = out_of("err_nofile")
    args = ["--chapter", os.path.join(SCEN, "err_nofile", "不存在.md"),
            "--chapter-no", "113", "--ledger-dir", led, "--out", out]
    rc, so, se = cli("run_pipeline.py", args)
    add("RP-ERR-NOFILE", "run_pipeline.py", "--chapter 指向不存在文件", 1, rc, so, se,
        "stdout 中文提示", "run_pipeline.py --chapter <不存在.md>")

    # C2 未指定台账（config.novel.ledger_dir 为空）
    out = out_of("err_noledger")
    args = ["--chapter", os.path.join(BASE, "03_正文", "第0113章.md"),
            "--chapter-no", "113", "--out", out]
    rc, so, se = cli("run_pipeline.py", args)
    add("RP-ERR-NOLEDGER", "run_pipeline.py", "未传 --ledger-dir 且 config 未配置", 1, rc, so, se,
        "stdout 中文提示", "run_pipeline.py --chapter <body>（省略 --ledger-dir）")

    # C3 章卡有标记但缺该章（--chapter-no 999）
    out = out_of("err_cardmiss")
    args = ["--chapter", os.path.join(BASE, "03_正文", "第0113章.md"),
            "--outline", card, "--chapter-no", "999", "--ledger-dir", led, "--out", out]
    rc, so, se = cli("run_pipeline.py", args)
    add("RP-ERR-CARDMISS", "run_pipeline.py", "章卡有第113—118标记、请求999（slice missing）", 1, rc, so, se,
        "stdout 中文提示", "run_pipeline.py --chapter <body> --chapter-no 999 --outline <card>")

    # C4 台账目录不存在
    out = out_of("err_badledger")
    args = ["--chapter", os.path.join(BASE, "03_正文", "第0113章.md"),
            "--chapter-no", "113", "--ledger-dir", os.path.join(SCEN, "err_badledger", "no_such_ledger"),
            "--out", out]
    rc, so, se = cli("run_pipeline.py", args)
    add("RP-ERR-BADLEDGER", "run_pipeline.py", "--ledger-dir 指向不存在目录（fail-closed）", 1, rc, so, se,
        "stdout 中文提示", "run_pipeline.py --ledger-dir <不存在目录>")

    # ---- D. preflight.py：0 / 1 / 2 三态 ----
    # D1 openbook 清样 → 0
    out = os.path.join(SCEN, "pf_openbook", "report.md")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    rc, so, se = cli("preflight.py", ["--project", BASE, "--mode", "openbook", "--out", out])
    add("PF-OPENBOOK-CLEAN", "preflight.py", "五层齐备六章项目 openbook", 0, rc, so, se, out,
        "preflight.py --project <base> --mode openbook")

    # D2 openbook 缺 L1 → warning=1
    p = clone("pf_missing_l1")
    shutil.rmtree(os.path.join(p, "01_设定"))
    out = os.path.join(p, "report.md")
    rc, so, se = cli("preflight.py", ["--project", p, "--mode", "openbook", "--out", out])
    add("PF-WARN-MISSING-L1", "preflight.py", "缺 L1 设定圣经（warning）", 1, rc, so, se, out,
        "preflight.py --project <无01_设定> --mode openbook")

    # D3 change T3 → critical=2
    out = os.path.join(SCEN, "pf_change_t3", "report.md")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    rc, so, se = cli("preflight.py", ["--project", BASE, "--mode", "change", "--level", "T3",
        "--old", "平凡小镇", "--new", "修真世界", "--source", "L4", "--target", "L1",
        "--reason", "改设定", "--approval", "主编", "--evidence", "第113章", "--out", out])
    add("PF-CRIT-CHANGE-T3", "preflight.py", "T3 重设默认拒绝（critical）", 2, rc, so, se, out,
        "preflight.py --mode change --level T3")

    # D4 change T1 向下 → 0
    out = os.path.join(SCEN, "pf_change_t1", "report.md")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    rc, so, se = cli("preflight.py", ["--project", BASE, "--mode", "change", "--level", "T1",
        "--old", "无此旧值ABC", "--new", "新增细节", "--source", "L3", "--target", "L4", "--out", out])
    add("PF-CHANGE-T1", "preflight.py", "T1 向下细化（通过）", 0, rc, so, se, out,
        "preflight.py --mode change --level T1 --source L3 --target L4")

    # D5 graph 拓扑缺陷 → warning=1
    p = clone("pf_graph")
    w(os.path.join(p, "02_大纲", "01_六卷总纲.md"),
      "# 六卷总纲\n\n> 版本 v1.0\n\n## 主线因果链\n\n"
      "| 节点ID | 卷 | 事件 | 起因 | 冲突 | 结果 | 不可逆改变 |\n"
      "|---|---|---|---|---|---|---|\n"
      "| N-01 | 1 | 起点 | 命运 | 冲突 | N-02 | 启程 |\n"
      "| N-02 | 1 | 中局 | N-01 | 冲突 | | 受伤 |\n"
      "| N-03 | 2 | 孤儿节点 | 无 | 冲突 | | 变化 |\n\n"
      "## 支线表\n\n| 支线ID | 触发章 | 核心冲突 | 汇入主线章 | 状态 |\n"
      "|---|---|---|---|---|\n| S-01 | 5 | 支线冲突 | | 进行中 |\n\n"
      "## 关键转折清单\n\n| 转折ID | 章 | 类型 | 前置铺垫章 |\n"
      "|---|---|---|---|\n| T-01 | 30 | 反转 | 45 |\n")
    out = os.path.join(p, "report.md")
    rc, so, se = cli("preflight.py", ["--project", p, "--mode", "graph", "--out", out])
    add("PF-GRAPH-WARN", "preflight.py", "graph 拓扑缺陷（warning）", 1, rc, so, se, out,
        "preflight.py --project <含拓扑缺陷> --mode graph")

    # D6 symbolic 无台账目录 → rc=1
    p = clone("pf_symbolic_noledger")
    shutil.rmtree(os.path.join(p, "04_台账"))
    out = os.path.join(p, "report.md")
    rc, so, se = cli("preflight.py", ["--project", p, "--mode", "symbolic", "--out", out])
    add("PF-SYMBOLIC-NOLEDGER", "preflight.py", "symbolic 模式缺 04_台账", 1, rc, so, se, out,
        "preflight.py --project <无04_台账> --mode symbolic")

    # D7 batch 清样 → 0
    out = os.path.join(SCEN, "pf_batch", "report.md")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    rc, so, se = cli("preflight.py", ["--project", BASE, "--mode", "batch", "--out", out])
    add("PF-BATCH-CLEAN", "preflight.py", "六章章卡 batch 清样", 0, rc, so, se, out,
        "preflight.py --project <base> --mode batch")

    after = engine_snapshot()
    changed = [k for k in before if before[k] != after.get(k)]
    summary = {
        "total": len(SCENARIOS),
        "passed": sum(1 for s in SCENARIOS if s["pass"]),
        "failed": [s["id"] for s in SCENARIOS if not s["pass"]],
        "rc_matrix": {
            "run_pipeline": {
                "clean_113_118": [s["actual_rc"] for s in SCENARIOS if s["id"].startswith("RP-CLEAN")],
                "critical": {s["id"]: s["actual_rc"] for s in SCENARIOS if s["id"].startswith("RP-CRIT")},
                "error": {s["id"]: s["actual_rc"] for s in SCENARIOS if s["id"].startswith("RP-ERR")},
            },
            "preflight": {s["id"]: s["actual_rc"] for s in SCENARIOS if s["id"].startswith("PF-")},
        },
        "engine_source_changed": changed,
    }
    result = {
        "meta": {
            "task": "D 替代六章退出码契约",
            "agent": "白樾（系统·验收级）",
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "python": sys.version.split()[0],
            "engine": ENGINE,
            "mode": "本地离线实跑；engine 只读，产物落 .workbuddy/qa",
            "disclaimer": "合成替代夹具，非 FROZEN:274 所述原著 113—118 语料；原语料目录已删除。"
                          "仅验证退出码契约，不据合成内容判定原著需求符合性。",
        },
        "contract_source": {
            "run_pipeline.py": {"0": "通过（无 critical）", "2": "critical 或检测不完整（report.merge hold）",
                                "1": "入参/环境问题（正文不存在、无台账、台账异常、章卡缺该章）",
                                "file": "engine/run_pipeline.py:83-92,109-110,118-125,287"},
            "preflight.py": {"0": "通过", "1": "warning", "2": "critical",
                             "file": "engine/preflight.py:35-39,174-175,194-195,293"},
            "frozen_claim": "FROZEN.md:274『113—118 六章 退出码全 0，零拦截』",
        },
        "scenarios": SCENARIOS,
        "summary": summary,
    }
    with open(RESULT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print("结果：%s" % RESULT)
    print("场景 %d，通过 %d，失败 %s" % (summary["total"], summary["passed"], summary["failed"]))
    print("engine 源码变更：%s" % (changed or "无"))


if __name__ == "__main__":
    main()
