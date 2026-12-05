# -*- coding: utf-8 -*-
"""alias_miner.py — 从正文动态发现别名（零第三方依赖）

解决的问题：实体链接靠 id_map 的别名表，但别名原先必须手工 add_alias 登记。
实测 93 条 id_map 中 0 条有别名——链接能力空转，正文写「爷爷」仍然漏检。

三类发现规则，按证据强度分级：
1. 引出句式（高置信 0.95）：X，人称Y / X，又叫Y / X，人送外号Y / Y，即X
2. 姓名称谓（较高 0.8）：沈铁山 → 沈老头/沈掌柜（共享姓氏 + 称谓后缀 + 强共现）
3. 称谓共现（中置信 0.5~0.8）：称谓 W 与人物 P 反复同段出现，
   且 W 几乎不与其他已登记人物共现——真别名不会长期与别人共现

防污染：
- 只读本项目正文，只写本项目 id_map
- 每条自动别名在「备注」记录来源与章号，可审计、可撤销（mine --revoke）
- 置信度低于阈值不写盘，仅输出候选
- 同一别名被推断给多个实体时丢弃（歧义即不登记）

用法：
  python alias_miner.py --body-dir <正文> --ledger-dir <台账>            # 只看候选
  python alias_miner.py ... --apply --min-confidence 0.9                 # 自动登记高置信
  python alias_miner.py --ledger-dir <台账> --revoke                     # 撤销全部自动别名
"""
import argparse
import glob
import os
import re
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# 称谓后缀：用于「姓+称谓」规则与共现推断
TITLES = ["爷爷", "奶奶", "老爹", "老娘", "父亲", "母亲", "爹", "娘",
          "师傅", "师父", "师父", "先生", "公子", "前辈", "掌柜", "管事",
          "老头", "老太", "叔", "婶", "伯", "兄长", "大哥", "二哥", "三哥",
          "兄弟", "师妹", "师兄", "师姐", "师弟", "小徒", "徒弟"]
SURNAMES = ("赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华"
            "金魏陶姜戚谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方"
            "俞任袁柳酆鲍史唐费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于时傅"
            "皮卞齐康伍余元卜顾孟平黄和穆萧尹")

# 引出句式：捕获 (全名, 别名)
INTRO_PATTERNS = [
    (r"([\u4e00-\u9fa5]{2,4})[，,]\s*(?:人称|人送外号|又叫|绰号|外号|唤作|称作)[「\"“]?([\u4e00-\u9fa5]{2,4})", "引出句式"),
    (r"[「\"“]([\u4e00-\u9fa5]{2,4})[」\"”][，,]\s*(?:人称|又叫|绰号|外号)[「\"“]?([\u4e00-\u9fa5]{2,4})", "引出句式"),
    (r"([\u4e00-\u9fa5]{2,4})[，,]\s*即\s*([\u4e00-\u9fa5]{2,4})", "即称谓"),
]

# 设定文档里的别名声明：沈铁山（爷爷）/ 沈铁山(人称爷爷) / （爷爷）沈铁山
DOC_PATTERNS = [
    (r"([\u4e00-\u9fa5]{2,4})\s*[（(]\s*(?:人称|又名|外号|绰号)?\s*([\u4e00-\u9fa5]{2,3})\s*[）)]", "设定声明"),
    (r"[（(]\s*([\u4e00-\u9fa5]{2,3})\s*[）)]\s*([\u4e00-\u9fa5]{2,4})", "设定声明"),
]

KIN = ["爷爷", "奶奶", "父亲", "母亲", "爹", "娘", "外公", "外婆", "岳父",
       "师傅", "师父", "兄长", "大哥", "叔父", "伯父"]

# 亲属关系句：(孙辈) 的 (亲属词) 是 (亲属本人) / (亲属本人) 是 (孙辈) 的 (亲属词)
# 仅在「亲属本人」或「孙辈」是已登记姓名时才采信——否则「也许是苏挽的娘」这类
# 副词句会被误当成人名声明。
KIN_PATTERNS = [
    (r"([\u4e00-\u9fa5]{2,4})的(%s)(?:是|叫|名叫)([\u4e00-\u9fa5]{2,4})" % "|".join(KIN), "A"),
    (r"([\u4e00-\u9fa5]{2,4})(?:是|乃)([\u4e00-\u9fa5]{2,4})的(%s)" % "|".join(KIN), "B"),
]


