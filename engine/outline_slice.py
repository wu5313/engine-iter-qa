# -*- coding: utf-8 -*-
"""outline_slice.py — 从整册章卡中切出本章章纲（零第三方依赖）

解决的问题：章卡实际是「10 章一写」甚至整册一个文件（如第1-80章，16909 字）。
若整份传给流水线，会产生三处失真：
- 路由扫全文 → 命中其他章的关键词，激活与本章无关的专家
- 上下文包注入全部章纲 → 严重超预算，且大部分与本章无关
- 出场人物解析 → 取到第一处「出场人物：」，可能是第 1 章的

结论：**写作粒度（10 章一写）与引入粒度（每章一份）是两件事**。
本模块只管引入：按章号切出本章块，写作方式不变。

支持格式：
    # 第 12 章 标题    ## 第 12 章 标题    ### 第 12 章 标题
    ### 第12章         **第 12 章** 标题
无「第 N 章」标记时视为单章文件，原样返回（如 `# 《书名》章卡`）。
"""
import re

CHAPTER_HEAD_RE = re.compile(
    r"^(?:#{1,4}\s*|\*\*\s*)?第\s*(\d+)\s*章[^\n]*$", re.M)


def slice_chapter(card_text, chapter_no):
    """切出第 chapter_no 章的内容块。

    返回 (text, status)：
    - status="sliced"    成功切出
    - status="single"    无章节标记，按单章文件原样返回
    - status="missing"   有章节标记但找不到该章（章卡尚未写到该章）
    """
    if not card_text or not card_text.strip():
        return "", "missing"
    marks = list(CHAPTER_HEAD_RE.finditer(card_text))
    if not marks:
        return card_text, "single"

    for i, m in enumerate(marks):
        if int(m.group(1)) != chapter_no:
            continue
        start = m.start()
        # 本章块到下一个章节标记为止；同一章的次级标记（如"### 第N章"重复）并入本章
        end = marks[i + 1].start() if i + 1 < len(marks) else len(card_text)
        return card_text[start:end].strip(), "sliced"
    return "", "missing"


def available_chapters(card_text):
    """返回章卡中已有的章号列表（升序）。"""
    if not card_text:
        return []
    return sorted({int(m.group(1)) for m in CHAPTER_HEAD_RE.finditer(card_text)})


def explain(status, chapter_no, card_path="", avail=None):
    """给用户看的说明文本。"""
    if status == "sliced":
        return ""
    if status == "single":
        return "章卡无「### 第 N 章」标记，按单章文件整体使用（%s）" % card_path
    if status == "missing":
        hint = ""
        if avail:
            hint = "；章卡现有章号 %d—%d" % (avail[0], avail[-1])
        return "章卡中找不到第 %d 章%s——请先补该章章卡，或确认章号是否正确" % (
            chapter_no, hint)
    return ""
