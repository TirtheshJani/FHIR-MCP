# MCP Registry Entry: fhir-r4b-mcp

Draft `server.json` submission for the Model Context Protocol server registry at
`github.com/modelcontextprotocol/registry`, plus the steps to file the PR.

The PR is filed manually. Treat this file as the canonical source for the
entry's content until it is merged upstream.

Status: **not yet submitted, and not yet published to PyPI.** Nothing in this
repository is listed in the registry today.

## server.json

The block below conforms to the `2025-12-11` `server.schema.json`. The `name`
uses reverse-DNS namespacing tied to the GitHub owner. The PyPI distribution is
`fhir-r4b-mcp`; the short name `fhir-mcp` is owned by an unrelated project, so
it must not appear anywhere in this entry.

```json
{
  "$schema": "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
  "name": "io.github.tirtheshjani/fhir-r4b-mcp",
  "title": "FHIR R4B MCP",
  "description": "Model Context Protocol server for FHIR R4B. Exposes Patient, Observation, MedicationRequest, Condition, and Encounter as agent tools, plus a composite compute_adherence tool that routes between a structured FHIR pipeline and a narrative-notes pipeline. Ships with a synthetic Synthea bundle so it runs with no FHIR server.",
  "version": "0.2.0",
  "websiteUrl": "https://github.com/TirtheshJani/FHIR-MCP#readme",
  "repository": {
    "url": "https://github.com/TirtheshJani/FHIR-MCP",
    "source": "github"
  },
  "packages": [
    {
      "registryType": "pypi",
      "registryBaseUrl": "https://pypi.org",
      "identifier": "fhir-r4b-mcp",
      "version": "0.2.0",
      "runtimeHint": "uvx",
      "transport": {
        "type": "stdio"
      },
      "packageArguments": [
        {
          "type": "named",
          "name": "--bundle",
          "description": "Absolute path to a FHIR R4B bundle (.json or .json.gz) to serve. Optional: the package ships an 8-patient Synthea bundle used by default.",
          "valueHint": "bundle_path",
          "isRequired": false
        },
        {
          "type": "named",
          "name": "--fhir-base-url",
          "description": "Base URL of a live FHIR R4B server to proxy instead of loading a bundle. Requires the 'proxy' extra.",
          "valueHint": "url",
          "isRequired": false
        }
      ],
      "environmentVariables": [
        {
          "name": "FHIR_MCP_BUNDLE",
          "description": "Default value for --bundle. Path to a FHIR R4B bundle file.",
          "isRequired": false
        },
        {
          "name": "FHIR_MCP_BASE_URL",
          "description": "Default value for --fhir-base-url. Base URL of an upstream FHIR R4B server.",
          "isRequired": false
        },
        {
          "name": "FHIR_MCP_TRANSPORT",
          "description": "Default transport: 'stdio' (default) or 'sse'.",
          "default": "stdio",
          "choices": ["stdio", "sse"],
          "isRequired": false
        }
      ]
    }
  ]
}
```

The `runtimeHint` of `uvx` works because the console script is named after the
distribution: `uvx fhir-r4b-mcp` resolves. If the script were named differently
from the distribution, clients would need `uvx --from fhir-r4b-mcp <script>`.

There is deliberately no `remotes` array. A `remotes` entry advertises a hosted
endpoint, and no hosted instance of this server exists. Add one only after an
endpoint is actually live and authenticated.

Notes on the fields:

- `name` must contain exactly one `/` separating namespace from server name.
- `version` must track `pyproject.toml` `[project].version`. Bump both together.
- The PyPI distribution must be published before this entry validates.

## Submission steps

1. Publish `fhir-r4b-mcp==0.2.0` to PyPI, so the registry can resolve the
   `pypi` identifier during validation. See "PyPI setup" below.
2. Fork `https://github.com/modelcontextprotocol/registry`.
3. Clone the fork and create a branch, for example `add-fhir-r4b-mcp`.
4. Submit the `server.json` above with the registry's publisher tooling
   (`make publisher` in the registry repo), which validates against
   `server.schema.json`.
5. Commit as `Add fhir-r4b-mcp` and push.
6. Open a PR against `modelcontextprotocol/registry:main` titled
   `Add fhir-r4b-mcp`, linking this repo, the README quickstart, and the PyPI
   release page.

Do not skip step 1: submitting before the release exists fails schema
validation on `packages[].identifier`.

## PyPI setup required before the first release

`.github/workflows/publish.yml` publishes on a `v*` tag using Trusted
Publishing, which needs one-time configuration on PyPI that cannot be done from
this repository:

1. Create the project on PyPI, or reserve the name by uploading `0.2.0` once
   manually with an API token.
2. On PyPI, go to the project's Publishing settings and add a GitHub trusted
   publisher with owner `TirtheshJani`, repository `FHIR-MCP`, workflow
   `publish.yml`, and environment `pypi`.
3. In this repository's settings, create the `pypi` environment referenced by
   the workflow.

Without step 2, a tag push fails when minting the OIDC token, before upload.

## Spec reference

Sources consulted on 2026-05-18:

- `https://raw.githubusercontent.com/modelcontextprotocol/registry/main/README.md`
- `https://raw.githubusercontent.com/modelcontextprotocol/registry/main/docs/reference/server-json/generic-server-json.md`
- `https://raw.githubusercontent.com/modelcontextprotocol/registry/main/docs/reference/api/openapi.yaml`
