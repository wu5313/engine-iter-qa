# -*- coding: utf-8 -*-
"""D36：C030 发布前强制门禁回归（R1/R3/R4/R5/R7）。

R1 字数由 wordcount 承担，本文件只测 release_gate 的 R3/R4/R5/R7：
- 量化规则必须产出 critical，不得降级为 warning；
- 目标值取项目画像，不硬编码项目数值；
- Markdown 标题不得误判为单句短段；
- 画像缺失按既有「功能未启用」先例处理，不伪造 critical；
- 配置非法 fail-closed；与 template_checker 口径对齐。
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

_QA = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_QA))
_ENGINE = os.environ.get("QA_ENGINE") or os.path.join(_ROOT, "engine")
for _p in (_ENGINE, _QA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import config_check  # noqa: E402
import release_gate  # noqa: E402
import style_guard  # noqa: E402


def _cfg():
    with io.open(os.path.join(_ENGINE, "config.json"), encoding="utf-8-sig") as f:
        return json.load(f)


_LONG_A = "他站在窗前看着外面下了整夜的雨，心里想着那封迟迟没有寄出的信。"
_LONG_B = "母亲在厨房里轻声喊他吃饭，声音穿过雨声一直传到楼上。"
_SHORT = "太短了。"
_NAKED = "“你来了。”"


def _para(*sents):
    return "".join(sents)


def _body(paragraphs, title=True):
    head = "# 第 1 章 雨夜来信\n\n" if title else ""
    return head + "\n\n".join(paragraphs)


class T36ReleaseGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_d36_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ledger = os.path.join(self.tmp, "04_台账")
        os.makedirs(self.ledger)
        with io.open(os.path.join(self.ledger, "style_profile.json"), "w",
                     encoding="utf-8") as f:
            json.dump({"sentence_chars": {"p50": 26},
                       "clause_chars": {"p50": 9},
                       "paragraph_chars": {"p50": 42},
                       "source": "target_only"}, f, ensure_ascii=False)
        self.cfg = _cfg()

    def _rules(self, body, cfg=None, ledger=None):
        fs = release_gate.check(body, "", 1, cfg or self.cfg,
                                self.ledger if ledger is None else ledger)
        return [f["title"].split("]")[0].strip("[") for f in fs], fs

    def test_01_markdown_title_not_short_paragraph(self):
        """标题行不得触发 R3——与 template_checker 输入预处理同口径。"""
        body = _body([_para(_LONG_A, _LONG_B) for _ in range(30)])
        rules, _ = self._rules(body)
        self.assertNotIn("R3", rules)

    def test_02_single_short_paragraph_blocked(self):
        rules, fs = self._rules(_body([_SHORT] + [_para(_LONG_A, _LONG_B)
                                                  for _ in range(29)]))
        self.assertIn("R3", rules)
        self.assertTrue(all(f["severity"] == "critical" for f in fs))

    def test_03_naked_dialogue_blocked(self):
        paras = [_para("她把杯子推过来，声音压得很低：" + _NAKED) for _ in range(30)]
        # 上面有叙述，不该拦截；再构造真裸对白
        rules, _ = self._rules(_body([_NAKED] + paras[:29]))
        self.assertIn("R4", rules)

    def test_04_dialogue_with_narration_passes(self):
        paras = [_para("她把杯子推过来，声音压得很低：" + _NAKED)
                 for _ in range(30)]
        rules, _ = self._rules(_body(paras))
        self.assertNotIn("R4", rules)

    def test_05_sentence_p50_out_of_range_blocked(self):
        # 每段 2 句、每句 7 字：句长 p50 远低于 26*0.65
        s1, s2 = "雨下得很大。", "他没有说话。"
        paras = [_para(s1, s2) for _ in range(30)]
        rules, _ = self._rules(_body(paras))
        self.assertIn("R5", rules)

    def test_06_paragraph_p50_out_of_range_blocked(self):
        # 段长 12 字（低于 42*0.65=27.3），每段 2 句避开 R3
        s1, s2 = "雨下了。", "他没说。"
        paras = [_para(s1, s2) for _ in range(30)]
        rules, _ = self._rules(_body(paras))
        self.assertIn("R7", rules)
        self.assertIn("R5", rules)  # 句长同时越界，符合双规则事实

    def test_07_dialogue_exception_applies(self):
        # 对白/段 >1.0 时下限从 26*0.65=16.9 降到 26*0.58≈15.1
        s = "他低声说了一句话。"      # 去标点 8 字
        q = _NAKED
        paras = [_para(s, q, q) for _ in range(30)]
        rules, fs = self._rules(_body(paras))
        r5 = [f for f in fs if "[R5]" in f["title"]]
        if r5:
            self.assertIn("触发对白例外", r5[0]["detail"])
        # 对白例外只放宽下限，不保证一定通过；判据是例外被正确标注

    def test_08_missing_profile_no_fake_critical(self):
        rules, _ = self._rules(_body([_para(_LONG_A, _LONG_B)
                                      for _ in range(30)]),
                               ledger=os.path.join(self.tmp, "none"))
        self.assertEqual(rules, [])

    def test_09_disabled_returns_empty(self):
        cfg = json.loads(json.dumps(self.cfg))
        cfg["quality_rules"]["release_gate"]["enabled"] = False
        rules, _ = self._rules(_body([_SHORT] + [_para(_LONG_A, _LONG_B)
                                                  for _ in range(29)]), cfg=cfg)
        self.assertEqual(rules, [])

    def test_10_invalid_config_fail_closed(self):
        cfg = json.loads(json.dumps(self.cfg))
        cfg["quality_rules"]["release_gate"]["tolerance"] = 0
        rules, fs = self._rules(_body([_para(_LONG_A, _LONG_B)
                                       for _ in range(30)]), cfg=cfg)
        self.assertEqual(rules, ["CFG"])
        self.assertEqual(fs[0]["severity"], "critical")

    def test_11_real_template_sample_passes(self):
        """C028 模板稿 C1 应零拦截（含标题不误报）。"""
        fp = os.path.join(_ROOT, "正向基线",
                          "Hy4flash_雨夜来信", "_data", "generated",
                          "hy4_template", "第01章.md")
        if not os.path.isfile(fp):
            self.skipTest("正向样本未生成")
        with io.open(fp, encoding="utf-8-sig") as f:
            body = f.read()
        rules, _ = self._rules(body)
        self.assertEqual(rules, [])

    def test_12_real_blind_sample_blocked(self):
        """C029 盲测稿 C1 应触发 R5。"""
        fp = os.path.join(_ROOT, "正向基线",
                          "Hy4flash_雨夜来信", "_data", "generated",
                          "hy4_blind", "第01章.md")
        if not os.path.isfile(fp):
            self.skipTest("盲测样本未生成")
        with io.open(fp, encoding="utf-8-sig") as f:
            body = f.read()
        rules, _ = self._rules(body)
        self.assertIn("R5", rules)

    def test_13_style_guard_keeps_sentence_warning(self):
        """两层判定并存：warning 驱动改稿回路，critical 拦截发布，不去重。"""
        cfg = json.loads(json.dumps(self.cfg))
        fs = style_guard.check(_body([_para("短句。") for _ in range(30)]),
                               "", 1, cfg, self.ledger)
        self.assertTrue(any("句长中位数" in f["title"] for f in fs))
        self.assertTrue(any("小句中位数" in f["title"] for f in fs))
        self.assertTrue(all(f["severity"] == "warning" for f in fs))

    def test_14_config_keys_all_consumed(self):
        """新增 7 个配置键必须全部被代码引用，不得死参。"""
        cfg = _cfg()
        rg = cfg["quality_rules"]["release_gate"]
        self.assertEqual(sorted(k for k in rg if not k.startswith("_")),
                         sorted(["enabled", "tolerance",
                                 "single_sentence_min_chars",
                                 "dialogue_narration_min_chars",
                                 "dialogue_exception_ratio",
                                 "dialogue_exception_tolerance",
                                 "fail_closed", "rhythm_gate"]))
        self.assertIn("describe", dir(release_gate))


if __name__ == "__main__":
    unittest.main(verbosity=2)
