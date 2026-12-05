# -*- coding: utf-8 -*-
"""ledger.py — 台账读写库（T8-T11 的标准接口，MoE 专家的共享表征总线）
零第三方依赖。CSV 格式，UTF-8。所有专家只通过本模块读写台账（MoE 共享表征原则）。
"""
import argparse
import csv
import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager

LEDGER_FIELDS = {
    "foreshadow": ["编号", "表层提示", "谜底", "可见性", "埋设章", "提点章", "计划回收章", "实际回收章", "关联设定", "状态"],
    "state":      ["ID", "对象", "境界", "伤势", "法宝", "灵石", "所在地", "人脉变化", "可见性", "最后更新章"],
    "naming":     ["ID", "类别", "正名", "禁用变体", "首次出现章", "可见性"],
    "timeline":   ["ID", "叙事年份", "主角修龄", "触发事件", "章号", "可见性"],
    # ---- 人物四表 ----
    "character": ["ID", "姓名", "席位等级", "核心标签", "反差标签", "行为底层逻辑", "禁忌行为",
                  "外貌记忆点", "习惯细节", "短期欲望", "长期欲望", "读者已知过往", "作者私藏过往",
                  "当前成长阶段", "上次记忆点章", "记忆点复现间隔", "可见性", "最后更新章"],
    "growth":    ["ID", "角色", "成长类型", "起点状态", "触发事件", "触发章", "挣扎章", "改变章",
                  "沉淀章", "终点状态", "当前阶段", "阶段序号", "不可逆点", "可见性", "状态"],
    "ensemble":  ["ID", "角色", "功能席位", "共同目标", "引入事件", "首次出场章", "专属副本",
                  "副本章范围", "上次出场章", "欠账阈值", "权重", "可见性", "状态"],
    "cp":        ["关系编号", "角色A", "角色B", "CP类型", "关系类型", "天然冲突", "致命吸引",
                  "互补点", "当前阶段", "阶段序号", "下一阶段标志", "允许下一阶段章",
                  "偏爱证据", "可见性", "状态"],
}

# 需要 ID 主键的表 + 其 ID 前缀 + 用于识别实体的字段
ID_KEYED = {
    "character": ("CHR", "姓名"),
    "growth":    ("CHR", "角色"),
    "ensemble":  ("CHR", "角色"),
    "state":     ("CHR", "对象"),
    "naming":    ("NAM", "正名"),
    "timeline":  ("EVT", "触发事件"),
}
# 可见性取值：known=读者已知(可喂AI) / hidden=未揭示(剧透锁,生成时不喂) / meta=纯工程信息(永不喂生成)
VISIBILITY = {"known", "hidden", "meta"}

# 字段级剧透锁：即使整行 known，以下字段也属于作者私藏，生成装配时永不外泄。
# 对齐"info gap = 悬念"的第一性原理：作者对人物的认知必须恒大于读者，差值归零则人物死亡。
GENERATION_DROP = {
    "character": ["作者私藏过往"],
    "growth":    ["不可逆点", "终点状态"],
    "ensemble":  ["副本章范围"],
    # 致命吸引靠整行可见性控制：已揭示的吸引点必须喂，未揭示的随 hidden 行整体屏蔽
    "cp":        ["下一阶段标志", "允许下一阶段章"],
}


