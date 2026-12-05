# -*- coding: utf-8 -*-
"""naming_tool.py — T11 名词表自动补登工具

目的：用户不应手工补登专名。本工具从**已写正文事实**中抽取稳定出现的专名候选，
按规则分类后追加到名词表。这是「事后追认已出现之名」，不是「事前授权造设定」——
候选必须来自正文，且达到出现频次门槛，才允许写入。

用法（在 engine 目录执行）：
  python naming_tool.py                          # 干跑，只输出候选清单
  python naming_tool.py --apply                  # 写入命名表（追加，不覆盖）
  python naming_tool.py --chapters 113-118       # 只扫描指定章段
  python naming_tool.py --out candidates.json    # 导出候选清单供审阅

人物卡草稿（两步确认）：
  python naming_tool.py --char-draft drafts.json      # 生成人物卡草稿（含两类来源）
  python naming_tool.py --apply-characters --draft-file drafts.json
       # 人审阅草稿后确认写入 character.csv，只填有证据的三字段，其余留空

两类草稿来源：
  A 新候选：两表都没有，从正文抽取（频次/首现章/样例）
  B 已登记未建卡：naming.csv 有人物类正名，但 character.csv 无卡

铁律：草稿不臆造性格/欲望/底线/过往。只写姓名、可见性、最后更新章三个有证据的字段。
"""
import argparse
import csv
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from experts import extract_name_candidates  # 与 E5 共用同一抽取口径
from ledger import LEDGER_FIELDS

DEFAULT_BODY_DIR = os.path.join(
    os.path.dirname(HERE), "原著小说", "灯下无谱_长篇", "03_正文")


