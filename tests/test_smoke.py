from __future__ import annotations

import tomllib
from pathlib import Path


def test_package_imports_with_version() -> None:
    import fhir_mcp

    assert isinstance(fhir_mcp.__version__, str)
    assert fhir_mcp.__version__ != ""


def test_version_matches_pyproject() -> None:
    """Version is declared once; this guards the fallback in __init__ from drifting."""
    import fhir_mcp

    pyproject = Path(__file__).parent.parent / "pyproject.toml"
    declared = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["version"]

    assert fhir_mcp.__version__ == declared


def test_distribution_name_is_not_taken_by_another_project() -> None:
    """`fhir-mcp` on PyPI belongs to a different author; we must not claim it."""
    pyproject = Path(__file__).parent.parent / "pyproject.toml"
    project = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]

    assert project["name"] == "fhir-r4b-mcp"
    assert project["name"] in project["scripts"] or "fhir-r4b-mcp" in project["scripts"]
