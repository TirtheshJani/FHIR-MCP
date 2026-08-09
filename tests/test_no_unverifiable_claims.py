"""Guards against re-introducing claims the project cannot support.

The tool descriptions and payloads an agent reads previously asserted specific
AUC figures from an unpublished preprint next to a keyword regex router, and the
README advertised a live hosted endpoint that does not exist.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
DOCS = [
    ROOT / "README.md",
    ROOT / "CHANGELOG.md",
    *(ROOT / "docs").glob("*.md"),
]


def _agent_visible_text() -> str:
    from fhir_mcp.adherence import compute
    from fhir_mcp.tools import conditions, encounters, medications, observations, patients

    mods = (patients, observations, medications, conditions, encounters, compute)
    return " ".join(str(m.TOOL_DEF.description) for m in mods) + " " + compute._ROUTING_BASIS


def test_tool_descriptions_do_not_cite_auc_figures() -> None:
    text = _agent_visible_text().lower()

    assert "auc" not in text
    assert "0.997" not in text
    assert "0.843" not in text


def test_tool_descriptions_do_not_claim_a_validated_adherence_measure() -> None:
    from fhir_mcp.adherence.compute import TOOL_DEF

    description = str(TOOL_DEF.description).lower()

    assert "not a validated" in description


@pytest.mark.parametrize("path", DOCS, ids=lambda p: p.name)
def test_docs_do_not_claim_a_live_endpoint(path: Path) -> None:
    text = path.read_text(encoding="utf-8").lower()

    for phrase in ("a live sse endpoint runs", "is listed in the public mcp registry"):
        assert phrase not in text, f"{path.name} makes an unsupported claim: {phrase!r}"


def _code_blocks(text: str) -> str:
    """Fenced code blocks only: prose may discuss the old name, commands may not."""
    return "\n".join(re.findall(r"```[^\n]*\n(.*?)```", text, re.DOTALL))


@pytest.mark.parametrize("path", DOCS, ids=lambda p: p.name)
def test_docs_do_not_tell_users_to_install_someone_elses_package(path: Path) -> None:
    # `pip install fhir-mcp` installs an unrelated project by another author.
    # The CHANGELOG has to name it in prose to explain the rename, so only
    # copy-pasteable commands are checked.
    commands = _code_blocks(path.read_text(encoding="utf-8"))

    assert not re.search(r"pip install\s+['\"]?fhir-mcp(?![\w-])", commands), path.name
    assert not re.search(r"uvx\s+fhir-mcp(?![\w-])", commands), path.name
    assert not re.search(r'"identifier":\s*"fhir-mcp"', commands), path.name


@pytest.mark.parametrize("path", DOCS, ids=lambda p: p.name)
def test_docs_have_no_em_dashes(path: Path) -> None:
    text = path.read_text(encoding="utf-8")

    assert "\u2014" not in text, f"{path.name} contains an em dash"
