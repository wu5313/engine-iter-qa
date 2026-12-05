# -*- coding: utf-8 -*-
"""章节功能分档句长节奏画像专项回归（C086-ITER，零依赖 unittest）

运行：python qa_sentence_rhythm_profile.py
证明四件事：
1. 只读正式 `04_台账/sentence_rhythm_by_chapter_type.json`，不读 `_init/` 骨架；
2. 非法分档画像 fail-closed，缺字段/宽度不足/顺序错/CV 门槛非法均拒绝；
3. 样本 <55 句只给 insufficient，不下硬结论；达标文本按 P25/P50/P75、CV、
   连续句长差、碎句/长句存在性给出 pass/warn/fail；
4. 导入必须显式 --confirm 且按运行前锁定规则校验，导入留痕可追溯。
"""
from __future__ import unicode_literals

import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import init_data
import sentence_rhythm_profile as srp

ITEM = "sentence_rhythm_by_chapter_type"


def _write_json(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def _data():
    return {
        "version": "1.0",
        "source": "qa fixture",
        "tiers": {
            "tension": {
                "label": "紧张 / 冲突 / 爽点",
                "p25": 10, "p50": 20, "p75": 36,
                "cv_target": [0.65, 0.75],
                "cv_warn_below": 0.60, "cv_hard_below": 0.55,
            },
            "normal": {
                "label": "常规叙事 / 推进",
                "p25": 13, "p50": 25, "p75": 44,
                "cv_target": [0.60, 0.70],
                "cv_warn_below": 0.55, "cv_hard_below": 0.50,
            },
            "atmosphere": {
                "label": "氛围 / 情绪 / 描写",
                "p25": 16, "p50": 31, "p75": 55,
                "cv_target": [0.55, 0.65],
                "cv_warn_below": 0.52, "cv_hard_below": 0.50,
            },
        },
        "_verification": {
            "precheck_pass": True,
            "user_asserted_real_data": True,
            "raw_corpus_available": False,
            "source_type": "user_provided_large_sample_summary",
        },
    }


def _text(lengths):
    return "".join("字" * int(n) + "。" for n in lengths)


# 10 轮 [8,60,13,44,20,30]：分位 P25=13/P50=25/P75=44，CV≈0.62，
# 且相邻句长差均较大，不触发连续句长差告警。
VALID_LENGTHS = [v for _ in range(10) for v in (8, 60, 13, 44, 20, 30)]
# 同分布升序排列：统计值不变，但大量连续句长差 <8，应触发局部告警。
SUSPICIOUS_LENGTHS = sorted(VALID_LENGTHS)
# 用 10 字替代 8 字碎句：分位与 CV 仍达标，但碎句率为 0，应触发存在性告警。
NO_FRAGMENT_LENGTHS = [v for _ in range(10) for v in (10, 60, 13, 44, 20, 30)]
# 13/25/44 各 20 句：分位达标且宽度达标，但 CV≈0.42，硬门槛失败。
LOW_CV_LENGTHS = [v for _ in range(20) for v in (13, 25, 44)]


class SentenceRhythmProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qa_sentence_rhythm_")
        self.proj = os.path.join(self.tmp, "project")
        self.led = os.path.join(self.proj, "04_台账")
        os.makedirs(self.led)
        self.formal = os.path.join(self.led, srp.FORMAL_NAME)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_formal(self, data):
        _write_json(self.formal, data)
        return self.formal

    # ---------- 只读边界与初始化隔离 ----------
    def test_01_load_reads_only_formal_file(self):
        self.assertIsNone(srp.load(self.led))
        init_data.bootstrap(self.proj, ITEM)
        self.assertIsNone(srp.load(self.led))
        self.assertEqual(
            srp.evaluate("字。", "常规", ledger_dir=self.led)["status"],
            "not_measured")

        skeleton = init_data.load_skeleton(self.proj, ITEM)
        self.assertEqual(skeleton["_meta"]["status"], "not_enabled")
        self.assertFalse(os.path.exists(self.formal))

        valid = _data()
        self._write_formal(valid)
        init_side = os.path.join(self.led, "_init", srp.FORMAL_NAME)
        bad = _data()
        bad["source"] = "skeleton_must_be_ignored"
        _write_json(init_side, bad)
        self.assertEqual(srp.load(self.led)["source"], "qa fixture")

    def test_02_invalid_formal_fails_closed(self):
        bad = _data()
        bad["tiers"]["normal"]["p25"] = 30
        self._write_formal(bad)
        self.assertIsNone(srp.load(self.led))
        with self.assertRaises(ValueError) as e:
            srp.load(self.led, strict=True)
        self.assertIn("分档画像非法", str(e.exception))

        with io.open(self.formal, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertIsNone(srp.load(self.led))
        with self.assertRaises(ValueError) as e:
            srp.load(self.led, strict=True)
        self.assertIn("分档画像读取失败", str(e.exception))

    # ---------- validate_data 与分档映射 ----------
    def test_03_validate_data_rejects_bad_tiers_and_cv_thresholds(self):
        self.assertEqual(srp.validate_data(_data()), [])

        d = _data()
        del d["tiers"]["atmosphere"]
        self.assertTrue(any("缺分档 atmosphere" in e for e in srp.validate_data(d)))

        d = _data()
        d["tiers"]["normal"]["p25"] = 20
        d["tiers"]["normal"]["p75"] = 30
        self.assertTrue(any("宽度不足" in e for e in srp.validate_data(d)))

        d = _data()
        d["tiers"]["normal"]["p25"] = 30
        self.assertTrue(any("P25 < P50 < P75" in e for e in srp.validate_data(d)))

        d = _data()
        d["tiers"]["normal"]["cv_hard_below"] = 0.70
        self.assertTrue(any("hard <= warn" in e for e in srp.validate_data(d)))

        d = _data()
        d["tiers"]["normal"]["cv_warn_below"] = 0.90
        self.assertTrue(any("hard <= warn" in e for e in srp.validate_data(d)))

        d = _data()
        d["tiers"]["normal"]["cv_target"] = [0.80, 0.70]
        self.assertTrue(any("cv_target 非法" in e for e in srp.validate_data(d)))

    def test_04_resolve_tier_label(self):
        self.assertEqual(srp.resolve_tier("紧张冲突章"), "tension")
        self.assertEqual(srp.resolve_tier("氛围描写章"), "atmosphere")
        self.assertEqual(srp.resolve_tier("常规推进章"), "normal")
        self.assertEqual(srp.resolve_tier("未知类型"), "normal")

    # ---------- evaluate 诊断 ----------
    def test_05_insufficient_sample_is_not_hard_verdict(self):
        data = _data()
        out = srp.evaluate(_text([8, 60, 13, 44, 20, 30]), "常规", data=data)
        self.assertEqual(out["status"], "insufficient")
        self.assertFalse(out["sample_ok"])
        self.assertNotIn("p25", out)
        self.assertEqual(out["sample_sentences"], 6)

    def test_06_valid_text_passes_all_rhythm_checks(self):
        out = srp.evaluate(_text(VALID_LENGTHS), "常规叙事", data=_data())
        self.assertEqual(out["status"], "pass")
        self.assertTrue(out["sample_ok"])
        self.assertTrue(out["width_ok"])
        self.assertTrue(out["quantile_ok"])
        self.assertTrue(out["cv_hard_ok"])
        self.assertTrue(out["cv_target_ok"])
        self.assertEqual(out["suspicious_windows"], 0)
        self.assertGreaterEqual(out["fragment_rate"], 1.0 / 7.0)
        self.assertGreaterEqual(out["long_sentence_count"], 2)

    def test_07_low_cv_fails_even_when_quantiles_match(self):
        out = srp.evaluate(_text(LOW_CV_LENGTHS), "常规叙事", data=_data())
        self.assertEqual(out["status"], "fail")
        self.assertTrue(out["quantile_ok"])
        self.assertTrue(out["width_ok"])
        self.assertFalse(out["cv_hard_ok"])
        self.assertLess(out["cv"], 0.50)

    def test_08_local_or_extreme_value_issues_warn(self):
        suspicious = srp.evaluate(_text(SUSPICIOUS_LENGTHS), "常规", data=_data())
        self.assertEqual(suspicious["status"], "warn")
        self.assertTrue(suspicious["quantile_ok"])
        self.assertGreater(suspicious["suspicious_windows"], 0)

        no_fragment = srp.evaluate(_text(NO_FRAGMENT_LENGTHS), "常规", data=_data())
        self.assertEqual(no_fragment["status"], "warn")
        self.assertTrue(no_fragment["quantile_ok"])
        self.assertEqual(no_fragment["fragment_rate"], 0.0)

    # ---------- 导入闭环 ----------
    def test_09_import_requires_confirm_and_locked_rules(self):
        init_data.bootstrap(self.proj, ITEM)
        self.assertIsNone(srp.load(self.led))

        good = _data()
        src = os.path.join(self.tmp, "good.json")
        _write_json(src, good)
        with self.assertRaises(ValueError) as e:
            init_data.import_item(self.proj, ITEM, src, confirm=False)
        self.assertIn("显式 --confirm", str(e.exception))

        bad = _data()
        bad["tiers"]["normal"]["p25"] = 20
        bad["tiers"]["normal"]["p75"] = 30
        bad_src = os.path.join(self.tmp, "bad.json")
        _write_json(bad_src, bad)
        with self.assertRaises(ValueError) as e:
            init_data.import_item(self.proj, ITEM, bad_src, confirm=True)
        self.assertIn("宽度不足", str(e.exception))
        self.assertFalse(os.path.exists(self.formal))

        res = init_data.import_item(self.proj, ITEM, src, confirm=True,
                                    note="C086 分档基数导入")
        self.assertEqual(res["status"], "imported")
        self.assertTrue(os.path.exists(res["formal"]))
        self.assertEqual(srp.load(self.led)["source"], "qa fixture")
        logs = [r for r in init_data.import_log(self.proj) if r.get("item") == ITEM]
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["rules_hash"], init_data.rules_hash(ITEM))
        row = [r for r in init_data.status(self.proj)
               if r["item"] == ITEM][0]
        self.assertEqual(row["status"], "not_enabled")
        self.assertEqual(row["formal"], "present")
        self.assertEqual(row["imports"], 1)
        again = init_data.import_item(self.proj, ITEM, src, confirm=True)
        self.assertEqual(again["status"], "unchanged")
        self.assertEqual(len([r for r in init_data.import_log(self.proj)
                              if r.get("item") == ITEM]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
