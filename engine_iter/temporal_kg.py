# -*- coding: utf-8 -*-
"""temporal_kg.py — 零依赖时序叙事知识图谱（MoE-K8AI A/2.0）

融合 NWM（Narrative World Model, arXiv 2607.05577）的核心思想：
  1. 类型化记录：焦点/认知状态、事件与揭示顺序、戏剧功能、承诺/回报；
  2. 时序有效性：每条边带 valid_at / invalid_at 章号区间；
  3. chapter-safe 查询：只返回 ≤ 当前章且仍有效的事实，杜绝未来信息泄漏；
  4. 1-hop 邻接扩展：支撑"谁知道什么/伏笔是否回收"多跳问题。

零依赖实现：JSON 存储，不引入 Neo4j / 图数据库 / 第三方库。

**能力边界（对抗式声明）**：
- 本模块只管存储与查询，**不做抽取**。事实抽取由会话大模型任务包完成
  （workbuddy 模式），或由既有 ledger 8 表导入。
- 每条边保留 confidence 与 source_chapter，可证伪、可追溯。
- 查询结果不直接作为唯一事实判定；确定性事实仍以 ledger 为准。
- NWM 的抽取依赖 Opus 4.8——本模块不宣称达到其 0.898 多跳命中率。

用法：
  python temporal_kg.py init --out <kg.json>
  python temporal_kg.py add --kg <kg.json> --subject CHR001 --predicate 知晓 \
      --object 秘密X --valid-at 12 --source-chapter 30
  python temporal_kg.py query --kg <kg.json> --chapter 30 --subject CHR001
  python temporal_kg.py import --kg <kg.json> --ledger-dir <台账目录>
"""
import argparse
import json
import os
import re
import sys
from collections import defaultdict

TYPES = ("focus", "cognition", "event", "reveal", "drama", "promise", "payoff")


def empty_graph():
    return {"version": "1.0", "edges": [], "nodes": {}}


def load(path):
    if not os.path.exists(path):
        return empty_graph()
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, graph):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(graph, f, ensure_ascii=False, indent=1)


def add_edge(graph, subject, predicate, obj, valid_at, source_chapter,
             invalid_at=None, confidence="confirmed", edge_type="event",
             evidence="", acquisition=""):
    """发布一条时序边。因果隔离：source_chapter 不得晚于 valid_at 太多（允许补录）。"""
    edge = {
        "subject": str(subject),
        "predicate": str(predicate),
        "object": str(obj),
        "valid_at": int(valid_at),
        "invalid_at": int(invalid_at) if invalid_at else None,
        "source_chapter": int(source_chapter),
        "confidence": confidence,
        "type": edge_type if edge_type in TYPES else "event",
        "evidence": evidence,
        # B6/C067-ITER：知识边界四元组补「获知方式」。空串表示来源未登记，
        # 不得把"未登记"解释成"亲眼所见"。
        "acquisition": acquisition,
    }
    graph.setdefault("edges", []).append(edge)
    for node in (edge["subject"], edge["object"]):
        graph.setdefault("nodes", {})[node] = {
            "id": node,
            "first_chapter": min(
                graph["nodes"].get(node, {}).get("first_chapter", valid_at),
                valid_at),
        }
    return edge


def _active(edge, chapter):
    """chapter-safe：valid_at ≤ chapter 且（无 invalid_at 或 invalid_at ≥ chapter）。"""
    va = edge.get("valid_at") or 0
    vi = edge.get("invalid_at")
    return va <= chapter and (vi is None or vi >= chapter)


def query(graph, chapter, subject=None, predicate=None, obj=None):
    """按章号查询仍有效的事实。chapter=0 表示不限章（返回全部有效）。"""
    out = []
    for e in graph.get("edges", []):
        if chapter and not _active(e, chapter):
            continue
        if subject and e.get("subject") != subject:
            continue
        if predicate and e.get("predicate") != predicate:
            continue
        if obj and e.get("object") != obj:
            continue
        out.append(dict(e))
    return out


def multi_hop(graph, chapter, start, depth=2, predicate=None):
    """从 start 出发做 1—2 跳邻接扩展，返回 {depth: [edge,...]}。

    第一性原理：叙事多跳问题的答案是"关系链"，不是单点事实。
    1 跳 = start 的直接关系；2 跳 = 这些关系对象再往外一跳。
    """
    depth = max(1, min(int(depth), 2))
    result = {1: [], 2: []}
    first = query(graph, chapter, subject=start, predicate=predicate)
    result[1] = first
    if depth >= 2:
        seen = set()
        for e in first:
            nxt = e.get("object")
            if not nxt or nxt in seen:
                continue
            seen.add(nxt)
            result[2].extend(query(graph, chapter, subject=nxt, predicate=predicate))
    return result


