from __future__ import annotations

import gzip
import json
import subprocess
import sys
from pathlib import Path

import pytest

from fhir_mcp.__main__ import BundleError, build_backend, demo_bundle_path, load_bundle, main

FIXTURE = Path(__file__).parent / "fixtures" / "mini_bundle.json"


def test_demo_bundle_ships_with_the_package() -> None:
    path = demo_bundle_path()

    assert path.exists(), "the wheel must carry a runnable demo bundle"
    assert load_bundle(path)["entry"]


def test_server_starts_with_no_arguments() -> None:
    """A user who runs `pip install` and nothing else must get a working server."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from fhir_mcp.__main__ import build_backend;"
            "b=build_backend(None, None); print(len(b.search('Patient', {})))",
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert int(result.stdout.strip()) > 0


def test_load_bundle_accepts_plain_json() -> None:
    assert load_bundle(FIXTURE)["resourceType"] == "Bundle"


def test_load_bundle_accepts_gzip(tmp_path: Path) -> None:
    path = tmp_path / "b.json.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump({"resourceType": "Bundle", "entry": []}, f)

    assert load_bundle(path)["entry"] == []


def test_missing_bundle_raises_actionable_error(tmp_path: Path) -> None:
    with pytest.raises(BundleError, match="not found"):
        load_bundle(tmp_path / "nope.json")


def test_corrupt_gzip_raises_actionable_error(tmp_path: Path) -> None:
    path = tmp_path / "bad.json.gz"
    path.write_bytes(b"not gzip data")

    with pytest.raises(BundleError, match="could not read|not valid JSON"):
        load_bundle(path)


def test_invalid_json_raises_actionable_error(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{oops")

    with pytest.raises(BundleError, match="not valid JSON"):
        load_bundle(path)


def test_non_bundle_json_raises_actionable_error(tmp_path: Path) -> None:
    path = tmp_path / "x.json"
    path.write_text('{"resourceType": "Patient"}')

    with pytest.raises(BundleError, match="not a FHIR Bundle"):
        load_bundle(path)


def test_main_reports_missing_bundle_without_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["--bundle", str(tmp_path / "missing.json")])

    assert code == 1
    assert "error:" in capsys.readouterr().err


def test_main_rejects_bundle_and_url_together(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--bundle", str(FIXTURE), "--fhir-base-url", "http://example.invalid/fhir"])

    assert code == 2
    assert "not both" in capsys.readouterr().err


def test_build_backend_uses_proxy_when_url_given() -> None:
    pytest.importorskip("httpx")
    from fhir_mcp.backend.hapi_proxy import HapiProxyBackend

    backend = build_backend(None, "http://example.invalid/fhir")

    assert isinstance(backend, HapiProxyBackend)


def test_version_flag_matches_package_version() -> None:
    import fhir_mcp

    result = subprocess.run(
        [sys.executable, "-m", "fhir_mcp", "--version"], capture_output=True, text=True
    )

    assert result.returncode == 0
    assert fhir_mcp.__version__ in result.stdout
