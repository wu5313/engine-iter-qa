"""Generate a structured, offline tool-version snapshot for the semgrep pin audit.

No network access. Uses only importlib.metadata + packaging.
"""
import importlib.metadata as md
import json
import platform
import sys
from datetime import datetime, timezone

from packaging.requirements import Requirement
from packaging.version import Version, InvalidVersion

OUT = "_tool_versions.json"

# Packages relevant to the semgrep pin-conflict analysis.
TARGETS = [
    "semgrep",
    "mcp",
    "wcmatch",
    "bracex",
    "opentelemetry-api",
    "opentelemetry-sdk",
    "opentelemetry-proto",
    "opentelemetry-exporter-otlp-proto-common",
    "opentelemetry-exporter-otlp-proto-http",
    "opentelemetry-semantic-conventions",
    "opentelemetry-instrumentation",
    "opentelemetry-instrumentation-requests",
    "opentelemetry-instrumentation-threading",
    "opentelemetry-util-http",
    "opentelemetry-exporter-http-transport",
    "opentelemetry-exporter-otlp-common",
]


def installed_version(name):
    try:
        return md.version(name)
    except md.PackageNotFoundError:
        return None


def satisfies(installed, spec_str):
    """Return (bool, detail) for whether installed version meets the specifier."""
    if installed is None:
        return False, "not installed"
    try:
        v = Version(installed)
    except InvalidVersion:
        return False, f"unparseable version {installed!r}"
    try:
        ok = v in Requirement(f"x{spec_str}").specifier
        return ok, "ok" if ok else "mismatch"
    except Exception as e:  # noqa: BLE001 - diagnostic only
        return False, f"spec parse error: {e}"


# Collect semgrep's declared requirements (Requires-Dist).
semgrep_reqs = []
try:
    dist = md.distribution("semgrep")
    for raw in dist.metadata.get_all("Requires-Dist", []) or []:
        semgrep_reqs.append(raw)
except md.PackageNotFoundError:
    pass

# Focus on the three families named in the task plus their otlp siblings.
FOCUS = {"mcp", "opentelemetry-api", "opentelemetry-sdk",
         "opentelemetry-exporter-otlp-proto-http", "wcmatch"}

conflicts = []
semgrep_pins = []
for raw in semgrep_reqs:
    try:
        req = Requirement(raw)
    except Exception:  # noqa: BLE001
        continue
    name = req.name.lower()
    if name not in FOCUS:
        continue
    spec = str(req.specifier) if req.specifier else ""
    inst = installed_version(req.name)
    ok, detail = satisfies(inst, spec)
    rec = {
        "requirement": raw,
        "package": req.name,
        "semgrep_specifier": spec,
        "installed_version": inst,
        "satisfied": ok,
        "detail": detail,
    }
    semgrep_pins.append(rec)
    if not ok:
        conflicts.append(rec)

snapshot = {
    "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    "offline": True,
    "python": {
        "version": sys.version,
        "executable": sys.executable,
        "platform": platform.platform(),
    },
    "installed_versions": {
        name: installed_version(name) for name in TARGETS
    },
    "semgrep": {
        "installed_version": installed_version("semgrep"),
        "declared_requirements_focus": semgrep_pins,
    },
    "conflicts": conflicts,
    "conflict_count": len(conflicts),
}

with open(OUT, "w", encoding="utf-8") as f:
    json.dump(snapshot, f, indent=2, ensure_ascii=False)
    f.write("\n")

print(f"wrote {OUT}: {len(conflicts)} conflicts among {len(semgrep_pins)} focus pins")
for c in conflicts:
    print(f"  - {c['package']}: pin {c['semgrep_specifier']} vs installed {c['installed_version']}")