def knowledge_boundary(graph, chapter, character):
    """角色知识边界：返回该角色"已知晓"的对象集合。

    对齐建议书 2.1"谁知道什么/何时知道"。剧透锁是对读者/生成侧隐藏，
    本函数是对**角色视角**的建模——两者正交，不可互相替代。
    """
    edges = query(graph, chapter, subject=character, predicate="知晓")
    return sorted({e.get("object") for e in edges if e.get("object")})


def knowledge_boundary_details(graph, chapter, character):
    """四元组视图：角色—事实—获知章—获知方式（B6 / C067-ITER）。

    不替换 knowledge_boundary()：旧调用方仍拿字符串列表；本函数供需要
    审计"怎么知道的"时使用。acquisition 为空如实标注未登记。
    """
    edges = query(graph, chapter, subject=character, predicate="知晓")
    return [{"object": e.get("object"), "valid_at": e.get("valid_at"),
             "acquisition": e.get("acquisition") or "未登记",
             "source_chapter": e.get("source_chapter")}
            for e in edges if e.get("object")]


def parse_chapter(value):
    """解析台账章号字段，兼容真实数据的多种写法。

    真实台账出现过 '10-17'（跨章事件）、'第12章'、'12章'、空串。
    取起始章——区间事件在 valid_at 记录起点，invalid_at 由具体检查决定。
    解析失败返回 0，绝不抛异常中断整表导入（fail-closed 由调用方按章号为 0 跳过）。
    """
    s = str(value or "").strip()
    if not s:
        return 0
    m = re.search(r"(\d+)", s)
    return int(m.group(1)) if m else 0


def import_ledger(graph, ledger_dir, upto_chapter=0):
    """从 ledger 8 表导入时序事实（不修改台账，只读）。

    - timeline.csv：叙事年份/触发事件/章号 → event 边
    - foreshadow.csv：埋设章→计划回收章 → promise 边
    - growth.csv：起点→终点阶段 → drama 边
    """
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from ledger import Ledger
    led = Ledger(ledger_dir)
    added = 0

    for r in led.load("timeline"):
        ch = parse_chapter(r.get("章号"))
        if not ch or (upto_chapter and ch > upto_chapter):
            continue
        ev = r.get("触发事件") or ""
        if not ev:
            continue
        add_edge(graph, "EVENT-T%03d" % ch, "发生于", ev, ch, ch,
                 edge_type="event", evidence="timeline.csv C%d" % ch)
        added += 1

    for r in led.load("foreshadow"):
        fid = r.get("编号") or ""
        plant = parse_chapter(r.get("埋设章"))
        due = parse_chapter(r.get("计划回收章"))
        actual = parse_chapter(r.get("实际回收章"))
        if not fid or not plant:
            continue
        if upto_chapter and plant > upto_chapter:
            continue
        add_edge(graph, fid, "承诺回收", r.get("表层提示") or "", plant, plant,
                 edge_type="promise", evidence="foreshadow.csv %s" % fid)
        if actual and actual >= plant:
            add_edge(graph, fid, "已回收", r.get("谜底") or "", plant, actual,
                     edge_type="payoff", evidence="foreshadow.csv %s" % fid)
        added += 1

    # 空表显式提示：foreshadow/growth 为空时不报错，但不能静默让人以为已导入
    for table, label in (("foreshadow", "伏笔承诺"), ("growth", "成长线")):
        if not led.load(table):
            print("[时序图谱] %s表（%s）为空，该类时序边未导入；"
                  "如需多跳查询请先在台账补录。" % (table, label),
                  file=sys.stderr)

    for r in led.load("growth"):
        who = r.get("角色") or ""
        start = r.get("起点状态") or ""
        end = r.get("终点状态") or ""
        trig = parse_chapter(r.get("触发章"))
        if not who or not trig:
            continue
        if upto_chapter and trig > upto_chapter:
            continue
        add_edge(graph, who, "成长于", start or end, trig, trig,
                 edge_type="drama", evidence="growth.csv %s" % who)
        # 终点状态是剧透：仅当确已发生（有沉淀章）才发布，且标注 confidence
        settle = parse_chapter(r.get("沉淀章"))
        if end and settle and (not upto_chapter or settle <= upto_chapter):
            add_edge(graph, who, "终点状态", end, settle, settle,
                     confidence="revealed", edge_type="drama",
                     evidence="growth.csv %s" % who)
        added += 1
    return added


