# -*- coding: utf-8 -*-
"""C135-ITER 闭环审计守卫（独立于章级节奏探针的 qa_c135.py）。

守卫对象：c135_closure_audit.py + c135_closure_criteria.json + 审计产物。
断言：
1. 判据 hash 可复算且与产物一致，scope 为 STOP_LOCAL_MODEL_PROBES。
2. 五门全过且 valid=true；verdict 如实为 OPEN_DEFECT（不伪造绿灯）。
3. A 类 config 键逐项覆盖，死参数 0；B 类四分类互斥且完备。
4. V3 按判据读满 33 包质检正文（不是 30 章正文），8 组零命中均带证据行号。
5. CLI 13 项全部有消费；k8 键只认 load() 返回值的真实读取，
   temporal_store / transition_block_on_forbidden 不得被误判为未传递。
6. 未传递键恰好是 temporal_enabled / transition_enabled，且带定义行号。
7. 审计工具只读：不写 config.json、不改路由规则、不写生产模块。
8. 同变量重跑除 generated_at 外逐字一致；既有 qa_c135.py 未被覆盖。

运行：python -m pytest qa_c135_closure.py -q
"""
from __future__ import unicode_literals

import ast
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

CRITERIA = "c135_closure_criteria.json"
RESULT = os.path.join("output", "c135_closure_audit", "audit_result.json")
CLASSES = ("runtime_injected", "non_config_object", "param_unresolved",
           "candidate_defect")


def _path(*parts):
    return os.path.join(HERE, *parts)


