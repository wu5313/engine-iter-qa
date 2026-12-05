# -*- coding: utf-8 -*-
"""测试脚手架公共件（只读被审仓库，全部产物落临时目录）

约定：
- ENGINE 只读；任何 CLI 都必须传 --out 到临时目录，禁止写 engine/output。
- 项目夹具一律从 demo/ledger 复制到临时目录，再改 project.json，绝不污染 demo。
- 所有子进程显式 UTF-8，避免 Windows 控制台编码干扰断言。
"""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile

# 变异测试通过 QA_ENGINE 指向 engine 临时副本；默认审原始目录。
ENGINE = os.environ.get("QA_ENGINE") or r"D:\MoE-AI\engine"
DEMO_LEDGER = os.path.join(ENGINE, "demo", "ledger")
DEMO_CHAPTER = os.path.join(ENGINE, "demo", "chapter.md")
DEMO_OUTLINE = os.path.join(ENGINE, "demo", "outline.md")
QA_ROOT = os.path.dirname(os.path.abspath(__file__))

TABLES = ["foreshadow", "state", "naming", "timeline",
          "character", "growth", "ensemble", "cp"]


def engine_on_path():
    if ENGINE not in sys.path:
        sys.path.insert(0, ENGINE)


class Project(object):
    """临时项目：8 张台账 + project.json + 正文/章卡目录"""

    def __init__(self, name="测试项目", with_tables=True, source=None):
        self.dir = tempfile.mkdtemp(prefix="qa_proj_")
        self.ledger = os.path.join(self.dir, "04_台账")
        os.makedirs(self.ledger, exist_ok=True)
        self.body_dir = os.path.join(self.dir, "03_正文")
        os.makedirs(self.body_dir, exist_ok=True)
        if with_tables:
            src = source or DEMO_LEDGER
            for t in TABLES:
                fp = os.path.join(src, t + ".csv")
                if os.path.exists(fp):
                    shutil.copy(fp, os.path.join(self.ledger, os.path.basename(fp)))
        self.write_json(os.path.join(self.ledger, "project.json"), {"name": name})
        self.write_json(os.path.join(self.dir, "project.json"), {"name": name})

    # ---- io ----
    @staticmethod
    def write(path, text, encoding="utf-8"):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding=encoding, newline="") as f:
            f.write(text)
        return path

    @staticmethod
    def write_json(path, obj):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        return path

    @staticmethod
    def read(path, encoding="utf-8"):
        with open(path, encoding=encoding) as f:
            return f.read()

    def chapter(self, text, name="第0008章.md"):
        return self.write(os.path.join(self.body_dir, name), text)

    def card(self, text, name="章卡.md"):
        return self.write(os.path.join(self.dir, "03_章卡_" + name), text)

    def table_rows(self, name):
        fp = os.path.join(self.ledger, name + ".csv")
        if not os.path.exists(fp):
            return []
        with open(fp, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    def overwrite_table(self, name, header, rows):
        fp = os.path.join(self.ledger, name + ".csv")
        with open(fp, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            for r in rows:
                w.writerow(r)
        return fp

    def out(self, sub="out"):
        p = os.path.join(self.dir, sub)
        os.makedirs(p, exist_ok=True)
        return p

    def cleanup(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def run_cli(script, args, timeout=180, env_extra=None, cwd=ENGINE):
    """执行 engine 脚本；返回 (returncode, stdout, stderr)。"""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if env_extra:
        env.update(env_extra)
    cp = subprocess.run(
        [sys.executable, os.path.join(ENGINE, script)] + [str(a) for a in args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, cwd=cwd, timeout=timeout)
    return cp.returncode, cp.stdout, cp.stderr


def run_py(code, timeout=180, env_extra=None):
    """在 engine 目录执行一段内联 Python（用于直接调库）。"""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if env_extra:
        env.update(env_extra)
    cp = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                        encoding="utf-8", errors="replace", env=env, cwd=ENGINE,
                        timeout=timeout)
    return cp.returncode, cp.stdout, cp.stderr


def walk_files(root, exts=(".md", ".csv", ".json", ".txt")):
    out = []
    for base, _dirs, files in os.walk(root):
        for fn in files:
            if fn.lower().endswith(exts):
                out.append(os.path.join(base, fn))
    return out


def grep_text(root, needles, exts=(".md", ".csv", ".json", ".txt")):
    """在 root 下所有文本文件中找 needles，返回 [(needle, path, 行号)]。"""
    hits = []
    for fp in walk_files(root, exts):
        try:
            with open(fp, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            for nd in needles:
                if nd and nd in line:
                    hits.append((nd, fp, i))
    return hits


def file_fingerprint(path):
    """内容指纹，用于判定“读动作是否写盘”。"""
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return (os.path.getsize(path), h.hexdigest())


def tree_fingerprint(root):
    out = {}
    for base, _d, files in os.walk(root):
        for fn in sorted(files):
            fp = os.path.join(base, fn)
            try:
                out[os.path.relpath(fp, root)] = file_fingerprint(fp)
            except OSError:
                out[os.path.relpath(fp, root)] = None
    return out
