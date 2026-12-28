from __future__ import annotations

import json

from fhir_mcp.backend.in_memory import InMemoryBackend
from fhir_mcp.tools.medications import TOOL_DEF, get_medications, handle


def test_returns_resources_for_patient(backend: InMemoryBackend) -> None:
    results = get_medications(backend, patient_id="p1")

    assert len(results) >= 1
    assert all(r["resourceType"] == "MedicationRequest" for r in results)


def test_scoped_to_requested_patient(backend: InMemoryBackend) -> None:
    for patient_id in ("p1", "p2", "p3"):
        for resource in get_medications(backend, patient_id=patient_id):
            assert resource["subject"]["reference"].endswith(patient_id)


def test_empty_patient_id_returns_error_not_everyone(backend: InMemoryBackend) -> None:
    payload = json.loads(handle(backend, {"patient_id": ""})[0].text)

    assert "error" in payload
    assert "resources" not in payload


def test_unknown_patient_returns_empty_envelope(backend: InMemoryBackend) -> None:
    payload = json.loads(handle(backend, {"patient_id": "nobody"})[0].text)

    assert payload["total"] == 0
    assert payload["resources"] == []


def test_handle_returns_bounded_envelope(backend: InMemoryBackend) -> None:
    payload = json.loads(handle(backend, {"patient_id": "p1"})[0].text)

    assert payload["resource_type"] == "MedicationRequest"
    assert payload["patient_id"] == "p1"


def test_tool_schema_is_documented() -> None:
    props = TOOL_DEF.inputSchema["properties"]

    assert "patient_id" in props
    assert TOOL_DEF.description
    assert all(props[key].get("description") for key in props)


def test_response_bounded_on_real_data(demo_backend: InMemoryBackend, demo_patient_id: str) -> None:
    text = handle(demo_backend, {"patient_id": demo_patient_id})[0].text

    assert len(text) < 30_000, f"response was {len(text)} chars"
