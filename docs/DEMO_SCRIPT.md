# fhir-r4b-mcp demo script

A run sheet for a live demo or screen recording of Claude Desktop driving all
six tools. Each step gives the query to type and what to check in the response.

## Setup

1. Install and wire up the server:

   ```bash
   pip install "git+https://github.com/TirtheshJani/FHIR-MCP.git"
   ```

2. Add to `claude_desktop_config.json` (macOS:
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

   No `--bundle` is needed: the package ships an 8-patient Synthea R4B bundle.

3. Restart Claude Desktop and confirm the six tools appear under the tool icon.

Patient ids are Synthea UUIDs. The two used below exist in the bundled demo
data:

- `cba9886a-c0e5-be29-5d1e-953145461043` (Albert Cormier, male, born 1973)
- `1680002a-8fd7-c6cd-76ab-1bce857043b6` (Alma Brakus, female, born 1967)

Let the agent discover ids from Step 1 rather than pasting them, so the demo
shows tool chaining.

## Step 1: search patients

**Type:** "Find female patients born on or before 1 January 1970."

Check:

- Claude calls `fhir_search_patients` with
  `criteria: {"gender": "female", "birthdate": "le1970-01-01"}`.
- The result names Alma Brakus.
- The response is an envelope with `total`, `returned` and `truncated`, not a
  raw list.

## Step 2: search that cannot be satisfied

**Type:** "Find all patients with type 2 diabetes."

Check:

- The tool returns an error naming the supported criteria, because this server
  cannot search by diagnosis.
- Claude does **not** present every patient as diabetic. It should instead
  search patients and check conditions per patient, or say what it cannot do.

This step is worth showing: silently ignoring the filter is the failure mode
this design prevents.

## Step 3: observations

**Type:** "Show recent lab results for Alma."

Check:

- Claude calls `fhir_get_observations` with her `patient_id`.
- She has roughly 1500 observations, so `truncated` is true and Claude should
  say the list is partial and offer to filter.

**Type:** "Just her body weight measurements since 2020."

Check:

- Claude re-calls with a `code` filter and `date: "ge2020-01-01"`.

## Step 4: medications

**Type:** "What medications is Albert prescribed?"

Check:

- Claude calls `fhir_get_medications` and lists medication names, status and
  `authoredOn` dates. Prescriptions that point to a separate `Medication` record
  (3 of Albert's 17) show the bare reference in place of a name.

## Step 5: conditions

**Type:** "Does Albert have any cardiovascular diagnoses?"

Check:

- Claude calls `fhir_get_conditions` and answers from the returned list.

## Step 6: encounters

**Type:** "How many encounters has Albert had, and when was the most recent?"

Check:

- Claude calls `fhir_get_encounters` and reads `total` from the envelope rather
  than counting the truncated page.

## Step 7: compute_adherence, structured branch

**Type:** "Did Albert take lisinopril during 2024?"

Check:

- Claude calls `compute_adherence`; `branch` is `structured`.
- On Synthea data the result is usually
  `status: "insufficient_data"` with a reason, because Synthea does not record
  dispensed quantities. Claude should report that limitation rather than
  claiming zero adherence.

To demonstrate the calculation producing a real number, restart the server
against the test fixture:

```bash
python -m fhir_mcp --bundle tests/fixtures/mini_bundle.json
```

**Type:** "Did patient p2 take metformin in 2026?"

Check:

- `adherence_ratio` is `0.5`, from 15 administrations against a once-daily
  schedule over 30 days, with `confidence: "low"` and a note explaining that
  administration events understate outpatient adherence.

## Step 8: compute_adherence, narrative branch

**Type:** "Describe patient p1's overall adherence pattern."

Check:

- `branch` is `narrative`.
- The payload contains decoded note **text**, not base64, and Claude summarises
  it.

## Step 9: compute_adherence, ambiguous branch

**Type:** "Tell me about patient p1."

Check:

- `branch` is `ambiguous` and both `structured` and `narrative` are present.

## Closing points for narration

- Six tools, one seam: swapping `--bundle` for `--fhir-base-url` points the same
  tools at a live FHIR R4B server.
- Routing is a documented keyword heuristic behind a `Router` protocol. No
  trained classifier ships with this package and no accuracy figures are
  claimed for it.
- The adherence figure is a naive proxy, not a validated PDC or MPR measure, and
  the tool says so in its own payload.
- Synthetic Synthea data only. No authentication, no audit logging: not a
  component to point at real patient data.
