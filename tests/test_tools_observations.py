from __future__ import annotations

import json

from fhir_mcp.backend.in_memory import InMemoryBackend
from fhir_mcp.tools.observations import TOOL_DEF, get_observations, handle


def test_returns_observations_for_patient(backend: InMemoryBackend) -> None:
    observations = get_observations(backend, patient_id="p1")

    assert len(observations) >= 1
    assert all(o["resourceType"] == "Observation" for o in observations)


def test_filters_by_code(backend: InMemoryBackend) -> None:
    observations = get_observations(backend, patient_id="p1", code="2339-0")

    assert observations
    for o in observations:
        assert any(c["code"] == "2339-0" for c in o["code"]["coding"])


def test_code_filter_that_matches_nothing_returns_nothing(backend: InMemoryBackend) -> None:
    assert get_observations(backend, patient_id="p1", code="0000-0") == []


def test_date_filter(backend: InMemoryBackend) -> None:
    assert get_observations(backend, patient_id="p1", date="ge2026-01-01")
    assert get_observations(backend, patient_id="p1", date="ge2027-01-01") == []


def test_handle_returns_bounded_envelope(backend: InMemoryBackend) -> None:
    payload = json.loads(handle(backend, {"patient_id": "p1"})[0].text)

    assert payload["resource_type"] == "Observation"
    assert payload["patient_id"] == "p1"
    assert payload["truncated"] is False
    assert payload["summary"] is True


def test_handle_full_resources_when_summary_false(backend: InMemoryBackend) -> None:
    payload = json.loads(handle(backend, {"patient_id": "p1", "summary": False})[0].text)

    assert payload["resources"][0]["resourceType"] == "Observation"
    assert "valueQuantity" in payload["resources"][0]


def test_tool_schema_documents_its_arguments() -> None:
    props = TOOL_DEF.inputSchema["properties"]

    assert set(props) >= {"patient_id", "code", "date", "limit", "summary"}
    assert all(props[key].get("description") for key in props)


class TestResponseSize:
    """A single tool call must not blow up the agent's context window."""

    def test_default_response_is_bounded_on_real_data(
        self, demo_backend: InMemoryBackend, demo_patient_id: str
    ) -> None:
        text = handle(demo_backend, {"patient_id": demo_patient_id})[0].text

        # The unbounded version returned ~220 KB (~56k tokens) for one patient.
        assert len(text) < 30_000, f"response was {len(text)} chars"

    def test_truncation_is_reported(
        self, demo_backend: InMemoryBackend, demo_patient_id: str
    ) -> None:
        payload = json.loads(handle(demo_backend, {"patient_id": demo_patient_id})[0].text)

        if payload["total"] > payload["returned"]:
            assert payload["truncated"] is True
            assert "hint" in payload

    def test_limit_is_clamped_to_maximum(
        self, demo_backend: InMemoryBackend, demo_patient_id: str
    ) -> None:
        payload = json.loads(
            handle(demo_backend, {"patient_id": demo_patient_id, "limit": 100_000})[0].text
        )

        assert payload["returned"] <= 200
