from __future__ import annotations

import json
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

FIXTURE = Path(__file__).parent / "fixtures" / "mini_bundle.json"

ALL_TOOLS = [
    "fhir_search_patients",
    "fhir_get_observations",
    "fhir_get_medications",
    "fhir_get_conditions",
    "fhir_get_encounters",
    "compute_adherence",
]


@asynccontextmanager
async def mcp_session() -> AsyncIterator[ClientSession]:
    """Start the server as a subprocess and drive it as a real MCP client.

    This is a context manager rather than a pytest fixture: an async generator
    fixture would enter and exit anyio's cancel scope in different tasks.
    """
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "fhir_mcp", "--bundle", str(FIXTURE)],
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
        await client.initialize()
        yield client


def payload_of(result: Any) -> Any:
    return json.loads(result.content[0].text)


@pytest.mark.asyncio
async def test_create_server_registers_tools() -> None:
    from fhir_mcp.server import create_server

    server = create_server(backend=object())  # type: ignore[arg-type]

    assert sorted(await server.list_tool_names()) == sorted(ALL_TOOLS)


@pytest.mark.asyncio
async def test_list_tools_over_stdio() -> None:
    async with mcp_session() as session:
        tools = await session.list_tools()

        assert sorted(t.name for t in tools.tools) == sorted(ALL_TOOLS)
        for tool in tools.tools:
            assert tool.description, f"{tool.name} has no description for the agent to read"
            assert tool.inputSchema["type"] == "object"


@pytest.mark.asyncio
async def test_search_patients_round_trip() -> None:
    async with mcp_session() as session:
        result = await session.call_tool("fhir_search_patients", {"criteria": {}})

        payload = payload_of(result)
        assert payload["total"] == 3
        assert {p["id"] for p in payload["resources"]} == {"p1", "p2", "p3"}


@pytest.mark.asyncio
async def test_search_patients_criteria_filters() -> None:
    async with mcp_session() as session:
        result = await session.call_tool("fhir_search_patients", {"criteria": {"gender": "female"}})

        payload = payload_of(result)
        assert payload["total"] == 1
        assert payload["resources"][0]["id"] == "p2"


@pytest.mark.asyncio
async def test_unsupported_criteria_returns_error_not_everything() -> None:
    async with mcp_session() as session:
        result = await session.call_tool(
            "fhir_search_patients", {"criteria": {"diagnosis": "diabetes"}}
        )

        payload = payload_of(result)
        assert "error" in payload
        assert "resources" not in payload


@pytest.mark.parametrize(
    "tool,expected_type",
    [
        ("fhir_get_observations", "Observation"),
        ("fhir_get_medications", "MedicationRequest"),
        ("fhir_get_conditions", "Condition"),
        ("fhir_get_encounters", "Encounter"),
    ],
)
@pytest.mark.asyncio
async def test_patient_scoped_tools_round_trip(tool: str, expected_type: str) -> None:
    async with mcp_session() as session:
        result = await session.call_tool(tool, {"patient_id": "p1"})

        payload = payload_of(result)
        assert payload["resource_type"] == expected_type
        assert payload["total"] >= 1
        assert all(r["resourceType"] == expected_type for r in payload["resources"])


@pytest.mark.parametrize("tool", ["fhir_get_observations", "fhir_get_conditions"])
@pytest.mark.asyncio
async def test_patient_scoped_tools_reject_empty_patient_id(tool: str) -> None:
    async with mcp_session() as session:
        result = await session.call_tool(tool, {"patient_id": ""})

        payload = payload_of(result)
        assert "error" in payload


@pytest.mark.asyncio
async def test_compute_adherence_round_trip() -> None:
    async with mcp_session() as session:
        result = await session.call_tool(
            "compute_adherence",
            {
                "patient_id": "p2",
                "medication": "metformin",
                "question": "Did p2 take metformin in 2026?",
            },
        )

        payload = payload_of(result)
        assert payload["branch"] == "structured"
        assert payload["structured"]["adherence_ratio"] == 0.5


@pytest.mark.asyncio
async def test_compute_adherence_narrative_branch_returns_text() -> None:
    async with mcp_session() as session:
        result = await session.call_tool(
            "compute_adherence",
            {
                "patient_id": "p1",
                "medication": "metformin",
                "question": "Describe the overall adherence pattern.",
            },
        )

        payload = payload_of(result)
        assert payload["branch"] == "narrative"
        documents = payload["narrative"]["documents"]
        assert documents and documents[0]["text"], "notes must be decoded, not base64"


@pytest.mark.asyncio
async def test_unknown_tool_is_rejected() -> None:
    async with mcp_session() as session:
        result = await session.call_tool("no_such_tool", {})

        assert result.isError


@pytest.mark.asyncio
async def test_limit_bounds_the_response() -> None:
    async with mcp_session() as session:
        result = await session.call_tool("fhir_search_patients", {"criteria": {}, "limit": 1})

        payload = payload_of(result)
        assert payload["returned"] == 1
        assert payload["truncated"] is True
        assert payload["total"] == 3
