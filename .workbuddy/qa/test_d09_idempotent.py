# -*- coding: utf-8 -*-
"""D9 · 幂等与副作用（8 条，编号 11—18）

被审对象：D:\\Workbuddy\\写作库\\engine（严格只读）
所有 CLI 均传 --out / --ledger-dir 到临时目录；不写 engine/output。
运行：python -m unittest test_d09_idempotent -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (ENGINE, Project, TABLES, file_fingerprint, run_cli,
                     tree_fingerprint, engine_on_path)

engine_on_path()
from ledger import Ledger            # noqa: E402
from ledger_sync import plan_updates, apply_updates  # noqa: E402
from id_registry import IDRegistry   # noqa: E402

REPORT_NAME = "report_C008.md"


def _mtime_ns(path):
    return os.stat(path).st_mtime_ns


def _normalize(text, replacements):
    for old, new in replacements:
        text = text.replace(old, new)
        text = text.replace(old.replace("\\", "/"), new)
    return text


class D09Idempotent(unittest.TestCase):
    def setUp(self):
        self.p = Project("幂等测试")

    def tearDown(self):
        self.p.cleanup()

    # ---- 11. 同一 CLI 连跑两次报告内容一致（仅路径行可不同）----
    def test_11_report_repeatable(self):
        body = self.p.chapter("叶尘出关，与叶孤鸿对峙。三年之后青云剑宗。仿佛世界都变了模样。")
        outline = self.p.write(os.path.join(self.p.dir, "outline.md"),
                               "# 第 8 章\n⑧ 出场人物：叶尘\n")
        outs, texts = [], []
        for i in (1, 2):
            out = self.p.out("out%d" % i)
            outs.append(out)
            rc, so, se = run_cli("run_pipeline.py", [
                "--chapter", body, "--outline", outline, "--chapter-no", "8",
                "--ledger-dir", self.p.ledger, "--out", out], timeout=120)
            self.assertIn(rc, (0, 2), "流水线异常退出 rc=%s\n%s" % (rc, se))
            rp = os.path.join(out, REPORT_NAME)
            self.assertTrue(os.path.exists(rp), "未生成报告 %s" % rp)
            with open(rp, encoding="utf-8") as f:
                texts.append(f.read())
        rep = [(o, "<OUT>") for o in outs]
        rep.append((self.p.dir, "<TMP>"))
        a, b = (_normalize(t, rep) for t in texts)
        self.assertEqual(a, b,
                         "【缺陷】同一输入两次运行报告不一致（已归一化输出路径）：\n%s\n---\n%s"
                         % (a[:600], b[:600]))

    # ---- 12. Ledger.load() 对已存在表不改 mtime / hash ----
    def test_12_load_no_mtime_no_hash(self):
        fp = os.path.join(self.p.ledger, "character.csv")
        before = (_mtime_ns(fp), file_fingerprint(fp))
        led = Ledger(self.p.ledger)
        for name in TABLES:
            led.load(name)
        after = (_mtime_ns(fp), file_fingerprint(fp))
        self.assertEqual(before, after,
                         "【缺陷】Ledger.load() 读取已存在台账改变了 mtime 或内容：%s → %s"
                         % (before, after))

    # ---- 13. ledger_sync 默认干跑不改台账 ----
    def test_13_ledger_sync_dry_run(self):
        body = self.p.chapter("叶尘出关，左臂旧伤摩挲玉佩，与叶孤鸿对峙。")
        led = Ledger(self.p.ledger)
        # 13a 进程内：plan_updates 是纯计算
        before = tree_fingerprint(self.p.ledger)
        with open(body, encoding="utf-8") as f:
            body_text = f.read()
        changes = plan_updates(led, body_text, 9)
        self.assertGreater(len(changes), 0, "夹具应能产生待回写项")
        self.assertEqual(before, tree_fingerprint(self.p.ledger),
                         "【缺陷】plan_updates 计算过程中写盘")
        # 13b CLI 默认（无 --apply）不改台账
        rc, so, se = run_cli("ledger_sync.py", [
            "--chapter", body, "--ledger-dir", self.p.ledger, "--chapter-no", "9"],
            timeout=60)
        self.assertEqual(rc, 0, "干跑应正常退出，rc=%s\n%s" % (rc, se))
        self.assertIn("干跑", so, "干跑应给出明确提示")
        self.assertEqual(before, tree_fingerprint(self.p.ledger),
                         "【缺陷】ledger_sync.py 默认干跑仍回写了台账")

    # ---- 14. 有 critical 时 apply_updates 不回写 ----
    def test_14_critical_blocks_writeback(self):
        body = self.p.chapter("叶尘出关，左臂旧伤摩挲玉佩，与叶孤鸿对峙。")
        led = Ledger(self.p.ledger)
        with open(body, encoding="utf-8") as f:
            text = f.read()
        self.assertGreater(len(plan_updates(led, text, 9, has_critical=False)), 0,
                           "夹具在无 critical 时应产生回写项（对照基线）")
        blocked = plan_updates(led, text, 9, has_critical=True)
        self.assertEqual(blocked, [],
                         "【缺陷】has_critical=True 仍产生回写项：%s" % blocked)
        before = tree_fingerprint(self.p.ledger)
        applied, rejected, why = apply_updates(led, blocked)
        self.assertEqual((applied, rejected), (0, 0))
        self.assertEqual(before, tree_fingerprint(self.p.ledger),
                         "【缺陷】critical 拦截后 apply_updates 仍写盘")

    # ---- 15. version_tool rollback 前自动备份 ----
    def test_15_rollback_auto_backup(self):
        fp = self.p.write(os.path.join(self.p.dir, "versioned.txt"), "ORIGINAL")
        rc, so, se = run_cli("version_tool.py", ["snapshot", "--file", fp,
                                                 "--label", "初版"], timeout=60)
        self.assertEqual(rc, 0, "快照失败：%s" % se)
        with open(fp, "w", encoding="utf-8") as f:
            f.write("MODIFIED")
        rc, so, se = run_cli("version_tool.py", ["rollback", "--file", fp,
                                                 "--to", "001"], timeout=60)
        self.assertEqual(rc, 0, "回退失败：%s" % se)
        with open(fp, encoding="utf-8") as f:
            restored = f.read()
        self.assertEqual(restored, "ORIGINAL",
                         "回退后正文应恢复为初版")
        vdir = os.path.join(self.p.dir, ".versions", "versioned.txt")
        self.assertTrue(os.path.isdir(vdir), "版本目录不存在")
        backed = []
        for fn in sorted(os.listdir(vdir)):
            with open(os.path.join(vdir, fn), encoding="utf-8") as f:
                backed.append((fn, f.read()))
        self.assertTrue(any("回退前自动备份" in fn and content == "MODIFIED"
                            for fn, content in backed),
                        "【缺陷】rollback 未把回退前状态自动存为快照：%s" % backed)

    # ---- 16. alias_miner 干跑不改台账 ----
    def test_16_alias_miner_dry_run(self):
        reg = IDRegistry(self.p.ledger)
        reg.add("人物", "叶尘", first_chapter=1)
        f = os.path.join(self.p.body_dir, "第0008章_别名.md")
        self.p.write(f, "叶尘，人称小叶子，走进山门。\n小叶子拔剑。\n")
        before = tree_fingerprint(self.p.ledger)
        rc, so, se = run_cli("alias_miner.py", [
            "--body-dir", self.p.body_dir, "--ledger-dir", self.p.ledger], timeout=60)
        self.assertEqual(rc, 0, "干跑应正常退出，rc=%s\n%s" % (rc, se))
        self.assertIn("未写入", so, "干跑应给出明确提示")
        self.assertEqual(before, tree_fingerprint(self.p.ledger),
                         "【缺陷】alias_miner 干跑仍修改了 id_map / 台账")

    # ---- 17. naming_tool 重复 apply 幂等 ----
    def test_17_naming_tool_apply_idempotent(self):
        f = os.path.join(self.p.body_dir, "第0009章_专名.md")
        self.p.write(f, "# 第 9 章\n少年叫沈铁山。少年叫沈铁山。孩子叫柳三丰。孩子叫柳三丰。\n")
        nf = os.path.join(self.p.ledger, "naming.csv")
        args = ["--body-dir", self.p.body_dir, "--ledger-dir", self.p.ledger, "--apply"]
        rc1, so1, se1 = run_cli("naming_tool.py", args, timeout=60)
        self.assertEqual(rc1, 0, "首次 apply 失败：%s" % se1)
        self.assertIn("已追加", so1, "首次 apply 应有候选写入：%s" % so1)
        fp1 = file_fingerprint(nf)
        rc2, so2, se2 = run_cli("naming_tool.py", args, timeout=60)
        self.assertEqual(rc2, 0, "二次 apply 失败：%s" % se2)
        fp2 = file_fingerprint(nf)
        self.assertEqual(fp1, fp2,
                         "【缺陷】naming_tool 重复 apply 不幂等：首次后 %s，二次后 %s；"
                         "疑似写入列与表头错位（naming_tool.py:283-289 用 LEDGER_FIELDS['naming']"
                         "含 ID 列，而实际 naming.csv 无 ID 列），导致正名写入禁用变体列、"
                         "load_known 永远读不到已登记名而反复追加"
                         % (fp1, fp2))
        # 附加证据：正名列不得出现重复
        with open(nf, encoding="utf-8-sig") as fh:
            names = [r.get("正名", "") for r in __import__("csv").DictReader(fh) if r.get("正名")]
        self.assertEqual(len(names), len(set(names)),
                         "【缺陷】naming.csv 出现重复正名：%s" % names)

    # ---- 18. migrate_ids --dry-run 指纹不变 ----
    def test_18_migrate_ids_dry_run(self):
        before = tree_fingerprint(self.p.ledger)
        rc, so, se = run_cli("migrate_ids.py", ["--ledger-dir", self.p.ledger,
                                               "--dry-run"], timeout=60)
        self.assertEqual(rc, 0, "干跑应正常退出，rc=%s\n%s" % (rc, se))
        self.assertIn("干跑", so, "干跑应给出明确提示")
        self.assertEqual(before, tree_fingerprint(self.p.ledger),
                         "【缺陷】migrate_ids.py --dry-run 仍改写了台账或 id_map")


if __name__ == "__main__":
    unittest.main()