def _read_csv_text(fp):
    """只认 UTF-8（含 BOM）；非 UTF-8 明确报错，绝不静默转码吞数据。"""
    try:
        with open(fp, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    except UnicodeDecodeError as ex:
        # 目录内任何 CLI 调用 load 都能看到中文提示；异常类型保持
        # UnicodeDecodeError，调用方可用同一类型做 fail-closed 判定。
        print("[编码] 台账 %s 非 UTF-8，已拒绝读取；请转码为 UTF-8 后重试。"
              % os.path.basename(fp), file=sys.stderr)
        raise UnicodeDecodeError(
            ex.encoding, ex.object, ex.start, ex.end,
            "台账 %s 非 UTF-8（禁止静默按 GBK 读取），请转码为 UTF-8" % fp) from ex


@contextmanager
def file_lock(base_dir, name="ledger.lock", timeout=15):
    """零依赖跨进程文件锁：Windows 用 msvcrt 区域锁，POSIX 用 flock。

    锁文件常驻不删除——「创建锁文件再删除」在 Windows 上会引发 PermissionError
    竞争，反而把 8 进程追加的 P95 拖到 25 秒。区域锁由内核释放，进程崩溃也不残留。
    timeout 参数保留供调用方表达意图；系统锁本身为阻塞式。
    """
    path = os.path.join(base_dir, name)
    # Windows 上多进程首次同时创建锁文件时，os.open(O_CREAT) 偶发
    # PermissionError[Errno 13]（另一句柄正在创建/打开同一路径）。加锁阶段
    # 已有非阻塞重试，但 open 阶段原本没有——高并发下 8 进程约 25% 概率
    # 有 worker 直接崩在 open。此处同样短退避重试，超时则原样抛出（fail-closed）。
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o666)
            break
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.01)
    locked = False
    try:
        if os.name == "nt":
            import msvcrt
            # 不用 LK_LOCK：高并发下其固定重试会抛 EDEADLK（Errno 36），
            # 使整批 append 失败并丢行。非阻塞锁 + 短重试由调用方控制超时。
            deadline = time.monotonic() + timeout
            while True:
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.01)
            locked = True
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX)
            locked = True
        yield
    finally:
        try:
            if locked:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


