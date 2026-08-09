"""
Normalize a Synthea FHIR bundle to FHIR R4B.

Synthea's R5 exporter (and the earlier, misnamed convert_r4_to_r4b.py in this
repo) emit R5 spellings for several resources: Encounter.actualPeriod,
MedicationRequest.medication as a CodeableReference, DocumentReference.context
as a list of References, and so on. R4B keeps the R4 spellings for all of
these. This script rewrites those fields back to R4B and validates the result
against fhir.resources.R4B models.

Note that `import fhir.resources.X` resolves to R5 in fhir.resources 8.x. R4B
models live under `fhir.resources.R4B.X`. Validating against the top-level
import is what previously let R5 data pass as "R4B".

Usage:
    python scripts/normalize_to_r4b.py IN.json[.gz] OUT.json.gz [--keep-only-served]
"""

from __future__ import annotations

import argparse
import gzip
import importlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

# Resource types this MCP server actually reads. Everything else in a Synthea
# bundle (Claim, ExplanationOfBenefit, ImagingStudy, ...) is dead weight for a
# demo bundle and is dropped when --keep-only-served is passed.
SERVED_TYPES = frozenset(
    {
        "Patient",
        "Observation",
        "Encounter",
        "MedicationRequest",
        "MedicationAdministration",
        "Medication",
        "Condition",
        "DocumentReference",
        "SupplyDelivery",
        "Organization",
        "Practitioner",
    }
)

# Shared resources kept regardless of which patients are retained, because
# clinical resources reference them.
_ALWAYS_KEEP = frozenset({"Organization", "Practitioner", "Medication"})

# resourceType -> fhir.resources.R4B submodule name, for validation.
_R4B_MODULES = {
    "Patient": "patient",
    "Observation": "observation",
    "Encounter": "encounter",
    "MedicationRequest": "medicationrequest",
    "MedicationAdministration": "medicationadministration",
    "Medication": "medication",
    "Condition": "condition",
    "DocumentReference": "documentreference",
    "SupplyDelivery": "supplydelivery",
    "Organization": "organization",
    "Practitioner": "practitioner",
}


def _split_codeable_references(items: list[dict[str, Any]]) -> tuple[list, list]:
    """Split an R5 CodeableReference list into (concepts, references) for R4B."""
    concepts: list[dict[str, Any]] = []
    refs: list[dict[str, Any]] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        # Encounter.reason wraps its CodeableReferences in a .value list.
        values = item.get("value") if isinstance(item.get("value"), list) else [item]
        for value in values:
            if not isinstance(value, dict):
                continue
            if "concept" in value:
                concepts.append(value["concept"])
            elif "reference" in value:
                refs.append(value["reference"])
            elif "coding" in value or "text" in value:
                concepts.append(value)
    return concepts, refs


def _demote_reason(resource: dict[str, Any]) -> None:
    """R5 `reason` (CodeableReference list) -> R4B reasonCode / reasonReference."""
    if "reason" not in resource:
        return
    concepts, refs = _split_codeable_references(resource.pop("reason"))
    if concepts:
        resource.setdefault("reasonCode", []).extend(concepts)
    if refs:
        resource.setdefault("reasonReference", []).extend(refs)


def _demote_medication(resource: dict[str, Any]) -> None:
    """R5 `medication` (CodeableReference) -> R4B medicationCodeableConcept/Reference."""
    med = resource.pop("medication", None)
    if not isinstance(med, dict):
        if med is not None:
            resource["medication"] = med
        return
    if "concept" in med:
        resource["medicationCodeableConcept"] = med["concept"]
    elif "reference" in med:
        resource["medicationReference"] = med["reference"]


def fix_encounter(r: dict[str, Any]) -> dict[str, Any]:
    """R5 Encounter -> R4B Encounter."""
    # class: list[CodeableConcept] -> Coding
    cls = r.get("class")
    if isinstance(cls, list):
        coding = None
        for entry in cls:
            if isinstance(entry, dict) and entry.get("coding"):
                coding = entry["coding"][0]
                break
        if coding is not None:
            r["class"] = coding
        else:
            r.pop("class", None)

    if "actualPeriod" in r:
        r["period"] = r.pop("actualPeriod")
    if "admission" in r:
        r["hospitalization"] = r.pop("admission")

    for participant in r.get("participant", []) or []:
        if isinstance(participant, dict) and "actor" in participant:
            participant["individual"] = participant.pop("actor")

    _demote_reason(r)
    return r


