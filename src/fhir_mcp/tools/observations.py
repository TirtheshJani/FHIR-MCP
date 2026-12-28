from __future__ import annotations

from typing import Any

from mcp.types import TextContent, Tool

from fhir_mcp.backend.base import FhirBackend
from fhir_mcp.tools._common import handle_patient_scoped, patient_scoped_schema

TOOL_NAME = "fhir_get_observations"

TOOL_DEF = Tool(
    name=TOOL_NAME,
    description=(
        "Get Observation (lab result, vital sign) history for one patient, optionally "
        "filtered by code. A patient can have hundreds of observations, so always pass "
        "`code` or `date` when looking for something specific, and check `truncated` in "
        "the result."
    ),
    inputSchema=patient_scoped_schema(
        code={
            "type": "string",
            "description": "LOINC code or a substring of the observation name, "
            "e.g. '4548-4' or 'Hemoglobin A1c'.",
        },
        date={
            "type": "string",
            "description": "FHIR date with optional prefix, e.g. ge2020-01-01 for "
            "observations on or after that date.",
        },
    ),
)


def get_observations(
    backend: FhirBackend,
    patient_id: str,
    code: str | None = None,
    date: str | None = None,
) -> list[dict[str, Any]]:
    """Return Observation resources for one patient, optionally filtered."""
    criteria: dict[str, str] = {"patient": patient_id}
    if code:
        criteria["code"] = code
    if date:
        criteria["date"] = date
    return backend.search("Observation", criteria)


def handle(backend: FhirBackend, arguments: dict[str, Any]) -> list[TextContent]:
    extra: dict[str, str] = {}
    if arguments.get("code"):
        extra["code"] = str(arguments["code"])
    if arguments.get("date"):
        extra["date"] = str(arguments["date"])
    return handle_patient_scoped(backend, arguments, "Observation", extra)
