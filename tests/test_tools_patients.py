from __future__ import annotations

import json

from fhir_mcp.backend.in_memory import InMemoryBackend
from fhir_mcp.tools.patients import TOOL_DEF, handle


def test_handle_returns_all_patients(backend: InMemoryBackend) -> None:
    payload = json.loads(handle(backend, {"criteria": {}})[0].text)

    assert payload["total"] == 3
    assert {p["id"] for p in payload["resources"]} == {"p1", "p2", "p3"}


def test_handle_without_criteria_argument(backend: InMemoryBackend) -> None:
    payload = json.loads(handle(backend, {})[0].text)

    assert payload["total"] == 3


def test_criteria_actually_filter(backend: InMemoryBackend) -> None:
    payload = json.loads(handle(backend, {"criteria": {"gender": "male"}})[0].text)

    assert {p["id"] for p in payload["resources"]} == {"p1", "p3"}


def test_unsupported_criteria_returns_error(backend: InMemoryBackend) -> None:
    payload = json.loads(handle(backend, {"criteria": {"diagnosis": "diabetes"}})[0].text)

    assert "error" in payload
    assert "supported_criteria" in payload
    assert "resources" not in payload


def test_non_object_criteria_returns_error(backend: InMemoryBackend) -> None:
    payload = json.loads(handle(backend, {"criteria": "diabetes"})[0].text)

    assert "error" in payload


def test_summary_projection_is_readable(backend: InMemoryBackend) -> None:
    payload = json.loads(handle(backend, {"criteria": {"_id": "p1"}})[0].text)

    patient = payload["resources"][0]
    assert patient["name"] == "John Smith"
    assert patient["gender"] == "male"
    assert patient["birthDate"] == "1960-03-15"


def test_tool_description_lists_supported_criteria() -> None:
    assert "birthdate" in TOOL_DEF.description
    assert "gender" in TOOL_DEF.description


def test_response_bounded_on_real_bundle(demo_backend: InMemoryBackend) -> None:
    text = handle(demo_backend, {"criteria": {}})[0].text

    # Previously every patient search returned ~356 KB of full FHIR resources.
    assert len(text) < 20_000, f"response was {len(text)} chars"


def test_birthdate_search_supports_the_documented_demo_query(
    demo_backend: InMemoryBackend,
) -> None:
    payload = json.loads(
        handle(demo_backend, {"criteria": {"birthdate": "le1966-01-01"}, "limit": 200})[0].text
    )

    assert payload["total"] >= 1
    assert all(p["birthDate"] <= "1966-01-01" for p in payload["resources"])
