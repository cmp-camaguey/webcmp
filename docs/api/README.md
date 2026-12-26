---
title: API contracts
owner: TBD
sources:
  - apps/api/**
  - config/settings/base.py
verified: 06153b6e
status: current
---

# API contracts — Centro Meteorológico Provincial Camagüey

## Generation

The REST API contract is **generated**, never hand-edited:

- Schema: `drf-spectacular` at `/api/schema/` (`SpectacularAPIView`)
- Swagger UI: `/api/doc/` (`SpectacularSwaggerView`)
- Redoc: `/api/redoc/` (`SpectacularRedocView`)

Regenerate: the schema is produced at runtime from the DRF viewsets/serializers; no build step is required.

## Global API contract

| Item | Value | Source |
|---|---|---|
| Default permission | `DjangoModelPermissionsOrAnonReadOnly` | `config/settings/base.py:REST_FRAMEWORK` |
| Anonymous rate limit | 100/hour | `DEFAULT_THROTTLE_RATES.anon` |
| Authenticated rate limit | 1000/hour | `DEFAULT_THROTTLE_RATES.user` |
| Pagination | `PageNumberPagination`, `PAGE_SIZE = 50` | `REST_FRAMEWORK` |
| Schema class | `drf_spectacular.openapi.AutoSchema` | `REST_FRAMEWORK` |
| URL prefix | `/api/` | `config/urls.py` |

## Endpoints

| Path | Method | Description |
|---|---|---|
| `/api/stations/` | GET | Meteorological stations list (`StationListAPIView`) |
| `/api/station/observation/<hour>/<station_number>/` | GET | SYNOP observation for a station at an hour (`StationObservationView`, cached 60s) |
| `/api/forecast/<date>/` | GET | Forecast for a date (`ForecastAPIView`) |
| `/api/early-warnings/` | GET | Early warnings list (`EarlyWarningListAPIView`) |
| `/api/tropical-cyclones/` | GET | Tropical cyclone warnings (`TropicalCycloneListAPIView`) |
| `/api/storm-warnings/` | GET | Storm warnings (`StormWarningListAPIView`) |
| `/api/weather-reports/<type>/` | GET | Weather report: `today`, `tomorrow`, `commentary`, `note` (`WeatherReportListAPIView`) |
| `/api/publications/` | GET | Scientific publications list (`ScientificPublicationListAPIView`) |
| `/api/services/` | GET | Commercial services list (`ServiceListAPIView`) |
| `/api/auth/` | — | Browsable API login (`rest_framework.urls`) |

## Open questions

| Question | Owner | Status |
|---|---|---|
| Whether to publish a frozen OpenAPI file under `docs/api/` per release | `api-team` | `TBD` |
| Per-endpoint rate limits beyond the global defaults | `api-team` | `TBD` |
