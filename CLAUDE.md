# CLAUDE.md

Guidance for Claude Code (claude.ai/code) when working in this repository.

## What this project is

`fhir-r4b-mcp` is a Python **Model Context Protocol** server exposing **FHIR
R4B** resources as agent tools: Patient, Observation, MedicationRequest,
Condition, Encounter, plus the composite `compute_adherence`.

The scaffold exists and the package works. Current version is 0.2.0.

**Distribution name is `fhir-r4b-mcp`, import package is `fhir_mcp`.** The short
name `fhir-mcp` on PyPI belongs to an unrelated project by a different author.
Never reintroduce it in install instructions, badges, the registry entry, or
`[project].name`. There is a test that enforces this.

**Neither name is ours on PyPI yet.** `fhir-r4b-mcp` has not been published, so
install instructions must use the GitHub URL. A `v*` tag triggers
`.github/workflows/publish.yml`; do not push one until the PyPI setup in
`docs/MCP_REGISTRY_ENTRY.md` is done and the owner has decided to publish.

## Layout

- `fhir_mcp/server.py` MCP server: tool registration, stdio and SSE apps, `/health`.
- `fhir_mcp/__main__.py` CLI: argument and environment parsing, backend selection.
- `fhir_mcp/backend/` the single seam between tools and data. `base.py` protocol,
  `in_memory.py` bundle-backed, `hapi_proxy.py` live-server proxy (extra: `proxy`).
- `fhir_mcp/tools/` one module per resource, sharing `_common.py` helpers.
- `fhir_mcp/adherence/` `routing.py` intent router, `structured.py` calculation,
  `narrative.py` notes, `compute.py` the tool.
- `fhir_mcp/data/demo_bundle.json.gz` 8-patient R4B bundle shipped in the wheel.
- `scripts/normalize_to_r4b.py` converts Synthea R4/R5 output to validated R4B.

## Invariants worth protecting

These encode bugs that already shipped once. Breaking them is a regression.

1. **R4B means R4B.** `import fhir.resources.bundle` gives **R5** models in
   fhir.resources 8.x. Always validate against `fhir.resources.R4B.*`.
   `tests/test_r4b_conformance.py` holds every shipped bundle to this.
2. **`mcp` stays pinned `>=1.9,<2`.** The low-level `Server.list_tools()` and
   `Server.call_tool()` decorators this server uses do not exist in mcp 2.x.
3. **Never silently ignore a search parameter.** Unsupported criteria raise
   `UnsupportedSearchCriteria`. An agent that asks for diabetic patients and
   receives everyone may report them all as diabetic.
4. **Never return a number the data cannot support.** `compute_adherence`
   returns `status: "insufficient_data"` with a reason rather than `0.0`.
5. **Patient scoping is an exact match on the final id segment**, never a suffix
   match. Suffix matching let `patient_id: ""` return every patient's records.
6. **Tool responses stay bounded.** Full resources for one patient can exceed an
   agent's whole context window.
7. **Logs go to stderr.** stdout carries the MCP protocol on stdio transport.
8. **Do not claim what is not true.** No hosted endpoint exists, the server is
   not in the MCP registry, and no trained classifier ships here. Accuracy
   figures from unpublished work must not appear in tool descriptions or
   payloads that an LLM reads as fact. `tests/test_no_unverifiable_claims.py`
   guards this.

## Commands

```bash
pip install -e ".[dev,proxy]"
pytest -q
ruff check . && ruff format --check .
mypy
python -m fhir_mcp                                     # bundled demo data, stdio
python -m fhir_mcp --transport sse --port 8000         # then GET /health
python scripts/validate_bundle.py <bundle.json.gz>     # R4B validation
```

## Data

Synthetic Synthea data only. No PHI, no real clinical sources. The server has no
authentication, audit logging, or de-identification, and is not a
HIPAA-compliant component.

## Project skills (in `.claude/skills/`)

`writing-plans`, `executing-plans`, `test-driven-development`,
`dispatching-parallel-agents`, `karpathy-guidelines`.

## Branch policy

Work on a `claude/*` branch and open a PR against `main`.