def load_known(ledger_dir):
    fp = os.path.join(ledger_dir, "naming.csv")
    known, rows = set(), []
    if os.path.exists(fp):
        with open(fp, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        known = {r.get("正名", "") for r in rows if r.get("正名")}
    return known, rows


def load_existing_characters(ledger_dir):
    """已建人物卡的姓名集合，防重复补登。"""
    fp = os.path.join(ledger_dir, "character.csv")
    names = set()
    if os.path.exists(fp):
        with open(fp, encoding="utf-8-sig", newline="") as f:
            names = {r.get("姓名", "") for r in csv.DictReader(f) if r.get("姓名")}
    return names


def build_character_draft(name, source, first_ch, count, chapters, sample, visibility="known"):
    """生成人物卡草稿：只含有证据的三字段，其余留空待人补。

    可证字段：姓名（已登记正名）、可见性（承名词表）、最后更新章（首现章）。
    不臆造：核心标签/反差/底层逻辑/禁忌/欲望/过往一律留空，E6 会提示补卡。
    """
    return {
        "姓名": name,
        "席位等级": "",
        "核心标签": "",
        "反差标签": "",
        "行为底层逻辑": "",
        "禁忌行为": "",
        "外貌记忆点": "",
        "习惯细节": "",
        "短期欲望": "",
        "长期欲望": "",
        "读者已知过往": "",
        "作者私藏过往": "",
        "当前成长阶段": "首现第%s章，待补" % first_ch,
        "上次记忆点章": "",
        "记忆点复现间隔": "20",
        "可见性": visibility or "known",
        "最后更新章": str(first_ch or ""),
        "_草稿元信息": {
            "来源": source,
            "首现章": first_ch,
            "出现次数": count,
            "出现章数": len(chapters) if chapters else 0,
            "样例": sample,
            "变更级别": "T0 补充",
            "说明": "只填有证据字段；性格/欲望/底线留空待人补，E6 会提示补卡",
        },
    }


# 对话中高频出现的非专名词素：含这些即判为非专名候选
STOP_CHARS = set("的了是在有和与就不都也很太又再还才只被把让给对从向到说问想看做听走"
                 "我你他她它这那哪谁什么怎么为因所如果但而却已经过着得地")
# 常见普通词（含专名后缀但实为日常词），需排除
COMMON_WORDS = {
    "官司", "没有腰牌", "腰牌", "东西", "事情", "时候", "地方", "样子",
    "功夫", "本事", "规矩", "道理", "意思", "出路", "活路", "死路",
    "帐", "账", "牌子", "门", "家", "司", "会", "宗",
}


def is_plausible_name(name, sample=""):
    """判断候选是否像专名。过滤对话里的普通词，降低误报。"""
    n = (name or "").strip()
    if not (2 <= len(n) <= 5):
        return False
    if n in COMMON_WORDS:
        return False
    # 含虚词/动词性字 → 短语而非专名
    if any(c in STOP_CHARS for c in n):
        return False
    # 以虚词结尾（李了/说了/好的）
    if n[-1] in STOP_CHARS:
        return False
    return True


def guess_category(name, sample):
    if name.endswith(("烽台", "台", "碑", "村", "岭", "巷", "街", "市", "城", "渡", "沟", "关", "陂", "崖", "堂", "阁")):
        return "地名"
    if name.endswith(("账", "牌", "册", "刀", "灯", "芯", "印", "砚", "图", "匣", "坛")):
        return "器物"
    if name.endswith(("条陈", "律", "制", "礼", "令", "训", "规", "债", "赎")):
        return "制度"
    if name.endswith(("司", "家", "会", "盟", "宗", "门")):
        return "势力"
    if re.search(r"(?:叫|喊|姓)\s*$", sample) or name.endswith(("老", "九", "三", "儿", "子", "婆", "伯")):
        return "人物"
    return "人物"


def collect(body_dir, chapter_range=None):
    files = sorted(glob.glob(os.path.join(body_dir, "第*章_*.md")))
    if chapter_range:
        lo, hi = chapter_range
        files = [f for f in files if lo <= int(re.search(r"第(\d+)章", f).group(1)) <= hi]
    agg = {}
    for fp in files:
        ch = int(re.search(r"第(\d+)章", fp).group(1))
        text = open(fp, encoding="utf-8").read().split("\n", 1)[1]
        for name, n in extract_name_candidates(text).items():
            if not is_plausible_name(name):
                continue
            rec = agg.setdefault(name, {"count": 0, "chapters": [], "sample": ""})
            rec["count"] += n
            rec["chapters"].append(ch)
            if not rec["sample"]:
                i = text.find(name)
                rec["sample"] = text[max(0, i - 12): i + len(name) + 12].replace("\n", " ")
    for name, rec in agg.items():
        rec["chapters"] = sorted(set(rec["chapters"]))
        rec["first_chapter"] = rec["chapters"][0]
    return agg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--body-dir", default=DEFAULT_BODY_DIR)
    ap.add_argument("--ledger-dir", default=None, help="默认取 config.novel.ledger_dir")
    ap.add_argument("--chapters", help="章段，如 113-118")
    ap.add_argument("--min-count", type=int, default=2, help="出现次数门槛，默认 2")
    ap.add_argument("--apply", action="store_true", help="写入名词表（默认只干跑）")
    ap.add_argument("--out", help="候选清单 JSON 输出路径")
    ap.add_argument("--char-draft", help="生成人物卡草稿 JSON（两类来源，只填有证据字段）")
    ap.add_argument("--apply-characters", action="store_true", help="确认后写入 character.csv（须配 --draft-file）")
    ap.add_argument("--draft-file", help="已审阅的草稿 JSON 路径")
    args = ap.parse_args()

    with open(os.path.join(HERE, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    ledger_dir = args.ledger_dir or (
        os.path.join(HERE, (cfg.get("novel") or {}).get("ledger_dir"))
        if (cfg.get("novel") or {}).get("ledger_dir") else "")
    if not ledger_dir:
        print("❌ 未指定台账目录。请用 --ledger-dir 指定本项目 04_台账，"
              "或先在 config.novel.ledger_dir 配置。禁止隐式复用其他项目台账。")
        sys.exit(1)
    chapter_range = None
    if args.chapters:
        a, b = args.chapters.split("-")
        chapter_range = (int(a), int(b))

    known, rows = load_known(ledger_dir)
    existing_chars = load_existing_characters(ledger_dir)
    agg = collect(args.body_dir, chapter_range)
    cands = []
    for name, rec in agg.items():
        if name in known or any(name in k or k in name for k in known if len(k) >= 2):
            continue
        if rec["count"] < args.min_count and not re.search(r"(?:叫|喊|姓)", rec["sample"]):
            continue
        cands.append({
            "正名": name,
            "类别": guess_category(name, rec["sample"]),
            "出现次数": rec["count"],
            "首现章": rec["first_chapter"],
            "出现章数": len(rec["chapters"]),
            "样例": rec["sample"],
        })
    cands.sort(key=lambda x: (x["首现章"], x["正名"]))

    # ---- 人物卡草稿：A 新候选 + B 名词表已登记但未建卡 ----
    if args.char_draft or args.apply_characters:
        drafts = []
        # A：本次新候选中的人物类
        for c in cands:
            if c["类别"] != "人物":
                continue
            if c["正名"] in existing_chars:
                continue
            drafts.append(build_character_draft(
                c["正名"], "A-正文新候选", c["首现章"], c["出现次数"],
                [c["首现章"]], c["样例"], "known"))
        # B：名词表已有人物类，但 character.csv 无卡
        for r in rows:
            if r.get("类别") != "人物":
                continue
            name = r.get("正名", "")
            if not name or name in existing_chars:
                continue
            rec = agg.get(name, {})
            drafts.append(build_character_draft(
                name, "B-名词表已登记未建卡",
                rec.get("first_chapter", r.get("首次出现章", "")),
                rec.get("count", 0), rec.get("chapters", []),
                rec.get("sample", "（来自名词表）"), r.get("可见性", "known")))
        for d in drafts:
            print("  [%s] %s ｜ 首现%s ｜ %s" % (
                d["_草稿元信息"]["来源"], d["姓名"],
                d["最后更新章"] or "?", d["_草稿元信息"]["说明"][:20]))
        print("人物卡草稿 %d 条（只填有证据字段，其余留空待人补）" % len(drafts))
        if args.char_draft:
            with open(args.char_draft, "w", encoding="utf-8") as f:
                json.dump(drafts, f, ensure_ascii=False, indent=2)
            print("草稿已导出：%s（审阅后加 --apply-characters --draft-file <路径> 写入）" % args.char_draft)
        if args.apply_characters:
            if not args.draft_file or not os.path.exists(args.draft_file):
                print("错误：--apply-characters 须配 --draft-file 指向已审阅草稿")
                sys.exit(1)
            reviewed = json.load(open(args.draft_file, encoding="utf-8"))
            fp = os.path.join(ledger_dir, "character.csv")
            need_header = not os.path.exists(fp)
            written = skipped = 0
            with open(fp, "a", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=LEDGER_FIELDS["character"])
                if need_header:
                    w.writeheader()
                for d in reviewed:
                    name = d.get("姓名", "")
                    if not name or name in existing_chars:
                        skipped += 1
                        continue
                    # 只写 schema 字段，丢弃草稿元信息；空字段保持空
                    w.writerow({k: d.get(k, "") for k in LEDGER_FIELDS["character"]})
                    existing_chars.add(name)
                    written += 1
            print("已以 T0 补登 %d 条到 %s；跳过 %d 条（重名/空名）" % (written, fp, skipped))
            print("提醒：这是 T0 补充，须在创作台账登记；空字段待人补，E6 会提示未登记底层逻辑。")
        sys.exit(0)

    print("扫描范围：%s ｜ 门槛：≥%d 次 ｜ 已有正名 %d 条 ｜ 候选 %d 条"
          % (args.chapters or "全书", args.min_count, len(known), len(cands)))
    for c in cands:
        print("  C%03d [%s] %s ×%d（%d章）｜ %s"
              % (c["首现章"], c["类别"], c["正名"], c["出现次数"], c["出现章数"], c["样例"]))

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(cands, f, ensure_ascii=False, indent=2)
        print("候选清单已导出：%s" % args.out)

    if args.apply and cands:
        fp = os.path.join(ledger_dir, "naming.csv")
        # 以实际表头为准：旧表无 ID 列（5 列），LEDGER_FIELDS 有 6 列。
        # 旧版按 6 列 DictWriter 写 5 列表头，导致「人物」落到正名列、真名落到禁用变体列。
        header = None
        if os.path.exists(fp):
            with open(fp, encoding="utf-8-sig", newline="") as f:
                header = next(csv.reader(f), None)
        fields = header or LEDGER_FIELDS["naming"]
        fresh = [c for c in cands if c.get("正名") not in known]
        with open(fp, "a", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            if header is None:
                w.writeheader()
            for c in fresh:
                row = {k: "" for k in fields}
                mapping = {"类别": c.get("类别", ""), "正名": c.get("正名", ""),
                           "禁用变体": "", "首次出现章": c.get("首现章", ""),
                           "可见性": "known"}
                row.update({k: v for k, v in mapping.items() if k in row})
                w.writerow(row)
        known.update(c.get("正名") for c in fresh if c.get("正名"))
        print("已追加 %d 条到 %s（跳过已登记 %d 条）" % (len(fresh), fp, len(cands) - len(fresh)))
    elif not args.apply:
        print("（干跑，未写入。确认候选后加 --apply）")


if __name__ == "__main__":
    main()