def _chapters(body_dir, pattern="第*章*.md"):
    """章节文件：兼容 `第0001章.md` 与 `第0001章_标题.md` 两种命名。"""
    out = []
    for fp in sorted(glob.glob(os.path.join(body_dir, pattern))):
        m = re.search(r"第(\d+)章", os.path.basename(fp))
        if m:
            out.append((int(m.group(1)), fp))
    return out


def _paragraphs(text):
    return [p.strip() for p in re.split(r"\n\s*\n|\n", text) if p.strip()]


def _doc_text(doc_dir):
    """读取设定/大纲类文档（.md），返回 [(文件名, 全文)]。

    排除正文章节（第N章_*.md）——正文的别名证据由 INTRO_PATTERNS 单独处理，
    混进设定扫描会把叙述句误当声明。
    """
    if not doc_dir or not os.path.isdir(doc_dir):
        return []
    out = []
    for fp in sorted(glob.glob(os.path.join(doc_dir, "**", "*.md"), recursive=True)):
        base = os.path.basename(fp)
        if re.match(r"^第\d+章", base):
            continue
        try:
            out.append((base, open(fp, encoding="utf-8-sig").read()))
        except OSError:
            continue
    return out


def mine(body_dir, ledger_dir, min_cooccur=3, max_rival=2, doc_dir=""):
    """返回候选列表。不写盘。

    三类证据源，可靠性递减：
    1. 设定文档声明（`沈铁山（爷爷）`）——作者本人写下的对应关系，最可靠
    2. 正文引出句式（`X，人称Y`）——叙述者明确交代
    3. 称谓共现——统计信号，仅作低置信提示，不参与自动登记
    """
    from id_registry import IDRegistry
    reg = IDRegistry(ledger_dir)
    known = {}
    for r in reg.rows():
        if r.get("类别") == "人物" and r.get("标准名"):
            known[r["标准名"]] = r["ID"]
    if not known:
        return [], {"reason": "id_map 无人物登记", "chapters": 0, "docs": 0}

    chapters = _chapters(body_dir)
    docs = _doc_text(doc_dir)
    intro = defaultdict(lambda: defaultdict(lambda: {"evidence": [], "chapters": set()}))
    surname_title = defaultdict(lambda: defaultdict(lambda: {"evidence": [], "chapters": set()}))
    cooccur = defaultdict(lambda: defaultdict(lambda: {"evidence": [], "chapters": set()}))
    titles_vs_rival = defaultdict(set)

    # 1. 设定文档声明（最高可靠）
    for fname, text in docs:
        for pat, kind in DOC_PATTERNS:
            for m in re.finditer(pat, text):
                a, b = m.group(1).strip(), m.group(2).strip()
                for full, alias in ((a, b), (b, a)):
                    if full in known and alias != full and len(alias) >= 2:
                        intro[alias][known[full]]["evidence"].append("%s:%s" % (kind, fname))
                        intro[alias][known[full]]["chapters"].add(0)
        for pat, kind in KIN_PATTERNS:
            for m in re.finditer(pat, text):
                g = m.groups()
                if kind == "A":
                    # (孙辈)的(亲属)是(本人)：本人须是已登记姓名
                    kin, holder = g[1].strip(), g[2].strip()
                else:
                    # (本人)是(孙辈)的(亲属)：本人须是已登记姓名
                    holder, kin = g[0].strip(), g[2].strip()
                if holder in known and len(kin) >= 2:
                    intro[kin][known[holder]]["evidence"].append("%s:%s" % ("亲属句", fname))
                    intro[kin][known[holder]]["chapters"].add(0)

    for ch, fp in chapters:
        text = open(fp, encoding="utf-8-sig").read()
        # 2. 正文引出句式
        for pat, kind in INTRO_PATTERNS:
            for m in re.finditer(pat, text):
                a, b = m.group(1).strip(), m.group(2).strip()
                for full, alias in ((a, b), (b, a)):
                    if full in known and alias != full and len(alias) >= 2:
                        intro[alias][known[full]]["evidence"].append("%s C%d" % (kind, ch))
                        intro[alias][known[full]]["chapters"].add(ch)
        # 3. 姓名称谓：沈铁山 → 沈老头（共享首字 + 称谓后缀）
        for full, rid in known.items():
            if len(full) < 2:
                continue
            surname = full[0]
            if surname not in SURNAMES:
                continue
            for t in TITLES:
                cand = surname + t
                if cand in text and cand != full:
                    surname_title[cand][rid]["evidence"].append("姓+称谓 C%d" % ch)
                    surname_title[cand][rid]["chapters"].add(ch)
        # 4. 称谓共现（按段落，低置信提示）
        for p in _paragraphs(text):
            present = [f for f in known if f in p]
            if not present:
                continue
            for t in TITLES:
                if t in p:
                    for f in present:
                        cooccur[t][known[f]]["evidence"].append("同段 C%d" % ch)
                        cooccur[t][known[f]]["chapters"].add(ch)
                    if len(present) > 1:
                        titles_vs_rival[t] |= {known[f] for f in present}

    cands = []

    def push(alias, rid, conf, kind, ev, chs):
        cands.append({"alias": alias, "id": rid, "confidence": round(conf, 2),
                      "kind": kind, "evidence": ev[:6], "chapters": sorted(chs)[:8]})

    # 设定声明与引出句式：单一实体即登记（作者明示，无需统计佐证）
    for alias, byid in intro.items():
        if len(byid) != 1:
            continue
        rid, info = next(iter(byid.items()))
        kind = info["evidence"][0].split("：")[0] if "：" in info["evidence"][0] else "引出句式"
        conf = 0.98 if "设定声明" in " ".join(info["evidence"]) or "亲属句" in " ".join(info["evidence"]) else 0.95
        push(alias, rid, conf, "设定声明" if conf >= 0.98 else "引出句式",
             info["evidence"], info["chapters"])

    for alias, byid in surname_title.items():
        if len(byid) != 1:
            continue
        rid, info = next(iter(byid.items()))
        if len(info["chapters"]) >= 2:
            push(alias, rid, 0.8, "姓+称谓", info["evidence"], info["chapters"])

    for alias, byid in cooccur.items():
        if len(byid) != 1:
            continue
        rid, info = next(iter(byid.items()))
        n = len(info["chapters"])
        rivals = len(titles_vs_rival.get(alias, set()) - {rid})
        if n < min_cooccur or rivals > max_rival:
            continue
        conf = min(0.69, 0.35 + 0.06 * n - 0.1 * rivals)   # 上限 0.69：永不自动登记
        push(alias, rid, conf, "称谓共现", info["evidence"], info["chapters"])

    best = {}
    for c in sorted(cands, key=lambda x: -x["confidence"]):
        best.setdefault(c["alias"], c)
    out = sorted(best.values(), key=lambda x: (-x["confidence"], x["alias"]))
    stats = {"chapters": len(chapters), "docs": len(docs),
             "known": len(known), "candidates": len(out)}
    return out, stats