class Ledger:
    def __init__(self, base_dir, strict=False):
        """台账入口：目录不存在即报错，绝不静默创建。

        fail-closed 是防污染的第一道闸：路径拼错时若自动建空目录 + 空表，
        所有台账类检查退化为「无数据」，流水线会给出「通过」——没查被当成没问题。
        建目录/建表只由 init_project.py 显式执行。
        """
        if not os.path.isdir(base_dir):
            raise FileNotFoundError(
                "台账目录不存在：%s（请先运行 init_project.py，或检查 --ledger-dir）" % base_dir)
        self.base = base_dir
        self.strict = strict
        self._mem_next = {}

    def path(self, name):
        return os.path.join(self.base, name + ".csv")

    def project_id(self):
        """读取台账的项目身份标识；未初始化返回 None。

        防污染锚点：init_project.py 写入的 project.json 记录了所属书名。
        跨项目复用台账会污染数据，调用方应据此校验。
        """
        fp = os.path.join(self.base, "project.json")
        if not os.path.exists(fp):
            return None
        try:
            import json as _json
            with open(fp, encoding="utf-8") as f:
                return _json.load(f)
        except (OSError, ValueError):
            return None

    def encoding_problem(self):
        """返回首个非 UTF-8 台账文件路径；全部正常返回 None。只读。

        流水线在专家执行前调用，避免编码错误被包成「专家执行异常 warning」
        后仍以退出码 0/2 给出看似正常的质检结论。
        """
        for name in LEDGER_FIELDS:
            fp = self.path(name)
            if not os.path.exists(fp):
                continue
            try:
                with open(fp, encoding="utf-8-sig", newline="") as f:
                    f.read()
            except UnicodeDecodeError:
                return fp
        return None

    def same_project(self, other_ledger_dir):
        """判断两个台账目录是否属同一项目。任一方无标识时返回 None（无法判定）。"""
        a = self.project_id()
        try:
            import json as _json
            fp = os.path.join(other_ledger_dir, "project.json")
            if os.path.exists(fp):
                with open(fp, encoding="utf-8") as f:
                    b = _json.load(f)
            else:
                b = None
        except (OSError, ValueError):
            b = None
        if not a or not b:
            return None
        return a.get("name") == b.get("name")

    def load(self, name):
        """加载台账 -> list[dict]；不存在则返回空表（按字段模板建文件）。

        兼容无 ID 列的旧表：读入时按实体名在 id_map 中解析或注册，内存补 ID。
        不回写——升级表头由 migrate_ids.py 显式执行，避免读取动作产生写入副作用。
        """
        fp = self.path(name)
        if not os.path.exists(fp):
            # 读取不得产生写入副作用。缺表返回空集，由调用方决定是否提示。
            return []
        rows = _read_csv_text(fp)
        if name in ID_KEYED and rows and "ID" not in (rows[0].keys() if rows else {}):
            prefix, key_field = ID_KEYED[name]
            for r in rows:
                # register=False：读取只做内存解析，不写 id_map——避免读动作产生写入副作用
                r["ID"] = self._resolve_id(name, prefix, r.get(key_field, ""),
                                           register=False, row=r)
        return rows

    def _registry(self):
        """延迟创建 ID 注册表（避免与 id_registry 循环导入）。"""
        if getattr(self, "_reg", None) is None:
            try:
                from id_registry import IDRegistry
                self._reg = IDRegistry(self.base)
            except ImportError:
                self._reg = None
        return self._reg

    def _resolve_id(self, table, prefix, entity_name, register=False, row=None):
        """解析实体 ID。

        register=False（读取路径）：查 id_map，查不到则在**进程内**分配临时 ID，
        不写盘——保证读取无副作用，且同一次运行内跨表一致。
        register=True（写入路径）：真正注册到 id_map。
        """
        name = (entity_name or "").strip()
        if not name:
            return ""
        reg = self._registry()
        if reg is None:
            return ""
        rid = reg.resolve(name)
        if rid:
            return rid
        if register:
            return reg.add(self._category_of(prefix, row), name,
                           first_chapter=(row or {}).get("首次出现章", ""))

        # 内存临时 ID：同进程内同一实体稳定，不落盘。
        # 计数器初始化一次，后续每行 O(1)；旧实现每行遍历 reg.rows()+mem 求 max，
        # 千行台账装配退化到 O(n²)（实测 10 倍数据 34 倍耗时）。
        mem = self.__dict__.setdefault("_mem_ids", {})
        key = (prefix, name)
        if key not in mem:
            nxt = self._mem_next.get(prefix)
            if nxt is None:
                used = [int(r["ID"].split("-")[1]) for r in reg.rows()
                        if r.get("ID", "").startswith(prefix + "-")
                        and r["ID"].split("-")[-1].isdigit()]
                nxt = (max(used) + 1) if used else 1
            mem[key] = "%s-%04d" % (prefix, nxt)
            self._mem_next[prefix] = nxt + 1
        return mem[key]

    @staticmethod
    def _category_of(prefix, row):
        """ID 前缀 → id_registry 类别；naming 表按「类别」列细分。"""
        if prefix == "NAM":
            cat = ((row or {}).get("类别") or "").strip()
            return cat if cat in ("地点", "势力", "物品", "能力") else "物品"
        return {"CHR": "人物", "EVT": "事件"}.get(prefix, "物品")

    def next_id(self, prefix):
        reg = self._registry()
        if reg is None:
            return ""
        rows = reg.rows()
        used = [int(r["ID"].split("-")[1]) for r in rows
                if r.get("ID", "").startswith(prefix + "-")
                and r["ID"].split("-")[-1].isdigit()]
        return "%s-%04d" % (prefix, (max(used) + 1) if used else 1)

    def append(self, name, row):
        """追加一行（自动补齐缺失字段；ID 主键表自动生成 ID）。

        整段在跨进程文件锁内执行：多进程同时写同一张表时不得丢行或串列。
        """
        with file_lock(self.base, "ledger_append.lock"):
            return self._append_unlocked(name, row)

    def _append_unlocked(self, name, row):
        """已持锁的追加实现。未定义字段显式告警；strict=True 时抛错。"""
        fp = self.path(name)
        new = not os.path.exists(fp)
        if new:
            fields = list(LEDGER_FIELDS[name])
        else:
            # 旧表可能还没有 ID 列。必须按**实际表头**写，不能按新模板写——
            # 否则 DictWriter 会把新列的值写进旧列，整行静默串列。
            with open(fp, encoding="utf-8-sig", newline="") as f:
                fields = next(csv.reader(f), None) or list(LEDGER_FIELDS[name])
        unknown = [k for k in row if k not in fields]
        if unknown:
            msg = "[ledger] 表 %s 无字段 %s，已丢弃（可能拼写错误或未升 schema）" % (
                name, unknown)
            if getattr(self, "strict", False):
                raise ValueError(msg)
            print(msg, file=sys.stderr)
        row = {k: str(row.get(k, "")) for k in fields}
        if name in ID_KEYED and "ID" in fields and not row.get("ID"):
            prefix, key_field = ID_KEYED[name]
            row["ID"] = self._resolve_id(name, prefix, row.get(key_field),
                                         register=True, row=row)
        elif name in ID_KEYED and "ID" not in fields:
            # 旧表不写 ID 列，但仍登记 id_map，load() 会按实体名补 ID；
            # 升级表头是 migrate_ids.py 的显式动作，append 不静默替用户升级。
            prefix, key_field = ID_KEYED[name]
            self._resolve_id(name, prefix, row.get(key_field), register=True, row=row)
        with open(fp, "a", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            if new:
                w.writeheader()
            w.writerow(row)

    def update_row(self, name, key_field, key_value, updates):
        """按主键更新一行；与 append 共用写锁，避免读-改-写互相覆盖。"""
        with file_lock(self.base, "ledger_append.lock"):
            return self._update_row_unlocked(name, key_field, key_value, updates)

    def _update_row_unlocked(self, name, key_field, key_value, updates):
        """已持写锁的更新实现。

        旧表无 ID 列时 load() 只给内存临时 ID；若直接 _write_all 会把未注册
        的 ID 落盘，随后 append 新实体又发同一号 → 两实体共用 ID。落盘前必须注册。
        """
        rows = self.load(name)
        hit = False
        for r in rows:
            if r.get(key_field) == key_value:
                r.update({k: str(v) for k, v in updates.items()})
                hit = True
        if hit:
            reg = self._registry()
            if name in ID_KEYED and reg is not None:
                prefix, entity_field = ID_KEYED[name]
                for r in rows:
                    rid = (r.get("ID") or "").strip()
                    entity = (r.get(entity_field) or "").strip()
                    if not rid or not entity or reg.resolve(entity):
                        continue
                    reg.add(self._category_of(prefix, r), entity,
                            first_chapter=r.get("首次出现章", ""), force_id=rid)
            self._write_all(name, rows)
        return hit

    def _write_all(self, name, rows):
        """整表原子替换：临时文件写完再 os.replace，读者不会看到半截 CSV。"""
        fields = LEDGER_FIELDS[name]
        path = self.path(name)
        parent = os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix="." + name + "_", suffix=".tmp",
                                   dir=parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                w.writerows(rows)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    def _init_file(self, name):
        self._write_all(name, [])

    # ---- 领域查询（供专家直接调用）----
    def foreshadow_due(self, chapter_no, window=10, include_hidden=True):
        """到期/超期伏笔清单（E4 规则核心）。

        超期是确定性事故，hidden 行也必须参与检查——否则 F002 超期会被放过。
        但 hidden 行的「表层提示」是剧透：消费方（E4 finding、生成上下文）
        必须按可见性脱敏，而不是把整行从检查中剔除。
        """
        due, overdue = [], []
        for r in self.load("foreshadow"):
            if r.get("状态") == "已回收":
                continue
            if not include_hidden and (r.get("可见性") or "").strip() not in ("known", ""):
                continue
            try:
                plan = int(r.get("计划回收章") or 0)
            except ValueError:
                continue
            if plan and chapter_no - plan > 0:
                overdue.append(r)
            elif plan and 0 <= plan - chapter_no <= window:
                due.append(r)
        return due, overdue

    def visible_rows(self, name, for_generation=True):
        """剧透锁：生成装配时只返回读者已知条目；伏笔类返回表层提示（谜底永不喂给生成）"""
        rows = []
        for r in self.load(name):
            vis = (r.get("可见性") or "known").strip()
            if vis not in ("known", ""):
                continue
            r2 = dict(r)
            if for_generation:
                if name == "foreshadow":
                    # 剧透锁核心：谜底永不进入生成上下文，只给表层提示
                    r2["伏笔内容"] = r.get("表层提示") or "(表层提示未填写)"
                    r2.pop("谜底", None)
                # 字段级剧透锁：整行 known 仍可能夹带作者私藏字段
                for k in GENERATION_DROP.get(name, []):
                    r2.pop(k, None)
            rows.append(r2)
        return rows

    def state_rows(self, for_generation=False):
        return self.visible_rows("state", for_generation) if for_generation else self.load("state")

    def naming_table(self):
        return self.load("naming")

    def timeline_last_year(self):
        rows = self.load("timeline")
        return rows[-1] if rows else None

    # ---- v3 人物域查询（供 E6/E8/E9/E10 与上下文包共用）----
    def _as_int(self, value, default=0):
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return default

    def characters_in(self, body):
        """正文实际出现的角色。返回原表行，不做可见性过滤（检查用）。

        优先用实体链接（别名可命中：「爷爷」→ 沈铁山）；
        链接表为空或无 id_map 时退化为姓名子串匹配，保证旧项目可用。
        """
        rows = self.load("character")
        if not rows or not body:
            return []
        try:
            from entity_linker import EntityLinker
            lk = EntityLinker(self._registry()) if self._registry() else None
        except ImportError:
            lk = None
        if lk:
            hit_ids = lk.ids_in(body)
            if hit_ids:
                out = [r for r in rows if r.get("ID") in hit_ids]
                if out:
                    return out
        # 退化：姓名子串
        return [r for r in rows if r.get("姓名") and r["姓名"] in body]

    def entities_in(self, body):
        """正文出现的全部实体（人物/地点/势力/物品），供上下文装配与诊断。"""
        try:
            from entity_linker import EntityLinker
            reg = self._registry()
            return EntityLinker(reg).link(body) if reg else {}
        except ImportError:
            return {}

    def character_debt(self, chapter_no):
        """记忆点欠账：已出场且距上次记忆点复现超过阈值的角色。"""
        out = []
        for r in self.load("character"):
            if r.get("可见性") not in ("known", ""):
                continue
            gap = self._as_int(r.get("记忆点复现间隔"), 20)
            last = self._as_int(r.get("上次记忆点章"), 0)
            if last and chapter_no - last > gap:
                out.append((r, chapter_no - last))
        return out

    def cp_due(self, chapter_no, window=5):
        """CP 阶段到期：允许进入下一阶段的章号已临近或已过。"""
        due, overdue = [], []
        for r in self.load("cp"):
            if r.get("状态") not in ("", "进行中", "活跃"):
                continue
            plan = self._as_int(r.get("允许下一阶段章"), 0)
            if not plan:
                continue
            if chapter_no > plan:
                overdue.append(r)
            elif 0 <= plan - chapter_no <= window:
                due.append(r)
        return due, overdue

    def ensemble_overdue(self, chapter_no):
        """群像席位欠账：活跃角色超过阈值章未出场。"""
        out = []
        for r in self.load("ensemble"):
            if r.get("状态") not in ("", "活跃", "进行中"):
                continue
            threshold = self._as_int(r.get("欠账阈值"), 30)
            last = self._as_int(r.get("上次出场章"), 0)
            if last and chapter_no - last > threshold:
                out.append((r, chapter_no - last))
        return out

    def growth_pending(self, chapter_no):
        """成长线待推进：触发章已到但仍停在起点/挣扎阶段。"""
        out = []
        for r in self.load("growth"):
            if r.get("状态") not in ("", "进行中"):
                continue
            trigger = self._as_int(r.get("触发章"), 0)
            stage = self._as_int(r.get("阶段序号"), 0)
            if trigger and chapter_no >= trigger and stage < 2:
                out.append(r)
        return out


def main():
    """单表追加 CLI：让 append/strict 不再是只在测试里可达的死开关。"""
    ap = argparse.ArgumentParser(description="向台账追加一行（JSON 对象）")
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--table", required=True, choices=sorted(LEDGER_FIELDS))
    ap.add_argument("--row", required=True, help='JSON 对象，如 \'{"对象":"叶尘","境界":"淬骨"}\'')
    ap.add_argument("--strict", action="store_true", help="出现未定义字段即拒绝写入")
    args = ap.parse_args()
    try:
        row = json.loads(args.row)
    except ValueError as ex:
        print("[ERROR] --row 不是合法 JSON：%s" % ex)
        sys.exit(1)
    if not isinstance(row, dict):
        print("[ERROR] --row 必须是 JSON 对象，实际为 %s" % type(row).__name__)
        sys.exit(1)
    try:
        led = Ledger(args.ledger_dir, strict=args.strict)
        led.append(args.table, row)
    except (FileNotFoundError, ValueError) as ex:
        print("[ERROR] %s" % ex)
        sys.exit(1)
    print("[台账] 已追加 %s（输入 %d 字段）" % (args.table, len(row)))


if __name__ == "__main__":
    main()
