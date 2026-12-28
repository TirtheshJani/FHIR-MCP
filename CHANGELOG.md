# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] - 2026-08-09

Ship-readiness release. Nothing before this was published to PyPI. The
distribution is renamed and several correctness bugs that made the 0.1.0 code
unusable or misleading are fixed.

### Changed (breaking)

- **Renamed the distribution to `fhir-r4b-mcp`.** The name `fhir-mcp` on PyPI is
  owned by an unrelated project by a different author, so `pip install fhir-mcp`
  installed someone else's package and a release under that name could never
  have succeeded. The console script is now `fhir-r4b-mcp`; the import package
  remains `fhir_mcp`.
- **Pinned `mcp>=1.9,<2`.** The previous unbounded `mcp>=1.0.0` resolved to
  mcp 2.x on a fresh install, which removed the `Server.list_tools()` and
  `Server.call_tool()` decorators this server is built on, so the server raised
  `AttributeError` on startup for both transports.
- Resource tools now return a bounded envelope
  (`{"total", "returned", "truncated", "summary", "resources"}`) instead of a
  bare list, and default to compact summaries. One patient's full Observation
  history previously serialised to roughly 220 KB, and an unfiltered patient
  search to roughly 356 KB, enough to exhaust an agent's context window in a
  single call. Pass `summary: false` for complete resources and `limit` up to
  200 to page.
- Install instructions use the GitHub URL. `fhir-r4b-mcp` is not on PyPI yet.
- Unsupported search criteria now return an error naming the supported
  parameters. They were previously ignored, so a search for a nonexistent name,
  or for a diagnosis, returned every patient.

### Fixed

- **SSE transport was completely broken.** `/sse` raised `TypeError` on every
  request because the Starlette endpoint was declared with the raw ASGI
  signature while Starlette calls it with a single `Request`. Its only test
  asserted `callable(app)`, which is true of any Starlette app, and the CI smoke
  step piped `curl` into `head`, which masked the exit code.
- **`compute_adherence` always returned `adherence_ratio: 0.0`.** Observed doses
  were read only from `MedicationRequest.dispenseRequest`, a field absent from
  all 3409 MedicationRequests in the shipped Synthea bundle. Adherence is now
  computed from `MedicationAdministration` events plus dispensed quantities
  where present, against a dosing schedule derived from `dosageInstruction` over
  per-prescription coverage windows.
- `compute_adherence` returns `status: "insufficient_data"` with a reason and a
  null ratio when the record cannot support the calculation, rather than a zero
  that reads as total non-adherence.
- `compute_adherence` now resolves medication names through
  `medicationReference` to the referenced `Medication` resource. Roughly a third of Synthea MedicationRequests use that
  form and previously resolved to an empty string, so they could never match a
  medication name.
- Patient scoping used a suffix match, so `patient_id: ""` matched every
  reference and returned all patients' records, and a short id could match
  another patient. Matching is now exact on the final identifier.
- `numberOfRepeatsAllowed` (refills *authorised*) is no longer counted as doses
  dispensed.
- Narrative branch returns decoded note text instead of base64 blobs, truncated
  per document, and no longer queries for `Composition` resources that Synthea
  does not emit.
- Logging goes to stderr, so it cannot corrupt the stdio MCP protocol stream.
- Docker image binds `0.0.0.0`; with the new default of `127.0.0.1` the
  container port was unreachable. It also runs as a non-root user, drops the
  compiler toolchain, and has a healthcheck. The Caddy config sets
  `flush_interval -1`, without which SSE responses are buffered and clients hang.

### Fixed (FHIR conformance)

- **The shipped data was FHIR R5, not R4B**, contradicting the project's central
  claim. `scripts/convert_r4_to_r4b.py` converted R4 to R5 spellings
  (`actualPeriod`, `admission`, `medication.concept`, `class` as a list), and
  `scripts/validate_bundle.py` validated against `fhir.resources`' top-level
  models, which are **R5** in fhir.resources 8.x, so the wrong output passed.
  Bundles are now genuinely R4B and validated against `fhir.resources.R4B`
  models in CI.
- Replaced the converter with `scripts/normalize_to_r4b.py`, which accepts R4-,
  R4B- or R5-shaped Synthea output and emits validated R4B.
- The test fixture was also R5-shaped, and carried `dispenseRequest` fields that
  no real Synthea record has, which is why the adherence bug passed its tests.

### Added

- An 8-patient Synthea R4B bundle ships **inside the wheel**, so the server runs
  with no arguments after `pip install`. `--bundle` is now optional.
- `/health` endpoint on the SSE app reporting status, version, FHIR release and
  tool list, giving deployments and CI something checkable that does not hang
  like an event stream.
- `--fhir-base-url` exposes the existing `HapiProxyBackend` from the CLI; it was
  previously unreachable except by importing the class.
- Environment variables `FHIR_MCP_BUNDLE`, `FHIR_MCP_BASE_URL`,
  `FHIR_MCP_TRANSPORT`, `FHIR_MCP_HOST` and `FHIR_MCP_PORT`, which the MCP
  registry entry already advertised but the code did not implement.
- `--host` and `--log-level` flags. The SSE transport binds `127.0.0.1` by
  default rather than `0.0.0.0`, since the server has no authentication.
- Search support for `_id`, `name`, `family`, `given`, `gender` and `birthdate`
  on Patient, and `code` and `date` filters on clinical resources, with FHIR
  date prefixes (`ge`, `le`, `gt`, `lt`, `eq`, `ne`).
- `starlette` and `uvicorn` declared as dependencies; both were imported at
  runtime but relied on transitively through `mcp`.
- `[project.urls]` metadata, a Python 3.13 classifier, and a `package` CI job
  that builds the artifacts, installs the wheel into a clean venv, and drives it
  with a real MCP client.
- Test suite grew from 32 to 159 tests, covering the SSE transport end to end
  against a live uvicorn process, adherence arithmetic, cross-patient scoping,
  criteria filtering, response size limits, R4B conformance of the demo bundle
  and the test fixture, and CLI error paths.

### Removed

- Claims that could not be supported: a live hosted SSE endpoint (none exists),
  a listing in the public MCP registry (not submitted), and specific AUC figures
  quoted in a tool description that an LLM reads as fact, while the shipped
  router is a keyword regex. `fhir.resources` and `pydantic` were dropped from runtime dependencies;
  neither is imported by the server.

## [0.1.0] - 2026-05-18

Initial internal release. Never published to PyPI.

### Added

- MCP tools `fhir_search_patients`, `fhir_get_observations`,
  `fhir_get_medications`, `fhir_get_conditions`, `fhir_get_encounters`, and the
  composite `compute_adherence` with a `HeuristicRouter`.
- `FhirBackend` protocol, `InMemoryBackend`, and an optional `HapiProxyBackend`.
- stdio and SSE transports, Synthea test bundles, Docker and Oracle ARM
  deployment scaffolding, and CI running ruff, mypy and pytest.

[Unreleased]: https://github.com/TirtheshJani/FHIR-MCP/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/TirtheshJani/FHIR-MCP/releases/tag/v0.2.0
[0.1.0]: https://github.com/TirtheshJani/FHIR-MCP/releases/tag/v0.1.0
