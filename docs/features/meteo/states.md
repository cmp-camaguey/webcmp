---
title: Meteo — states
owner: TBD
sources:
  - apps/meteo/models.py
verified: 7d34c59a
status: current
---

# Meteo — states

## Warning lifecycle

`Warning` has **no status enum**; its lifecycle is bounded by `valid_until` and physical deletion.

```mermaid
stateDiagram-v2
    [*] --> draft : create
    draft --> valid : publish (valid_until set)
    valid --> expired : valid_until passed
    expired --> [*] : physically delete
```

- `Warning` is **physically deleted**, not soft-deleted (`AGENTS.md`).
- Protection: `delete_warning` permission, not `record_active`.

## WeatherReport

Type enum: `today`, `tomorrow`, `commentary`, `note`. No explicit status transitions beyond creation/replacement.

## Forecasts

One `Forecasts` row per `date`; superseded by creating a new row for the same date (unique constraint). No soft delete.

## Findings

- `Warning` is the only meteo entity physically deleted; `Forecasts` and `WeatherReport` are not soft-deleted either (no `record_active`), consistent with `AGENTS.md` (soft delete reserved for sensitive business models).

## Open questions

| Question | Owner | Status |
|---|---|---|
| Who expires a `Warning` after `valid_until` and when | `meteo-team` | `TBD` |
| Whether a published forecast can be edited or only replaced | `meteo-team` | `TBD` |
