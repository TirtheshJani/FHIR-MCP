# fhir-mcp

A Python Model Context Protocol (MCP) server that gives LLM agents typed tools over FHIR patient records. Its composite `compute_adherence` tool sends each medication-adherence question to a structured-data pipeline, a clinical-notes pipeline, or both.

[![CI](https://github.com/TirtheshJani/FHIR-MCP/actions/workflows/ci.yml/badge.svg)](https://github.com/TirtheshJani/FHIR-MCP/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)

Clinical records come in two shapes: coded FHIR resources (prescriptions, labs, encounters) and free-text notes. "How many metformin refills in 2020?" needs arithmetic over `MedicationRequest`. "Describe this patient's adherence pattern" needs the notes. fhir-mcp exposes Patient, Observation, MedicationRequest, Condition and Encounter as MCP tools behind one backend interface, and makes the structured-versus-narrative choice inside a single tool where it can be read and tested.

Version 0.1.0 runs over stdio or SSE against a FHIR bundle loaded from disk, and the repo ships a 100-patient Synthea bundle in `examples/` to run it on. Routing uses a keyword heuristic for now. The trained classifier the tool is built to host has not landed yet.

## Highlights

- Six MCP tools registered on the low-level `mcp.server.Server` API in [`server.py`](src/fhir_mcp/server.py). Each tool module exports a name, a JSON Schema input definition and a `handle(backend, arguments)` function, so adding a tool takes one module, one import and one tuple entry in `server.py`.
- Tools reach data only through the `FhirBackend` protocol (`read`, `search`). `InMemoryBackend` indexes a FHIR Bundle (which the CLI loads from `.json` or `.json.gz`) by type and id. `HapiProxyBackend` sends the same calls to a FHIR HTTP server through `httpx` and is unit-tested against `httpx.MockTransport`.
- `compute_adherence` depends on a `Router` protocol, not a concrete router. The shipped `HeuristicRouter` matches regex cues and runs both pipelines when the cues conflict or are missing.
- One CLI serves two transports: stdio for desktop MCP clients and SSE (Starlette + uvicorn) for remote ones. For deployment there is a Dockerfile, a Caddy TLS sidecar and a runbook for an Oracle Cloud ARM instance.
- For synthetic data, `scripts/` holds a Synthea wrapper, a converter with 15 per-resource fixers for Synthea's R4 export, and a `fhir.resources` validator. The demo bundle holds 100 patients and 93,678 resources.
- GitHub Actions runs ruff, ruff format, strict mypy and pytest on x86-64 and ARM64 runners for Python 3.11 and 3.12. A separate job builds the `linux/arm64` image and smoke-tests its `/sse` endpoint. Among the 28 test functions is a stdio round trip that launches the server as a subprocess and calls it with the MCP client SDK.

## Tools

| Tool | Arguments | Returns |
|------|-----------|---------|
| `fhir_search_patients` | `criteria` (object of strings, `{}` for all) | Patient resources |
| `fhir_get_observations` | `patient_id`, optional `code` | Observation resources, optionally filtered by `code.coding[].code` |
| `fhir_get_medications` | `patient_id` | MedicationRequest resources |
| `fhir_get_conditions` | `patient_id` | Condition resources |
| `fhir_get_encounters` | `patient_id` | Encounter resources |
| `compute_adherence` | `patient_id`, `medication`, `question` | `{"branch": ...}` with the structured result, the narrative resources, or both |

Every tool returns its result as JSON text content.

## How it works

```mermaid
flowchart LR
    Client["MCP client (Claude Desktop or any SDK client)"] -->|"stdio or SSE"| Server["FhirMcpServer (server.py)"]
    Server --> Tools["5 resource tools (tools/)"]
    Server --> CA["compute_adherence (adherence/compute.py)"]
    CA --> Router{"HeuristicRouter"}
    Router -->|structured| S["Dose-count ratio over MedicationRequest"]
    Router -->|narrative| N["DocumentReference and Composition passthrough"]
    Router -->|ambiguous| S
    Router -->|ambiguous| N
    Tools --> Backend[["FhirBackend protocol: read, search"]]
    S --> Backend
    N --> Backend
    Backend --> IM["InMemoryBackend: bundle .json or .json.gz"]
    Backend -.-> HP["HapiProxyBackend: FHIR HTTP server via httpx (library only)"]
```

The five resource tools are thin passthroughs to the backend. All of the branching lives in [`src/fhir_mcp/adherence/`](src/fhir_mcp/adherence), which sorts each question into one of three branches:

- Structured: the question matches only structured cues ("did ... take", "refill", "how many", a three-letter month abbreviation, a four-digit number such as a year). The pipeline sums `dispenseRequest.quantity` over the patient's MedicationRequests whose medication text contains the `medication` argument. It then divides that sum by the larger of itself and the number of days between the first and last `authoredOn` dates, which keeps the ratio in [0, 1].
- Narrative: the question matches only narrative cues ("describe", "summarize", "overall", "pattern"). The pipeline returns the patient's DocumentReference and Composition resources for the calling agent to summarize.
- Ambiguous: both kinds of cue match, or neither does. Both pipelines run and both results come back.

`compute_adherence()` already accepts any `Router`, but the MCP handler always uses the default `HeuristicRouter`.

The split is motivated by Jani (2026), "Representation Wins on QA, Not on ML" (completed manuscript, May 2026; Zenodo deposit, doi:10.5281/zenodo.20263384). On 200 synthetic patients and 13,800 adherence questions, the manuscript reports that narrative RAG won free-form QA (40.6% exact match, against 35.3% and 33.4% for two structured systems) and structured FHIR features won adherence prediction (LightGBM AUC 0.997, against 0.846 for narrative features). Those figures describe the manuscript's systems. This repo does not reproduce them, and the keyword router has not been evaluated against them.

## Tech stack

| Area | Tools |
|------|-------|
| Server | Python 3.11+, MCP Python SDK (`mcp>=1.0,<2`), Starlette and uvicorn (pulled in by `mcp`) for SSE |
| FHIR | `fhir.resources`, `pydantic` v2, `httpx` for the proxy backend, Synthea for synthetic data |
| Quality | pytest + pytest-asyncio, ruff, mypy (strict), pre-commit, GitHub Actions |
| Packaging and deploy | hatchling, Docker (`python:3.11-slim` base; CI builds `linux/arm64` with buildx), Caddy |

## Getting started

The name `fhir-mcp` on PyPI belongs to a different, unrelated project, so `pip install fhir-mcp` will not install this server. Install from this repository.

### Install

Requires Python 3.11 or newer and git.

```bash
git clone https://github.com/TirtheshJani/FHIR-MCP.git
cd FHIR-MCP
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
fhir-mcp --version                 # fhir-mcp 0.1.0
```

`pip install git+https://github.com/TirtheshJani/FHIR-MCP.git` also works, but the demo bundle lives in `examples/` and is not part of the wheel, so clone the repo if you want the sample data.

### Run the server

```bash
# stdio: waits for an MCP client on stdin/stdout
fhir-mcp --bundle examples/synthea_patients.json.gz

# SSE over HTTP (GET /sse, POST /messages/)
fhir-mcp --transport sse --port 8000 --bundle examples/synthea_patients.json.gz

# in a second terminal, check the SSE endpoint answers
curl -sf http://127.0.0.1:8000/sse | head -1
```

`python -m fhir_mcp` accepts the same flags. The SSE server binds `0.0.0.0` and has no authentication.

### Connect Claude Desktop

1. Merge [`examples/claude_desktop_config.json`](examples/claude_desktop_config.json) into `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) or `%APPDATA%/Claude/claude_desktop_config.json` (Windows).
2. Set `--bundle` to the absolute path of `examples/synthea_patients.json.gz`, and replace `"python"` with the interpreter from the virtualenv where you installed the package.
3. Restart the app. The six tools should then appear in its tool list.

Synthea patient ids are UUIDs, so ask the agent to search first. [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) walks through all six tools, and [`examples/demo_queries.md`](examples/demo_queries.md) has more prompts.

### Run with Docker

```bash
docker build -f docker/Dockerfile -t fhir-mcp .
docker run --rm -p 8000:8000 fhir-mcp
```

The image bakes in the demo bundle and serves SSE on port 8000. [`docker/docker-compose.yml`](docker/docker-compose.yml) adds a Caddy TLS sidecar (set your hostname in [`docker/Caddyfile`](docker/Caddyfile)), and [`docs/DEPLOY_ORACLE.md`](docs/DEPLOY_ORACLE.md) covers an Oracle Cloud Always Free ARM host. The SSE endpoint has no authentication, so expose it only with synthetic data.

### Tests and lint

```bash
ruff check .
ruff format --check .
mypy              # strict, over src/fhir_mcp
pytest -q
```

[`ci.yml`](.github/workflows/ci.yml) runs the same commands.

### Regenerate the demo data

```bash
bash scripts/generate_synthea.sh examples/synthea_raw          # needs Java; downloads the Synthea JAR
python scripts/convert_r4_to_r4b.py input.json.gz output.json.gz
python scripts/validate_bundle.py examples/synthea_patients.json.gz
```

Synthea writes one bundle per patient, and no script in `scripts/` merges them into the single collection bundle in `examples/`. The inline snippet used to build the demo bundle is in Task 1.7 of the [v0.1.0 plan](docs/superpowers/plans/2026-05-17-fhir-mcp-v0.1.0.md). Run that merge before the converter.

## Repository layout

```
src/fhir_mcp/
  __main__.py        CLI: --bundle, --transport {stdio,sse}, --port, --version
  server.py          tool registry, stdio and SSE apps
  backend/           FhirBackend protocol, InMemoryBackend, HapiProxyBackend
  tools/             one module per resource tool
  adherence/         routing.py, structured.py, narrative.py, compute.py
tests/               pytest suite; fixtures/mini_bundle.json has 3 patients
scripts/             Synthea wrapper, R4 converter, bundle validator
examples/            100-patient demo bundle, Claude Desktop config, demo queries
docker/              Dockerfile, docker-compose.yml, Caddyfile
docs/                deploy runbook, demo script, MCP registry draft, plans
.github/workflows/   ci.yml (lint, types, tests, arm64 image), publish.yml (PyPI upload on v* tags; unused, the name is taken)
```

## Status and roadmap

The current version is 0.1.0, per [`pyproject.toml`](pyproject.toml) and [`CHANGELOG.md`](CHANGELOG.md). There is no tag, GitHub release or PyPI package, no public endpoint, and no evaluation of the router or the adherence ratio in this repo.

Known gaps in the current code:

- `InMemoryBackend.search` ignores every criterion except `patient`, so `fhir_search_patients` returns every patient for criteria such as gender or birth date and the agent does the filtering. `HapiProxyBackend` forwards criteria as FHIR search parameters, but the CLI cannot select it yet; it is usable from Python only.
- The structured ratio reads `dispenseRequest.quantity`. None of the 3,409 MedicationRequests in the demo bundle carry that field, so on the demo data the structured branch reports `observed_doses: 0` and a ratio of 0.0. The test fixture does carry quantities. MedicationRequests that reference a separate Medication resource are not matched.
- The project targets FHIR R4B, but `scripts/convert_r4_to_r4b.py` produces shapes such as `Encounter.actualPeriod` and `MedicationRequest.medication.concept` that come from FHIR R5, and `scripts/validate_bundle.py` imports the top-level `fhir.resources` models, which are R5 from fhir.resources 7.0 on (R4B lives under `fhir.resources.R4B`). Treat the demo bundle as R5-shaped in places until both scripts use the R4B models.
- The `compute_adherence` tool description and the narrative pipeline's `note` field in `src/fhir_mcp/adherence/` still quote an older "narrative AUC 0.843" figure, as do [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) and [`examples/demo_queries.md`](examples/demo_queries.md). That figure predates the manuscript figures above and does not match them.

Planned, not implemented:

- A `ClassifierRouter` behind the `Router` protocol, chosen with a `FHIR_MCP_ROUTER` environment variable, plus structlog logging and a `/health` route on the SSE app. See the [v0.2.0 plan](docs/superpowers/plans/2026-05-18-fhir-mcp-v0.2.0.md). The classifier depends on an artifact that is not in this repo.
- Backend selection from the CLI or environment for `HapiProxyBackend`.
- An MCP registry listing; the draft entry is in [`docs/MCP_REGISTRY_ENTRY.md`](docs/MCP_REGISTRY_ENTRY.md). The draft still assumes a `fhir-mcp` PyPI package (that name belongs to another project) and a `FHIR_MCP_BACKEND` variable that the code does not read, so it needs revising before submission.

## Data and acknowledgements

All bundled data is synthetic, generated with [Synthea](https://github.com/synthetichealth/synthea). Do not use this server with real PHI. The server is built on the [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) and uses [`fhir.resources`](https://pypi.org/project/fhir.resources/) for bundle validation.

## Author

Tirthesh Jani ([GitHub](https://github.com/TirtheshJani), [LinkedIn](https://www.linkedin.com/in/tirthesh-jani))

## License

MIT. See [`LICENSE`](LICENSE).
