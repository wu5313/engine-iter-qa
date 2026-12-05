# -*- coding: utf-8 -*-
"""D63：台账并发追加零丢失回归（探索性测试 X-7/X-8 的修复锁）。

背景：
- id_registry._ensure() 按进程缓存 _rows，锁内未重读 → 后写者用过期快照
  覆盖先写者登记（实测 16×10 追加只剩 40/160 条 id_map）。
- ledger.file_lock 在 Windows 用 msvcrt.LK_LOCK，16 路争用偶发 EDEADLK
  （Errno 36），整批 append 失败丢行。
本测试锁定修复：多进程并发追加同一张表，行与 ID 登记都不丢。
"""
import csv
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.path.join(_ROOT, "engine")
for _p in (_ENGINE, _QA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from _common import Project  # noqa: E402

_NL = chr(10)


class T63LedgerConcurrency(unittest.TestCase):
    def setUp(self):
        self.p = Project("并发台账回归")
        self.addCleanup(self.p.cleanup)
        self.worker = os.path.join(self.p.dir, "worker.py")
        src = [
            "import sys",
            "sys.path.insert(0, " + repr(_ENGINE) + ")",
            "from ledger import Ledger",
            "w = int(sys.argv[1])",
            "led = Ledger(" + repr(self.p.ledger) + ")",
            "for i in range(10):",
            "    led.append('state', {'对象': ('并发宽W%dR%d' % (w, i)),",
            "                         '境界': '淬骨', '可见性': 'known'})",
        ]
        with open(self.worker, "w", encoding="utf-8") as f:
            f.write(_NL.join(src))

    def _append(self, n_workers):
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        def run(w):
            return subprocess.run(
                [sys.executable, self.worker, str(w)],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", env=env, timeout=120)
        with ThreadPoolExecutor(max_workers=n_workers) as ex:
            return list(ex.map(run, range(n_workers)))

    def test_01_concurrent_append_no_lost_rows(self):
        fp = os.path.join(self.p.ledger, "state.csv")
        with open(fp, encoding="utf-8-sig", newline="") as f:
            base = len(list(csv.DictReader(f)))
        results = self._append(8)
        for i, r in enumerate(results):
            self.assertEqual(r.returncode, 0,
                             "worker %d 失败：%s" % (i, (r.stderr or "")[-500:]))
        with open(fp, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows) - base, 80, "并发追加不得丢行")

    def test_02_concurrent_registration_no_lost_ids(self):
        self._append(8)
        fp = os.path.join(self.p.ledger, "id_map.csv")
        self.assertTrue(os.path.isfile(fp))
        with open(fp, encoding="utf-8-sig", newline="") as f:
            names = [r.get("标准名", "") for r in csv.DictReader(f)
                     if r.get("标准名", "").startswith("并发宽W")]
        self.assertEqual(len(names), 80, "id_map 登记不得丢")
        self.assertEqual(len(set(names)), 80, "id_map 登记不得重复")


class T63UpdateRowConcurrency(unittest.TestCase):
    """update_row 与 append 共用写锁：并发时既不丢行也不覆盖更新。"""

    def setUp(self):
        self.p = Project("并发更新回归")
        self.addCleanup(self.p.cleanup)
        self.worker = os.path.join(self.p.dir, "rw_worker.py")
        src = [
            "import sys",
            "sys.path.insert(0, " + repr(_ENGINE) + ")",
            "from ledger import Ledger",
            "mode, tag = sys.argv[1], sys.argv[2]",
            "led = Ledger(" + repr(self.p.ledger) + ")",
            "if mode == 'append':",
            "    for i in range(8):",
            "        led.append('state', {'对象': ('U%dR%d' % (int(tag), i)),",
            "                             '境界': '淬骨', '可见性': 'known'})",
            "else:",
            "    for _ in range(8):",
            "        led.update_row('state', '对象', '基准人物', {'境界': tag})",
        ]
        with open(self.worker, "w", encoding="utf-8") as f:
            f.write(_NL.join(src))
        self.p.overwrite_table("state", ["对象", "境界", "可见性"],
                               [["基准人物", "初始", "known"]])

    def test_concurrent_update_and_append(self):
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        jobs = [("append", str(i)) for i in range(4)] + \
               [("update", "已更新") for _ in range(4)]
        def run(job):
            return subprocess.run(
                [sys.executable, self.worker, job[0], job[1]],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", env=env, timeout=120)
        with ThreadPoolExecutor(max_workers=8) as ex:
            results = list(ex.map(run, jobs))
        for i, r in enumerate(results):
            self.assertEqual(r.returncode, 0,
                             "worker %d 失败：%s" % (i, (r.stderr or "")[-500:]))
        with open(os.path.join(self.p.ledger, "state.csv"),
                  encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 33, "并发追加不得丢行")  # 1 基准 + 4×8
        base = [r for r in rows if r.get("对象") == "基准人物"]
        self.assertEqual(len(base), 1)
        self.assertEqual(base[0]["境界"], "已更新")


if __name__ == "__main__":
    unittest.main()
