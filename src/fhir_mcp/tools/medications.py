from __future__ import annotations

from typing import Any

from mcp.types import TextContent, Tool

from fhir_mcp.backend.base import FhirBackend
from fhir_mcp.tools._common import handle_patient_scoped, patient_scoped_schema

TOOL_NAME = "fhir_get_medications"

TOOL_DEF = Tool(
    name=TOOL_NAME,
    description=(
        "Get MedicationRequest (prescription) history for one patient, most useful for "
        "reviewing what a patient has been prescribed and when. Responses are bounded; "
        "check `truncated` in the result."
    ),
    inputSchema=patient_scoped_schema(),
)


def get_medications(backend: FhirBackend, patient_id: str) -> list[dict[str, Any]]:
    """Return MedicationRequest resources for one patient."""
    criteria: dict[str, str] = {"patient": patient_id}
    return backend.search("MedicationRequest", criteria)


def handle(backend: FhirBackend, arguments: dict[str, Any]) -> list[TextContent]:
    return handle_patient_scoped(
        backend,
        arguments,
        "MedicationRequest",
    )
