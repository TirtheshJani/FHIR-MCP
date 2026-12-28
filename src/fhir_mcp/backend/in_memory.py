from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any

logger = logging.getLogger(__name__)


class UnsupportedSearchCriteria(ValueError):
    """Raised when a search parameter is not implemented by this backend.

    Silently ignoring an unrecognised parameter is dangerous in a clinical tool:
    an agent that searches for "patients with diabetes" and receives every
    patient may report all of them as diabetic. Failing loudly is the safe
    behaviour.
    """


# FHIR search parameters implemented per resource type. Anything outside this
# map raises UnsupportedSearchCriteria rather than being ignored.
_SUPPORTED: dict[str, frozenset[str]] = {
    "Patient": frozenset({"_id", "name", "family", "given", "gender", "birthdate"}),
    "Observation": frozenset({"_id", "patient", "subject", "code", "date"}),
    "MedicationRequest": frozenset({"_id", "patient", "subject", "code", "status", "date"}),
    "MedicationAdministration": frozenset({"_id", "patient", "subject", "code", "date"}),
    "Condition": frozenset({"_id", "patient", "subject", "code", "clinical-status"}),
    "Encounter": frozenset({"_id", "patient", "subject", "date", "class"}),
    "DocumentReference": frozenset({"_id", "patient", "subject", "type"}),
    "SupplyDelivery": frozenset({"_id", "patient", "subject"}),
}

_DEFAULT_SUPPORTED = frozenset({"_id", "patient", "subject"})

# Where the clinically relevant date lives, per resource type (R4B spellings).
_DATE_FIELDS = {
    "Observation": ("effectiveDateTime", "effectivePeriod"),
    "MedicationRequest": ("authoredOn",),
    "MedicationAdministration": ("effectiveDateTime", "effectivePeriod"),
    "Encounter": ("period",),
    "Condition": ("recordedDate", "onsetDateTime"),
}

_PREFIXES = ("ge", "le", "gt", "lt", "eq", "ne")


def reference_matches(reference: str, resource_id: str) -> bool:
    """True when a FHIR reference points at `resource_id`.

    Handles the reference styles Synthea and FHIR servers emit:
    `Patient/<id>`, `urn:uuid:<id>`, and a bare `<id>`. Matching is exact on the
    final identifier, never a suffix match: a suffix match would let a short or
    empty id pull back other patients' records.
    """
    if not resource_id or not reference:
        return False
    tail: str = reference.rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    return tail == resource_id


def _split_prefix(value: str) -> tuple[str, str]:
    """Split a FHIR date search value like `ge1960-01-01` into (prefix, date)."""
    for prefix in _PREFIXES:
        if value.startswith(prefix) and len(value) > len(prefix):
            return prefix, value[len(prefix) :]
    return "eq", value


def _compare_date(actual: str, prefix: str, expected: str) -> bool:
    """Compare ISO date strings under a FHIR date prefix. Lexicographic works for ISO-8601."""
    actual = actual[: len(expected)] if len(actual) > len(expected) else actual
    if prefix == "eq":
        return actual == expected
    if prefix == "ne":
        return actual != expected
    if prefix == "ge":
        return actual >= expected
    if prefix == "gt":
        return actual > expected
    if prefix == "le":
        return actual <= expected
    if prefix == "lt":
        return actual < expected
    return False


def _resource_date(resource: dict[str, Any], resource_type: str) -> str | None:
    for field in _DATE_FIELDS.get(resource_type, ()):
        value = resource.get(field)
        if isinstance(value, str):
            return value
        if isinstance(value, dict):
            start = value.get("start")
            if isinstance(start, str):
                return start
    return None


def _codes_of(resource: dict[str, Any], field: str = "code") -> list[str]:
    """All code and display/text strings for a CodeableConcept field, lowercased."""
    concept = resource.get(field)
    out: list[str] = []
    if isinstance(concept, dict):
        text = concept.get("text")
        if isinstance(text, str):
            out.append(text.lower())
        for coding in concept.get("coding", []) or []:
            if isinstance(coding, dict):
                for key in ("code", "display"):
                    value = coding.get(key)
                    if isinstance(value, str):
                        out.append(value.lower())
    return out


