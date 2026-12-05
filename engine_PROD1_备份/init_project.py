# -*- coding: utf-8 -*-
"""init_project.py — 新小说项目初始化与防污染（零第三方依赖）

解决的问题：开新书时若误用其他项目的台账，会双向污染——
旧书的人物卡/状态/伏笔被拿去检查新书（全面误报），新书数据也可能写进旧台账。

三层防护：
1. 本脚本：建项目骨架 + 8 张空台账 + project.json 身份标识；已存在则拒绝。
2. Ledger.project_id()：读取台账目录的身份标识。
3. run_pipeline：校验台账与正文属同一项目，不匹配则拒绝运行。

用法：
  python init_project.py --project "D:/作品/新书" --name "书名"
  python init_project.py --project ... --name ... --dry-run   # 只预览不创建
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from ledger import LEDGER_FIELDS, Ledger  # noqa: E402

LAYOUT = [
    "00_创作总案.md",
    "01_设定/01_设定圣经.md",
    "02_大纲/01_六卷总纲.md",
    "02_大纲/02_卷纲_第一卷.md",
    "02_大纲/03_章卡_第1-30章.md",
    "03_正文",
    "04_台账",
    "05_复盘",
]
SKELETONS = {
    "00_创作总案.md": "# 《%s》创作总案\n\n> 版本 v1.0 ｜ 状态：待填写\n\n"
                    "## 一、一句话故事\n\n## 二、三层命题\n\n## 三、规模与结构\n\n"
                    "## 四、不可动的地基\n",
    "01_设定/01_设定圣经.md": "# 《%s》设定圣经\n\n> 版本 v1.0 ｜ 状态：待填写\n\n"
                            "## 一、世界规则\n\n## 二、力量体系\n\n## 三、势力与地点\n",
    "02_大纲/01_六卷总纲.md": "# 《%s》总纲\n\n> 版本 v1.0 ｜ 状态：待填写\n\n"
                            "## 主线因果链\n\n| 节点ID | 卷 | 事件 | 起因 | 冲突 | 结果 | 不可逆改变 | 信息增量 |\n"
                            "|---|---|---|---|---|---|---|---|\n\n"
                            "## 支线表\n\n| 支线ID | 触发章 | 核心冲突 | 汇入主线章 | 状态 | 对主线的贡献 |\n"
                            "|---|---|---|---|---|---|\n\n"
                            "## 关键转折清单\n\n| 转折ID | 章 | 类型 | 前置铺垫章 | 影响范围 | 删掉会导致结局不成立吗 |\n"
                            "|---|---|---|---|---|---|\n",
    "02_大纲/02_卷纲_第一卷.md": "# 《%s》卷一 卷纲\n\n> 版本 v1.0 ｜ 状态：待填写\n\n"
                                "本卷一句话：\n\n卷首状态：\n\n卷末状态：\n\n"
                                "副本序列：\n\n节奏表：\n\n本卷回收伏笔：\n\n本卷埋设伏笔：\n",
    "02_大纲/03_章卡_第1-30章.md": "# 《%s》章卡\n\n"
        "> 每章须填 T6 六要素 + 三项控制要素（场景预算v3/未结义务/反AI味约束）。\n"
        "> **本场节拍** 是本场承担的叙事功能，\n"
        "> 取值来自本书自定词典（见 04_台账/project_rules.json 的 beat_vocabulary），\n"
        "> 引擎只认功能位、不认具体词——各题材用什么词，见本书词典，此处不举例。\n"
        "> 缺 ⑧出场人物/⑨字数分解/⑩不许清单/⑪节点保护 会致下游降级。\n\n"
        "## 章卡字段速查\n\n"
        "| 项 | 说明 | 是否题材相关 |\n|---|---|---|\n"
        "| 目标 / 冲突 / 信息增量 | 本章推进什么、谁挡谁、读者多知道什么 | 否 |\n"
        "| 情绪曲线 | 读者的情绪走向（如「压→压→一星火」） | 否 |\n"
        "| 章末钩子 | 悬念/危机/期待/反转/信息缺口，按书自定类型轮换 | 类型词自定 |\n"
        "| **本场节拍** | 本章承担的叙事功能 | **是——用本书词典的词** |\n"
        "| 字数与场景 | 字数预算、场景数与换场锚点 | 否 |\n"
        "| 场景预算v3 | 每场景目标字符/动作锚点/对白轮次/感官细节/结束状态，钩子信号前置 | 否 |\n"
        "| 未结义务 | 本章承诺/待回收物与截止章，导入 narrative_state 三栏状态 | 否 |\n"
        "| 反AI味约束 | 本章禁用套语/必含信息锚点，由 ai_flavor_guard 消费 | 否 |\n"
        "| 出场人物 | 本章实际登场者 | 否 |\n"
        "| 不许清单 | 本章禁止引入的设定/人物 | 否 |\n"
        "| 节点保护 | 本章不得提前兑现的终局节点（可从总案自动提取） | 否 |\n\n",
}


def init_project(project_dir, name, dry_run=False, force=False, genre=""):
    project_dir = os.path.abspath(project_dir)
    ledger_dir = os.path.join(project_dir, "04_台账")
    meta_path = os.path.join(ledger_dir, "project.json")

    # 防覆盖：已有身份标识则拒绝
    if os.path.exists(meta_path) and not force:
        existing = {}
        try:
            existing = json.load(open(meta_path, encoding="utf-8"))
        except (OSError, ValueError):
            pass
        return False, "目标台账已初始化（书名：%s）。换新目录或用 --force 明确覆盖。" % (
            existing.get("name", "未知"))

    # 防污染：目录下已有非空台账而后强行初始化
    if os.path.isdir(ledger_dir) and not force:
        data_files = [f for f in os.listdir(ledger_dir)
                      if f.endswith(".csv") and os.path.getsize(os.path.join(ledger_dir, f)) > 100]
        if data_files and not os.path.exists(meta_path):
            return False, ("台账目录已有数据（%s），但没有身份标识。"
                          "可能是旧版项目，请确认后加 --force。" % "、".join(data_files[:3]))

    plan = []
    for rel in LAYOUT:
        plan.append(os.path.join(project_dir, rel))
    if dry_run:
        return True, "将创建 %d 个路径：\n  %s" % (len(plan), "\n  ".join(plan))

    for rel in LAYOUT:
        fp = os.path.join(project_dir, rel)
        if rel.endswith(".md"):
            os.makedirs(os.path.dirname(fp) or project_dir, exist_ok=True)
            if not os.path.exists(fp):
                sk = SKELETONS.get(rel, "# %s\n")
                with open(fp, "w", encoding="utf-8") as f:
                    f.write(sk % name if "%s" in sk else sk)
        else:
            os.makedirs(fp, exist_ok=True)

    # 空台账（仅表头）
    led = Ledger(ledger_dir)
    for table in LEDGER_FIELDS:
        led._init_file(table)

    # 身份标识：防污染的锚点
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump({
            "name": name,
            "created": __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M"),
            "engine_version": "A/1.0",
            "note": "此文件是项目身份标识。台账与正文必须属同一项目，跨项目使用会污染数据。",
        }, f, ensure_ascii=False, indent=2)

    # 项目级规则模板：本书专有语汇在这里登记，不写进通用 config
    try:
        from rules_loader import write_template
        rp, created = write_template(ledger_dir, name)
        rule_note = "；项目规则模板已生成（routing_rules 填本书专有词）" if created else ""
    except ImportError:
        rule_note = ""
    genre_note = ""
    if genre:
        try:
            from genre_profile import init as init_genre
            init_genre(ledger_dir, genre, name)
            genre_note = "；题材档案已生成（%s）" % genre
        except (ImportError, ValueError) as ex:
            genre_note = "；题材档案生成失败（%s）" % ex
    return True, "已初始化《%s》：%s（8 张空台账 + 身份标识%s%s）" % (
        name, project_dir, rule_note, genre_note)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True, help="新小说项目根目录")
    ap.add_argument("--name", required=True, help="书名")
    ap.add_argument("--dry-run", action="store_true", help="只预览不创建")
    ap.add_argument("--force", action="store_true", help="已存在时强制覆盖标识与骨架（不动已有数据）")
    ap.add_argument("--genre", choices=["都市", "武侠", "东方玄幻", "言情"], default="",
                    help="可选：生成题材档案到 04_台账/genre_profile.json")
    args = ap.parse_args()
    ok, msg = init_project(args.project, args.name, args.dry_run, args.force, args.genre)
    print(("✅ " if ok else "❌ ") + msg)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
