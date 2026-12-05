# -*- coding: utf-8 -*-
"""id_registry.py — 统一 ID 体系（零第三方依赖）

解决的问题：同一实体在不同文件里名字写法不同（「沈铁山」/「沈老爷子」/「爷爷」），
人能看懂但机器对不上；同义改写导致全文字符串搜索漏检。

设计原则：不改动 8 张台账的 schema，用独立 id_map.csv 做双向映射。
这样零数据迁移风险，旧台账原样可用；新项目可从零按 ID 登记。

ID 格式：<类别前缀>-<序号>，如 CHR-0007 / LOC-0012 / ITM-0031
类别前缀：CHR人物 LOC地点 ORG势力 ITM物品/能力 FOB伏笔 EVT事件
"""
import csv
import os
import re
import sys

PREFIX = {
    "人物": "CHR", "地点": "LOC", "势力": "ORG",
    "物品": "ITM", "能力": "ITM", "伏笔": "FOB", "事件": "EVT",
}
FIELDS = ["ID", "类别", "标准名", "别名", "首现章", "备注"]
ID_RE = re.compile(r"^(CHR|LOC|ORG|ITM|FOB|EVT)-\d{4}$")


class IDRegistry:
    def __init__(self, base_dir):
        self.base = base_dir
        self.path = os.path.join(base_dir, "id_map.csv")
        self._rows = None

    def _ensure(self):
        """读取映射。文件不存在时返回空表但**不创建**——读动作无副作用。"""
        if self._rows is None:
            if os.path.exists(self.path):
                with open(self.path, encoding="utf-8-sig", newline="") as f:
                    self._rows = list(csv.DictReader(f))
            else:
                self._rows = []
        return self._rows

    def _save(self):
        os.makedirs(self.base, exist_ok=True)
        with open(self.path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(self._rows)

    def resolve(self, name_or_id):
        """名称/别名/ID → ID；找不到返回空串。"""
        if not name_or_id:
            return ""
        v = str(name_or_id).strip()
        if ID_RE.match(v):
            return v if any(r.get("ID") == v for r in self._ensure()) else ""
        for r in self._ensure():
            if v == r.get("标准名"):
                return r.get("ID", "")
            if v in [a.strip() for a in (r.get("别名") or "").split("/") if a.strip()]:
                return r.get("ID", "")
        return ""

    def name(self, id_or_name):
        """ID → 标准名；已是名称则原样返回。"""
        v = str(id_or_name or "").strip()
        if not ID_RE.match(v):
            return v
        for r in self._ensure():
            if r.get("ID") == v:
                return r.get("标准名", "")
        return ""

    def aliases(self, id_or_name):
        """返回该实体的全部别名（含标准名）。"""
        rid = self.resolve(id_or_name)
        if not rid:
            return set([str(id_or_name).strip()]) if id_or_name else set()
        for r in self._ensure():
            if r.get("ID") == rid:
                out = {r.get("标准名", "")}
                out |= {a.strip() for a in (r.get("别名") or "").split("/") if a.strip()}
                out.discard("")
                return out
        return set()

    def add(self, category, standard_name, aliases="", first_chapter="", note="", force_id=""):
        """登记实体。返回 ID。重复标准名则复用已有 ID。"""
        from ledger import file_lock
        with file_lock(self.base, "id_map.lock"):
            # 锁内必须重读：_ensure() 按进程缓存 _rows，跨进程并发追加时
            # 后写者会用过期快照覆盖先写者新增的登记（实测 160 行只留 40 条）。
            self._rows = None
            return self._add_unlocked(category, standard_name, aliases,
                                      first_chapter, note, force_id)

    def _add_unlocked(self, category, standard_name, aliases="", first_chapter="",
                      note="", force_id=""):
        """已持 id_map 锁的登记实现。"""
        if force_id and not ID_RE.match(force_id):
            raise ValueError("force_id 格式非法：%s（应为 CHR-/LOC-/... -0001）" % force_id)
        existing = self.resolve(standard_name)
        if existing:
            return existing
        prefix = PREFIX.get(category, "ITM")
        rows = self._ensure()
        used = [int(r["ID"].split("-")[1]) for r in rows
                if re.match(r"^" + prefix + r"-\d{4}$", r.get("ID", ""))]
        nxt = max(used) + 1 if used else 1
        rid = force_id or "%s-%04d" % (prefix, nxt)
        rows.append({"ID": rid, "类别": category, "标准名": standard_name,
                     "别名": aliases, "首现章": str(first_chapter), "备注": note})
        self._save()
        return rid

    def add_alias(self, id_or_name, alias):
        """为实体追加别名。"""
        from ledger import file_lock
        with file_lock(self.base, "id_map.lock"):
            self._rows = None  # 同 add()：锁内重读，避免覆盖他进程新增
            return self._add_alias_unlocked(id_or_name, alias)

    def _add_alias_unlocked(self, id_or_name, alias):
        """已持 id_map 锁的别名追加实现。"""
        rid = self.resolve(id_or_name)
        if not rid or not alias:
            return False
        for r in self._ensure():
            if r.get("ID") == rid:
                cur = [a.strip() for a in (r.get("别名") or "").split("/") if a.strip()]
                if alias not in cur and alias != r.get("标准名"):
                    cur.append(alias)
                    r["别名"] = "/".join(cur)
                    self._save()
                return True
        return False

    def check_dangling(self, text):
        """扫描文本中的 ID 引用，返回未登记的 ID 列表。"""
        found = set(re.findall(r"\b(CHR|LOC|ORG|ITM|FOB|EVT)-\d{4}\b", text or ""))
        known = {r.get("ID") for r in self._ensure()}
        return sorted(found - known)

    def check_alias_collisions(self):
        """同一别名被登记到多个实体 = 引用歧义。"""
        seen = {}
        dup = []
        for r in self._ensure():
            names = {r.get("标准名", "")} | {
                a.strip() for a in (r.get("别名") or "").split("/") if a.strip()}
            for n in names:
                if n in seen and seen[n] != r.get("ID"):
                    dup.append((n, seen[n], r.get("ID")))
                seen[n] = r.get("ID")
        return dup

    def rows(self):
        return list(self._ensure())


def bootstrap_from_ledger(ledger_dir):
    """从现有台账建立初始 ID 映射（不修改原台账）。

    人物取 character.姓名；伏笔取 foreshadow.编号；
    地名/势力/物品从 naming.csv 按类别取。
    """
    reg = IDRegistry(ledger_dir)
    try:
        from ledger import Ledger
        led = Ledger(ledger_dir)
        for r in led.load("character"):
            n = r.get("姓名", "")
            if n:
                reg.add("人物", n, first_chapter=r.get("最后更新章", ""))
        for r in led.load("foreshadow"):
            n = r.get("编号", "")
            if n and not reg.resolve(n):
                reg.add("伏笔", n, first_chapter=r.get("埋设章", ""))
        for r in led.load("naming"):
            n = r.get("正名", "")
            cat = r.get("类别", "")
            if cat in ("地点", "势力", "物品", "能力") and n and not reg.resolve(n):
                reg.add(cat, n, first_chapter=r.get("首次出现章", ""))
    except (ImportError, OSError, ValueError):
        pass
    return reg


def _main():
    """CLI：让 FROZEN 宣称的悬空引用/别名碰撞/引导建表三项能力真正可达。"""
    import argparse
    ap = argparse.ArgumentParser(description="统一 ID 体系检查")
    ap.add_argument("command", choices=("check-dangling", "check-collisions", "bootstrap"))
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--text", default="")
    args = ap.parse_args()
    reg = IDRegistry(args.ledger_dir)
    from report import exit_code
    if args.command == "check-dangling":
        bad = reg.check_dangling(args.text)
        print("悬空引用 %d 条：%s" % (len(bad), "、".join(bad) or "无"))
        return exit_code([{"severity": "critical"}] if bad else [])
    if args.command == "check-collisions":
        dup = reg.check_alias_collisions()
        print("别名碰撞 %d 条：%s" % (len(dup), "、".join("%s→%s/%s" % x for x in dup) or "无"))
        return exit_code([{"severity": "critical"}] if dup else [])
    reg = bootstrap_from_ledger(args.ledger_dir)
    print("已引导建立 %d 条 ID 映射（%s）" % (len(reg.rows()), args.ledger_dir))
    return 0


if __name__ == "__main__":
    sys.exit(_main())