def _patient_names(resource: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for name in resource.get("name", []) or []:
        if not isinstance(name, dict):
            continue
        family = name.get("family")
        if isinstance(family, str):
            out.append(family.lower())
        for given in name.get("given", []) or []:
            if isinstance(given, str):
                out.append(given.lower())
        text = name.get("text")
        if isinstance(text, str):
            out.append(text.lower())
    return out


class InMemoryBackend:
    """FHIR backend backed by a bundle loaded into memory.

    Implements the subset of FHIR search parameters listed in `_SUPPORTED`.
    Unsupported parameters raise `UnsupportedSearchCriteria`.
    """

    def __init__(self) -> None:
        self._by_id: dict[tuple[str, str], dict[str, Any]] = {}
        self._by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)

    @classmethod
    def from_bundle(cls, bundle: dict[str, Any]) -> InMemoryBackend:
        backend = cls()
        for entry in bundle.get("entry", []):
            resource = entry.get("resource") or entry
            if not isinstance(resource, dict):
                continue
            rtype = resource.get("resourceType")
            rid = resource.get("id")
            if rtype and rid:
                backend._by_id[(rtype, rid)] = resource
                backend._by_type[rtype].append(resource)
        logger.info(
            "loaded bundle: %d resources across %d types",
            len(backend._by_id),
            len(backend._by_type),
        )
        return backend

    def read(self, resource_type: str, resource_id: str) -> dict[str, Any] | None:
        return self._by_id.get((resource_type, resource_id))

    def supported_criteria(self, resource_type: str) -> frozenset[str]:
        return _SUPPORTED.get(resource_type, _DEFAULT_SUPPORTED)

    def search(
        self,
        resource_type: str,
        criteria: dict[str, str],
    ) -> list[dict[str, Any]]:
        criteria = criteria or {}
        # An explicitly empty patient/subject filter must match nothing. Dropping it
        # as "no filter" would return every patient's records.
        for scope_key in ("patient", "subject"):
            if scope_key in criteria and not str(criteria[scope_key] or "").strip():
                logger.info("search %s with empty %s filter -> 0 results", resource_type, scope_key)
                return []
        criteria = {k: v for k, v in criteria.items() if v not in (None, "")}
        supported = self.supported_criteria(resource_type)
        unknown = sorted(set(criteria) - supported)
        if unknown:
            raise UnsupportedSearchCriteria(
                f"{resource_type} search does not support {unknown}. "
                f"Supported parameters: {sorted(supported)}."
            )

        results = list(self._by_type.get(resource_type, []))

        for key, raw in criteria.items():
            value = str(raw)
            lowered = value.lower()

            if key == "_id":
                results = [r for r in results if r.get("id") == value]
            elif key in ("patient", "subject"):
                results = [r for r in results if self._subject_matches(r, value)]
            elif key == "gender":
                results = [r for r in results if str(r.get("gender", "")).lower() == lowered]
            elif key == "status":
                results = [r for r in results if str(r.get("status", "")).lower() == lowered]
            elif key == "name":
                results = [r for r in results if any(lowered in n for n in _patient_names(r))]
            elif key == "family":
                results = [
                    r
                    for r in results
                    if any(
                        lowered in str(n.get("family", "")).lower()
                        for n in r.get("name", []) or []
                        if isinstance(n, dict)
                    )
                ]
            elif key == "given":
                results = [
                    r
                    for r in results
                    if any(
                        lowered in str(g).lower()
                        for n in r.get("name", []) or []
                        if isinstance(n, dict)
                        for g in n.get("given", []) or []
                    )
                ]
            elif key == "birthdate":
                prefix, expected = _split_prefix(value)
                results = [
                    r
                    for r in results
                    if isinstance(r.get("birthDate"), str)
                    and _compare_date(r["birthDate"], prefix, expected)
                ]
            elif key == "date":
                prefix, expected = _split_prefix(value)
                filtered = []
                for r in results:
                    actual = _resource_date(r, resource_type)
                    if actual and _compare_date(actual, prefix, expected):
                        filtered.append(r)
                results = filtered
            elif key == "code":
                results = [r for r in results if self._code_matches(r, lowered)]
            elif key == "type":
                results = [r for r in results if any(lowered in c for c in _codes_of(r, "type"))]
            elif key == "class":
                results = [r for r in results if any(lowered in c for c in _codes_of(r, "class"))]
            elif key == "clinical-status":
                results = [
                    r for r in results if any(lowered in c for c in _codes_of(r, "clinicalStatus"))
                ]

        logger.info(
            "search %s criteria=%s -> %d results", resource_type, sorted(criteria), len(results)
        )
        return results

    @staticmethod
    def _subject_matches(resource: dict[str, Any], patient_id: str) -> bool:
        for key in ("subject", "patient"):
            ref = resource.get(key)
            if not isinstance(ref, dict):
                continue
            if reference_matches(str(ref.get("reference", "")), patient_id):
                return True
        return False

    @staticmethod
    def _code_matches(resource: dict[str, Any], lowered: str) -> bool:
        fields = ("code", "medicationCodeableConcept", "type")
        return any(any(lowered in c for c in _codes_of(resource, f)) for f in fields)