def import_knowledge(graph, ledger_dir):
    """从可选 04_台账/knowledge.csv 导入知识边界四元组（B6 / C067-ITER）。

    表头：角色,事实,获知章,获知方式。缺文件只 stderr 提示，不改既有导入口径。
    """
    fp = os.path.join(ledger_dir or "", "knowledge.csv")
    if not os.path.isfile(fp):
        print("[时序图谱] 无 knowledge.csv，知识边界四元组未导入（不是空知识）",
              file=sys.stderr)
        return 0
    import csv
    added = 0
    with open(fp, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            who, fact = (row.get("角色") or "").strip(), (row.get("事实") or "").strip()
            ch = parse_chapter(row.get("获知章"))
            if not who or not fact or not ch:
                continue
            add_edge(graph, who, "知晓", fact, ch, ch, edge_type="cognition",
                     acquisition=(row.get("获知方式") or "").strip(),
                     evidence="knowledge.csv %s" % who)
            added += 1
    return added


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["init", "add", "query", "hops", "boundary",
                                       "import", "import-knowledge"])
    ap.add_argument("--kg", help="KG JSON 路径")
    ap.add_argument("--out", help="init：输出路径")
    ap.add_argument("--subject")
    ap.add_argument("--predicate")
    ap.add_argument("--object")
    ap.add_argument("--valid-at", type=int)
    ap.add_argument("--invalid-at", type=int)
    ap.add_argument("--source-chapter", type=int)
    ap.add_argument("--chapter", type=int, default=0)
    ap.add_argument("--depth", type=int, default=2)
    ap.add_argument("--ledger-dir")
    ap.add_argument("--upto-chapter", type=int, default=0)
    ap.add_argument("--details", action="store_true", help="boundary 输出获知方式四元组")
    args = ap.parse_args()

    if args.action == "init":
        if not args.out:
            ap.error("init 需要 --out")
        save(args.out, empty_graph())
        print("时序图谱已初始化：%s" % args.out)
        return

    if not args.kg:
        ap.error("需要 --kg")
    g = load(args.kg)

    if args.action == "add":
        if not all([args.subject, args.predicate, args.object,
                    args.valid_at is not None, args.source_chapter is not None]):
            ap.error("add 需要 --subject --predicate --object --valid-at --source-chapter")
        e = add_edge(g, args.subject, args.predicate, args.object, args.valid_at,
                     args.source_chapter, args.invalid_at)
        save(args.kg, g)
        print("已发布边：%s --%s--> %s [valid_at=%d]" % (
            e["subject"], e["predicate"], e["object"], e["valid_at"]))

    elif args.action == "query":
        rows = query(g, args.chapter, args.subject, args.predicate, args.object)
        print("chapter-safe 查询（第 %d 章）：%d 条" % (args.chapter, len(rows)))
        for e in rows:
            print("  %s --%s--> %s [%d..%s] %s" % (
                e["subject"], e["predicate"], e["object"],
                e["valid_at"], e["invalid_at"] or "∞", e["confidence"]))

    elif args.action == "hops":
        if not args.subject:
            ap.error("hops 需要 --subject")
        import k8_config
        k8 = k8_config.load()
        depth = args.depth if args.depth != 2 else k8["temporal_max_hop"]
        hops = multi_hop(g, args.chapter, args.subject, depth, args.predicate)
        for d in (1, 2):
            print("%d 跳：%d 条" % (d, len(hops[d])))
            for e in hops[d][:10]:
                print("  %s --%s--> %s" % (
                    e["subject"], e["predicate"], e["object"]))

    elif args.action == "boundary":
        if not args.subject:
            ap.error("boundary 需要 --subject（角色 ID）")
        if args.details:
            rows = knowledge_boundary_details(g, args.chapter, args.subject)
            print("第 %d 章 %s 知识边界四元组：%d 条" % (
                args.chapter, args.subject, len(rows)))
            for r in rows:
                print("  %s｜事实=%s｜获知章=%s｜获知方式=%s" % (
                    args.subject, r["object"], r["valid_at"], r["acquisition"]))
        else:
            print("第 %d 章 %s 已知晓：%s" % (
                args.chapter, args.subject,
                "、".join(knowledge_boundary(g, args.chapter, args.subject)) or "（无记录）"))

    elif args.action == "import-knowledge":
        if not args.ledger_dir or not args.kg:
            ap.error("import-knowledge 需要 --kg 与 --ledger-dir")
        n = import_knowledge(g, args.ledger_dir)
        save(args.kg, g)
        print("从 knowledge.csv 导入 %d 条知识边界边 → %s" % (n, args.kg))

    elif args.action == "import":
        if not args.ledger_dir:
            ap.error("import 需要 --ledger-dir")
        n = import_ledger(g, args.ledger_dir, args.upto_chapter)
        save(args.kg, g)
        print("从台账导入 %d 条时序边 → %s" % (n, args.kg))


if __name__ == "__main__":
    main()
