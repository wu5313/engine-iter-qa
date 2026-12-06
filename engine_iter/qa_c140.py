# -*- coding: utf-8 -*-
"""qa_c140.py — C140 消歧命名守卫（独立路径，不复用执行器判定）"""
import ast
import hashlib
import io
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CRITERIA_SHA256_LF = "2db5c776b351a292228d602a8fa5c012517bedb27e0390e8b5616198c4a8b996"
CRITERIA_HASH = "2c380480d9be3123fd84299aa5259907c54738d23d9d0452a14cd39ba3e41d2b"


def _read(path):
    with io.open(path, "rb") as fh:
        return fh.read()


def _json(path):
    return json.loads(_read(path).decode("utf-8"))


def _sha_lf(raw):
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


class T140(unittest.TestCase):
    def test_01_criteria_double_hash(self):
        raw = _read(os.path.join(HERE, "c140_g_namespace_criteria.json"))
        c = json.loads(raw.decode("utf-8"))
        self.assertEqual(_sha_lf(raw), CRITERIA_SHA256_LF)
        self.assertEqual(c["criteria_hash"], CRITERIA_HASH)
        recomputed = hashlib.sha256(json.dumps(
            {k: v for k, v in c.items() if k != "criteria_hash"},
            ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()
        self.assertEqual(recomputed, CRITERIA_HASH)
        self.assertEqual(c["eol_policy"], "lf_normalized")
        self.assertEqual(c["status"], "locked_before_running")

    def test_02_three_namespaces_defined(self):
        c = _json(os.path.join(HERE, "c140_g_namespace_criteria.json"))
        ns = c["namespaces"]
        self.assertEqual(sorted(ns.keys()), ["GE", "MG", "VG"])
        self.assertEqual(len(ns["GE"]["members"]), 4)
        self.assertEqual(len(ns["MG"]["members"]), 5)
        self.assertIn("VG-C139-1", ns["VG"]["members"])
        for key in ("GE", "MG", "VG"):
            self.assertTrue(ns[key]["source_of_truth"])
            self.assertFalse(ns[key]["renamed_in_production"])

    def test_03_no_g8_namespace(self):
        c = _json(os.path.join(HERE, "c140_g_namespace_criteria.json"))
        ns = c["namespaces"]
        for key in ("GE", "MG", "VG"):
            for k in ns[key]["members"]:
                self.assertNotIn("G8", k)
        view = _json(os.path.join(HERE, "output", "c140_g_namespace", "namespace_map.json"))
        self.assertIn("CPU", view["g8_status"])

    def test_04_production_identifiers_unchanged(self):
        tree = ast.parse(_read(os.path.join(HERE, "generation.py")).decode("utf-8"))
        guides = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name) and t.id == "GUIDES" and isinstance(node.value, ast.Dict):
                        guides = {k.value for k in node.value.keys if isinstance(k, ast.Constant)}
        self.assertEqual(guides, {"G1", "G2", "G3", "G4"})
        cfg = _json(os.path.join(HERE, "config.json"))
        bound = {r.get("gen_expert") for r in cfg.get("routing_rules", []) if r.get("gen_expert")}
        self.assertEqual(bound, guides)
        c127 = _json(os.path.join(HERE, "c127_five_gate_contract.json"))
        self.assertEqual([g["id"] for g in c127["gates"]], ["G1", "G2", "G3", "G4", "G5"])
        self.assertTrue(c127["criteria_hash"].startswith("eb61c00d"))

    def test_05_manifest_artifacts_byte_identical(self):
        man = _json(os.path.join(HERE, "c140_g_namespace_manifest.json"))
        self.assertEqual(man["count"], len(man["files"]))
        # C140 CI 修正：manifest 范围只含 git 入库工件；C136 未入库并行产物
        # 在纯净克隆不存在，另列 excluded_untracked，不参与存在性断言。
        # 门槛不放宽：入库工件仍逐字节复算 sha256_lf。
        self.assertEqual(man["count"], 31)
        self.assertEqual(man["excluded_untracked_count"],
                         len(man["excluded_untracked"]))
        for item in man["files"]:
            path = os.path.join(HERE, item["path"].replace("/", os.sep))
            self.assertTrue(os.path.exists(path), item["path"])
            self.assertEqual(_sha_lf(_read(path)), item["sha256_lf"], item["path"])

    def test_06_result_all_gates_ok(self):
        r = _json(os.path.join(HERE, "output", "c140_g_namespace", "result.json"))
        self.assertEqual(r["verdict"], "NAMESPACE_CLOSED")
        self.assertEqual([g["id"] for g in r["gates"]],
                         ["VG-C140-%d" % i for i in range(1, 7)])
        self.assertTrue(all(g["ok"] for g in r["gates"]))
        self.assertFalse(r["closure_hit"])

    def test_07_not_wired_to_main_chain(self):
        src = _read(os.path.join(HERE, "run_pipeline.py")).decode("utf-8")
        self.assertNotIn("g_namespace", src)
        self.assertNotIn("c140_g_namespace", src)
        tree = ast.parse(src)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
        self.assertNotIn("g_namespace", imported)

    def test_08_documentation_rule_present(self):
        c = _json(os.path.join(HERE, "c140_g_namespace_criteria.json"))
        doc = c["documentation_rule"]
        self.assertIn("GE1", doc["new_writing"])
        self.assertIn("MG1", doc["new_writing"])
        self.assertIn("VG-Cxxx", doc["new_writing"])
        not_auth = c["not_authorized"]
        self.assertTrue(not_auth["edit_historical_artifact"])
        self.assertTrue(not_auth["rename_production_identifier"])
        self.assertTrue(not_auth["add_generation_expert"])

    def test_09_view_members_canonical(self):
        view = _json(os.path.join(HERE, "output", "c140_g_namespace", "namespace_map.json"))
        ge = [m["canonical"] for m in view["namespaces"]["GE"]["members"]]
        mg = [m["canonical"] for m in view["namespaces"]["MG"]["members"]]
        self.assertEqual(ge, ["GE1", "GE2", "GE3", "GE4"])
        self.assertEqual(mg, ["MG1", "MG2", "MG3", "MG4", "MG5"])
        self.assertIn("VG-C139-5", view["namespaces"]["VG"]["members"])
        self.assertEqual(view["ambiguity"]["same_legacy_label_across_namespaces"],
                         ["G1", "G2", "G3", "G4"])

    def test_10_report_rendered(self):
        p = os.path.join(HERE, "output", "c140_g_namespace", "namespace_report.md")
        s = _read(p).decode("utf-8")
        for token in ("GE1", "MG5", "VG-C139", "i7-1165G7", "引用规范"):
            self.assertIn(token, s)


if __name__ == "__main__":
    unittest.main(verbosity=2)
