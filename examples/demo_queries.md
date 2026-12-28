# fhir-r4b-mcp demo queries

Queries to try once the server is connected to Claude Desktop or another MCP
client. They work against the 8-patient bundle shipped inside the package, which
is the default when no `--bundle` is passed.

Patient ids are Synthea UUIDs. Two from the bundled demo data:

| Patient | id | Notes |
|---------|----|-------|
| Albert Cormier | `cba9886a-c0e5-be29-5d1e-953145461043` | male, born 1973, 36 conditions, 162 observations |
| Alma Brakus | `1680002a-8fd7-c6cd-76ab-1bce857043b6` | female, born 1967, 83 conditions, 1484 observations |

Start with a search so the agent picks up ids itself rather than being handed one.

## 1. Find patients

**Query:** "Search for female patients born on or before 1 January 1970."

Expected: calls `fhir_search_patients` with
`criteria: {"gender": "female", "birthdate": "le1970-01-01"}` and lists the
matches with names and birth dates.

**Query:** "List all patients in the bundle."

Expected: calls `fhir_search_patients` with empty criteria. The response is
bounded, so the agent should mention that only the first 20 of the total were
returned if `truncated` is true.

**Query:** "Find patients with diabetes."

Expected: the server does not support searching by diagnosis, so the tool
returns an error naming the supported parameters. A well-behaved agent then
searches patients and calls `fhir_get_conditions` for each, rather than
reporting every patient as diabetic.

## 2. Observations

**Query:** "Show the lab results for patient `1680002a-8fd7-c6cd-76ab-1bce857043b6`."

Expected: calls `fhir_get_observations`. That patient has 1484 observations, so
the response is truncated and the agent should say so and offer to narrow down.

**Query:** "What is that patient's most recent body weight?"

Expected: calls `fhir_get_observations` with a `code` filter such as
`29463-7` or `body weight`, then reports the value and date.

**Query:** "Any observations for that patient since 2020?"

Expected: calls `fhir_get_observations` with `date: "ge2020-01-01"`.

## 3. Medications

**Query:** "What medications is patient `cba9886a-c0e5-be29-5d1e-953145461043` prescribed?"

Expected: calls `fhir_get_medications` and lists medication names, status and
`authoredOn` dates.

## 4. Conditions

**Query:** "What conditions does that patient have? Any hypertension?"

Expected: calls `fhir_get_conditions` and answers from the returned list rather
than from memory.

## 5. Encounters

**Query:** "How many encounters has that patient had, and when was the latest?"

Expected: calls `fhir_get_encounters` and reads `total` from the envelope.

## 6. compute_adherence

**Query:** "Did patient `cba9886a-c0e5-be29-5d1e-953145461043` take lisinopril in 2024?"

Expected: routes to the **structured** branch. On Synthea data this usually
returns `status: "insufficient_data"` with a reason, because Synthea does not
record dispensed quantities. A good agent reports that limitation instead of
claiming zero adherence.

To see the calculation produce a real ratio, run the server against the test
fixture, which contains administration records:

```bash
python -m fhir_mcp --bundle tests/fixtures/mini_bundle.json
```

Then ask: "Did patient p2 take metformin in 2026?" The structured branch returns
`adherence_ratio: 0.5` from 15 administrations against a once-daily schedule
over 30 days.

**Query:** "Describe patient p1's overall adherence pattern."

Expected: routes to the **narrative** branch and returns decoded clinical note
text for the agent to summarise.

**Query:** "Tell me about patient p1."

Expected: routes to **ambiguous** and returns both branches.
