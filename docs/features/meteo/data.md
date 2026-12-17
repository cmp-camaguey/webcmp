---
title: Meteo — data model
owner: TBD
sources:
  - apps/meteo/models.py
verified: 1fe89846
status: current
---

# Meteo — data model

```mermaid
erDiagram
    Forecasts ||--o{ ForecastRegions : has
    Forecasts ||--o{ ForecastExtendedDay : has
    Province ||--o{ Town : contains
    Town ||--o{ Station : hosts
    Warning }|..|| Station : relates_to
    WeatherReport }|..|| Station : relates_to
```

## Data dictionary

### Forecasts (`apps/meteo/models.py:Forecasts`)
UUID primary key, unique `date`, one per day.

| Field | Type | Meaning | Valid values | Who writes |
|---|---|---|---|---|
| `uuid` | UUID | Primary key | UUID | System |
| `date` | Date | Forecast date | unique | Meteorology staff |
| `lp` / `nlp` | Char | Moon phase / next phase | `LUNA_CHOICES` | Staff |
| `sunrise` / `sunset` | Time | Solar times | | Staff |
| `uv_index` | Integer | UV index | | Staff |
| `date` regions/periods | via `ForecastRegions` | 3 regions × 3 periods | `TIEMPO_CHOICES`, `VIENTO_DIRECCION_CHOICES` | Staff |

Regions: `north`, `interior`, `south`. Periods: morning / afternoon / night (`get_region_data`). Extended forecast: 5 days (`ForecastExtendedDay`). Astronomical data: moon/sun/UV.

### Warning (`Warning`)
Unified warning model, `warning_type` (`early` / `tropical_cyclone` / `storm`). UUID, `summary`, `file` (PDF), `valid_until`, `email_recipient_list`. **Physically deleted** (not soft-deleted); protection is `delete_warning` permission.

### WeatherReport (`WeatherReport`)
Type: `today` / `tomorrow` / `commentary` / `note`. PDF + email recipient list.

### Province / Town / Station
Geography: Province → Town → Station (meteorological stations with coordinates).

### Observations (`apps/api/data/`)
SYNOP observations from stations (clouds, visibility, wind, temperatures, precipitation) — consumed by the API (`StationObservationView`).

## Open questions

| Question | Owner | Status |
|---|---|---|
| Observation ingestion schedule and source (FTP `FTP_OBS_*`) | `meteo-team` | `TBD` |
| Forecast publication cadence per region/period | `meteo-team` | `TBD` |
