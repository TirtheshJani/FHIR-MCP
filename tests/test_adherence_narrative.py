from __future__ import annotations

import base64
from typing import Any

from fhir_mcp.adherence.narrative import collect_narrative_resources
from fhir_mcp.backend.in_memory import InMemoryBackend


def test_returns_decoded_note_text(backend: InMemoryBackend) -> None:
    result = collect_narrative_resources(backend, patient_id="p1")

    assert result["source"] == "narrative"
    assert result["patient_id"] == "p1"
    assert result["documents"]
    note = result["documents"][0]
    # The agent must receive readable text, not the base64 blob it cannot summarise.
    assert note["text_available"] is True
    assert "adherent to metformin" in note["text"]


def test_scoped_to_the_requested_patient(backend: InMemoryBackend) -> None:
    result = collect_narrative_resources(backend, patient_id="p2")

    assert result["total"] == 1
    assert "p2" in result["documents"][0]["text"]


def test_unknown_patient_returns_empty(backend: InMemoryBackend) -> None:
    result = collect_narrative_resources(backend, patient_id="nobody")

    assert result["total"] == 0
    assert result["documents"] == []


def test_limit_truncates(backend: InMemoryBackend) -> None:
    result = collect_narrative_resources(backend, patient_id="p1", limit=0)

    assert result["returned"] == 0
    assert result["truncated"] is True


def test_long_note_is_truncated() -> None:
    long_text = "x" * 10_000
    bundle: dict[str, Any] = {
        "resourceType": "Bundle",
        "entry": [
            {
                "resource": {
                    "resourceType": "DocumentReference",
                    "id": "d1",
                    "status": "current",
                    "subject": {"reference": "Patient/x1"},
                    "content": [
                        {
                            "attachment": {
                                "contentType": "text/plain",
                                "data": base64.b64encode(long_text.encode()).decode(),
                            }
                        }
                    ],
                }
            }
        ],
    }
    backend = InMemoryBackend.from_bundle(bundle)

    note = collect_narrative_resources(backend, "x1")["documents"][0]

    assert len(note["text"]) < 10_000
    assert "truncated" in note["text"]


def test_undecodable_attachment_is_flagged() -> None:
    bundle: dict[str, Any] = {
        "resourceType": "Bundle",
        "entry": [
            {
                "resource": {
                    "resourceType": "DocumentReference",
                    "id": "d1",
                    "status": "current",
                    "subject": {"reference": "Patient/x1"},
                    "content": [{"attachment": {"contentType": "application/pdf", "data": "AAAA"}}],
                }
            }
        ],
    }
    backend = InMemoryBackend.from_bundle(bundle)

    result = collect_narrative_resources(backend, "x1")

    assert result["documents"][0]["text_available"] is False
    assert "no decodable text" in result["note"]


def test_real_synthea_notes_decode(demo_backend: InMemoryBackend, demo_patient_id: str) -> None:
    result = collect_narrative_resources(demo_backend, demo_patient_id, limit=3)

    assert result["documents"]
    assert any(d["text_available"] for d in result["documents"])
