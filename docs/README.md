# Documentation Map — Centro Meteorológico Provincial Camagüey

This is the central map for all project documentation. Each document is grounded in code: every statement points at the file, symbol, or command it describes.

## Documents by type

| Category | Path | Description |
|---|---|---|
| **Architecture** | `docs/architecture/` | C4 context, containers, deployment, NFRs |
| **ADRs** | `docs/adr/` | Architecture decision records (global numbering) |
| **Security** | `docs/security/` | Auth, data classification, threat model |
| **Operations** | `docs/operations/` | Local setup, deploy & rollback, config, errors, runbooks |
| **API** | `docs/api/` | Generated API contracts |
| **Features** | `docs/features/<name>/` | Per-feature docs: README, data, states, flows |
| **Glossary** | `docs/glossary.md` | Defined terms, linked from other docs |

## How to use this map

- Start here to understand the project layout.
- Every document includes a `verified` front-matter field: the short git commit hash when it was last checked against its sources.
- If a document says `TBD` for a value, it means the information could not be grounded in code — ask the owner or check the **Open questions** section.
- Link to the glossary (`docs/glossary.md`) for defined terms; other docs link to it instead of repeating definitions.

## Documents created during init

The following documents were created as part of the initial repository mapping. Each is grounded in the code it describes; check the `sources` field to see which code changes would make it stale.

- `docs/architecture/c4-context.md` — Context diagram (C4 level 1)
- `docs/architecture/c4-containers.md` — Container diagram (C4 level 2)
- `docs/architecture/deployment.md` — Deployment & upgrade flow
- `docs/architecture/nfr.md` — Non-functional requirements
- `docs/security/auth.md` — Authentication flow and backends
- `docs/security/data-classification.md` — Personal-data categories and handling
- `docs/security/threat-model.md` — STRIDE per trust boundary
- `docs/glossary.md` — Terms and definitions
- `docs/operations/local-setup.md` — Local development setup
- `docs/operations/deploy-and-rollback.md` — Deploy and rollback process
- `docs/operations/config.md` — Environment variables and feature flags
- `docs/operations/errors.md` — HTTP error catalog
- `docs/api/README.md` — Generated API contracts (drf-spectacular)
- `docs/features/meteo/README.md` — Meteo feature overview
- `docs/features/meteo/data.md` — Meteo entities and dictionary
- `docs/features/meteo/states.md` — Meteo lifecycles
- `docs/features/meteo/flows.md` — Meteo critical flows
- `docs/features/commercial/README.md` — Commercial feature overview
- `docs/features/commercial/data.md` — Commercial entities and dictionary
- `docs/features/commercial/states.md` — Commercial lifecycles
- `docs/features/commercial/flows.md` — Commercial critical flows

## Quick links

- [Architecture](#) → `docs/architecture/`
- [Security](#) → `docs/security/`
- [Operations](#) → `docs/operations/`
- [API contracts](#) → `docs/api/`
- [Feature: meteo](#) → `docs/features/meteo/README.md`
- [Feature: commercial](#) → `docs/features/commercial/README.md`
- [Glossary](#) → `docs/glossary.md`

No ADRs exist yet: none of the decisions recorded in this repo required one. Add `docs/adr/NNNN-title.md` when a decision is made.

---

*Last verified: check the `verified` field in each document. If you find a document that is stale (sources changed since `verified`), run `node scripts/docs-check.mjs` from the repository root.*
