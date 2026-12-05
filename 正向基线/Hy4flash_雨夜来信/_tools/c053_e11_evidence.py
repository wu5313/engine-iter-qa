# -*- coding: utf-8 -*-
r"""C053：E11 升基线前置证据采集（只读审计，零依赖，不改配置/基线/台账）。

运行前冻结口径（不得事后调整）：
1. 证据分三类，互不冒充：
   A. 真实语料失败面：在人类完本正文上按 E11 当前规则层复算 e11_2
      （场景切换标记 >=2 且感官锚点 =0）。这是「若由引擎生成会报警」的
      counterfactual 失败面，不是引擎实际事故，不能单独充作「真实事故」。
   B. 真实项目事故：在已有章卡 + 已有生成正文上核对场景预算承诺
      （感官锚点 N）与实际正文锚点数；承诺 >0 而实际 =0 记为可复现事故。
   C. 状态机类证据：前置/后置/禁止状态必须有真实 scenes.json 才能采集；
      无文件即判「不可采集」，不得用合成场景冒充。
2. 词表与阈值逐字复用 experts.E11 的 TRANSITION_MARKERS / SENSORY 与
   symbolic.PLACE_SUFFIX；不重算、不放宽、不新增规则。
3. 可复现性：每条命中带正文 sha256；全量命中列表再算一个集合 hash。
   连续章失败面统计按 C043 同一章序与 hash 去重口径。
4. 覆盖判定：E5 只查名词表外专名/禁用变体，不查环境锚点；E7 仅在语义
   prompt 中提到场景切换与锚点，属语义且受路由门控。二者均记作「部分覆盖」，
   不记为「完全覆盖」，也不把部分覆盖宣称为未覆盖。
5. 本脚本只读源文件，只写 _data/compare 下的 JSON/MD 产物；不写语料、
   不改台账、不改 config、不改 baseline_experts。
"""
from __future__ import unicode_literals

import hashlib
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(BASE))
ENGINE = os.path.join(ROOT, "engine")
if ENGINE not in sys.path:
    sys.path.insert(0, ENGINE)

import experts  # noqa: E402
import symbolic  # noqa: E402

# C053 历史词表快照（C054 修复前口径）。C054 起引擎 SENSORY 会收窄，
# 但本脚本必须永久用修复前词表重算，保证零命中结论可复现、不被事后改写。
SENSORY_C053 = ("看见", "望见", "听见", "嗅到", "闻到", "摸到", "触到", "冷", "热",
                "潮湿", "干燥", "光", "暗", "声", "味", "风", "雨", "尘", "火")
TRANSITION_C053 = ("离开", "来到", "进入", "走出", "回到", "穿过", "抵达",
                   "转过", "另一侧", "片刻后", "与此同时")

DESKTOP = r"C:\Users\wumeng\Desktop"
SOURCES = [
    ("绝世武神", r"D:\Workbuddy\写作库\原著小说\绝世武神.md", "玄幻"),
    ("大奉打更人", os.path.join(DESKTOP, "大奉打更人.txt"), "玄幻"),
    ("斗破苍穹", os.path.join(DESKTOP, "斗破苍穹.txt"), "玄幻"),
]
LEDGER = os.path.join(BASE, "04_台账")
CARDS = os.path.join(BASE, "_data", "cards")
BODIES = os.path.join(BASE, "_data", "generated", "hy4_blind")
OUT_JSON = os.path.join(BASE, "_data", "compare", "c053_e11_evidence.json")
OUT_MD = os.path.join(BASE, "_data", "compare", "c053_e11_evidence.md")

CHAPTER_RE = re.compile(
    r"^[ \t]*#{0,6}[ \t]*第\s*([\d〇零一二三四五六七八九十百千两]+)\s*章[ \t]*(.*)$",
    re.M)
WS_RE = re.compile(r"\s+")
WATERMARK_RE = re.compile(r"(友情提醒|请阅读正版|请收藏|手机阅读)")
PLACE_RE = re.compile(r"([\u4e00-\u9fa5]{2,8}?(?:%s))" % symbolic.PLACE_SUFFIX)
SCENE_BUDGET_RE = re.compile(r"动作锚点\s*(\d+).*?对白\s*(\d+)\s*轮.*?感官\s*(\d+)")
SCENE_LINE_RE = re.compile(r"^(.*?场景预算v3.*?)$", re.M)


def load_text(fp):
    with open(fp, "rb") as f:
        raw = f.read()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("gb18030")


def norm(body):
    return WS_RE.sub("", body)


def digest(body):
    return hashlib.sha256(norm(body).encode("utf-8")).hexdigest()


