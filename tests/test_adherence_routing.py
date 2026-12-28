from __future__ import annotations

import pytest

from fhir_mcp.adherence.compute import compute_adherence
from fhir_mcp.adherence.routing import HeuristicRouter, Intent, Router
from fhir_mcp.backend.in_memory import InMemoryBackend


@pytest.mark.parametrize(
    "question,expected",
    [
        ("Did patient p1 take metformin between Jan and June 2026?", Intent.STRUCTURED),
        ("How many refills did patient p1 get for metformin?", Intent.STRUCTURED),
        ("Describe patient p1's overall adherence pattern.", Intent.NARRATIVE),
        ("Summarize this patient's medication history.", Intent.NARRATIVE),
        ("Tell me about patient p1.", Intent.AMBIGUOUS),
    ],
)
def test_detect_intent(question: str, expected: Intent) -> None:
    assert HeuristicRouter().detect(question) == expected


def test_structured_branch(backend: InMemoryBackend) -> None:
    result = compute_adherence(
        backend,
        patient_id="p2",
        medication="metformin",
        question="Did patient p2 take metformin between Jan and June 2026?",
    )

    assert result["branch"] == "structured"
    assert result["structured"]["adherence_ratio"] == 0.5
    assert "narrative" not in result


def test_narrative_branch(backend: InMemoryBackend) -> None:
    result = compute_adherence(
        backend,
        patient_id="p1",
        medication="metformin",
        question="Describe patient p1's overall adherence pattern.",
    )

    assert result["branch"] == "narrative"
    assert result["narrative"]["documents"]
    assert "structured" not in result


def test_ambiguous_branch_runs_both(backend: InMemoryBackend) -> None:
    result = compute_adherence(
        backend,
        patient_id="p1",
        medication="metformin",
        question="Tell me about patient p1.",
    )

    assert result["branch"] == "ambiguous"
    assert "structured" in result
    assert "narrative" in result


def test_routing_basis_is_stated_honestly(backend: InMemoryBackend) -> None:
    """The payload must not advertise a trained classifier this package does not ship."""
    result = compute_adherence(
        backend, patient_id="p1", medication="metformin", question="Tell me about p1."
    )

    basis = result["routing_basis"].lower()
    assert "heuristic" in basis
    assert "auc" not in basis


def test_custom_router_is_honoured(backend: InMemoryBackend) -> None:
    class AlwaysNarrative:
        def detect(self, question: str) -> Intent:
            return Intent.NARRATIVE

    router: Router = AlwaysNarrative()
    result = compute_adherence(
        backend,
        patient_id="p1",
        medication="metformin",
        question="Did p1 take metformin in 2026?",
        router=router,
    )

    assert result["branch"] == "narrative"
