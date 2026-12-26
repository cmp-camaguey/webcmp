---
title: Feature: Meteo — Centro Meteorológico Provincial Camagüey
owner: TBD
sources:
  - apps/meteo/**
  - apps/meteo/templates/**
  - apps/api/**
verified: 06153b6e
status: current
---

# Feature: Meteo — Centro Meteorológico Provincial Camagüey

## What it does

The `meteo` app provides meteorological forecasting and warning services for the province of Camagüey. It includes:

- **Forecasts**: Detailed 3-day forecasts with 3 periods each (morning/afternoon/night) for 3 regions (north/interior/south), plus 5-day extended forecasts with min/max temperatures.
- **Weather Reports**: Daily reports (today/tomorrow/commentary/note) with PDF attachments and email recipient lists.
- **Warnings**: Unified warning system with `warning_type` (early/tropical_cyclone/storm), PDF files, valid until dates, and email recipient lists.
- **Geography**: Provinces, towns, and meteorological stations with coordinates.
- **Observations**: Real-time SYNOP observations from stations, with complete meteorological data (clouds, visibility, wind, temperatures, precipitation).

## Who uses it

- **Administrativos**: Crean y gestionan pronósticos, avisos y reportes desde el panel administrativo.
- **Usuarios del portal**: Consultan el tiempo actual, pronósticos y avisos en la página pública.
- **API externas**: Terceros consumen los endpoints `/api/stations/`, `/api/forecasts/`, `/api/warnings/`, `/api/weather-reports/`.

## Components (C4 level 3)

```mermaid
flowchart TD
    subgraph "UI Layer"
        web_app[Panel Django<br/>`templates/pages/`]
        portal[Portal Público<br/>HTML/templates]
    end

    subgraph "Business Logic"
        meteo_svc[Aplicación meteo<br/>`apps/meteo/`]
    end

    subgraph "Data Layer"
        db[PostgreSQL<br/>via Django ORM]
        media[Archivos PDF/media]
    end

    subgraph "Related Apps"
        core[Core utilities<br/>`apps/core/`]
        commercial[Commercial<br/>`apps/commercial/`]
        api[API REST<br/>`apps/api/`]
    end

    %% Relationships
    web_app -->|HTTP requests| meteo_svc
    portal -->|HTTPS| web_app
    meteo_svc -->|Queries/Updates| db
    meteo_svc -->|Reads/writes files| media
    meteo_svc -->|Uses utilities| core
    meteo_svc -->|Services consumed| commercial
    meteo_svc -->|API endpoints| api

    style meteo_svc fill:#fff3e0,stroke:#f57c00,stroke-width:2px
    style db fill:#e8f5e9,stroke:#388e3c,stroke-width:2px
    style media fill:#e3f2fd,stroke:#1976d2,stroke-width:2px
```

## External dependencies

| Dependencia | Tipo | Descripción |
|---|---|---|
| `django.contrib.gis` | Opcional | Para capacidades geoespaciales (no usado actualmente en modelos principales) |
| `Pillow` | Imagen | Procesamiento de imágenes para iconos meteorológicos |
| `drf-spectacular` | API | Generación de schema OpenAPI en `/api/schema/` |
| `FileHandlerMixin` | Mixin | Gestión de archivos en modelos con `FileField`/`ImageField` |
| `Huey` | Cola | Tareas en segundo plano (generación de PDFs, envío de correos) |

## Links

- [API docs: meteo endpoints](#) → `docs/api/` (generado por drf-spectacular)
- [Data model: entities and dictionary](#) → `docs/features/meteo/data.md`
- [States and transitions](#) → `docs/features/meteo/states.md`
- [Critical flows](#) → `docs/features/meteo/flows.md`
- [Glossary term: Forecast](#) → `docs/glossary.md`

## Open questions (TBD)

| Question | Owner | Status |
|---|---|---|
| Integración con GIS para mapas cantonales | `meteo-team` | `TBD` |
| Frecuencia de actualización de observaciones en tiempo real | `dev-team` | `TBD` |
| Almacenamiento y compresión de archivos PDF generados | `ops-team` | `TBD` |
