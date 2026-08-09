"""The project claims FHIR R4B. These tests hold the shipped data to that claim.

`import fhir.resources.bundle` resolves to R5 in fhir.resources 8.x, which is how
R5-shaped data previously passed as R4B. These tests validate against
`fhir.resources.R4B.*` explicitly.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fhir.resources")

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from normalize_to_r4b import normalize_bundle, validate_r4b  # noqa: E402


def _assert_r4b_clean(bundle: dict[str, Any]) -> None:
    report = validate_r4b(bundle)
    failures = {rtype: dict(entry["errors"]) for rtype, entry in report.items() if entry["failed"]}

    assert not failures, f"resources are not valid FHIR R4B: {failures}"


def test_mini_fixture_is_r4b(mini_bundle: dict[str, Any]) -> None:
    _assert_r4b_clean(mini_bundle)


def test_shipped_demo_bundle_is_r4b(demo_bundle: dict[str, Any]) -> None:
    _assert_r4b_clean(demo_bundle)


def test_r5_shapes_are_rejected() -> None:
    """Guard the guard: R5 data must fail R4B validation."""
    r5_bundle = {
        "resourceType": "Bundle",
        "entry": [
            {
                "resource": {
                    "resourceType": "Encounter",
                    "id": "e1",
                    "status": "finished",
                    "class": [{"coding": [{"code": "AMB"}]}],
                    "subject": {"reference": "Patient/p1"},
                    "actualPeriod": {"start": "2026-01-01"},
                }
            }
        ],
    }

    report = validate_r4b(r5_bundle)

    assert report["Encounter"]["failed"] == 1


def test_normalizer_converts_r5_to_r4b() -> None:
    r5_bundle = {
        "resourceType": "Bundle",
        "entry": [
            {
                "resource": {
                    "resourceType": "Encounter",
                    "id": "e1",
                    "status": "finished",
                    "class": [{"coding": [{"code": "AMB"}]}],
                    "subject": {"reference": "Patient/p1"},
                    "actualPeriod": {"start": "2026-01-01"},
                    "participant": [{"actor": {"reference": "Practitioner/x"}}],
                }
            },
            {
                "resource": {
                    "resourceType": "MedicationRequest",
                    "id": "m1",
                    "status": "active",
                    "intent": "order",
                    "subject": {"reference": "Patient/p1"},
                    "medication": {"concept": {"text": "metformin"}},
                }
            },
        ],
    }

    normalized = normalize_bundle(r5_bundle)

    _assert_r4b_clean(normalized)
    encounter = normalized["entry"][0]["resource"]
    assert encounter["period"] == {"start": "2026-01-01"}
    assert encounter["class"] == {"code": "AMB"}
    assert encounter["participant"][0]["individual"] == {"reference": "Practitioner/x"}
    request = normalized["entry"][1]["resource"]
    assert request["medicationCodeableConcept"] == {"text": "metformin"}