def chapters(text):
    """与 C043 canonical 同口径：章序保留、hash 去重、水印剔除。"""
    marks = list(CHAPTER_RE.finditer(text))
    out, seen = [], set()
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = text[m.end():end]
        d = digest(body)
        if len(norm(body)) < 80 and WATERMARK_RE.search(body):
            continue
        if d in seen:
            continue
        seen.add(d)
        out.append({"chapter": experts.cn_num(m.group(1)), "title": m.group(2).strip(),
                    "body": body, "digest": d})
    return out


def scan(body, known_places=None):
    # 只用 C053 冻结词表，禁止读引擎现值——否则历史证据会被后续修复追溯改写。
    switches = sum(body.count(m) for m in TRANSITION_C053)
    sensory = sum(body.count(m) for m in SENSORY_C053)
    places = sorted(set(p for p in PLACE_RE.findall(body or "") if len(p) >= 3))
    novel = sorted(set(p for p in places if known_places and p not in known_places))
    return {"switches": switches, "sensory": sensory,
            "e11_2_hit": switches >= 2 and sensory == 0,
            "place_candidates": places, "unregistered_places": novel}


def excerpt(body, marker):
    i = body.find(marker)
    if i < 0:
        i = 0
    return body[max(0, i - 40):i + 100].replace("\n", " ")


