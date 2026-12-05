# -*- coding: utf-8 -*-
"""D5 · 语义任务包接缝（编号 23—34）

被审对象：D:\\Workbuddy\\写作库\\engine（严格只读）
运行：python -m unittest test_d05_taskpack -v
"""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import ENGINE, Project, engine_on_path, run_cli, walk_files

engine_on_path()
from llm import LLMClient, _fill_prompt, has_spoiler   # noqa: E402
from ledger import Ledger                            # noqa: E402

BASE_CFG = os.path.join(ENGINE, "config.json")
DEMO_LEDGER = os.path.join(ENGINE, "demo", "ledger")
TASK_SUBDIR = "质检任务"
TABLES = ["foreshadow", "state", "naming", "timeline",
          "character", "growth", "ensemble", "cp"]

ALL_ROUTED = ("闭关出关；感情牵挂；战斗对决；日常闲聊；群像席位；CP心动；"
              "成长蜕变弧光；伏笔铺垫；"


              "爽点打脸；人设底线；当年回忆；新人物登场")


def load_cfg():
    with open(BASE_CFG, encoding="utf-8") as f:
        return json.load(f)


def task_files(out):
    d = os.path.join(out, TASK_SUBDIR)
    if not os.path.isdir(d):
        return []
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".md"))


