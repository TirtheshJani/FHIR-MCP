from __future__ import annotations

from typing import Any

import pytest

from fhir_mcp.backend.in_memory import (
    InMemoryBackend,
    UnsupportedSearchCriteria,
    reference_matches,
)


def test_read_patient_by_id(backend: InMemoryBackend) -> None:
    patient = backend.read("Patient", "p1")

    assert patient is not None
    assert patient["resourceType"] == "Patient"
    assert patient["id"] == "p1"


def test_read_unknown_id_returns_none(backend: InMemoryBackend) -> None:
    assert backend.read("Patient", "does-not-exist") is None


def test_search_patients_returns_all_three(backend: InMemoryBackend) -> None:
    results = backend.search("Patient", criteria={})

    assert {p["id"] for p in results} == {"p1", "p2", "p3"}


def test_search_observations_for_patient(backend: InMemoryBackend) -> None:
    results = backend.search("Observation", criteria={"patient": "p1"})

    assert len(results) >= 1
    assert all(reference_matches(o["subject"]["reference"], "p1") for o in results)


class TestPatientScoping:
    """A patient filter must never leak another patient's records."""

    def test_empty_patient_id_returns_nothing(self, backend: InMemoryBackend) -> None:
        # Suffix matching would make "" match every reference.
        assert backend.search("Observation", {"patient": ""}) == []

    def test_partial_id_does_not_match(self, backend: InMemoryBackend) -> None:
        # "1" is a suffix of "p1" but is not a patient id.
        assert backend.search("Observation", {"patient": "1"}) == []

    def test_patient_filter_excludes_other_patients(self, backend: InMemoryBackend) -> None:
        for patient_id in ("p1", "p2", "p3"):
            results = backend.search("Observation", {"patient": patient_id})
            assert results
            for observation in results:
                assert observation["subject"]["reference"].endswith(patient_id)

    @pytest.mark.parametrize(
        "reference,patient_id,expected",
        [
            ("Patient/p1", "p1", True),
            ("urn:uuid:abc-123", "abc-123", True),
            ("p1", "p1", True),
            ("Patient/p11", "p1", False),
            ("Patient/p1", "", False),
            ("", "p1", False),
            ("urn:uuid:xp1", "p1", False),
        ],
    )
    def test_reference_matches(self, reference: str, patient_id: str, expected: bool) -> None:
        assert reference_matches(reference, patient_id) is expected


class TestSearchCriteria:
    """Criteria must actually filter, and unknown criteria must fail loudly."""

    def test_unsupported_criteria_raises(self, backend: InMemoryBackend) -> None:
        with pytest.raises(UnsupportedSearchCriteria) as exc:
            backend.search("Patient", {"diagnosis": "diabetes"})

        assert "diagnosis" in str(exc.value)

    def test_unsupported_criteria_does_not_return_everything(
        self, backend: InMemoryBackend
    ) -> None:
        # The dangerous old behaviour: an unknown filter silently returned all patients.
        with pytest.raises(UnsupportedSearchCriteria):
            backend.search("Patient", {"age": "60"})

    def test_gender_filter(self, backend: InMemoryBackend) -> None:
        results = backend.search("Patient", {"gender": "female"})

        assert {p["id"] for p in results} == {"p2"}

    def test_name_filter_matches_family_and_given(self, backend: InMemoryBackend) -> None:
        assert {p["id"] for p in backend.search("Patient", {"name": "smith"})} == {"p1"}
        assert {p["id"] for p in backend.search("Patient", {"given": "jane"})} == {"p2"}

    def test_name_filter_that_matches_nothing_returns_nothing(
        self, backend: InMemoryBackend
    ) -> None:
        assert backend.search("Patient", {"name": "nonexistent-zzz"}) == []

    def test_id_filter(self, backend: InMemoryBackend) -> None:
        assert [p["id"] for p in backend.search("Patient", {"_id": "p3"})] == ["p3"]

    @pytest.mark.parametrize(
        "birthdate,expected",
        [
            ("le1966-01-01", {"p1"}),
            ("ge1980-01-01", {"p3"}),
            ("gt1960-03-15", {"p2", "p3"}),
            ("eq1972-07-22", {"p2"}),
        ],
    )
    def test_birthdate_prefix_filters(
        self, backend: InMemoryBackend, birthdate: str, expected: set[str]
    ) -> None:
        results = backend.search("Patient", {"birthdate": birthdate})

        assert {p["id"] for p in results} == expected

    def test_code_filter_on_conditions(self, backend: InMemoryBackend) -> None:
        results = backend.search("Condition", {"patient": "p1", "code": "44054006"})

        assert len(results) == 1
        assert results[0]["id"] == "cond-p1-1"

    def test_empty_criteria_values_are_ignored(self, backend: InMemoryBackend) -> None:
        assert len(backend.search("Patient", {"gender": ""})) == 3


def test_from_bundle_skips_malformed_entries() -> None:
    bundle: dict[str, Any] = {
        "resourceType": "Bundle",
        "entry": [
            {"resource": {"resourceType": "Patient", "id": "ok"}},
            {"resource": {"resourceType": "Patient"}},  # no id
            {"resource": "not-a-dict"},
            {},
        ],
    }

    backend = InMemoryBackend.from_bundle(bundle)

    assert [p["id"] for p in backend.search("Patient", {})] == ["ok"]
