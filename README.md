[![CI](https://github.com/TirtheshJani/FHIR-MCP/actions/workflows/ci.yml/badge.svg)](https://github.com/TirtheshJani/FHIR-MCP/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/fhir-r4b-mcp)](https://pypi.org/project/fhir-r4b-mcp/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

# fhir-r4b-mcp

A [Model Context Protocol](https://modelcontextprotocol.io) server that exposes
**FHIR R4B** clinical resources as tools an LLM agent can call: Patient,
Observation, MedicationRequest, Condition and Encounter, plus a composite
`compute_adherence` tool.

It ships with an 8-patient synthetic bundle, so it runs with no configuration
and no FHIR server.

> The distribution is named `fhir-r4b-mcp`. The shorter name `fhir-mcp` on PyPI
> belongs to an unrelated project by a different author.

## Quick start

```bash
pip install fhir-r4b-mcp
fhir-r4b-mcp --version
```

That is enough to run the server: with no arguments it serves the bundled demo
data over stdio.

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

Restart Claude Desktop, then try the queries in
[examples/demo_queries.md](examples/demo_queries.md), for example:

- "Search for female patients born before 1966."
- "List the conditions for patient `<id>`."
- "What was that patient's last HbA1c?"

To use your own data, add arguments:

```json
{
  "mcpServers": {
    "fhir-r4b-mcp": {
      "command": "fhir-r4b-mcp",
      "args": ["--bundle", "/absolute/path/to/bundle.json.gz"]
    }
  }
}
```

### From source

```bash
git clone https://github.com/TirtheshJani/FHIR-MCP.git
cd FHIR-MCP
pip install -e ".[dev]"
pytest -q
python -m fhir_mcp --bundle examples/synthea_patients.json.gz
```

`examples/synthea_patients.json.gz` is the larger 100-patient bundle used by the
demo script; the 8-patient bundle inside the package is a subset of it.

## Tools

| Tool | Returns |
|------|---------|
| `fhir_search_patients(criteria, limit, summary)` | Patients matching `_id`, `name`, `family`, `given`, `gender`, `birthdate` |
| `fhir_get_observations(patient_id, code?, date?, ...)` | Observation history, filterable by LOINC code or date |
| `fhir_get_medications(patient_id, ...)` | MedicationRequest history |
| `fhir_get_conditions(patient_id, ...)` | Condition list |
| `fhir_get_encounters(patient_id, ...)` | Encounter history |
| `compute_adherence(patient_id, medication, question)` | Routed adherence answer |

Every resource tool returns a bounded envelope rather than a raw list:

```json
{"total": 162, "returned": 20, "truncated": true, "summary": true, "resources": [...]}
```

Responses default to compact summaries because full Synthea resources are large
enough to exhaust an agent's context window (one patient's complete Observation
history is roughly 220 KB). Pass `summary: false` for complete FHIR R4B
resources, and `limit` (up to 200) to page.

Search criteria are validated. An unsupported parameter returns an error listing
what is supported; it is never silently ignored, because an agent that asks for
"patients with diabetes" and receives every patient may report all of them as
diabetic. This server cannot search by diagnosis: search patients, then call
`fhir_get_conditions` per patient.

## `compute_adherence`

The tool routes a question to one of two pipelines:

- **structured** (dates, refill counts, "did X take Y") computes a dose-count
  comparison over MedicationRequest and MedicationAdministration.
- **narrative** (describe, summarise, overall, pattern) returns the patient's
  clinical notes, decoded to text, for the agent to read.
- **ambiguous** runs both.

Routing is done by the keyword heuristic in
[`routing.py`](src/fhir_mcp/adherence/routing.py). The motivating idea is that
structured and narrative sources win on different question types, which is the
subject of ongoing work by the author; **a trained intent classifier is not part
of this package**, and no accuracy figures are claimed for the shipped
heuristic. The `Router` protocol is the substitution point if you want to plug
one in.

### What the structured branch measures

It is a naive dose-count proxy, **not** a validated PDC or MPR adherence
measure: expected doses come from the prescription's `dosageInstruction` timing
over its coverage window, observed doses from `MedicationAdministration` events
plus dispensed quantities where present.

When the record cannot support the calculation, it returns
`status: "insufficient_data"` with a reason and a null ratio, rather than a
zero that reads as perfect non-adherence. This is the common case on Synthea
data, which does not emit dispense quantities, so most Synthea patients report
`insufficient_data` by design. The bundle at
[tests/fixtures/mini_bundle.json](tests/fixtures/mini_bundle.json) contains
records that do exercise the calculation.

## FHIR R4B conformance

Resources are FHIR **R4B**, and the shipped bundles are validated against
`fhir.resources.R4B` models in CI
([tests/test_r4b_conformance.py](tests/test_r4b_conformance.py)).

Note for anyone generating their own data: `import fhir.resources.bundle`
resolves to **R5** in `fhir.resources` 8.x. Validating through the top-level
import silently accepts R5-shaped data. Use
`scripts/validate_bundle.py`, which validates against `fhir.resources.R4B`, and
`scripts/normalize_to_r4b.py` to convert an R4 or R5 Synthea export to R4B.

## Remote access over SSE

```bash
fhir-r4b-mcp --transport sse --host 127.0.0.1 --port 8000
curl -s http://127.0.0.1:8000/health
```

`/health` reports status, version and tool list; `/sse` is the MCP event stream.
The server binds `127.0.0.1` by default. It has **no authentication**: do not
expose it to a public network without putting an authenticating proxy in front
of it. [docs/DEPLOY_ORACLE.md](docs/DEPLOY_ORACLE.md) is an untested runbook for
an Oracle Always Free ARM host; no hosted instance is currently running.

## Live FHIR server instead of a bundle

```bash
pip install "fhir-r4b-mcp[proxy]"
fhir-r4b-mcp --fhir-base-url https://your-fhir-server.example/fhir
```

Reads and searches are proxied to that server. Search parameters are passed
through as query parameters.

## Data and safety

Test data is Synthea-generated, MIT licensed, and entirely synthetic. **Do not
point this server at real patient data.** It performs no authentication,
authorisation, audit logging or de-identification, and is not a HIPAA-compliant
component. It is a research and demonstration tool.

## Development

```bash
pip install -e ".[dev]"
pytest -q                    # full suite
ruff check . && ruff format --check .
mypy
```

## License

MIT. See [LICENSE](LICENSE).
