# -*- coding: utf-8 -*-
"""C103-ITER 离线安全用例（P1-6）：密钥正则 / URL scheme / subprocess 注入 / 畸形 JSON。

全部离线、零第三方依赖、不调用模型；运行：python -m pytest qa_security.py -q。
"""
from __future__ import unicode_literals

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import safe_url
import token_length_guide as tlg

SK_RE = re.compile(r"sk-[A-Za-z0-9_-]{16,}")
B64_RE = re.compile(
    r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{32,}={0,2}(?![A-Za-z0-9+/=])")
HEX_RE = re.compile(r"^[0-9a-fA-F]+$")
KV_RE = re.compile(
    r"(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*"
    r"[\"']([A-Za-z0-9+/=_-]{20,})[\"']")
SKIP_DIRS = {"__pycache__", ".git", "output", "_c071_runtime",
             "_c083_runtime", "_c084_runtime"}
SCAN_EXTS = {".py", ".json", ".md", ".txt", ".ini", ".yml", ".yaml",
             ".cfg", ".csv"}


def _looks_like_secret(token):
    """剔除 SHA256 十六进制串与路径/枚举文本等合法长串误报。"""
    if HEX_RE.match(token) or token.isdigit():
        return False
    if not (re.search(r"[a-z]", token) and re.search(r"[A-Z]", token)
            and re.search(r"\d", token)):
        return False
    if not any(c in token for c in "+/="):
        return False
    if token.count("/") > 2:
        return False
    return True


def scan_secrets(root):
    """扫描仓库文本文件中的 sk-* 与疑似长 base64 密钥，返回 (相对路径, 行号, 类型, 片段)。"""
    hits = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            if os.path.splitext(name)[1].lower() not in SCAN_EXTS:
                continue
            fp = os.path.join(dirpath, name)
            try:
                with io.open(fp, encoding="utf-8", errors="ignore") as f:
                    lines = f.read().splitlines()
            except OSError:
                continue
            rel = os.path.relpath(fp, root)
            for lineno, line in enumerate(lines, 1):
                for m in SK_RE.finditer(line):
                    hits.append((rel, lineno, "sk", m.group(0)[:60]))
                for m in B64_RE.finditer(line):
                    if _looks_like_secret(m.group(0)):
                        hits.append((rel, lineno, "base64", m.group(0)[:60]))
                for m in KV_RE.finditer(line):
                    if _looks_like_secret(m.group(2)):
                        hits.append((rel, lineno, "key-value", m.group(2)[:60]))
    return hits


class _FakeResponse(object):
    def __init__(self, raw):
        self._raw = raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self._raw


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_security_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_repo_secret_scan_clean_and_falsifiable(self):
        self.assertEqual(scan_secrets(HERE), [])
        # 反证：同样规则必须能抓到注入的假密钥，避免空转断言。
        with io.open(os.path.join(self.tmp, "fake.py"), "w",
                     encoding="utf-8") as f:
            f.write('key = "' + "sk-" + "A" * 40 + '"\n')
            f.write('blob = "Ab3d+' + "x" * 48 + '"\n')
        hits = scan_secrets(self.tmp)
        self.assertEqual({h[2] for h in hits}, {"sk", "base64"})

    def test_02_safe_urlopen_rejects_file_custom_scheme_and_evil_host(self):
        with self.assertRaises(safe_url.UnsafeURLError) as e:
            safe_url.safe_urlopen("file:///etc/passwd")
        self.assertIn("file", str(e.exception))
        # 即便显式放行 file，也必须硬拒绝。
        with self.assertRaises(safe_url.UnsafeURLError):
            safe_url.safe_urlopen("file:///etc/passwd",
                                  allowed_schemes=("file", "http"))
        with self.assertRaises(safe_url.UnsafeURLError):
            safe_url.safe_urlopen("myproto://internal/path")
        with self.assertRaises(safe_url.UnsafeURLError) as e2:
            safe_url.safe_urlopen("http://evil.example/v1",
                                  allowed_hosts=("127.0.0.1", "localhost"))
        self.assertIn("host 不在白名单", str(e2.exception))
        with self.assertRaises(safe_url.UnsafeURLError):
            safe_url.safe_urlopen("http://user:pwd@127.0.0.1/v1")

    def test_03_subprocess_chapter_injection_has_no_side_effect(self):
        sentinel = os.path.join(self.tmp, "injected.txt")
        bad_chapter = "chapter.md; echo pwned > \"%s\"" % sentinel
        cmd = [sys.executable, os.path.join(HERE, "run_pipeline.py"),
               "--chapter", bad_chapter,
               "--ledger-dir", self.tmp, "--out", self.tmp]
        proc = subprocess.run(cmd, cwd=HERE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, universal_newlines=True,
                              timeout=60)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("正文路径不存在", proc.stdout)
        self.assertFalse(os.path.exists(sentinel))
        # 反证：同一 payload 在 shell=True 下确实会写文件，说明断言非空洞。
        vulnerable = os.path.join(self.tmp, "vulnerable.txt")
        subprocess.run([sys.executable, "-c",
                        "import subprocess,sys; subprocess.run(sys.argv[1], shell=True)",
                        "echo pwned > \"%s\"" % vulnerable],
                       cwd=self.tmp, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=60)
        self.assertTrue(os.path.exists(vulnerable))

    def test_04_malformed_json_and_unsafe_url_fail_closed(self):
        with mock.patch.object(safe_url, "safe_urlopen",
                               return_value=_FakeResponse(b"<html>not json</html>")):
            with self.assertRaises(tlg.GuideError) as e:
                tlg._post_json("http://127.0.0.1/v1", {"a": 1}, 1)
        self.assertIn("非法 JSON", str(e.exception))
        with mock.patch.object(safe_url, "safe_urlopen",
                               return_value=_FakeResponse(b'{"ok": true}')):
            self.assertEqual(tlg._post_json("http://127.0.0.1/v1", {}, 1),
                             {"ok": True})
        with self.assertRaises(tlg.GuideError) as e2:
            tlg._post_json("file:///etc/passwd", {}, 1)
        self.assertIn("scheme", str(e2.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