def fix_medication_request(r: dict[str, Any]) -> dict[str, Any]:
    """R5 MedicationRequest -> R4B MedicationRequest."""
    _demote_medication(r)
    _demote_reason(r)

    # R5 `reported` boolean -> R4B reportedBoolean choice element.
    if isinstance(r.get("reported"), bool):
        r["reportedBoolean"] = r.pop("reported")

    for dosage in r.get("dosageInstruction", []) or []:
        if not isinstance(dosage, dict):
            continue
        # R5 Dosage.asNeeded (boolean) -> R4B asNeededBoolean choice element.
        if isinstance(dosage.get("asNeeded"), bool):
            dosage["asNeededBoolean"] = dosage.pop("asNeeded")
        # R5 Dosage.asNeededFor (CodeableConcept list) -> R4B asNeededCodeableConcept.
        as_needed_for = dosage.pop("asNeededFor", None)
        if isinstance(as_needed_for, list) and as_needed_for:
            dosage.pop("asNeededBoolean", None)
            dosage["asNeededCodeableConcept"] = as_needed_for[0]
    return r


def fix_medication_administration(r: dict[str, Any]) -> dict[str, Any]:
    """R5 MedicationAdministration -> R4B MedicationAdministration."""
    _demote_medication(r)
    _demote_reason(r)

    if "encounter" in r:
        r["context"] = r.pop("encounter")
    # Synthea spells the R5 field "occurence..." (sic); accept both spellings.
    for r5_key, r4b_key in (
        ("occurenceDateTime", "effectiveDateTime"),
        ("occurrenceDateTime", "effectiveDateTime"),
        ("occurencePeriod", "effectivePeriod"),
        ("occurrencePeriod", "effectivePeriod"),
    ):
        if r5_key in r:
            r[r4b_key] = r.pop(r5_key)
    return r


def fix_supply_delivery(r: dict[str, Any]) -> dict[str, Any]:
    """R5 SupplyDelivery -> R4B SupplyDelivery."""
    supplied = r.get("suppliedItem")
    if isinstance(supplied, list):
        supplied = supplied[0] if supplied else None
        if supplied is None:
            r.pop("suppliedItem", None)
            return r
        r["suppliedItem"] = supplied
    if isinstance(supplied, dict):
        item = supplied.pop("item", None)
        if isinstance(item, dict):
            if "concept" in item:
                supplied["itemCodeableConcept"] = item["concept"]
            elif "reference" in item:
                supplied["itemReference"] = item["reference"]
    return r


def fix_document_reference(r: dict[str, Any]) -> dict[str, Any]:
    """R5 DocumentReference -> R4B DocumentReference."""
    context = r.get("context")
    if isinstance(context, list):
        encounters = [c for c in context if isinstance(c, dict) and "reference" in c]
        if encounters:
            r["context"] = {"encounter": encounters}
        else:
            r.pop("context", None)

    # R5 content[].profile -> R4B content[].format (first profile coding wins).
    for content in r.get("content", []) or []:
        if not isinstance(content, dict):
            continue
        profiles = content.pop("profile", None)
        if isinstance(profiles, list) and profiles:
            coding = profiles[0].get("valueCoding") if isinstance(profiles[0], dict) else None
            if coding:
                content["format"] = coding
    return r


_FIXERS = {
    "Encounter": fix_encounter,
    "MedicationRequest": fix_medication_request,
    "MedicationAdministration": fix_medication_administration,
    "SupplyDelivery": fix_supply_delivery,
    "DocumentReference": fix_document_reference,
}


def normalize_resource(resource: dict[str, Any]) -> dict[str, Any]:
    """Apply the R4B fixer for this resource type, if any."""
    fixer = _FIXERS.get(resource.get("resourceType", ""))
    return fixer(resource) if fixer else resource


def normalize_bundle(bundle: dict[str, Any], keep_only_served: bool = False) -> dict[str, Any]:
    """Return a new bundle whose resources use R4B spellings."""
    entries = []
    for entry in bundle.get("entry", []) or []:
        resource = entry.get("resource")
        if not isinstance(resource, dict):
            continue
        if keep_only_served and resource.get("resourceType") not in SERVED_TYPES:
            continue
        new_entry = dict(entry)
        new_entry["resource"] = normalize_resource(json.loads(json.dumps(resource)))
        entries.append(new_entry)
    out = dict(bundle)
    out["entry"] = entries
    return out


