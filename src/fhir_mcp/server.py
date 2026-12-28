from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from mcp.server import Server
from mcp.types import TextContent, Tool

from fhir_mcp import __version__
from fhir_mcp.backend.base import FhirBackend

if TYPE_CHECKING:  # pragma: no cover - import only for type checking
    from starlette.applications import Starlette

logger = logging.getLogger(__name__)

ToolHandler = Callable[[FhirBackend, dict[str, Any]], list[TextContent]]


class FhirMcpServer:
    """MCP server exposing FHIR R4B resources as tools over a pluggable backend."""

    def __init__(self, backend: FhirBackend) -> None:
        self._mcp: Server[Any, Any] = Server("fhir-r4b-mcp", version=__version__)
        self._backend = backend
        self._tools: list[Tool] = []
        self._handlers: dict[str, ToolHandler] = {}
        self._register_tools()

    def _register_tools(self) -> None:
        from fhir_mcp.adherence import compute as compute_adherence_mod
        from fhir_mcp.tools import conditions, encounters, medications, observations, patients

        all_tool_mods = (
            patients,
            observations,
            medications,
            conditions,
            encounters,
            compute_adherence_mod,
        )
        for tool_mod in all_tool_mods:
            self._tools.append(tool_mod.TOOL_DEF)
            self._handlers[tool_mod.TOOL_NAME] = tool_mod.handle

        self._update_tool_registration()
        self._update_call_handler()
        logger.info("registered %d tools: %s", len(self._tools), [t.name for t in self._tools])

    def _update_tool_registration(self) -> None:
        """Re-register list_tools after adding more tools."""
        tools_snapshot = list(self._tools)

        @self._mcp.list_tools()  # type: ignore[no-untyped-call,untyped-decorator]
        async def _list_tools() -> list[Tool]:
            return tools_snapshot

    def _update_call_handler(self) -> None:
        """Re-register call_tool dispatch handler."""
        backend = self._backend
        handlers = self._handlers

        @self._mcp.call_tool()  # type: ignore[untyped-decorator]
        async def _call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
            if name not in handlers:
                raise ValueError(f"unknown tool: {name}")
            logger.info("call_tool name=%s args=%s", name, sorted(arguments))
            return handlers[name](backend, arguments)

    def add_tool(self, tool_def: Tool, handler: ToolHandler) -> None:
        self._tools.append(tool_def)
        self._handlers[tool_def.name] = handler
        self._update_tool_registration()

    async def list_tool_names(self) -> list[str]:
        return [t.name for t in self._tools]

    def asgi(self) -> Server[Any, Any]:
        return self._mcp

    def sse_app(self) -> Starlette:
        """Build the Starlette app serving MCP over SSE, plus a /health endpoint.

        Starlette wraps a plain function endpoint with `request_response()`, so the
        endpoint receives a single Request. `SseServerTransport.connect_sse` wants the
        raw ASGI triple, which is unpacked from that Request here.
        """
        from mcp.server.sse import SseServerTransport
        from starlette.applications import Starlette
        from starlette.requests import Request
        from starlette.responses import JSONResponse, Response
        from starlette.routing import Mount, Route

        transport = SseServerTransport("/messages/")
        mcp_server = self._mcp
        tool_names = [t.name for t in self._tools]

        async def handle_sse(request: Request) -> Response:
            async with transport.connect_sse(request.scope, request.receive, request._send) as (
                read,
                write,
            ):
                await mcp_server.run(read, write, mcp_server.create_initialization_options())
            return Response()

        async def handle_health(request: Request) -> JSONResponse:
            return JSONResponse(
                {
                    "status": "ok",
                    "name": "fhir-r4b-mcp",
                    "version": __version__,
                    "fhir_release": "R4B",
                    "transport": "sse",
                    "tools": tool_names,
                }
            )

        return Starlette(
            routes=[
                Route("/health", endpoint=handle_health, methods=["GET"]),
                Route("/sse", endpoint=handle_sse, methods=["GET"]),
                Mount("/messages/", app=transport.handle_post_message),
            ]
        )


def create_server(backend: FhirBackend) -> FhirMcpServer:
    return FhirMcpServer(backend)