class D05TaskPack(unittest.TestCase):
    def setUp(self):
        self.p = Project("测试书名")
        self.body = self.p.chapter("叶尘出关，与人战斗，心中牵挂。")
        self.card = self.p.card("### 第 8 章 山门对峙\n\n" + ALL_ROUTED + "\n")

    def tearDown(self):
        self.p.cleanup()

    def _run(self, out, body_path=None, card=None, extra=None):
        args = ["--chapter", body_path or self.body,
                "--outline", card or self.card,
                "--ledger-dir", self.p.ledger, "--out", out, "--chapter-no", "8"]
        if extra:
            args += extra
        return run_cli("run_pipeline.py", args)

    # ---- 23. 六个语义专家任务包内是否真的注入台账 JSON ----
    #   E7 在 config 中 ledger=[]（不依赖台账），只要求注入章纲数据；
    #   其余五个必须注入其声明台账表的数据。
    EXPECT_KEY = {"E3": "时间线末条", "E6": "人物卡", "E7": "outline",
                  "E8": "席位表", "E9": "CP表", "E10": "成长线"}

    def test_23_semantic_experts_ledger_injection(self):
        out = self.p.out("out_inj")
        rc, so, se = self._run(out)
        packs = {re.search(r"task_C\d+_(\w+)\.md$", f).group(1): f for f in task_files(out)}
        for code in ("E3", "E6", "E7", "E8", "E9", "E10"):
            with self.subTest(expert=code):
                self.assertIn(code, packs,
                              "语义专家 %s 未产出任务包，实际 %s\nstdout:\n%s"
                              % (code, list(packs), so))
                text = Project.read(packs[code])
                key = self.EXPECT_KEY[code]
                self.assertIn('{"%s"' % key, text,
                              "%s 任务包未注入声明数据（应含键 %s）" % (code, key))
        # 注入内容不得为空壳：E9 声明 ledger=[cp]，cp.csv 有数据
        with self.subTest(expert="E9", check="data_not_empty"):
            text = Project.read(packs["E9"])
            cp_rows = self.p.table_rows("cp")
            self.assertTrue(cp_rows, "夹具 cp.csv 应有数据")
            self.assertNotIn('{"CP表": []}', text,
                             "【缺陷】cp.csv 有 %d 行，但 E9 任务包注入空表"
                             "（experts.py:493 用 visible_rows 过滤掉 hidden 行），"
                             "语义检查拿到空数据照样判「通过」——检查依据被静默剥离"
                             % len(cp_rows))
        # 注入内容不得夹带字段级私藏：E6 用 load 原始行，未走 GENERATION_DROP 字段锁
        with self.subTest(expert="E6", check="field_level_spoiler"):
            text = Project.read(packs["E6"])
            seg = text.split("## 检查指令")[1].split("## 章纲")[0]
            self.assertNotIn("作者私藏过往", seg,
                             "【缺陷】E6 任务包注入 character.csv 的「作者私藏过往」"
                             "（experts.py:400 直接用 load 原始行，未走 GENERATION_DROP 字段锁），"
                             "而 has_spoiler 只看整行可见性=known 故不告警 → 剧透静默外泄")

    # ---- 24. prompt 缺 %s → 静默不注入 ----
    def test_24_missing_placeholder_silent(self):
        cfg = load_cfg()
        cfg["experts"]["E7"]["prompt"] = "检查本章节奏与质感，无问题输出 []。"   # 无 %s
        tmp = tempfile.mkdtemp(prefix="qa_out_")
        try:
            led = Ledger(self.p.ledger)
            llm = LLMClient(cfg, out_dir=tmp)
            data = {"outline": "叶尘出关"}
            fp = llm.workbuddy_task("E7", "节奏质感专家",
                                    cfg["experts"]["E7"]["prompt"], data,
                                    "叶尘出关。" * 10, {"chapter_no": 8})
            text = Project.read(fp)
            self.assertIn("叶尘出关", text, "正文缺失")
            self.assertNotIn('{"outline"', text)
            # 关键：无任何提示说明「数据未注入」
            warned = any(k in text for k in ("未注入", "缺少占位符", "%s", "警告"))
            self.assertTrue(warned,
                            "【缺陷】prompt 无 %%s 占位符时 _fill_prompt 静默跳过台账注入"
                            "（llm.py:44-51 无告警、无回退），任务包照常落盘，"
                            "检查者看不出数据缺失。生成包正文：\n%s" % text[:600])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ---- 25. 台账 JSON 8k 截断成非法结构 ----
    def test_25_ledger_json_8k_truncation(self):
        rows = []
        big = "起" * 1200
        for i in range(6):
            rows.append(["CHR-%04d" % (i + 1), "角色%d" % i, "核心成长线",
                         big + "%d" % i, "触发事件", "3", "5", "", "", "终点",
                         "挣扎", "1", "不可逆", "known", "进行中"])
        header = ["ID", "角色", "成长类型", "起点状态", "触发事件", "触发章", "挣扎章",
                  "改变章", "沉淀章", "终点状态", "当前阶段", "阶段序号", "不可逆点",
                  "可见性", "状态"]
        self.p.overwrite_table("growth", header, rows)
        payload = json.dumps({"成长线": [dict(zip(header, r)) for r in rows][:6]},
                             ensure_ascii=False)
        self.assertGreater(len(payload), 8000, "构造数据应超过 8k，实际 %d" % len(payload))

        out = self.p.out("out_trunc")
        card = self.p.card("### 第 8 章 山门\n\n成长蜕变\n")
        rc, so, se = self._run(out, card=card)
        packs = [f for f in task_files(out) if "E10" in f]
        self.assertTrue(packs, "E10 任务包未生成：%s\n%s" % (so, se))
        text = Project.read(packs[0])
        m = re.search(r"本书台账数据（JSON，作为判定依据）：(\{.*?)(?:\n\n|\Z)", text, re.S)
        self.assertIsNotNone(m, "未定位到注入的 JSON 段")
        blob = m.group(1).strip()
        try:
            json.loads(blob)
            ok = True
        except ValueError:
            ok = False
        self.assertTrue(ok,
                        "【缺陷】台账 JSON 被 llm.py:47 的 [:8000] 硬截断成非法 JSON"
                        "（原 %d 字符 → 注入 %d 字符），检查者拿到的台账不可解析：\n%s…"
                        % (len(payload), len(blob), blob[-160:]))

    # ---- 26. 正文 8k 截断且无提示 ----
    def test_26_body_8k_truncation(self):
        evidence = "叶尘背叛师门，持剑杀死师兄。"
        body = "啊" * 9000 + evidence + "啊" * 3000
        self.assertGreater(len(body), 12000)
        bp = Project.write(os.path.join(self.p.dir, "03_正文", "长章.md"), body)
        out = self.p.out("out_body")
        rc, so, se = self._run(out, body_path=bp)
        packs = task_files(out)
        self.assertTrue(packs, "未产出任务包\n%s\n%s" % (so, se))
        text = Project.read(packs[0])
        seg = text.split("## 正文")[-1]
        self.assertLessEqual(len(seg.strip()), 8100,
                             "任务包正文段应被 body[:8000] 截断，实际 %d 字" % len(seg.strip()))
        self.assertNotIn(evidence, text,
                         "第 9000 字的关键证据不应出现在任务包中（会被截断）")
        hinted = any(k in text for k in ("截断", "仅前 8000", "已省略", "……（略"))
        self.assertTrue(hinted,
                        "【缺陷】正文被 llm.py:129 body[:8000] 静默截断（原文 %d 字 → 任务包 %d 字），"
                        "包内无任何截断提示，检查者会误以为读到全文，第 8000 字后的问题全部漏检"
                        % (len(body), len(seg.strip())))

    # ---- 27. has_spoiler 判定精度 ----
    def test_27_has_spoiler_detection(self):
        self.assertTrue(has_spoiler({"可见性": "hidden"}), "可见性=hidden 应命中")
        self.assertTrue(has_spoiler({"visibility": "hidden"}), "visibility=hidden 应命中")
        self.assertTrue(has_spoiler({"rows": [{"可见性": "HIDDEN "}]}), "大小写/空格应命中")
        self.assertFalse(has_spoiler({"可见性": "known", "x": [{"可见性": "known"}]}),
                         "全 known 不应命中")
        deep = {"可见性": "hidden"}
        for _ in range(7):
            deep = {"层": deep}
        found = has_spoiler(deep)
        self.assertTrue(found, "迭代遍历后 7 层 hidden 仍应命中；深度截断已移除")

    # ---- 28. 含 hidden 时包顶有警示且落盘到 质检任务/ ----
    def test_28_spoiler_banner_and_location(self):
        out = self.p.out("out_banner")
        card = self.p.card("### 第 8 章 山门\n\n成长蜕变；群像席位\n")
        rc, so, se = self._run(out, card=card)
        packs = task_files(out)
        self.assertTrue(packs, "未产出任务包\n%s" % so)
        for fp in packs:
            self.assertEqual(os.path.dirname(fp), os.path.join(out, TASK_SUBDIR),
                             "任务包必须落在 %s/ 子目录，实际 %s" % (TASK_SUBDIR, fp))
        spoiled = [f for f in packs if "本包含剧透" in Project.read(f)]
        self.assertTrue(spoiled, "含 hidden 台账的任务包应带剧透警示：%s" % packs)
        for fp in spoiled:
            lines = Project.read(fp).splitlines()
            idx = [i for i, L in enumerate(lines) if "本包含剧透" in L][0]
            self.assertLessEqual(idx, 5, "剧透警示应在包顶（前 5 行），实际第 %d 行" % (idx + 1))
        self.assertIn("[剧透提示]", so, "CLI 应输出剧透提示")

    # ---- 29. tier_for 三级判定 ----
    def test_29_tier_for(self):
        cfg = load_cfg()
        tmp = tempfile.mkdtemp(prefix="qa_out_")
        try:
            llm = LLMClient(cfg, out_dir=tmp)
            self.assertEqual(llm.tier_for("E1"), "light", "tier=rule 应为 light")
            self.assertEqual(llm.tier_for("E2"), "standard", "tier=rule+llm 应为 standard")
            self.assertEqual(llm.tier_for("E9"), "standard")
            cfg["experts"]["E9"]["model_tier"] = "reasoning"
            llm2 = LLMClient(cfg, out_dir=tmp)
            self.assertEqual(llm2.tier_for("E9"), "reasoning",
                             "显式 model_tier 应优先于 tier 类型")
            cfg["experts"]["E9"]["model_tier"] = "unknown_tier"
            llm3 = LLMClient(cfg, out_dir=tmp)
            self.assertEqual(llm3.tier_for("E9"), "standard",
                             "未知 model_tier 应回退到 tier 类型判定（standard）")
            self.assertEqual(llm3.tier_for("E99"), "light", "未登记专家应回退 light")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ---- 30. 任务包文件名 task_C%03d_Exx.md ----
    def test_30_task_filename(self):
        out = self.p.out("out_name")
        rc, so, se = self._run(out)
        files = task_files(out)
        self.assertTrue(files, "未产出任务包")
        for fp in files:
            self.assertRegex(os.path.basename(fp), r"^task_C008_E\d{1,2}\.md$",
                             "任务包命名不符 task_C%03d_Exx.md：%s" % (8, os.path.basename(fp)))
        out2 = self.p.out("out_name1000")
        rc, so, se = run_cli("run_pipeline.py",
                             ["--chapter", self.body, "--outline", self.card,
                              "--ledger-dir", self.p.ledger, "--out", out2,
                              "--chapter-no", "1000"])
        names = [os.path.basename(f) for f in task_files(out2)]
        self.assertTrue(all(n.startswith("task_C1000_") for n in names),
                        "第 1000 章任务包应命名 task_C1000_Exx.md，实际 %s" % names)

    # ---- 31. 同一专家重复运行是否覆盖 ----
    def test_31_rerun_overwrites(self):
        out = self.p.out("out_re")
        self._run(out)
        first = {os.path.basename(f): Project.read(f) for f in task_files(out)}
        self._run(out)
        second = {os.path.basename(f): Project.read(f) for f in task_files(out)}
        self.assertEqual(sorted(first), sorted(second), "重复运行不应新增任务包文件")
        for name in first:
            self.assertEqual(first[name], second[name],
                             "%s 重复运行内容应一致（覆盖而非追加）" % name)

    # ---- 32. --out 在项目内时打印排除提示 ----
    def test_32_out_inside_project_hint(self):
        proj_dir = tempfile.mkdtemp(prefix="qa_proj_")
        try:
            led = os.path.join(proj_dir, "04_台账")
            os.makedirs(led)
            for t in TABLES:
                shutil.copy(os.path.join(DEMO_LEDGER, t + ".csv"),
                            os.path.join(led, t + ".csv"))
            with open(os.path.join(proj_dir, "project.json"), "w", encoding="utf-8") as f:
                json.dump({"name": "测试书名"}, f, ensure_ascii=False)
            with open(os.path.join(led, "project.json"), "w", encoding="utf-8") as f:
                json.dump({"name": "测试书名"}, f, ensure_ascii=False)
            body = Project.write(os.path.join(proj_dir, "03_正文", "第0008章.md"), "叶尘出关。")
            card = Project.write(os.path.join(proj_dir, "02_大纲", "章卡.md"),
                                 "### 第 8 章 山门\n\n成长蜕变；群像席位\n")
            out = os.path.join(proj_dir, "05_复盘", "质检")
            rc, so, se = run_cli("run_pipeline.py",
                                 ["--chapter", body, "--outline", card, "--ledger-dir", led,
                                  "--out", out, "--chapter-no", "8"])
            self.assertIn("[剧透提示]", so, "构造应产生剧透提示\n%s" % so)
            self.assertIn("排除", so,
                          "【缺陷】--out 落在项目内时未提示「扫描项目请排除质检任务目录」，"
                          "写正文的会话读项目会把 hidden 剧透读进去。stdout:\n%s" % so)
            self.assertIn("质检任务", so, "提示中应点名「质检任务」目录")
        finally:
            shutil.rmtree(proj_dir, ignore_errors=True)

    # ---- 33. 无 hidden 数据时不得出现剧透提示 ----
    def test_33_no_hidden_no_hint(self):
        known_growth = [["CHR-0001", "叶尘", "核心成长线", "起点", "触发", "3", "5",
                         "", "", "终点", "挣扎", "1", "不可逆", "known", "进行中"]]
        self.p.overwrite_table("growth", ["ID", "角色", "成长类型", "起点状态", "触发事件",
                                          "触发章", "挣扎章", "改变章", "沉淀章", "终点状态",
                                          "当前阶段", "阶段序号", "不可逆点", "可见性", "状态"],
                               known_growth)
        ens = self.p.table_rows("ensemble")
        for r in ens:
            r["可见性"] = "known"
        if ens:
            self.p.overwrite_table("ensemble", list(ens[0].keys()), [list(r.values()) for r in ens])
        cp = self.p.table_rows("cp")
        for r in cp:
            r["可见性"] = "known"
        if cp:
            self.p.overwrite_table("cp", list(cp[0].keys()), [list(r.values()) for r in cp])
        out = self.p.out("out_clean")
        card = self.p.card("### 第 8 章 山门\n\n成长蜕变；群像席位；CP心动\n")
        rc, so, se = self._run(out, card=card)
        packs = task_files(out)
        self.assertTrue(packs, "未产出任务包\n%s" % so)
        for fp in packs:
            self.assertNotIn("本包含剧透", Project.read(fp),
                             "无 hidden 数据时 %s 不应带剧透警示" % os.path.basename(fp))
        self.assertNotIn("[剧透提示]", so, "无 hidden 数据时不应输出剧透提示\n%s" % so)

    # ---- 34. 建议档位/上下文预算与 config 一致 ----
    def test_34_tier_budget_consistency(self):
        cfg = load_cfg()
        out = self.p.out("out_tier")
        rc, so, se = self._run(out)
        packs = task_files(out)
        self.assertTrue(packs, "未产出任务包")
        for fp in packs:
            code = re.search(r"task_C\d+_(\w+)\.md$", fp).group(1)
            text = Project.read(fp)
            m = re.search(r"建议档位：\*\*(\w+)\*\*（([^）]*)）｜ 上下文预算 (\S+) tokens", text)
            self.assertIsNotNone(m, "%s 未声明建议档位/上下文预算" % code)
            tier, model, budget = m.group(1), m.group(2), m.group(3)
            tier_cfg = cfg["model_tiers"].get(tier)
            self.assertIsNotNone(tier_cfg, "%s 声明的档位 %s 不存在于 config.model_tiers" % (code, tier))
            self.assertEqual(budget, str(tier_cfg.get("max_context_tokens")),
                             "%s 上下文预算与 config 不一致：包内 %s vs config %s"
                             % (code, budget, tier_cfg.get("max_context_tokens")))
            expect_model = tier_cfg.get("model") or "会话默认"
            self.assertEqual(model, expect_model,
                             "%s 档位模型与 config 不一致：包内 %s vs config %s"
                             % (code, model, expect_model))

    # ---- 35. 台账数据自身含字面 %s 时不得被当成正文占位符 ----
    def test_35_literal_percent_s_in_ledger_data(self):
        # 契约：第 1 个 %s=台账 JSON，第 2 个 %s=正文。
        # 旧实现先替换数据、再在结果里查 %s；台账 JSON 自带 %s 时
        # 会把数据里的 %s 换成正文（数据被破坏），真正的正文占位符却原样留下。
        tpl = "数据：%s\n正文：%s"
        data = {"人物卡": [{"姓名": "张三", "备注": "模板%s占位符"}]}
        body = "第8章正文"
        text = _fill_prompt(tpl, data, body)
        self.assertIn('"备注": "模板%s占位符"', text,
                      "台账数据里的字面 %%s 被误替换为正文，数据被静默破坏")
        self.assertIn("正文：第8章正文", text,
                      "真正的正文占位符未被填充，任务包缺正文")
        self.assertNotIn("正文：%s", text)

    def test_36_single_placeholder_data_with_percent_s(self):
        # 单 %s 模板：数据里的字面 %s 必须原样保留，不得触发第二次替换。
        tpl = "台账：%s"
        data = {"备注": "含%s字面量"}
        text = _fill_prompt(tpl, data, "正文不应出现")
        self.assertIn('"备注": "含%s字面量"', text)
        self.assertNotIn("正文不应出现", text)

    def test_36b_two_and_three_placeholders(self):
        # 双 %s：第 1 个换数据、第 2 个换正文，末尾不得多出字面 %s；
        # 三 %s：第 3 个及以后保留（既有行为）。
        self.assertEqual(
            _fill_prompt("状态表：%s\n正文：%s", {"state": 1}, "正文"),
            '状态表：{"state": 1}\n正文：正文')
        self.assertEqual(
            _fill_prompt("A%sB%sC%sD", {"k": 1}, "正文"),
            'A{"k": 1}B正文C%sD')

    def test_37_cost_ledger_dir_can_be_branch_scoped(self):
        # 非 main 分支：任务包在 out_dir，调度器/dashboard 读分支账本。
        # LLMClient 须支持把代理账写到独立的 cost_out_dir，避免路径分裂。
        cfg = load_cfg()
        tmp = tempfile.mkdtemp(prefix="qa_cost_scope_")
        task_root = os.path.join(tmp, "out")
        cost_root = os.path.join(tmp, "out", "branches", "feature")
        try:
            llm = LLMClient(cfg, out_dir=task_root, cost_out_dir=cost_root)
            fp = llm.workbuddy_task(
                "E3", "时间线专家", "检查：%s",
                {"时间线末条": {"叙事年份": 409}}, "第8章正文", {"chapter_no": 8})
            self.assertTrue(os.path.isfile(fp))
            self.assertTrue(os.path.isfile(os.path.join(cost_root, "cost_ledger.csv")),
                            "代理账未写入分支账本目录")
            self.assertFalse(os.path.isfile(os.path.join(task_root, "cost_ledger.csv")),
                             "代理账不应污染未 scope 的 out 根目录")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_38_branch_cost_ledger_scoped(self):
        # 非 main 分支：任务包仍在 out/质检任务/，但账本须与调度器同源落到
        # out/branches/<id>/，否则预算检查与 dashboard 读不到代理账。
        import branch_scope
        from cost_ledger import rows
        branch_scope.create(self.p.dir, "feature")
        out = self.p.out("out_branch")
        rc, so, se = self._run(out)
        scoped = os.path.join(out, "branches", "feature", "cost_ledger.csv")
        unscoped = os.path.join(out, "cost_ledger.csv")
        self.assertTrue(os.path.isfile(scoped), "分支账本缺失\n%s" % so)
        self.assertFalse(os.path.isfile(unscoped),
                         "代理账不应落在未 scope 的 out 根目录")
        mods = {r.get("module") for r in rows(scoped)}
        self.assertIn("moe_scheduler.start", mods)
        self.assertIn("workbuddy.task", mods,
                      "任务包输入未计入分支账本（主链 cost_out_dir 未接线）")


if __name__ == "__main__":
    unittest.main(verbosity=2)
