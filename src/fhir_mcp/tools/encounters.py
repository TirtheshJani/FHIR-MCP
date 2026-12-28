from __future__ import annotations

from typing import Any

from mcp.types import TextContent, Tool

from fhir_mcp.backend.base import FhirBackend
from fhir_mcp.tools._common import handle_patient_scoped, patient_scoped_schema

TOOL_NAME = "fhir_get_encounters"

TOOL_DEF = Tool(
    name=TOOL_NAME,
    description=(
        "Get Encounter (visit) history for one patient, including class, type and dates. "
        "Responses are bounded; check `truncated` in the result."
    ),
    inputSchema=patient_scoped_schema(),
)


def get_encounters(backend: FhirBackend, patient_id: str) -> list[dict[str, Any]]:
    """Return Encounter resources for one patient."""
    criteria: dict[str, str] = {"patient": patient_id}
    return backend.search("Encounter", criteria)


def handle(backend: FhirBackend, arguments: dict[str, Any]) -> list[TextContent]:
    return handle_patient_scoped(
        backend,
        arguments,
        "Encounter",
    )
