# -*- coding: utf-8 -*-
"""准备 mutmut 隔离工作区：把 engine 副本放进 qa 目录，测试与变异同根。"""
import os
import shutil

ROOT = r"D:\Workbuddy\写作库\.workbuddy\qa\_mutmut_workspace\qa"
SRC_ENGINE = r"D:\Workbuddy\写作库\engine"
SRC_QA = r"D:\Workbuddy\写作库\.workbuddy\qa"
ENGINE_COPY = os.path.join(ROOT, "engine")

shutil.rmtree(ROOT, ignore_errors=True)
shutil.copytree(SRC_QA, ROOT,
                ignore=shutil.ignore_patterns("_engine_backup*", "_mutmut_workspace", "__pycache__"))
shutil.rmtree(ENGINE_COPY, ignore_errors=True)
shutil.copytree(SRC_ENGINE, ENGINE_COPY)

common = os.path.join(ROOT, "_common.py")
text = open(common, encoding="utf-8").read()
old = 'ENGINE = r"D:\\Workbuddy\\写作库\\engine"'
assert old in text, "ENGINE 常量未找到"
text = text.replace(old, 'ENGINE = r"%s"' % ENGINE_COPY)
open(common, "w", encoding="utf-8").write(text)

setup = os.path.join(ROOT, "setup.cfg")
with open(setup, "w", encoding="utf-8") as f:
    f.write("[mutmut]\n")
    f.write("source_paths = engine\n")
    f.write("runner = python -m pytest -q\n")
    f.write("use_coverage = False\n")
print(ROOT)
