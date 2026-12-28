"""Shared helpers for the FHIR resource tools.

Every tool returns a JSON envelope rather than a bare list, because an agent
needs to know whether it received the whole result set:

    {"total": 162, "returned": 20, "truncated": true, "resources": [...]}

Full Synthea resources are large. One patient's Observation history serialises
to roughly 220 KB, which alone can exhaust an agent's context window, so tools
default to compact summaries and a bounded page size. Pass `summary=false` for
complete FHIR R4B resources.
"""

from __future__ import annotations

import json
from typing import Any

from mcp.types import TextContent

DEFAULT_LIMIT = 20
MAX_LIMIT = 200


def _concept_text(concept: Any) -> str | None:
    if not isinstance(concept, dict):
        return None
    text = concept.get("text")
    if isinstance(text, str) and text:
        return text
    for coding in concept.get("coding", []) or []:
        if isinstance(coding, dict):
            display = coding.get("display") or coding.get("code")
            if isinstance(display, str) and display:
                return str(display)
    return None


def _reference_of(value: Any) -> str | None:
    if isinstance(value, dict):
        reference = value.get("reference")
        if isinstance(reference, str):
            return reference
    return None


def _code_of(value: Any) -> str | None:
    if isinstance(value, dict):
        code = value.get("code")
        if isinstance(code, str):
            return code
    return None


def _first_code(concept: Any) -> str | None:
    if not isinstance(concept, dict):
        return None
    for coding in concept.get("coding", []) or []:
        if isinstance(coding, dict):
            code = coding.get("code")
            if isinstance(code, str):
                return code
    return None


def _patient_name(resource: dict[str, Any]) -> str | None:
    for name in resource.get("name", []) or []:
        if not isinstance(name, dict):
            continue
        given = " ".join(g for g in name.get("given", []) or [] if isinstance(g, str))
        family = name.get("family") if isinstance(name.get("family"), str) else ""
        full = f"{given} {family}".strip()
        if full:
            return full
    return None


def _value(resource: dict[str, Any]) -> Any:
    quantity = resource.get("valueQuantity")
    if isinstance(quantity, dict):
        return {"value": quantity.get("value"), "unit": quantity.get("unit")}
    for key in ("valueString", "valueBoolean", "valueInteger"):
        if key in resource:
            return resource[key]
    return _concept_text(resource.get("valueCodeableConcept"))


def summarize(resource: dict[str, Any]) -> dict[str, Any]:
    """Compact, agent-readable projection of a FHIR R4B resource."""
    rtype = resource.get("resourceType")
    out: dict[str, Any] = {"id": resource.get("id"), "resourceType": rtype}

    if rtype == "Patient":
        out.update(
            name=_patient_name(resource),
            gender=resource.get("gender"),
            birthDate=resource.get("birthDate"),
            deceased=resource.get("deceasedDateTime"),
        )
    elif rtype == "Observation":
        out.update(
            code=_concept_text(resource.get("code")),
            loinc=_first_code(resource.get("code")),
            value=_value(resource),
            effective=resource.get("effectiveDateTime"),
            status=resource.get("status"),
        )
    elif rtype == "MedicationRequest":
        out.update(
            medication=_concept_text(resource.get("medicationCodeableConcept"))
            or _reference_of(resource.get("medicationReference")),
            status=resource.get("status"),
            intent=resource.get("intent"),
            authoredOn=resource.get("authoredOn"),
            dosage=(resource.get("dosageInstruction") or [{}])[0].get("text"),
        )
    elif rtype == "Condition":
        out.update(
            code=_concept_text(resource.get("code")),
            snomed=_first_code(resource.get("code")),
            clinicalStatus=_concept_text(resource.get("clinicalStatus")),
            onset=resource.get("onsetDateTime"),
            recorded=resource.get("recordedDate"),
        )
    elif rtype == "Encounter":
        raw_period = resource.get("period")
        period: dict[str, Any] = raw_period if isinstance(raw_period, dict) else {}
        out.update(
            type=_concept_text((resource.get("type") or [None])[0]),
            klass=_code_of(resource.get("class")),
            status=resource.get("status"),
            start=period.get("start"),
            end=period.get("end"),
        )
    elif rtype == "DocumentReference":
        out.update(
            type=_concept_text(resource.get("type")),
            date=resource.get("date"),
            status=resource.get("status"),
        )
    return {k: v for k, v in out.items() if v is not None}


