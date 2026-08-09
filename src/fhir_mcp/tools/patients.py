from __future__ import annotations

from typing import Any

from mcp.types import TextContent, Tool

from fhir_mcp.backend.base import FhirBackend
from fhir_mcp.backend.in_memory import UnsupportedSearchCriteria
from fhir_mcp.tools._common import (
    MAX_LIMIT,
    clamp_limit,
    envelope,
    error_result,
    text_result,
)

TOOL_NAME = "fhir_search_patients"

_SUPPORTED_CRITERIA = {
    "_id": "exact Patient resource id",
    "name": "substring match on any given or family name",
    "family": "substring match on family name",
    "given": "substring match on given name",
    "gender": "male | female | other | unknown",
    "birthdate": "FHIR date with optional prefix, e.g. le1966-01-01 for born on or before "
    "that date (patients aged 60 and over)",
}

TOOL_DEF = Tool(
    name=TOOL_NAME,
    description=(
        "Search Patient resources. Supported criteria: "
        + "; ".join(f"{k} ({v})" for k, v in _SUPPORTED_CRITERIA.items())
        + ". Empty criteria returns all patients (bounded by `limit`). "
        "Unsupported criteria return an error listing what is supported; criteria are "
        "never silently ignored. This server does not search by diagnosis: to find "
        "patients with a condition, search patients first, then call fhir_get_conditions "
        "per patient."
    ),
    inputSchema={
        "type": "object",
        "properties": {
            "criteria": {
                "type": "object",
                "description": "FHIR search parameters. "
                + "; ".join(f"{k}: {v}" for k, v in _SUPPORTED_CRITERIA.items()),
                "additionalProperties": {"type": "string"},
                "default": {},
            },
            "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": MAX_LIMIT,
                "default": 20,
                "description": f"Maximum patients to return (1-{MAX_LIMIT}).",
            },
            "summary": {
                "type": "boolean",
                "default": True,
                "description": "true (default) returns compact summaries; false returns "
                "complete FHIR R4B Patient resources.",
            },
        },
        "required": [],
        "additionalProperties": False,
    },
)


def search_patients(
    backend: FhirBackend,
    criteria: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    return backend.search("Patient", criteria or {})


def handle(backend: FhirBackend, arguments: dict[str, Any]) -> list[TextContent]:
    criteria = arguments.get("criteria") or {}
    if not isinstance(criteria, dict):
        return error_result("`criteria` must be an object of FHIR search parameters")
    try:
        results = search_patients(backend, criteria)
    except UnsupportedSearchCriteria as exc:
        return error_result(str(exc), supported_criteria=sorted(_SUPPORTED_CRITERIA))
    return text_result(
        envelope(
            results,
            clamp_limit(arguments.get("limit")),
            summary=arguments.get("summary", True),
            criteria=criteria,
        )
    )
