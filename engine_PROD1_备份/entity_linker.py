# -*- coding: utf-8 -*-
"""entity_linker.py — 实体链接：把正文提及解析为统一 ID（零第三方依赖）

解决的问题：`characters_in()` 原先只按姓名子串匹配，正文写「爷爷说」
而人物卡登记「沈铁山」时，E6 人设检查完全失效（记忆点欠账、底线违规全漏）。

做法：用 id_map.csv 的标准名 + 别名构建索引，对正文做**最长优先**扫描，
命中区间标记后不重复匹配，避免「沈」抢走「沈铁山」的子串。

边界：
- 只做字面别名匹配，不做指代消解（「他」「那人」不归因）
- 单字别名默认不收录（误报极高）；确有需要可在 id_map 显式登记并接受风险
- 同一别名登记到多个实体属引用歧义，由 id_registry.check_alias_collisions 报出
"""
import re

MIN_ALIAS_LEN = 2


class EntityLinker:
    def __init__(self, registry):
        """registry: id_registry.IDRegistry 实例。"""
        self.reg = registry

    def _alias_index(self):
        """{别名: ID}，仅收录长度 >= MIN_ALIAS_LEN 的别名。"""
        idx = {}
        for r in self.reg.rows():
            rid = r.get("ID", "")
            names = {r.get("标准名", "")} | {
                a.strip() for a in (r.get("别名") or "").split("/") if a.strip()}
            for n in names:
                n = n.strip()
                if len(n) >= MIN_ALIAS_LEN:
                    idx.setdefault(n, rid)
        return idx

    def link(self, text):
        """扫描正文，返回 {ID: {"name": 标准名, "hits": [命中别名], "count": N}}。"""
        text = text or ""
        idx = self._alias_index()
        if not idx:
            return {}
        # 最长优先，防止短别名抢走长名
        keys = sorted(idx, key=len, reverse=True)
        occupied = [False] * len(text)
        found = {}
        for k in keys:
            start = 0
            while True:
                pos = text.find(k, start)
                if pos < 0:
                    break
                end = pos + len(k)
                if not any(occupied[pos:end]):
                    for i in range(pos, end):
                        occupied[i] = True
                    rid = idx[k]
                    item = found.setdefault(rid, {"name": self.reg.name(rid), "hits": [], "count": 0})
                    if k not in item["hits"]:
                        item["hits"].append(k)
                    item["count"] += 1
                start = pos + 1
        return found

    def ids_in(self, text):
        """只返回出现的 ID 集合（供快速判断）。"""
        return set(self.link(text).keys())

    def resolve_names(self, text):
        """返回命中的标准名集合。"""
        return {v["name"] for v in self.link(text).values()}


def build(ledger_dir):
    """便捷构造：台账目录 → EntityLinker。"""
    from id_registry import IDRegistry
    return EntityLinker(IDRegistry(ledger_dir))


if __name__ == "__main__":
    import sys
    if "-h" in sys.argv[1:] or "--help" in sys.argv[1:]:
        print("用法：python entity_linker.py <正文片段> [台账目录，默认 ledger_dengxia]")
        print("输出：正文片段命中的标准名/别名与次数；只做字面匹配，不解析指代。")
        sys.exit(0)
    text = sys.argv[1] if len(sys.argv) > 1 else ""
    led = sys.argv[2] if len(sys.argv) > 2 else "ledger_dengxia"
    lk = build(led)
    hits = lk.link(text)
    if not hits:
        print("未命中任何已登记实体")
    for rid, v in sorted(hits.items()):
        print("%s %s ×%d 命中：%s" % (rid, v["name"], v["count"], "、".join(v["hits"])))
