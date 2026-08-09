"""
Validate a FHIR bundle against **R4B** models, resource by resource.

`import fhir.resources.bundle` resolves to R5 in fhir.resources 8.x, so
validating through the top-level import silently accepts R5 data. This script
validates every resource against `fhir.resources.R4B.*` instead, and exits
non-zero if any resource fails.

Usage:
    python scripts/validate_bundle.py <bundle.json|bundle.json.gz>
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from normalize_to_r4b import _load, validate_r4b  # noqa: E402


def validate(path: Path) -> int:
    bundle = _load(path)
    report = validate_r4b(bundle)

    total_ok = sum(entry["ok"] for entry in report.values())
    total_failed = sum(entry["failed"] for entry in report.values())
    total_skipped = sum(entry["skipped"] for entry in report.values())

    for rtype, entry in report.items():
        if entry["skipped"]:
            print(f"{rtype:26s} skipped ({entry['skipped']} resources, no R4B model mapped)")
            continue
        status = "ok" if entry["failed"] == 0 else "FAILED"
        print(f"{rtype:26s} {status:6s} ok={entry['ok']:6d} failed={entry['failed']:5d}")
        for message, count in entry["errors"].most_common(3):
            print(f"    {count:5d}x {message}")

    print(f"\nR4B: {total_ok} valid, {total_failed} invalid, {total_skipped} skipped")
    return 1 if total_failed else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: validate_bundle.py <bundle.json|bundle.json.gz>", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(validate(Path(sys.argv[1])))
