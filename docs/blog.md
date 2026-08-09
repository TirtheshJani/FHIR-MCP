# fhir-r4b-mcp: a FHIR R4B MCP server with question-aware adherence routing

## The problem: healthcare is underrepresented in the MCP ecosystem

The Model Context Protocol has seen rapid adoption in software engineering,
productivity, and data analysis tools. Healthcare lags behind. A developer who
wants to give an LLM agent access to FHIR R4B patient data today has to wire up
raw HTTP calls, parse FHIR bundles by hand, and build their own tool layer.

`fhir-r4b-mcp` is an MIT-licensed Python MCP server that exposes five core FHIR
R4B resource types as agent tools (Patient, Observation, MedicationRequest,
Condition, Encounter) plus a composite tool, `compute_adherence`, that routes
adherence questions to one of two pipelines depending on what is being asked.

## The idea behind the routing design

Two strategies exist for answering clinical questions over an EHR:

- **Structured FHIR**: query structured resources and compute a quantitative
  answer.
- **Narrative retrieval**: pull free-text clinical notes and let the model
  synthesise an answer.

Neither dominates. Date-bounded, countable questions ("did this patient fill
their metformin prescription in Q1?") are a poor fit for retrieval over prose.
Open-ended questions ("describe this patient's adherence behaviour") are a poor
fit for a dose-count calculation, which has no way to express nuance.

That asymmetry is the subject of work in progress by the author. **The preprint
is not public yet and no accuracy figures are quoted here**; when it is
available this post will link it. Nothing in this package is a trained model,
and no benchmark numbers are claimed for what ships.

## How compute_adherence works today

`compute_adherence` is the only tool with branching logic. It takes
`patient_id`, `medication`, and `question`. The question text goes through a
`Router` that classifies intent.

The shipped `HeuristicRouter` is a small set of regular expressions: it reads
structured intent from date ranges, month names, four-digit years, the word
"refill", and constructions like "did X take Y"; narrative intent from
"describe", "summarise", "overall", and "pattern". When neither or both fire,
the branch is `ambiguous` and both pipelines run.

`Router` is a Python Protocol, so a trained classifier can be substituted later
without touching any other file. That is the architectural point: the routing
rule is isolated at one seam, tested on its own, and swappable.

## Being honest about the adherence number

The structured branch compares doses evidenced in the record against doses
implied by the prescription's dosing schedule over its coverage window. It is a
naive proxy, not a validated PDC or MPR measure, and the payload says so.

This turned out to matter. An earlier version counted only
`MedicationRequest.dispenseRequest` quantities. No Synthea MedicationRequest
carries that field, so the tool returned `adherence_ratio: 0.0` for every
patient and every drug: a confident, wrong answer that looked like total
non-adherence. It now reports `status: "insufficient_data"` with a reason and a
null ratio when the record cannot support the calculation, which on Synthea data
is the common case.

A clinical tool that cannot compute something should say so rather than emit a
number. The same reasoning drove two other changes: search criteria that the
backend does not implement now return an error instead of being silently
dropped (an agent that asks for diabetic patients and receives all of them may
report all of them as diabetic), and every tool response is bounded, because one
patient's full Observation history is large enough to exhaust an agent's context
window on its own.

## Install and quickstart

```bash
pip install fhir-r4b-mcp
```

The package ships an 8-patient synthetic Synthea bundle, so it runs immediately:

```json
{
  "mcpServers": {
    "fhir-r4b-mcp": {
      "command": "fhir-r4b-mcp"
    }
  }
}
```

Drop that into `claude_desktop_config.json`, restart Claude Desktop, and ask it
to search for patients.

Note the distribution name: `fhir-mcp` on PyPI is an unrelated project by
another author.

## FHIR R4B, actually

The bundles are validated against `fhir.resources.R4B` models in CI. That check
exists because of a trap worth flagging: in `fhir.resources` 8.x,
`import fhir.resources.bundle` gives you **R5** models. Validating through the
top-level import accepts R5-shaped data as if it were R4B, which is exactly what
happened here before the conformance test existed. R4B models live under
`fhir.resources.R4B.*`.

## Status

Pre-1.0 and research-grade. It has no authentication, no audit logging, and no
de-identification, and it is not a HIPAA-compliant component. Use it with
synthetic data.

Source, issues, and contributions:
[github.com/TirtheshJani/FHIR-MCP](https://github.com/TirtheshJani/FHIR-MCP).
