from __future__ import annotations

from typing import Any

from fhir_mcp.adherence.structured import _medication_text, compute_structured_adherence
from fhir_mcp.backend.in_memory import InMemoryBackend


class TestAdherenceMath:
    """The ratio must reflect the record, not a constant."""

    def test_partial_adherence_from_administrations(self, backend: InMemoryBackend) -> None:
        # p2: 15 administrations against a once-daily schedule over a 30 day window.
        result = compute_structured_adherence(backend, "p2", "metformin")

        assert result["status"] == "ok"
        assert result["observed_doses"] == 15
        assert result["expected_doses"] == 30
        assert result["adherence_ratio"] == 0.5

    def test_high_adherence_from_administrations(self, backend: InMemoryBackend) -> None:
        result = compute_structured_adherence(backend, "p3", "metformin")

        assert result["status"] == "ok"
        assert result["adherence_ratio"] > 0.9

    def test_ratios_differ_between_patients(self, backend: InMemoryBackend) -> None:
        # A constant-returning implementation would pass every single-value assertion.
        p2 = compute_structured_adherence(backend, "p2", "metformin")["adherence_ratio"]
        p3 = compute_structured_adherence(backend, "p3", "metformin")["adherence_ratio"]

        assert p2 != p3

    def test_dispensed_quantity_is_higher_confidence(self, backend: InMemoryBackend) -> None:
        result = compute_structured_adherence(backend, "p1", "metformin")

        assert result["evidence"] == "dispensed_quantity"
        assert result["confidence"] == "medium"

    def test_authorised_refills_are_not_counted_as_dispensed(
        self, backend: InMemoryBackend
    ) -> None:
        # p1 has 2 requests x quantity 90, with 5 refills *authorised* but not filled.
        result = compute_structured_adherence(backend, "p1", "metformin")

        assert result["observed_doses"] == 180


class TestInsufficientData:
    """Missing evidence must be reported as such, never as an adherence of 0.0."""

    def test_unknown_medication_reports_insufficient_data(self, backend: InMemoryBackend) -> None:
        result = compute_structured_adherence(backend, "p1", "a-drug-nobody-takes")

        assert result["status"] == "insufficient_data"
        assert result["adherence_ratio"] is None
        assert "no MedicationRequest" in result["reason"]

    def test_unknown_patient_reports_insufficient_data(self, backend: InMemoryBackend) -> None:
        result = compute_structured_adherence(backend, "no-such-patient", "metformin")

        assert result["status"] == "insufficient_data"
        assert result["adherence_ratio"] is None

    def test_prescription_without_dosing_reports_reason(self) -> None:
        bundle: dict[str, Any] = {
            "resourceType": "Bundle",
            "entry": [
                {"resource": {"resourceType": "Patient", "id": "x1"}},
                {
                    "resource": {
                        "resourceType": "MedicationRequest",
                        "id": "mr1",
                        "status": "active",
                        "intent": "order",
                        "subject": {"reference": "Patient/x1"},
                        "authoredOn": "2026-01-01",
                        "medicationCodeableConcept": {"text": "metformin"},
                    }
                },
            ],
        }
        backend = InMemoryBackend.from_bundle(bundle)

        result = compute_structured_adherence(backend, "x1", "metformin")

        assert result["status"] == "insufficient_data"
        assert "dosageInstruction" in result["reason"]
        assert result["adherence_ratio"] is None


class TestMedicationResolution:
    def test_resolves_medication_reference_via_backend(self) -> None:
        bundle: dict[str, Any] = {
            "resourceType": "Bundle",
            "entry": [
                {"resource": {"resourceType": "Patient", "id": "x1"}},
                {
                    "resource": {
                        "resourceType": "Medication",
                        "id": "med-1",
                        "code": {"text": "lisinopril 10 MG Oral Tablet"},
                    }
                },
                {
                    "resource": {
                        "resourceType": "MedicationRequest",
                        "id": "mr1",
                        "status": "active",
                        "intent": "order",
                        "subject": {"reference": "Patient/x1"},
                        "medicationReference": {"reference": "urn:uuid:med-1"},
                    }
                },
            ],
        }
        backend = InMemoryBackend.from_bundle(bundle)
        request = backend.read("MedicationRequest", "mr1")
        assert request is not None

        assert "lisinopril" in _medication_text(request, backend).lower()

    def test_codeable_concept_text_and_display(self, backend: InMemoryBackend) -> None:
        request = backend.read("MedicationRequest", "med-p1-1")
        assert request is not None

        assert "metformin" in _medication_text(request, backend).lower()


class TestRealSyntheaBundle:
    """The shipped bundle must behave sanely, not just the hand-made fixture."""

    def test_no_medication_names_are_empty(self, demo_backend: InMemoryBackend) -> None:
        requests = demo_backend.search("MedicationRequest", {})
        assert requests

        resolved = [_medication_text(r, demo_backend) for r in requests]

        # Synthea uses medicationReference for roughly a third of requests; those
        # previously resolved to "" and could never be matched by name.
        assert all(name for name in resolved)

    def test_never_reports_zero_ratio_without_evidence(
        self, demo_backend: InMemoryBackend, demo_patient_id: str
    ) -> None:
        result = compute_structured_adherence(demo_backend, demo_patient_id, "lisinopril")

        if result["status"] == "insufficient_data":
            assert result["adherence_ratio"] is None
            assert result["reason"]
        else:
            assert result["adherence_ratio"] > 0