def clamp_limit(raw: Any) -> int:
    """Coerce a caller-supplied limit into [1, MAX_LIMIT]."""
    if raw is None:
        return DEFAULT_LIMIT
    try:
        limit = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    return max(1, min(limit, MAX_LIMIT))


def envelope(
    resources: list[dict[str, Any]],
    limit: int,
    summary: bool = True,
    **extra: Any,
) -> dict[str, Any]:
    """Build the bounded JSON envelope every resource tool returns."""
    page = resources[:limit]
    payload: dict[str, Any] = {
        "total": len(resources),
        "returned": len(page),
        "truncated": len(resources) > len(page),
        "summary": summary,
        "resources": [summarize(r) for r in page] if summary else page,
    }
    if payload["truncated"]:
        payload["hint"] = (
            f"{len(resources) - len(page)} more results. Narrow the query "
            f"(for example by code or date) or raise `limit` up to {MAX_LIMIT}."
        )
    payload.update(extra)
    return payload


def text_result(payload: Any) -> list[TextContent]:
    return [TextContent(type="text", text=json.dumps(payload, indent=2, default=str))]


def error_result(message: str, **extra: Any) -> list[TextContent]:
    return text_result({"error": message, **extra})


_LIMIT_SCHEMA = {
    "type": "integer",
    "minimum": 1,
    "maximum": MAX_LIMIT,
    "default": DEFAULT_LIMIT,
    "description": f"Maximum resources to return (1-{MAX_LIMIT}). Responses are bounded; "
    "check `truncated` in the result.",
}

_SUMMARY_SCHEMA = {
    "type": "boolean",
    "default": True,
    "description": "true (default) returns compact summaries. false returns complete "
    "FHIR R4B resources, which are much larger.",
}

_PATIENT_ID_SCHEMA = {
    "type": "string",
    "description": "Patient resource id, as returned in the `id` field by fhir_search_patients.",
}


def handle_patient_scoped(
    backend: Any,
    arguments: dict[str, Any],
    resource_type: str,
    extra_criteria: dict[str, str] | None = None,
) -> list[TextContent]:
    """Shared handler for the four single-patient resource tools."""
    from fhir_mcp.backend.in_memory import UnsupportedSearchCriteria

    patient_id = arguments.get("patient_id")
    if not isinstance(patient_id, str) or not patient_id.strip():
        return error_result(
            "`patient_id` is required and must be a non-empty string. "
            "Call fhir_search_patients first to obtain patient ids."
        )

    criteria: dict[str, str] = {"patient": patient_id}
    criteria.update(extra_criteria or {})
    try:
        results = backend.search(resource_type, criteria)
    except UnsupportedSearchCriteria as exc:
        return error_result(str(exc))

    return text_result(
        envelope(
            results,
            clamp_limit(arguments.get("limit")),
            summary=arguments.get("summary", True),
            patient_id=patient_id,
            resource_type=resource_type,
        )
    )


def patient_scoped_schema(**properties: Any) -> dict[str, Any]:
    """Input schema for a tool that reads one patient's records."""
    return {
        "type": "object",
        "properties": {
            "patient_id": _PATIENT_ID_SCHEMA,
            **properties,
            "limit": _LIMIT_SCHEMA,
            "summary": _SUMMARY_SCHEMA,
        },
        "required": ["patient_id"],
        "additionalProperties": False,
    }