def naming_places(fp):
    import csv
    out = set()
    if not os.path.isfile(fp):
        return out
    with io.open(fp, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            cat = str(row.get("类别", "") or row.get("类型", "") or "")
            if any(k in cat for k in ("地点", "地名", "场景", "地图")):
                nm = str(row.get("正名", "") or row.get("名称", "") or "").strip()
                if nm:
                    out.add(nm)
    return out


def card_promises(card_text):
    m = SCENE_LINE_RE.search(card_text)
    line = m.group(1) if m else ""
    scenes = re.findall(r"场景(\d+)：(.*?)(?=场景\d+：|$)", line)
    promised = {"action": 0, "dialogue": 0, "sensory": 0, "scenes": len(scenes)}
    for _, spec in scenes:
        hit = SCENE_BUDGET_RE.search(spec)
        if hit:
            promised["action"] += int(hit.group(1))
            promised["dialogue"] += int(hit.group(2))
            promised["sensory"] += int(hit.group(3))
    return promised


def e5_findings(body):
    """真实台账下的 E5 规则层命中数，用于覆盖重叠判定（只读）。"""
    try:
        from ledger import Ledger
        cfg = json.load(io.open(os.path.join(ENGINE, "config.json"), encoding="utf-8-sig"))
        led = Ledger(LEDGER)
        e = experts.E5Naming(cfg, led, None)
        return len(e.run({"body": body, "chapter_no": 0}))
    except Exception as ex:
        return -1  # 不静默：报告里会显示 -1 并说明


def find_scene_docs():
    found = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__")]
        for fn in filenames:
            if "scenes" in fn.lower() and fn.lower().endswith(".json"):
                found.append(os.path.join(dirpath, fn))
    return found


def human_audit(known_places):
    out = []
    for label, fp, genre in SOURCES:
        if not os.path.isfile(fp):
            raise SystemExit("[fail-closed] 语料缺失：%s" % fp)
        chs = chapters(load_text(fp))
        hits, run, max_run = [], 0, 0
        places_total = 0
        switches_ge2 = 0
        sensory_zero = 0
        sensory_values = []
        for c in chs:
            r = scan(c["body"], known_places)
            places_total += len(r["place_candidates"])
            switches_ge2 += 1 if r["switches"] >= 2 else 0
            sensory_zero += 1 if r["sensory"] == 0 else 0
            sensory_values.append(r["sensory"])
            if r["e11_2_hit"]:
                hits.append({"chapter": c["chapter"], "title": c["title"],
                             "digest": c["digest"], "switches": r["switches"],
                             "evidence": excerpt(c["body"], "离开")})
                run += 1
                max_run = max(max_run, run)
            else:
                run = 0
        keys = sorted("%s|%s|%s" % (label, x["chapter"], x["digest"]) for x in hits)
        out.append({
            "label": label, "genre": genre, "source": fp, "read_only": True,
            "chapters": len(chs), "e11_2_hits": len(hits),
            "hit_rate_pct": round(len(hits) * 100.0 / len(chs), 1) if chs else 0,
            "max_consecutive_hit_chapters": max_run,
            "switches_ge2_chapters": switches_ge2,
            "sensory_zero_chapters": sensory_zero,
            "sensory_min": min(sensory_values) if sensory_values else None,
            "sensory_median": sorted(sensory_values)[len(sensory_values) // 2] if sensory_values else None,
            "place_candidate_total": places_total,
            "repro_hash": hashlib.sha256("\n".join(keys).encode("utf-8")).hexdigest(),
            "sample_evidence": hits[:5],
        })
    return out


def project_audit(known_places):
    rows = []
    for n in range(1, 9):
        card_fp = os.path.join(CARDS, "第%02d章.md" % n)
        body_fp = os.path.join(BODIES, "第%02d章.md" % n)
        if not (os.path.isfile(card_fp) and os.path.isfile(body_fp)):
            continue
        card = load_text(card_fp)
        body = load_text(body_fp).split("\n\n## ")[-1]
        p = card_promises(card)
        r = scan(body, known_places)
        rows.append({
            "chapter": n, "promised": p, "actual_sensory": r["sensory"],
            "actual_switches": r["switches"],
            "promise_unfulfilled": p["sensory"] > 0 and r["sensory"] == 0,
            "e11_2_hit": r["e11_2_hit"],
            "unregistered_places": r["unregistered_places"],
            "e5_findings": e5_findings(body),
            "digest": digest(body),
            "evidence": excerpt(body, "看见") if r["sensory"] == 0 else "",
        })
    return rows


def main():
    known = naming_places(os.path.join(LEDGER, "naming.csv"))
    scene_docs = find_scene_docs()
    data = {
        "note": "C053 只读证据采集；口径见 c053_e11_evidence.py 文件头",
        "known_places": sorted(known),
        "human_corpus": human_audit(known),
        "real_project": project_audit(known),
        "state_machine": {
            "scenes_json_found": scene_docs,
            "collectable": bool(scene_docs),
            "note": "无真实 scenes.json 时 TR-1..TR-4 不可采集；合成场景不得冒充",
        },
    }
    data["totals"] = {
        "human_e11_2_hits": sum(x["e11_2_hits"] for x in data["human_corpus"]),
        "project_promise_unfulfilled": sum(
            1 for x in data["real_project"] if x["promise_unfulfilled"]),
        "project_e11_2_hits": sum(1 for x in data["real_project"] if x["e11_2_hit"]),
    }
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    lines = ["# C053 E11 升基线前置证据采集", "",
             "- 口径：只读；三类证据互不冒充；词表/阈值逐字复用 E11。",
             "- 已知地点：%s" % ("、".join(sorted(known)) or "无"), "",
             "## 一、真实语料失败面（counterfactual，不是引擎事故）", "",
             "| 作品 | 章数 | 切换≥2章 | 感官=0章 | E11-2 命中 | 最长连续 | 感官中位 | repro hash |",
             "|---|---:|---:|---:|---:|---:|---:|---|"]
    for x in data["human_corpus"]:
        lines.append("| %s | %d | %d | %d | %d | %d | %s | %s |" % (
            x["label"], x["chapters"], x["switches_ge2_chapters"],
            x["sensory_zero_chapters"], x["e11_2_hits"],
            x["max_consecutive_hit_chapters"], x["sensory_median"],
            x["repro_hash"][:12]))
    lines += ["", "## 二、真实项目事故（章卡承诺 vs 生成正文）", "",
              "| 章 | 承诺感官 | 实际感官 | 切换标记 | 承诺未兑现 | E11-2 | 表外地点 | E5 finding |",
              "|---:|---:|---:|---:|---|---|---|---:|"]
    for x in data["real_project"]:
        lines.append("| %d | %d | %d | %d | %s | %s | %s | %d |" % (
            x["chapter"], x["promised"]["sensory"], x["actual_sensory"],
            x["actual_switches"], "是" if x["promise_unfulfilled"] else "否",
            "是" if x["e11_2_hit"] else "否",
            "、".join(x["unregistered_places"]) or "—", x["e5_findings"]))
    lines += ["", "## 三、状态机类证据", "",
              "- 找到 scenes.json：%d" % len(scene_docs),
              "- 可采集：%s" % ("是" if scene_docs else "否（不得用合成场景冒充）"), "",
              "## 四、汇总", "",
              "- 人类语料 E11-2 命中：%d" % data["totals"]["human_e11_2_hits"],
              "- 真实项目章卡承诺未兑现：%d" % data["totals"]["project_promise_unfulfilled"],
              "- 真实项目 E11-2 命中：%d" % data["totals"]["project_e11_2_hits"]]
    with io.open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("[out]", OUT_JSON)
    print("[out]", OUT_MD)
    print("[totals]", json.dumps(data["totals"], ensure_ascii=False))


if __name__ == "__main__":
    main()
