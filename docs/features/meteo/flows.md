---
title: Meteo — flows
owner: TBD
sources:
  - apps/meteo/models.py
  - apps/meteo/services/**
  - apps/meteo/tasks.py
  - apps/api/views.py
verified: 7d34c59a
status: current
---

# Meteo — flows

## Publish a forecast

```mermaid
sequenceDiagram
    participant M as Meteorologist
    participant D as Dashboard
    participant F as Forecasts
    participant R as ForecastRegions
    participant API as API (/api/forecast/<date>/)

    M->>D: Create forecast (date + 3 regions × 3 periods)
    D->>F: Insert row (unique date)
    D->>R: Insert region/period rows (temp, weather, wind, sea)
    D-->>M: Confirmation
    API->>F: Serve forecast by date to portal / third parties
```

## Issue a warning

```mermaid
sequenceDiagram
    participant M as Meteorologist
    participant D as Dashboard
    participant W as Warning
    participant H as Huey
    participant C as Customer / public

    M->>D: Create warning (type, summary, PDF, valid_until, recipient list)
    D->>W: Insert row
    D->>H: Enqueue email to recipient list
    H-->>C: Warning PDF by email
    W-->>x: valid_until passed → expired
```

## Failure paths and retries

- Warning email delivery failures are handled by Huey (background mail/PDF worker, `run_huey.sh`).
- Observation retrieval: `StationObservationView` caches 60s; on Redis outage degrades to live uncached response (`CacheAPIMixin`, `apps/api/views.py`).

## Open questions

| Question | Owner | Status |
|---|---|---|
| Whether warning email tasks retry on SMTP failure | `meteo-team` | `TBD` |
| Observation FTP ingestion schedule | `meteo-team` | `TBD` |