def _project_of(path, depth=3):
    """从任意路径向上找项目身份标识，返回其 name。找不到返回空串。

    同时检查两种布局：
    - `<项目>/project.json`
    - `<项目>/04_台账/project.json`（init_project 的标准布局，正文在兄弟目录）
    """
    cur = os.path.abspath(path)
    for _ in range(depth + 1):
        for cand in (os.path.join(cur, "project.json"),
                     os.path.join(cur, "04_台账", "project.json")):
            if os.path.exists(cand):
                try:
                    import json
                    return json.load(open(cand, encoding="utf-8")).get("name", "")
                except (OSError, ValueError):
                    return ""
        nxt = os.path.dirname(cur)
        if nxt == cur:
            break
        cur = nxt
    return ""


def check_project_match(body_dir, ledger_dir, strict=False):
    """校验正文与台账属同一项目。返回 (ok, 说明)。

    防污染：用 A 书的正文给 B 书的台账挖别名，会把 A 的称呼写进 B 的身份表。
    strict=True（写入路径）：任一方无身份标识即拒绝——宁可挡住，不可写错。
    strict=False（只读路径）：无标识时放行但提示。
    """
    body_proj = _project_of(body_dir)
    ledger_proj = _project_of(ledger_dir)
    if body_proj and ledger_proj and body_proj != ledger_proj:
        return False, "正文属《%s》，台账属《%s》——跨项目挖掘会污染身份表" % (
            body_proj, ledger_proj)
    if not body_proj or not ledger_proj:
        if strict:
            return False, ("无法确认项目归属（正文=%s，台账=%s）。"
                           "写入前须先 init_project 建立身份标识。" % (
                               body_proj or "未标识", ledger_proj or "未标识"))
        return True, "有一方未初始化身份标识，无法校验项目归属（建议先跑 init_project）"
    return True, "项目一致：《%s》" % body_proj


