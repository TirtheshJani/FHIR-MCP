"""End-to-end SSE transport tests.

The previous SSE test asserted only `callable(app)`, which a Starlette app
always satisfies, so it passed while every request to /sse raised TypeError.
These tests drive a real uvicorn process over HTTP instead.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

FIXTURE = Path(__file__).parent / "fixtures" / "mini_bundle.json"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def sse_server() -> Iterator[str]:
    port = _free_port()
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "fhir_mcp",
            "--transport",
            "sse",
            "--bundle",
            str(FIXTURE),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 45
    try:
        while time.time() < deadline:
            if proc.poll() is not None:
                _, err = proc.communicate()
                pytest.fail(f"sse server exited early: {err.decode(errors='replace')[-2000:]}")
            try:
                if httpx.get(f"{base}/health", timeout=1.0).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.3)
        else:
            pytest.fail("sse server did not become healthy within 45s")
        yield base
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover - defensive
            proc.kill()


def test_health_endpoint_reports_ready(sse_server: str) -> None:
    response = httpx.get(f"{sse_server}/health", timeout=10)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["fhir_release"] == "R4B"
    assert "compute_adherence" in body["tools"]


def test_sse_endpoint_streams_an_endpoint_event(sse_server: str) -> None:
    """/sse must open an event stream, not raise TypeError."""
    with httpx.stream("GET", f"{sse_server}/sse", timeout=20) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")

        lines = []
        for line in response.iter_lines():
            lines.append(line)
            if len(lines) >= 2:
                break

    # The MCP SSE transport announces the POST-back endpoint first.
    assert any("endpoint" in line for line in lines), lines


def test_sse_endpoint_does_not_return_server_error(sse_server: str) -> None:
    """A regression guard: the broken handler produced a 500, not a stream."""
    with httpx.stream("GET", f"{sse_server}/sse", timeout=20) as response:
        assert response.status_code < 400
