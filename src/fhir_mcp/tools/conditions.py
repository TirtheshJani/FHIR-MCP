from __future__ import annotations

from typing import Any

from mcp.types import TextContent, Tool

from fhir_mcp.backend.base import FhirBackend
from fhir_mcp.tools._common import handle_patient_scoped, patient_scoped_schema

TOOL_NAME = "fhir_get_conditions"

TOOL_DEF = Tool(
    name=TOOL_NAME,
    description=(
        "Get Condition (diagnosis) list for one patient. Use this to check whether a "
        "patient has a given diagnosis, since patient search cannot filter by condition. "
        "Responses are bounded; check `truncated` in the result."
    ),
    inputSchema=patient_scoped_schema(),
)


def get_conditions(backend: FhirBackend, patient_id: str) -> list[dict[str, Any]]:
    """Return Condition resources for one patient."""
    criteria: dict[str, str] = {"patient": patient_id}
    return backend.search("Condition", criteria)


def handle(backend: FhirBackend, arguments: dict[str, Any]) -> list[TextContent]:
    return handle_patient_scoped(
        backend,
        arguments,
        "Condition",
    )
