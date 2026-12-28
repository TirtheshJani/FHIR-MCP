from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

from fhir_mcp.backend.base import FhirBackend

logger = logging.getLogger(__name__)

# Conversion of a FHIR Timing.repeat.periodUnit to days.
_PERIOD_UNIT_DAYS = {
    "s": 1 / 86400,
    "min": 1 / 1440,
    "h": 1 / 24,
    "d": 1.0,
    "wk": 7.0,
    "mo": 30.0,
    "a": 365.0,
}


def _medication_text(resource: dict[str, Any], backend: FhirBackend | None = None) -> str:
    """Human-readable medication name from a MedicationRequest/MedicationAdministration.

    Handles the R4B choice elements (`medicationCodeableConcept` /
    `medicationReference`), resolving a reference through the backend when
    given, and tolerates the R5 CodeableReference shape a live R5 server may
    return.
    """
    concept = resource.get("medicationCodeableConcept")
    if not isinstance(concept, dict):
        # R5 CodeableReference fallback.
        med = resource.get("medication")
        if isinstance(med, dict) and isinstance(med.get("concept"), dict):
            concept = med["concept"]

    if isinstance(concept, dict):
        text = concept.get("text")
        if isinstance(text, str) and text:
            return text
        for coding in concept.get("coding", []) or []:
            if isinstance(coding, dict):
                display = coding.get("display")
                if isinstance(display, str):
                    return display

    # Resolve a Medication reference (Synthea uses this for ~30% of requests).
    reference = resource.get("medicationReference")
    if not isinstance(reference, dict):
        med = resource.get("medication")
        if isinstance(med, dict) and isinstance(med.get("reference"), dict):
            reference = med["reference"]
    if isinstance(reference, dict) and backend is not None:
        ref = str(reference.get("reference", ""))
        med_id = ref.rsplit("/", 1)[-1].rsplit(":", 1)[-1]
        if med_id:
            medication = backend.read("Medication", med_id)
            if medication:
                return _medication_text({"medicationCodeableConcept": medication.get("code")})
    return ""


def _matches_medication(resource: dict[str, Any], medication: str, backend: FhirBackend) -> bool:
    return medication.lower() in _medication_text(resource, backend).lower()


def _period_start(resource: dict[str, Any]) -> Any:
    period = resource.get("effectivePeriod")
    return period.get("start") if isinstance(period, dict) else None


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _doses_per_day(request: dict[str, Any]) -> float | None:
    """Doses per day implied by a MedicationRequest's dosageInstruction timing."""
    for dosage in request.get("dosageInstruction", []) or []:
        if not isinstance(dosage, dict):
            continue
        timing = dosage.get("timing")
        repeat = timing.get("repeat") if isinstance(timing, dict) else None
        if not isinstance(repeat, dict):
            continue
        frequency = repeat.get("frequency")
        period = repeat.get("period")
        unit = repeat.get("periodUnit")
        if not isinstance(frequency, int | float) or not isinstance(period, int | float):
            continue
        unit_days = _PERIOD_UNIT_DAYS.get(str(unit))
        if not unit_days or period <= 0:
            continue
        return float(frequency) / (float(period) * unit_days)
    return None


def _dispensed_quantity(request: dict[str, Any]) -> float:
    """Dispensed dose count from dispenseRequest, when the source system supplies it.

    `numberOfRepeatsAllowed` is the number of refills *authorised*, not the
    number actually filled, so it is deliberately not multiplied in here.
    """
    dispense = request.get("dispenseRequest")
    if not isinstance(dispense, dict):
        return 0.0
    quantity = dispense.get("quantity")
    if not isinstance(quantity, dict):
        return 0.0
    value = quantity.get("value")
    if not isinstance(value, int | float):
        return 0.0
    return float(value)


# A prescription with no successor and no explicit supply duration is assumed to
# cover this many days. Stated explicitly so the number is auditable rather than
# buried in the arithmetic.
_DEFAULT_EPISODE_DAYS = 30
# Prescriptions are episodic in most records: a gap far longer than this is
# treated as a break in therapy, not as continuous coverage.
_MAX_EPISODE_DAYS = 90


def _expected_doses(
    requests: list[dict[str, Any]],
    last_date: date,
    per_day: float,
) -> tuple[int, float]:
    """Expected dose count, summed over prescription episodes.

    Treating the whole first-to-last interval as continuous therapy would be
    wrong for episodic prescribing (a drug prescribed twice ten years apart is
    not ten years of daily therapy). Each prescription instead covers the gap to
    the next one, capped at `_MAX_EPISODE_DAYS`.
    """
    dates = sorted(d for d in (_parse_date(r.get("authoredOn")) for r in requests) if d)
    if not dates:
        return 0, 0.0

    span_days = max((last_date - dates[0]).days, 1)
    covered_days = 0.0
    for index, start in enumerate(dates):
        if index + 1 < len(dates):
            gap = (dates[index + 1] - start).days
        else:
            gap = max((last_date - start).days, _DEFAULT_EPISODE_DAYS)
        covered_days += min(max(gap, 1), _MAX_EPISODE_DAYS)

    return span_days, round(covered_days * per_day, 2)