def _read_json(path):
    with io.open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def _criteria_hash(d):
    raw = json.dumps({k: v for k, v in d.items() if k != "criteria_hash"},
                     ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class T135Closure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.crit = _read_json(_path(CRITERIA))
        cls.res = _read_json(_path(RESULT))

    def test_01_criteria_hash_reproducible(self):
        self.assertEqual(_criteria_hash(self.crit), self.crit["criteria_hash"])
        self.assertEqual(self.crit["criteria_hash"], self.res["criteria_hash"])

    def test_02_scope_stop_and_restart_conditions(self):
        self.assertEqual(self.crit["scope"]["decision"], "STOP_LOCAL_MODEL_PROBES")
        self.assertTrue(self.crit["scope"]["no_new_model_probe"])
        self.assertEqual(len(self.crit["scope"]["restart_conditions"]), 3)
        joined = json.dumps(self.crit["scope"], ensure_ascii=False)
        self.assertIn("另立变更号", joined)
        self.assertIn("重新冻结判据", joined)

    def test_03_five_gates_and_honest_verdict(self):
        gates = self.res["validity_gates"]
        self.assertEqual([g["id"] for g in gates], ["V1", "V2", "V3", "V4", "V5"])
        self.assertTrue(all(g["ok"] for g in gates))
        self.assertTrue(self.res["valid"])
        # 存在真缺陷时必须 OPEN_DEFECT；不得因「门全过」伪造 PASS_CLOSED。
        self.assertEqual(self.res["verdict"], "OPEN_DEFECT")

    def test_04_a_config_coverage(self):
        a = self.res["A_config_key_without_consumer"]
        self.assertGreater(a["total"], 0)
        self.assertEqual(a["consumed"], a["total"])
        self.assertEqual(a["dead"], [])

    def test_05_b_classes_exhaustive_and_exclusive(self):
        b = self.res["B_consumer_key_without_config"]
        rows, counts = b["rows"], b["counts"]
        self.assertEqual(sum(counts.values()), len(rows))
        self.assertEqual(sorted(counts), sorted(CLASSES))
        for key in CLASSES:
            self.assertEqual(counts[key],
                             sum(1 for r in rows if r["classification"] == key))
        self.assertEqual(counts["candidate_defect"], 0)
        self.assertEqual(counts["param_unresolved"], 0)
        self.assertTrue(all(r.get("file") and r.get("line") for r in rows))

    def test_06_v3_uses_33_task_packs_not_30_chapters(self):
        c = self.res["C_rules_idle"]
        self.assertEqual(c["rule_count"], 17)
        self.assertEqual(c["packs_read"], 33)
        self.assertEqual(c["chapters_read"], 30)
        self.assertEqual(c["packs_without_body"], [])
        self.assertEqual(c["structural_problems"], [])
        self.assertIn("质检任务", c["corpus_source"])
        self.assertEqual(len(c["zero_hit"]), 8)

    def test_07_zero_hit_evidence_lines(self):
        rows = self.res["C_zero_hit_not_known"]
        self.assertEqual(len(rows), 8)
        for r in rows:
            self.assertTrue(r["evidence"].startswith("config.json:"))
            self.assertGreater(int(r["evidence"].split(":")[1]), 0)
            self.assertEqual(r["packs_with_hit"], 0)
            self.assertEqual(r["chapters_with_hit"], 0)

    def test_08_cli_all_consumed(self):
        d = self.res["D_cli"]
        self.assertEqual(len(d["declared"]), 13)
        self.assertEqual(d["not_consumed"], [])
        self.assertIn("route_off", d["consumed"])
        self.assertIn("uat5_fault_expert", d["consumed"])

    def test_09_k8_strict_consumption(self):
        rows = {r["key"]: r for r in self.res["D_k8"]["keys"]}
        self.assertEqual(len(rows), self.res["D_k8"]["total"])
        # 这两个键曾被首版按「任意字符串出现」误判为已传递，收紧后须仍有真实消费点。
        for key, site in (("temporal_store", "run_pipeline.py"),
                          ("transition_block_on_forbidden", "transition.py")):
            self.assertEqual(rows[key]["classification"], "transmitted")
            self.assertTrue(any(s.startswith(site + ":")
                                for s in rows[key]["consumers"]), rows[key])
        self.assertEqual(rows["product"]["classification"], "meta_only")
        self.assertEqual(rows["version"]["classification"], "meta_only")

    def test_10_k8_real_not_transmitted(self):
        nt = self.res["D_k8"]["not_transmitted"]
        self.assertEqual(sorted(nt), ["temporal_enabled", "transition_enabled"])
        rows = {r["key"]: r for r in self.res["D_k8"]["keys"]}
        for key in nt:
            self.assertTrue(rows[key]["evidence"].startswith("k8_config.py:"))
            self.assertEqual(rows[key]["consumers"], [])

    def test_11_audit_is_read_only(self):
        with io.open(_path("c135_closure_audit.py"), encoding="utf-8") as f:
            src = f.read()
        tree = ast.parse(src)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
        self.assertNotIn("run_pipeline", imported)
        # 唯一写文件是审计结果 JSON，目标必须是隔离目录。
        self.assertIn('"output", "c135_closure_audit"', src)
        self.assertNotIn("config.json\", \"w\"", src)
        self.assertNotIn("routing_rules\", \"w\"", src)

    def test_12_deterministic_rerun(self):
        """确定性只比环境无关的门槛起见字段。

        CI 纯净克隆不含未入库的 30 章辅助语料（output/c087_xuanhuan_corpus/
        chapters），辅助口径 chapters_read 会是 0 而非本机 30。判据 V3 只要求
        33 包质检正文，辅助 30 章明确不进门槛；把辅助字段纳入逐字比较会让
        「同环境确定性」误变成「跨环境资产一致性」（C128 已裁决过的同型错误）。
        """
        out = tempfile.mkdtemp(prefix="c135_closure_")
        r = subprocess.run([sys.executable, _path("c135_closure_audit.py"),
                            "--out-root", out], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        a = _read_json(_path(RESULT))
        b = _read_json(os.path.join(out, "audit_result.json"))

        def normalized(d):
            d = json.loads(json.dumps(d, ensure_ascii=False))
            d.pop("generated_at", None)
            c = d["C_rules_idle"]
            c.pop("chapters_read", None)
            for row in c.get("zero_hit", []) + c.get("hit", []):
                row.pop("chapters_with_hit", None)
            for g in d["validity_gates"]:
                if g["id"] == "V3":
                    g["detail"] = "V3 normalized"
            return d

        self.assertEqual(normalized(a), normalized(b))
        # 门槛相关字段必须在两种环境都保持真值，不得因归一化被掩盖。
        self.assertEqual(b["C_rules_idle"]["packs_read"], 33)
        self.assertEqual(b["C_rules_idle"]["structural_problems"], [])
        self.assertEqual(b["verdict"], "OPEN_DEFECT")
        self.assertTrue(all(g["ok"] for g in b["validity_gates"]))

    def test_13_existing_qa_c135_not_clobbered(self):
        with io.open(_path("qa_c135.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("chapter_rhythm_probe", src)
        self.assertIn("T135", src)
        self.assertNotIn("closure_audit", src)


if __name__ == "__main__":
    unittest.main()
