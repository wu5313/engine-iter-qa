# -*- coding: utf-8 -*-
"""D4b 台账读写契约验收用例（10 条）

只读被审仓库；所有台账落临时目录。断言以「契约」为准：
- 读动作不产生写副作用（FROZEN 第五节：读取无副作用 / 显式迁移）
- 数据完整性优先（ID 唯一、注册表与表内容一致）
"""
import csv
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, r"D:\MoE-AI\.workbuddy\qa")
from _common import (ENGINE, TABLES, Project, engine_on_path, file_fingerprint,  # noqa: E402
                     run_cli, tree_fingerprint)

engine_on_path()
from ledger import Ledger  # noqa: E402

STATE_HDR = ["ID", "对象", "境界", "伤势", "法宝", "灵石", "所在地",
             "人脉变化", "可见性", "最后更新章"]
BOM = b"\xef\xbb\xbf"


class LedgerBase(unittest.TestCase):
    def tmpdir(self):
        d = tempfile.mkdtemp(prefix="qa_d04b_")
        self.addCleanup(shutil.rmtree, d, True)
        return d

    def write_table(self, d, name, header, rows):
        fp = os.path.join(d, name + ".csv")
        with open(fp, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            for r in rows:
                w.writerow(r)
        return fp

    def old_character_table(self, d):
        """模拟旧项目：character 表无 ID 列。"""
        return self.write_table(d, "character",
                                ["姓名", "席位等级", "可见性"],
                                [["叶尘", "主角", "known"]])


# ---------------------------------------------------------------- 17
class T17LoadCreatesFile(LedgerBase):
    """17. Ledger.load() 对不存在的表 → 不应创建文件（读动作写盘属副作用）。"""

    def test_load_missing_table_does_not_write(self):
        d = self.tmpdir()
        led = Ledger(d)
        before = sorted(os.listdir(d))
        led.load("cp")
        after = sorted(os.listdir(d))
        self.assertEqual(before, after,
                         "load() 为不存在的表创建了文件（读动作产生写副作用）：%s" % (
                             set(after) - set(before),))


# ---------------------------------------------------------------- 18
class T18LedgerDirSideEffect(LedgerBase):
    """18. Ledger(不存在目录) → 不应静默 makedirs（误传路径会造出空结构）。"""

    def test_constructor_does_not_create_dir(self):
        d = self.tmpdir()
        target = os.path.join(d, "不存在的", "04_台账")
        with self.assertRaises(FileNotFoundError):
            Ledger(target)
        self.assertFalse(os.path.exists(target),
                         "Ledger(dir) 静默创建了目录，误传路径不会被发现：%s" % target)


# ---------------------------------------------------------------- 19 / 20
class T19AppendUnknownField(LedgerBase):
    """19. append 未知字段 → stderr 告警（且不写入该字段）。"""

    def test_unknown_field_warns_on_stderr(self):
        code = (
            "import sys; sys.path.insert(0, %r)\n"
            "from ledger import Ledger\n"
            "Ledger(%r).append('state', {'对象':'叶尘','拼错字段':'X'})\n"
        ) % (ENGINE, self.tmpdir())
        rc, so, se = run_py_wrapper(code)
        self.assertEqual(rc, 0, se)
        self.assertIn("无字段", se, "未知字段未告警到 stderr：%r" % se)
        self.assertIn("拼错字段", se)


class T20AppendStrict(LedgerBase):
    """20. append(strict=True) → 抛错而非静默丢弃。"""

    def test_strict_raises(self):
        d = self.tmpdir()
        led = Ledger(d)
        led.strict = True
        with self.assertRaises(ValueError):
            led.append("state", {"对象": "叶尘", "拼错字段": "X"})

    def test_strict_switch_reachable_from_cli(self):
        """strict 不能是只在测试里手动设置的死开关，CLI 必须可达。"""
        d = self.tmpdir()
        args = ["--ledger-dir", d, "--table", "state",
                "--row", '{"对象":"叶尘","拼错字段":"X"}']
        rc, so, se = run_cli("ledger.py", args + ["--strict"])
        self.assertNotEqual(rc, 0, "strict 模式遇到未知字段应拒绝写入")
        self.assertIn("无字段", so + se)
        fp = os.path.join(d, "state.csv")
        self.assertFalse(os.path.exists(fp), "strict 拒绝后不应落盘")

    def test_append_cli_warns_and_writes_known_fields(self):
        """非 strict 走警示+丢弃，且 CLI 能真正追加已知字段。"""
        d = self.tmpdir()
        rc, so, se = run_cli("ledger.py", [
            "--ledger-dir", d, "--table", "state",
            "--row", '{"对象":"叶尘","境界":"淬骨","拼错字段":"X"}'])
        self.assertEqual(rc, 0, se)
        self.assertIn("无字段", so + se, "未知字段必须显式告警，不能静默丢弃")
        with open(os.path.join(d, "state.csv"), encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["对象"], "叶尘")
        self.assertEqual(rows[0]["境界"], "淬骨")
        self.assertNotIn("拼错字段", rows[0])


# ---------------------------------------------------------------- 21
class T21BomHandling(LedgerBase):
    """21. BOM：连续 append 不得在文件中段出现 BOM；读回首字段不得夹带 BOM。"""

    def test_no_mid_file_bom(self):
        d = self.tmpdir()
        led = Ledger(d)
        led.append("state", {"对象": "叶尘", "境界": "淬骨", "所在地": "青石镇", "最后更新章": "8"})
        led.append("state", {"对象": "叶孤鸿", "境界": "金丹", "所在地": "落霞谷", "最后更新章": "9"})
        fp = os.path.join(d, "state.csv")
        with open(fp, "rb") as f:
            raw = f.read()
        positions = [i for i in range(len(raw)) if raw[i:i + 3] == BOM]
        self.assertEqual(positions, [0], "BOM 出现在非文件头位置：%s" % positions)
        with open(fp, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 2)
        self.assertEqual(list(rows[0].keys())[0], "ID", "表头首字段夹带 BOM：%r" % list(rows[0].keys())[0])
        self.assertEqual(rows[0]["对象"], "叶尘", "首字段夹带 BOM：%r" % rows[0]["对象"])
        self.assertTrue(rows[0]["ID"].startswith("CHR-"))


# ---------------------------------------------------------------- 22
class T22UpdateRowMiss(LedgerBase):
    """22. update_row 键不存在 → 返回 False 且不改文件（指纹必须一致）。"""

    def test_miss_returns_false_and_keeps_file(self):
        d = self.tmpdir()
        fp = self.old_character_table(d)
        led = Ledger(d)
        before = file_fingerprint(fp)
        hit = led.update_row("character", "姓名", "查无此人", {"席位等级": "配角"})
        self.assertFalse(hit)
        self.assertEqual(before, file_fingerprint(fp), "未命中却改写了文件")


# ---------------------------------------------------------------- 23
class T23UpdateRowHit(LedgerBase):
    """23. update_row 命中 → 写入后 ID 列不得为空/丢失；且不得产生未注册 ID。"""

    def test_hit_keeps_id_column(self):
        d = self.tmpdir()
        self.write_table(d, "state", STATE_HDR,
                         [["CHR-0001", "叶尘", "淬骨", "", "", "", "青石镇", "", "known", "8"]])
        led = Ledger(d)
        self.assertTrue(led.update_row("state", "对象", "叶尘", {"最后更新章": "9"}))
        with open(os.path.join(d, "state.csv"), encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(rows[0]["ID"], "CHR-0001", "更新后 ID 丢失/为空：%r" % rows[0])
        self.assertEqual(rows[0]["最后更新章"], "9")

    def test_persisted_id_must_be_registered(self):
        """旧表经 update_row 后 ID 落盘，但 id_map 未注册 → 后续 append 会重复发号。"""
        d = self.tmpdir()
        self.old_character_table(d)
        led = Ledger(d)
        led.update_row("character", "姓名", "叶尘", {"席位等级": "主角"})
        with open(os.path.join(d, "character.csv"), encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        ids = [r.get("ID") for r in rows]
        self.assertTrue(all(ids), "ID 列被写成空：%r" % rows)
        idmap = os.path.join(d, "id_map.csv")
        self.assertTrue(os.path.exists(idmap),
                        "台账已落盘 ID %s，但 id_map.csv 不存在（注册表与表内容不一致）" % ids)

    def test_no_id_collision_after_update_then_append(self):
        d = self.tmpdir()
        self.old_character_table(d)
        led = Ledger(d)
        led.update_row("character", "姓名", "叶尘", {"席位等级": "主角"})
        led.append("character", {"姓名": "沈铁山", "席位等级": "配角", "可见性": "known"})
        with open(os.path.join(d, "character.csv"), encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        ids = [r["ID"] for r in rows]
        self.assertEqual(len(ids), len(set(ids)),
                         "同一 ID 分配给不同实体（数据完整性破坏）：%s" % rows)


# ---------------------------------------------------------------- 24
class T24MigrateDryRun(LedgerBase):
    """24. migrate_ids.py --dry-run → 台账与目录指纹不变。"""

    def test_dry_run_keeps_fingerprint(self):
        d = self.tmpdir()
        self.old_character_table(d)
        before = tree_fingerprint(d)
        rc, so, se = run_cli("migrate_ids.py", ["--ledger-dir", d, "--dry-run"])
        self.assertEqual(rc, 0, so + se)
        self.assertIn("干跑", so)
        self.assertEqual(before, tree_fingerprint(d),
                         "dry-run 改动了目录：新增 %s" % (
                             set(tree_fingerprint(d)) - set(before),))


# ---------------------------------------------------------------- 25
class T25OldTableMemoryId(LedgerBase):
    """25. 旧表无 ID 列 → load() 内存补 ID 且不落盘。"""

    def test_memory_id_not_persisted(self):
        d = self.tmpdir()
        fp = self.old_character_table(d)
        before = file_fingerprint(fp)
        rows = Ledger(d).load("character")
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["ID"].startswith("CHR-"), "未在内存补 ID：%r" % rows[0])
        self.assertEqual(before, file_fingerprint(fp), "load() 回写了表头/ID")
        self.assertFalse(os.path.exists(os.path.join(d, "id_map.csv")),
                         "load() 写入了 id_map.csv（读取副作用）")

    def test_in_process_ids_stable(self):
        """同一次运行内同一实体 ID 稳定（跨表一致的前提）。"""
        d = self.tmpdir()
        self.write_table(d, "character", ["姓名", "席位等级"], [["叶尘", "主角"]])
        self.write_table(d, "state", ["对象", "所在地"], [["叶尘", "青石镇"]])
        led = Ledger(d)
        a = led.load("character")[0]["ID"]
        b = led.load("character")[0]["ID"]
        c = led.load("state")[0]["ID"]
        self.assertEqual(a, b)
        self.assertEqual(a, c, "同名实体跨表未共享同一 ID：%s vs %s" % (a, c))


# ---------------------------------------------------------------- 26
class T26AppendRegistersId(LedgerBase):
    """26. append 后 id_map 注册；重复实体复用同一 ID。"""

    def test_append_registers_and_reuses(self):
        d = self.tmpdir()
        led = Ledger(d)
        led.append("state", {"对象": "叶尘", "境界": "淬骨"})
        idmap = os.path.join(d, "id_map.csv")
        self.assertTrue(os.path.exists(idmap), "append 未注册 id_map")
        first = led.load("state")[0]["ID"]
        with open(idmap, encoding="utf-8-sig", newline="") as f:
            names = [r.get("标准名") for r in csv.DictReader(f)]
        self.assertIn("叶尘", names, "id_map 未登记实体：%r" % names)
        led.append("state", {"对象": "叶尘", "境界": "金丹"})
        ids = [r["ID"] for r in led.load("state")]
        self.assertEqual(ids, [first, first], "重复实体未复用同一 ID：%s" % ids)


def run_py_wrapper(code):
    from _common import run_py
    return run_py(code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
