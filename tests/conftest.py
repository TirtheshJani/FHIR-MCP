from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import pytest

from fhir_mcp.backend.in_memory import InMemoryBackend

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "mini_bundle.json"
_ROOT = Path(__file__).parent.parent
DEMO_BUNDLE_PATH = _ROOT / "src" / "fhir_mcp" / "data" / "demo_bundle.json.gz"
EXAMPLE_BUNDLE_PATH = _ROOT / "examples" / "synthea_patients.json.gz"


@pytest.fixture
def mini_bundle() -> dict[str, Any]:
    with FIXTURE_PATH.open(encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def backend(mini_bundle: dict[str, Any]) -> InMemoryBackend:
    return InMemoryBackend.from_bundle(mini_bundle)


@pytest.fixture(scope="session")
def demo_bundle() -> dict[str, Any]:
    """The Synthea R4B bundle that ships inside the wheel."""
    with gzip.open(DEMO_BUNDLE_PATH, "rt", encoding="utf-8") as f:
        return json.load(f)  # type: ignore[no-any-return]


@pytest.fixture(scope="session")
def demo_backend(demo_bundle: dict[str, Any]) -> InMemoryBackend:
    return InMemoryBackend.from_bundle(demo_bundle)


@pytest.fixture(scope="session")
def demo_patient_id(demo_backend: InMemoryBackend) -> str:
    patients = demo_backend.search("Patient", {})
    assert patients, "demo bundle has no patients"
    return str(patients[0]["id"])
