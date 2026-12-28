from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import logging
import os
import sys
from importlib import resources
from pathlib import Path
from typing import Any

from fhir_mcp.backend.base import FhirBackend
from fhir_mcp.backend.in_memory import InMemoryBackend
from fhir_mcp.server import create_server

logger = logging.getLogger(__name__)

DEMO_BUNDLE_RESOURCE = "demo_bundle.json.gz"


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value) if value else None


class BundleError(RuntimeError):
    """Raised when a bundle cannot be read, with a message meant for the user."""


def demo_bundle_path() -> Path:
    """Path to the 8-patient Synthea R4B bundle shipped inside the package."""
    return Path(str(resources.files("fhir_mcp.data").joinpath(DEMO_BUNDLE_RESOURCE)))


def load_bundle(path: Path) -> dict[str, Any]:
    """Load a FHIR bundle from JSON or gzipped JSON, with actionable errors."""
    if not path.exists():
        raise BundleError(f"bundle not found: {path}")
    try:
        if path.suffix == ".gz":
            with gzip.open(path, "rt", encoding="utf-8") as f:
                bundle = json.load(f)
        else:
            with path.open("rt", encoding="utf-8") as f:
                bundle = json.load(f)
    except (OSError, gzip.BadGzipFile) as exc:
        raise BundleError(f"could not read bundle {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise BundleError(f"bundle {path} is not valid JSON: {exc}") from exc

    if not isinstance(bundle, dict) or "entry" not in bundle:
        raise BundleError(f"bundle {path} is not a FHIR Bundle (no 'entry' array)")
    return bundle


def build_backend(bundle_path: Path | None, fhir_base_url: str | None) -> FhirBackend:
    """Build the backend: a live FHIR server if given a URL, else an in-memory bundle."""
    if fhir_base_url:
        try:
            from fhir_mcp.backend.hapi_proxy import HapiProxyBackend
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise BundleError(
                "--fhir-base-url needs the 'proxy' extra: pip install "
                '"fhir-r4b-mcp[proxy] @ git+https://github.com/TirtheshJani/FHIR-MCP.git"'
            ) from exc
        logger.info("using HapiProxyBackend base_url=%s", fhir_base_url)
        return HapiProxyBackend(fhir_base_url)

    path = bundle_path or demo_bundle_path()
    logger.info("using InMemoryBackend bundle=%s", path)
    return InMemoryBackend.from_bundle(load_bundle(path))


async def _run_stdio(backend: FhirBackend) -> None:
    from mcp.server.stdio import stdio_server

    server = create_server(backend=backend)
    mcp = server.asgi()
    async with stdio_server() as (read, write):
        await mcp.run(read, write, mcp.create_initialization_options())


async def _run_sse(backend: FhirBackend, host: str, port: int) -> None:
    import uvicorn

    server = create_server(backend=backend)
    config = uvicorn.Config(server.sse_app(), host=host, port=port, log_level="info")
    await uvicorn.Server(config).serve()


def build_parser() -> argparse.ArgumentParser:
    from fhir_mcp import __version__

    parser = argparse.ArgumentParser(
        prog="fhir-r4b-mcp",
        description="MCP server exposing FHIR R4B resources as agent tools. "
        "With no arguments it serves the bundled 8-patient Synthea demo bundle over stdio.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse"],
        default=os.environ.get("FHIR_MCP_TRANSPORT", "stdio"),
        help="stdio for Claude Desktop and local clients (default), sse for remote clients",
    )
    parser.add_argument(
        "--bundle",
        type=Path,
        default=_env_path("FHIR_MCP_BUNDLE"),
        help="path to a FHIR R4B bundle (.json or .json.gz). Defaults to $FHIR_MCP_BUNDLE, "
        "or the demo bundle shipped with the package.",
    )
    parser.add_argument(
        "--fhir-base-url",
        default=os.environ.get("FHIR_MCP_BASE_URL") or None,
        help="base URL of a live FHIR R4B server to proxy instead of loading a bundle "
        "(requires the 'proxy' extra). Defaults to $FHIR_MCP_BASE_URL.",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("FHIR_MCP_HOST", "127.0.0.1"),
        help="SSE bind host (default 127.0.0.1, or $FHIR_MCP_HOST). The server has no "
        "authentication: only bind a public interface behind an authenticating proxy.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("FHIR_MCP_PORT", "8000")),
        help="SSE port (default 8000, or $FHIR_MCP_PORT)",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="logging level (logs go to stderr so stdio transport stays clean)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    # stdout carries the MCP protocol on stdio transport, so logs must go to stderr.
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    if args.bundle and args.fhir_base_url:
        print("error: pass either --bundle or --fhir-base-url, not both", file=sys.stderr)
        return 2

    try:
        backend = build_backend(args.bundle, args.fhir_base_url)
    except BundleError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.transport == "stdio":
        asyncio.run(_run_stdio(backend))
    else:
        asyncio.run(_run_sse(backend, args.host, args.port))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