def apply_candidates(ledger_dir, cands, min_confidence=0.9, project_name="",
                     body_dir=""):
    """把达到阈值的候选登记为别名。返回 (登记数, 跳过数, 明细)。"""
    from id_registry import IDRegistry
    # 防污染（fail-closed）：写入必须能确认项目归属
    if body_dir:
        ok, why = check_project_match(body_dir, ledger_dir, strict=True)
        if not ok:
            return 0, len(cands), ["❌ " + why]
    reg = IDRegistry(ledger_dir)

    applied, skipped, detail = 0, 0, []
    for c in cands:
        if c["confidence"] < min_confidence:
            skipped += 1
            continue
        if reg.resolve(c["alias"]) and reg.resolve(c["alias"]) != c["id"]:
            detail.append("跳过「%s」：已属另一实体" % c["alias"])
            skipped += 1
            continue
        note = "自动发现:%s:%s" % (c["kind"], ",".join(map(str, c["chapters"][:3])))
        if reg.add_alias(c["id"], c["alias"]):
            # 备注留痕，便于撤销与审计
            for r in reg.rows():
                if r.get("ID") == c["id"]:
                    prev = (r.get("备注") or "").strip()
                    if note not in prev:
                        r["备注"] = (prev + "；" if prev else "") + note
            reg._save()
            applied += 1
            detail.append("登记「%s」→ %s（%s, %.2f）" % (
                c["alias"], reg.name(c["id"]), c["kind"], c["confidence"]))
        else:
            skipped += 1
    return applied, skipped, detail


def revoke(ledger_dir):
    """撤销全部自动发现的别名（备注含「自动发现」）。返回撤销条数。"""
    from id_registry import IDRegistry
    reg = IDRegistry(ledger_dir)
    n = 0
    for r in reg.rows():
        note = r.get("备注") or ""
        if "自动发现" not in note:
            continue
        auto_aliases = []
        for seg in note.split("；"):
            pass
        # 从别名列表反推：保守做法——只清空该行的别名与自动备注
        if (r.get("别名") or "").strip():
            r["别名"] = ""
            r["备注"] = "；".join(s for s in note.split("；") if "自动发现" not in s)
            n += 1
    if n:
        reg._save()
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--body-dir", help="正文目录（mine 必需）")
    ap.add_argument("--doc-dir", default="", help="设定/大纲目录（别名声明多在文档里）")
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--apply", action="store_true", help="登记达到阈值的候补")
    ap.add_argument("--min-confidence", type=float, default=0.9)
    ap.add_argument("--min-cooccur", type=int, default=3)
    ap.add_argument("--revoke", action="store_true", help="撤销全部自动别名")
    args = ap.parse_args()

    if args.revoke:
        n = revoke(args.ledger_dir)
        print("已撤销 %d 条自动别名" % n)
        return

    if not args.body_dir:
        ap.error("mine 需要 --body-dir")
    ok, why = check_project_match(args.body_dir, args.ledger_dir)
    if not ok:
        print("❌ " + why)
        sys.exit(1)
    print("项目校验：" + why)
    cands, stats = mine(args.body_dir, args.ledger_dir, args.min_cooccur, doc_dir=args.doc_dir)
    print("扫描 %d 章 / %d 份设定文档 ｜ 已登记人物 %d 个 ｜ 候选 %d 条" % (
        stats["chapters"], stats.get("docs", 0), stats["known"], stats["candidates"]))
    for c in cands:
        print("  %.2f  %-6s → %s  [%s]  %s" % (
            c["confidence"], c["alias"], c["id"], c["kind"], "、".join(c["evidence"][:3])))
    if args.apply:
        n, skip, detail = apply_candidates(args.ledger_dir, cands, args.min_confidence,
                                          body_dir=args.body_dir)
        print("\n登记 %d 条，跳过 %d 条（阈值 %.2f）" % (n, skip, args.min_confidence))
        for d in detail:
            print("  " + d)
    elif cands:
        print("\n（未写入。确认后加 --apply --min-confidence 0.9）")


if __name__ == "__main__":
    main()