def compute_structured_adherence(
    backend: FhirBackend,
    patient_id: str,
    medication: str,
) -> dict[str, Any]:
    """Naive dispense/administration-based adherence proxy for one patient and drug.

    This is NOT a validated PDC or MPR measure. It compares the number of doses
    actually evidenced in the record (MedicationAdministration events, plus
    dispensed quantities where the source system records them) against the
    number implied by the prescription's dosing schedule over the treatment
    window. Use it as a triage signal, not a clinical adherence score.

    Returns `status="insufficient_data"` with a reason, and `adherence_ratio=None`,
    when the record cannot support the calculation. It never reports 0.0 to mean
    "no data".
    """
    requests = [
        r
        for r in backend.search("MedicationRequest", {"patient": patient_id})
        if _matches_medication(r, medication, backend)
    ]
    administrations = [
        a
        for a in backend.search("MedicationAdministration", {"patient": patient_id})
        if _matches_medication(a, medication, backend)
    ]

    result: dict[str, Any] = {
        "source": "structured",
        "method": "naive dose-count proxy (not validated PDC/MPR)",
        "patient_id": patient_id,
        "medication": medication,
        "n_prescriptions": len(requests),
        "n_administrations": len(administrations),
    }

    if not requests and not administrations:
        result.update(
            status="insufficient_data",
            reason=f"no MedicationRequest or MedicationAdministration matching {medication!r}",
            adherence_ratio=None,
        )
        return result

    request_dates = sorted(d for d in (_parse_date(r.get("authoredOn")) for r in requests) if d)
    admin_dates = sorted(
        d
        for d in (
            _parse_date(a.get("effectiveDateTime")) or _parse_date(_period_start(a))
            for a in administrations
        )
        if d
    )
    all_dates = sorted(request_dates + admin_dates)
    first_date = all_dates[0] if all_dates else None
    last_date = all_dates[-1] if all_dates else None

    result["period"] = {
        "start": first_date.isoformat() if first_date else None,
        "end": last_date.isoformat() if last_date else None,
    }

    dispensed = sum(_dispensed_quantity(r) for r in requests)
    observed_doses = float(len(administrations)) + dispensed
    result["observed_doses"] = observed_doses
    result["observed_from"] = {
        "administrations": len(administrations),
        "dispensed_quantity": dispensed,
    }

    per_day = next((p for p in (_doses_per_day(r) for r in requests) if p), None)
    if per_day is None:
        result.update(
            status="insufficient_data",
            reason="no dosageInstruction timing on the matching MedicationRequests, "
            "so the expected dose count cannot be derived",
            adherence_ratio=None,
        )
        return result

    if first_date is None or last_date is None:
        result.update(
            status="insufficient_data",
            reason="no dated MedicationRequest or MedicationAdministration to bound the window",
            adherence_ratio=None,
        )
        return result

    span_days, expected_doses = _expected_doses(requests, last_date, per_day)
    result.update(
        span_days=span_days,
        covered_days=round(expected_doses / per_day, 1) if per_day else None,
        doses_per_day=round(per_day, 4),
        expected_doses=expected_doses,
    )

    if observed_doses == 0:
        result.update(
            status="insufficient_data",
            reason="prescriptions found but no administration or dispense events recorded, "
            "so observed dose count is unknown rather than zero",
            adherence_ratio=None,
        )
        return result

    ratio = observed_doses / expected_doses if expected_doses else None
    # Dispensed quantities support an MPR-style estimate. Administration events
    # alone usually capture only inpatient doses, so a ratio built from them
    # understates real adherence and is flagged as low confidence.
    if dispensed > 0:
        evidence, confidence = "dispensed_quantity", "medium"
        note = "Ratio derived from dispensed quantities, comparable to a refill-based MPR estimate."
    else:
        evidence, confidence = "administration_events", "low"
        note = (
            "Ratio derived only from MedicationAdministration events. Records that capture "
            "administrations for inpatient encounters only will understate outpatient adherence. "
            "Treat this as a triage signal, not a clinical adherence measure."
        )
    result.update(
        status="ok",
        adherence_ratio=round(ratio, 4) if ratio is not None else None,
        evidence=evidence,
        confidence=confidence,
        note=note,
    )
    logger.info(
        "adherence patient=%s medication=%s ratio=%s",
        patient_id,
        medication,
        result["adherence_ratio"],
    )
    return result
