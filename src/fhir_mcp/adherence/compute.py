from __future__ import annotations

import logging
from typing import Any

from mcp.types import TextContent, Tool

from fhir_mcp.adherence.narrative import collect_narrative_resources
from fhir_mcp.adherence.routing import HeuristicRouter, Intent, Router
from fhir_mcp.adherence.structured import compute_structured_adherence
from fhir_mcp.backend.base import FhirBackend
from fhir_mcp.tools._common import clamp_limit, error_result, text_result

logger = logging.getLogger(__name__)

TOOL_NAME = "compute_adherence"

TOOL_DEF = Tool(
    name=TOOL_NAME,
    description=(
        "Answer a medication adherence question for one patient, routing between two "
        "pipelines based on the question's phrasing. Countable questions (dates, refill "
        "counts, 'did X take Y') run a structured calculation over MedicationRequest and "
        "MedicationAdministration. Open-ended questions (describe, summarise, overall "
        "pattern) return the patient's clinical notes for you to read. Ambiguous "
        "questions return both. "
        "The structured branch is a naive dose-count proxy, not a validated PDC or MPR "
        "measure, and reports status='insufficient_data' when the record cannot support "
        "the calculation rather than returning a misleading zero."
    ),
    inputSchema={
        "type": "object",
        "properties": {
            "patient_id": {
                "type": "string",
                "description": "Patient resource id, from fhir_search_patients.",
            },
            "medication": {
                "type": "string",
                "description": "Medication name or fragment to match, e.g. 'metformin'.",
            },
            "question": {
                "type": "string",
                "description": "The adherence question in natural language. Its phrasing "
                "selects the structured or narrative branch.",
            },
            "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 200,
                "default": 20,
                "description": "Maximum narrative documents to return.",
            },
        },
        "required": ["patient_id", "medication", "question"],
        "additionalProperties": False,
    },
)

_DEFAULT_ROUTER: Router = HeuristicRouter()

# Why this tool routes at all. The trained classifier referenced here is not
# part of this package; the shipped router is the keyword heuristic in
# routing.py, and the Router protocol is the seam a trained model would slot
# into. See README "Routing" for the honest version of this claim.
_ROUTING_BASIS = (
    "Heuristic keyword router. A trained intent classifier is planned but not shipped; "
    "the Router protocol is the substitution point."
)


def compute_adherence(
    backend: FhirBackend,
    patient_id: str,
    medication: str,
    question: str,
    router: Router | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    router = router or _DEFAULT_ROUTER
    intent = router.detect(question)
    logger.info("compute_adherence patient=%s intent=%s", patient_id, intent)

    result: dict[str, Any] = {
        "branch": str(intent),
        "question": question,
        "routing_basis": _ROUTING_BASIS,
    }
    if intent in (Intent.STRUCTURED, Intent.AMBIGUOUS):
        result["structured"] = compute_structured_adherence(backend, patient_id, medication)
    if intent in (Intent.NARRATIVE, Intent.AMBIGUOUS):
        result["narrative"] = collect_narrative_resources(backend, patient_id, limit=limit)
    return result


def handle(backend: FhirBackend, arguments: dict[str, Any]) -> list[TextContent]:
    for field in ("patient_id", "medication", "question"):
        value = arguments.get(field)
        if not isinstance(value, str) or not value.strip():
            return error_result(f"`{field}` is required and must be a non-empty string")

    result = compute_adherence(
        backend,
        patient_id=arguments["patient_id"],
        medication=arguments["medication"],
        question=arguments["question"],
        limit=clamp_limit(arguments.get("limit")),
    )
    return text_result(result)
