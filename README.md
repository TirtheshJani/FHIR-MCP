# FHIR-MCP: let an AI assistant query health records in FHIR format

[![CI](https://github.com/TirtheshJani/FHIR-MCP/actions/workflows/ci.yml/badge.svg)](https://github.com/TirtheshJani/FHIR-MCP/actions/workflows/ci.yml)

FHIR is a standard format for exchanging patient records between health
systems. This project is a
[Model Context Protocol](https://modelcontextprotocol.io) (MCP) server that
gives an assistant such as Claude six tools for reading those records: patients,
lab results, prescriptions, diagnoses, visits, and a medication adherence check.

**Status:** version 0.2.0, alpha. It runs locally on synthetic patients and has
never been deployed or used with real patient data.

It ships with 8 synthetic patients, so it runs with no configuration and no FHIR
server. When the record cannot answer a question, the tools say so: an
unsupported search returns an error, a long result is marked as cut off, and an
adherence ratio that cannot be computed comes back empty with a reason. Version
0.1.0 got all three wrong; [CHANGELOG.md](CHANGELOG.md) lists what was fixed.

## Quick start

Needs Python 3.11 or newer, and git.

```bash
pip install "git+https://github.com/TirtheshJani/FHIR-MCP.git"
fhir-r4b-mcp --version
```

The package is not on PyPI yet; a release under the name `fhir-r4b-mcp` is
planned. The similar name `fhir-mcp` on PyPI is an unrelated project by another
author.

With no arguments, `fhir-r4b-mcp` serves the 8 demo patients over stdio and
waits for an MCP client to connect.

### Claude Desktop

Merge this into `claude_desktop_config.json` (macOS:
`~/Library/Application Support/Claude/`, Windows: `%APPDATA%/Claude/`):

```json
{
  "mcpServers": {
    "fhir-r4b-mcp": {
      "command": "fhir-r4b-mcp"
    }
  }
}
```

If you installed into a virtual environment, use the full path to the
`fhir-r4b-mcp` command. Restart Claude Desktop, then try:

- "Search for female patients born before 1966."
- "List the conditions for patient `<id>`."
- "What was that patient's last HbA1c?"

[examples/demo_queries.md](examples/demo_queries.md) has more. To use your own
FHIR R4B bundle, add `"args": ["--bundle", "/absolute/path/to/bundle.json.gz"]`.

## Tools

| Tool | Returns |
|------|---------|
| `fhir_search_patients(criteria, limit, summary)` | Patients matching `_id`, `name`, `family`, `given`, `gender`, `birthdate` |
| `fhir_get_observations(patient_id, code?, date?, ...)` | Lab results and vital signs, filterable by LOINC code or date |
| `fhir_get_medications(patient_id, ...)` | Prescriptions (MedicationRequest) |
| `fhir_get_conditions(patient_id, ...)` | Diagnoses and other conditions |
| `fhir_get_encounters(patient_id, ...)` | Visits |
| `compute_adherence(patient_id, medication, question)` | A dose-count estimate, the clinical notes, or both |

The five resource tools return a bounded envelope:

```json
{"total": 162, "returned": 20, "truncated": true, "summary": true, "resources": [...]}
```

Results are compact summaries by default, because one patient's complete
Observation history is roughly 220 KB of JSON. Pass `summary: false` for
complete FHIR R4B resources, and raise `limit` up to 200.

An unsupported search parameter returns an error listing the supported ones. An
assistant that asks for "patients with diabetes" and silently receives every
patient may report all of them as diabetic. This server cannot search by
diagnosis: search patients, then call `fhir_get_conditions` for each.

## How `compute_adherence` works

A keyword heuristic in [routing.py](src/fhir_mcp/adherence/routing.py) reads the
question and picks a branch:

- **structured** (dates, refill counts, "did X take Y") compares recorded doses
  with the doses the prescription implies.
- **narrative** (describe, summarise, overall, pattern) returns the patient's
  clinical notes as text for the assistant to read.
- **ambiguous** returns both.

No trained classifier ships here, and the routing has not been benchmarked. The
`Router` protocol is the place to plug one in.

The structured branch is a naive dose count and **not** a validated adherence
measure such as PDC or MPR. Expected doses come from the prescription's dosing
schedule, observed doses from `MedicationAdministration` events plus dispensed
quantities. If either side is missing it returns
`status: "insufficient_data"`, a reason, and a null ratio.

## Limits

- **Adherence ratios are rare on the sample data.** Synthea records few dosing
  schedules and no dispensed quantities. Of the 645 patient and drug pairs in
  the 100-patient bundle, one yields a ratio; in the 8-patient bundle, none do.
  [tests/fixtures/mini_bundle.json](tests/fixtures/mini_bundle.json) contains
  records that exercise the calculation.
- There is no paging beyond `limit: 200`. Narrow long histories by code or date.
- `fhir_get_medications` summaries show a bare reference where a prescription
  points to a separate `Medication` record (about 30% of the sample data).
- The live-server mode below is tested only against mocked responses, and it
  reads only the first page a server returns.
- No authentication, audit logging or de-identification. It is a demonstration
  tool and is not HIPAA compliant. **Do not point it at real patient data.**

## FHIR R4B conformance

The 8-patient bundle and the test fixture are validated as FHIR **R4B** in
[tests/test_r4b_conformance.py](tests/test_r4b_conformance.py); the 100-patient
bundle passes the same check through `scripts/validate_bundle.py`. If you generate
your own data, note that `import fhir.resources.bundle` resolves to **R5** in
`fhir.resources` 8.x and accepts R5-shaped data. Use
`scripts/validate_bundle.py`, which checks against `fhir.resources.R4B`, and
`scripts/normalize_to_r4b.py` to convert an R4 or R5 Synthea export.

## Other ways to run it

Over HTTP (SSE), with a health check:

```bash
fhir-r4b-mcp --transport sse --host 127.0.0.1 --port 8000
curl -s http://127.0.0.1:8000/health
```

It binds to `127.0.0.1` by default. Keep it there, or put an authenticating
proxy in front of it. [docs/DEPLOY_ORACLE.md](docs/DEPLOY_ORACLE.md) is an
untested runbook for an Oracle Always Free ARM host; no hosted instance exists.

Against a FHIR server that holds test data:

```bash
pip install "fhir-r4b-mcp[proxy] @ git+https://github.com/TirtheshJani/FHIR-MCP.git"
fhir-r4b-mcp --fhir-base-url https://your-fhir-server.example/fhir
```

## Development

```bash
git clone https://github.com/TirtheshJani/FHIR-MCP.git
cd FHIR-MCP
pip install -e ".[dev,proxy]"
pytest -q
ruff check . && ruff format --check .
mypy
python -m fhir_mcp --bundle examples/synthea_patients.json.gz   # 100 patients
```

- `src/fhir_mcp/`: `server.py` and `__main__.py` (server and command line),
  `tools/` (one module per resource), `adherence/`, `backend/` (bundle or live
  server), `data/` (the 8 demo patients)
- `scripts/`: generate, convert and validate sample data
- `docker/`, `docs/`: container setup, demo script, deployment runbook

## Data and licence

All patients are synthetic, generated with
[Synthea](https://github.com/synthetichealth/synthea) (a separate Apache 2.0
project). The code is MIT licensed; see [LICENSE](LICENSE).
