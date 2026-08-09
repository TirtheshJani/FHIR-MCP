"""MCP server exposing FHIR R4B resources as agent tools."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

try:
    # Single source of truth is the installed distribution metadata, which
    # hatchling fills from pyproject.toml [project].version.
    __version__ = version("fhir-r4b-mcp")
except PackageNotFoundError:  # pragma: no cover - running from a source tree
    __version__ = "0.2.0"

__all__ = ["__version__"]
