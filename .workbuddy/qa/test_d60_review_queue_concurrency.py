# -*- coding: utf-8 -*-
"""D60：审校工单并发写回归（探索性测试 X-1 的修复锁）。

背景：add()/transition() 是 read-modify-write，早期无跨进程锁；强制同步
起跑时 12 个进程各加一条，仅 1 条存活（实测丢 11 条）。本测试锁定修复：
多进程并发写同一 review_queue.csv 时，所有不同工单都必须存活，且幂等键仍生效。
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.path.join(_ROOT, "engine")
if _ENGINE not in sys.path:
    sys.path.insert(0, _ENGINE)

import review_queue  # noqa: E402

_WORKER = """
import sys
ENGINE, Q, GATE, TAG = sys.argv[1:5]
sys.path.insert(0, ENGINE)
import review_queue
while not os.path.exists(GATE):
    pass
review_queue.add(Q, {'severity': 'warning', 'title': '并发-' + TAG,
                     'detail': 'd' + TAG}, chapter_no=1)
"""
# 上面 worker 用到 os，单独补 import（避免在测试文件里拼反斜杠）
_WORKER = "import os\n" + _WORKER


class T60ReviewQueueConcurrency(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_d60_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.queue = os.path.join(self.tmp, "review_queue.csv")
        self.gate = os.path.join(self.tmp, "GO")
        self.worker = os.path.join(self.tmp, "worker.py")
        with open(self.worker, "w", encoding="utf-8") as f:
            f.write(_WORKER)
        review_queue.add(self.queue,
                         {"severity": "info", "title": "seed", "detail": ""},
                         chapter_no=0)

    def test_01_concurrent_adds_no_loss(self):
        n = 6
        procs = [subprocess.Popen(
            [sys.executable, self.worker, _ENGINE, self.queue, self.gate, str(i)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            for i in range(n)]
        with open(self.gate, "w", encoding="utf-8") as f:
            f.write("go")
        for p in procs:
            so, se = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0,
                             (se or b"").decode("utf-8", "replace"))
        titles = [r["title"] for r in review_queue._read(self.queue)]
        for i in range(n):
            self.assertIn("并发-%d" % i, titles)
        self.assertEqual(len(titles), n + 1, titles)

    def test_02_concurrent_same_finding_still_idempotent(self):
        n = 6
        procs = [subprocess.Popen(
            [sys.executable, self.worker, _ENGINE, self.queue, self.gate, "same"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            for _ in range(n)]
        with open(self.gate, "w", encoding="utf-8") as f:
            f.write("go")
        for p in procs:
            so, se = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0,
                             (se or b"").decode("utf-8", "replace"))
        titles = [r["title"] for r in review_queue._read(self.queue)]
        self.assertEqual(titles.count("并发-same"), 1, titles)


if __name__ == "__main__":
    unittest.main()
