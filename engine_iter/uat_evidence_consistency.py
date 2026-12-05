"""UAT 签字证据一致性核验器（当前判据 C113，明确 supersedes C112）。

只读核验 uat/ 签字文档、output/ 客观工件与认领画像；不调用模型、不改门禁、不写正文。
代理工件只锁去噪语义指纹，不锁每次 pytest 重写都会变化的 executed_at 与 stdout_excerpt。
运行：python uat_evidence_consistency.py --dry-run
      python uat_evidence_consistency.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent
DEFAULT_CRITERIA = ROOT / "c113_uat_evidence_consistency_criteria.json"
EXPECTED_CRITERIA_SHA256 = "58379893dd6cd374e1b3aba90a734d4f6b408d9565be2a9b576d61a7918094c9"
DEFAULT_OUT = ROOT / "output" / "uat_evidence" / "uat_evidence_report_v2.json"


def sha256_file(path):
    p = pathlib.Path(path)
    if not p.is_file():
        return ""
    h = hashlib.sha256()
    with p.open("rb") as fp:
        for chunk in iter(lambda: fp.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text(path):
    return pathlib.Path(path).read_text(encoding="utf-8")


def proxy_semantic_sha256(path):
    """去掉代理工件的合法噪声字段后取规范化 JSON 指纹。"""
    obj = load_json(path)
    obj.pop("executed_at", None)
    for scenario in obj.get("scenarios", []):
        if isinstance(scenario, dict):
            scenario.pop("stdout_excerpt", None)
    canonical = json.dumps(obj, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_json(path):
    return json.loads(read_text(path))


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_sign_table(text, expected_ids):
    rows = {}
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("| UAT-"):
            continue
        cells = _cells(s)
        if len(cells) < 5 or cells[0] not in expected_ids:
            continue
        rows[cells[0]] = {
            "signer": cells[1],
            "date": cells[2],
            "exit": cells[3],
            "conclusion": cells[4],
        }
    return rows


def parse_claim_table(text):
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("| B（大奉打更人·玄幻）"):
            continue
        cells = _cells(s)
        if len(cells) < 5:
            return None
        return {
            "profile": cells[0],
            "path": cells[1].strip("`"),
            "signer": cells[2],
            "date": cells[3],
            "note": cells[4],
        }
    return None


def _add(checks, name, ok, detail):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})


def check_all(criteria_path=DEFAULT_CRITERIA):
    checks = []
    criteria_digest = sha256_file(criteria_path)
    _add(checks, "criteria_hash", criteria_digest == EXPECTED_CRITERIA_SHA256,
         "expected=%s actual=%s" % (EXPECTED_CRITERIA_SHA256, criteria_digest))
    criteria = load_json(criteria_path)

    _add(checks, "criteria_status_locked",
         criteria.get("status") == "locked_before_running",
         "status=%s" % criteria.get("status"))
    _add(checks, "criteria_supersedes_c112",
         criteria.get("supersedes") == "C112-ITER",
         "supersedes=%s" % criteria.get("supersedes"))

    locked = criteria.get("locked_artifacts", {})
    artifact_paths = {}
    for rel, expected in locked.items():
        if rel in ("external_profile", "proxy_semantic"):
            continue
        p = ROOT / rel
        actual = sha256_file(p)
        artifact_paths[rel] = str(p)
        _add(checks, "artifact_hash:" + rel, actual == expected,
             "expected=%s actual=%s" % (expected, actual))

    proxy_cfg = locked.get("proxy_semantic", {})
    proxy_path = ROOT / proxy_cfg.get("path", "output/uat_proxy/uat_proxy_report.json")
    proxy_fp = proxy_semantic_sha256(proxy_path) if proxy_path.is_file() else ""
    _add(checks, "proxy_semantic_hash", proxy_fp == proxy_cfg.get("sha256", ""),
         "expected=%s actual=%s excluded=%s" %
         (proxy_cfg.get("sha256", ""), proxy_fp, proxy_cfg.get("exclude_fields", [])))

    profile_cfg = locked.get("external_profile", {})
    profile_path = pathlib.Path(profile_cfg.get("path", ""))
    profile_digest = sha256_file(profile_path)
    _add(checks, "external_profile_hash", profile_digest == profile_cfg.get("sha256", ""),
         "expected=%s actual=%s" % (profile_cfg.get("sha256", ""), profile_digest))

    try:
        profile = load_json(profile_path)
        sc = profile.get("sentence_cv", {})
        band = [float(sc.get("p25")), float(sc.get("p75"))]
        p50 = float(sc.get("p50"))
        expected_band = [float(x) for x in profile_cfg.get("cv_band", [])]
        band_ok = len(band) == 2 and len(expected_band) == 2 and \
            all(abs(a - b) < 1e-9 for a, b in zip(band, expected_band))
        p50_ok = abs(p50 - float(profile_cfg.get("cv_p50", -1))) < 1e-9
        _add(checks, "external_profile_cv", band_ok and p50_ok,
             "band=%s p50=%s" % (band, p50))
    except Exception as exc:
        _add(checks, "external_profile_cv", False, "load_failed: %s" % exc)

    doc_cfg = criteria.get("document_integrity", {})
    plan_cfg = doc_cfg.get("uat_plan", {})
    plan_path = ROOT / plan_cfg.get("path", "uat/UAT_PLAN.md")
    plan_digest = sha256_file(plan_path)
    plan_text = read_text(plan_path) if plan_path.is_file() else ""
    for token in plan_cfg.get("must_contain", []):
        _add(checks, "uat_plan_contains:" + token[:24], token in plan_text,
             "token=%s" % token)
    for token in plan_cfg.get("must_not_contain", []):
        _add(checks, "uat_plan_absent:" + token[:24], token not in plan_text,
             "token=%s" % token)

    claim_cfg = doc_cfg.get("profile_claim", {})
    claim_path = ROOT / claim_cfg.get("path", "uat/候选画像认领清单.md")
    claim_digest = sha256_file(claim_path)
    claim_text = read_text(claim_path) if claim_path.is_file() else ""
    for token in claim_cfg.get("must_contain", []):
        _add(checks, "claim_contains:" + token[:24], token in claim_text,
             "token=%s" % token)
    for token in claim_cfg.get("must_not_contain", []):
        _add(checks, "claim_absent:" + token[:24], token not in claim_text,
             "token=%s" % token)

    expected = criteria.get("expected_scenarios", {})
    signer = criteria.get("expected_signer", "")
    date_re = re.compile(criteria.get("date_regex", r"^$"))
    forbidden = set(criteria.get("forbidden_signer_values", []))
    rows = parse_sign_table(plan_text, set(expected.keys()))
    _add(checks, "signature_rows_complete", set(rows) == set(expected.keys()),
         "found=%s expected=%s" % (sorted(rows), sorted(expected.keys())))
    for sid, exp in expected.items():
        row = rows.get(sid, {})
        got_signer = row.get("signer", "")
        got_date = row.get("date", "")
        got_exit = row.get("exit", "")
        got_conclusion = row.get("conclusion", "")
        ok = (
            got_signer == signer
            and got_signer not in forbidden
            and bool(date_re.match(got_date))
            and got_exit == str(exp.get("exit"))
            and got_conclusion == exp.get("conclusion", "")
        )
        _add(checks, "signature_row:" + sid, ok,
             "signer=%s date=%s exit=%s conclusion_match=%s" %
             (got_signer, got_date, got_exit, got_conclusion == exp.get("conclusion", "")))

    overall = "5 场景判据与实测一致，UAT-4 认领画像已确认，需求符合性予以确认"
    _add(checks, "uat_overall_conclusion", overall in plan_text, "overall=%s" % overall)

    claim = parse_claim_table(claim_text)
    claim_ok = bool(claim) and claim.get("signer") == signer and \
        bool(date_re.match(claim.get("date", "")))
    _add(checks, "claim_signature", claim_ok,
         "profile=%s signer=%s date=%s" %
         (claim.get("profile") if claim else None,
          claim.get("signer") if claim else None,
          claim.get("date") if claim else None))
    checkbox_line = ""
    for line in claim_text.splitlines():
        if "作者确认该画像归属其真实项目" in line:
            checkbox_line = line.strip()
            break
    checkbox_ok = "☑ 是" in checkbox_line and "代填形式标记" in checkbox_line
    _add(checks, "claim_checkbox_audit_trail", checkbox_ok,
         "line=%s" % checkbox_line)

    prepared = load_json(ROOT / "output/uat_prepared/uat_prepared.json")
    _add(checks, "prepared_status",
         prepared.get("status") == "prepared_pending_author_signature",
         "status=%s" % prepared.get("status"))
    pmap = {s.get("id"): s for s in prepared.get("scenarios", [])}
    for sid in ("UAT-1", "UAT-2", "UAT-3"):
        s = pmap.get(sid, {})
        exp = expected.get(sid, {})
        ok = (
            s.get("status") == "prepared"
            and s.get("exit") == exp.get("exit")
            and s.get("conclusion") == exp.get("conclusion")
            and s.get("checks", {}).get("exit_matches") is True
            and s.get("checks", {}).get("report_text_matches") is True
        )
        _add(checks, "prepared_evidence:" + sid, ok,
             "exit=%s conclusion_match=%s checks=%s" %
             (s.get("exit"), s.get("conclusion") == exp.get("conclusion"), s.get("checks")))

    with_profile = load_json(ROOT / "output/uat_prepared_with_profile/uat_prepared.json")
    _add(checks, "with_profile_status",
         with_profile.get("status") == "prepared_pending_author_signature",
         "status=%s" % with_profile.get("status"))
    wmap = {s.get("id"): s for s in with_profile.get("scenarios", [])}
    u4 = wmap.get("UAT-4", {})
    u4exp = expected.get("UAT-4", {})
    evidence_text = "\n".join(str(x) for x in u4.get("evidence", []))
    u4_ok = (
        u4.get("status") == "prepared"
        and u4.get("exit") == u4exp.get("exit")
        and u4.get("conclusion") == u4exp.get("conclusion")
        and all(token in evidence_text for token in u4exp.get("evidence_required", []))
    )
    _add(checks, "with_profile_evidence:UAT-4", u4_ok,
         "exit=%s evidence=%s" % (u4.get("exit"), evidence_text[:240]))

    proxy = load_json(ROOT / "output/uat_proxy/uat_proxy_report.json")
    proxy_boundary = criteria.get("proxy_boundary", {})
    _add(checks, "proxy_status_boundary",
         proxy.get("status") == proxy_boundary.get("proxy_status"),
         "status=%s" % proxy.get("status"))
    pproxy = {str(s.get("id", "")): s for s in proxy.get("scenarios", [])}
    u5 = pproxy.get("UAT-5", {})
    u5exp = expected.get("UAT-5", {})
    report_excerpt = str(u5.get("report_excerpt", ""))
    u5_ok = (
        u5.get("exit") == u5exp.get("exit")
        and u5.get("mode") == u5exp.get("proxy_mode_required")
        and u5.get("proxy_result") == u5exp.get("proxy_result_required")
        and u5exp.get("conclusion", "") in report_excerpt
    )
    _add(checks, "proxy_evidence:UAT-5", u5_ok,
         "exit=%s mode=%s result=%s" %
         (u5.get("exit"), u5.get("mode"), u5.get("proxy_result")))

    ok = all(c["ok"] for c in checks)
    verdict = criteria.get("decision", {}).get("pass_verdict" if ok else "fail_verdict", "")
    return {
        "change_id": criteria.get("change_id", ""),
        "verdict": verdict,
        "ok": ok,
        "criteria_sha256": criteria_digest,
        "document_sha256": {
            "uat/UAT_PLAN.md": plan_digest,
            "uat/候选画像认领清单.md": claim_digest,
        },
        "artifact_sha256": {
            rel: sha256_file(p) for rel, p in artifact_paths.items()
        },
        "external_profile_sha256": profile_digest,
        "proxy_byte_sha256_audit_only": sha256_file(proxy_path),
        "proxy_semantic_sha256": proxy_fp,
        "counts": {
            "total": len(checks),
            "passed": sum(1 for c in checks if c["ok"]),
            "failed": sum(1 for c in checks if not c["ok"]),
        },
        "checks": checks,
        "boundary": {
            "does_not_change_gate": True,
            "does_not_upgrade_uat5_to_cli_e2e": True,
            "supersedes_c112": True,
            "local_model_calls": 0,
            "network_calls": 0,
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--criteria", default=str(DEFAULT_CRITERIA))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--dry-run", action="store_true", help="只核验不落盘")
    args = parser.parse_args(argv)

    report = check_all(args.criteria)
    if not args.dry_run:
        out = pathlib.Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
        print("report=%s" % out)
    print("verdict=%s passed=%s/%s" %
          (report["verdict"], report["counts"]["passed"], report["counts"]["total"]))
    for c in report["checks"]:
        if not c["ok"]:
            print("FAIL %s :: %s" % (c["name"], c["detail"]))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