def validate_r4b(bundle: dict[str, Any], sample_per_type: int | None = None) -> dict[str, Any]:
    """Validate bundle resources against fhir.resources.R4B models.

    Returns a report: {resource_type: {"ok": int, "failed": int, "errors": Counter}}.
    """
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in bundle.get("entry", []) or []:
        resource = entry.get("resource")
        if isinstance(resource, dict) and resource.get("resourceType"):
            by_type[resource["resourceType"]].append(resource)

    report: dict[str, Any] = {}
    for rtype, resources in sorted(by_type.items()):
        module_name = _R4B_MODULES.get(rtype)
        if module_name is None:
            report[rtype] = {"ok": 0, "failed": 0, "skipped": len(resources), "errors": Counter()}
            continue
        model = getattr(importlib.import_module(f"fhir.resources.R4B.{module_name}"), rtype)
        subset = resources if sample_per_type is None else resources[:sample_per_type]
        ok = 0
        errors: Counter[str] = Counter()
        for resource in subset:
            try:
                model.model_validate(resource)
                ok += 1
            except Exception as exc:  # noqa: BLE001 - collecting validation errors
                errors[str(exc).splitlines()[0][:120]] += 1
        report[rtype] = {
            "ok": ok,
            "failed": len(subset) - ok,
            "skipped": 0,
            "errors": errors,
        }
    return report


def _load(path: Path) -> dict[str, Any]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as f:
        return json.load(f)  # type: ignore[no-any-return]


def _dump(bundle: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".gz":
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump(bundle, f, separators=(",", ":"))
    else:
        with path.open("wt", encoding="utf-8") as f:
            json.dump(bundle, f, separators=(",", ":"))


def main() -> int:
    parser = argparse.ArgumentParser(prog="normalize_to_r4b")
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--keep-only-served",
        action="store_true",
        help="drop resource types this MCP server never reads",
    )
    parser.add_argument(
        "--max-patients",
        type=int,
        default=None,
        help="keep only the first N patients and the resources referencing them",
    )
    args = parser.parse_args()

    bundle = _load(args.input)
    normalized = normalize_bundle(bundle, keep_only_served=args.keep_only_served)

    if args.max_patients is not None:
        normalized = subset_patients(normalized, args.max_patients)

    report = validate_r4b(normalized)
    total_failed = sum(entry["failed"] for entry in report.values())
    for rtype, entry in report.items():
        status = "ok" if entry["failed"] == 0 else "FAILED"
        line = f"{rtype:26s} {status:6s} ok={entry['ok']:6d} failed={entry['failed']:5d}"
        if entry["skipped"]:
            line += f" skipped={entry['skipped']}"
        print(line)
        for message, count in entry["errors"].most_common(3):
            print(f"    {count:5d}x {message}")

    if total_failed:
        print(f"\nR4B validation FAILED: {total_failed} resources")
        return 1

    _dump(normalized, args.output)
    n = len(normalized.get("entry", []))
    size_mb = args.output.stat().st_size / 1e6
    print(f"\nR4B validation passed. Wrote {n} entries to {args.output} ({size_mb:.2f} MB)")
    return 0


def subset_patients(bundle: dict[str, Any], max_patients: int) -> dict[str, Any]:
    """Keep the first N patients plus every resource that references them."""
    entries = bundle.get("entry", []) or []
    patient_ids = [
        e["resource"]["id"]
        for e in entries
        if e.get("resource", {}).get("resourceType") == "Patient"
    ][:max_patients]
    keep_ids = set(patient_ids)

    def references_kept_patient(resource: dict[str, Any]) -> bool:
        for key in ("subject", "patient"):
            ref = resource.get(key, {})
            if isinstance(ref, dict):
                target = str(ref.get("reference", ""))
                if any(target.endswith(pid) for pid in keep_ids):
                    return True
        return False

    kept = []
    for entry in entries:
        resource = entry.get("resource", {})
        rtype = resource.get("resourceType")
        if rtype == "Patient":
            if resource.get("id") in keep_ids:
                kept.append(entry)
        elif rtype in _ALWAYS_KEEP or references_kept_patient(resource):
            kept.append(entry)

    out = dict(bundle)
    out["entry"] = kept
    return out


if __name__ == "__main__":
    raise SystemExit(main())
