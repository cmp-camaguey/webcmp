---
title: C4 Containers Diagram — Centro Meteorológico Provincial Camagüey
owner: TBD
sources:
  - docker-compose.yml
  - config/settings/production.py
  - config/huey.py
  - deploy/docker/install-docker-units.sh
verified: 7d34c59a
status: current
---

# C4 Containers Diagram — Centro Meteorológico Provincial Camagüey

Este diagrama muestra los contenedores y sus relaciones dentro del entorno Docker de desarrollo/local.

```mermaid
flowchart LR
    %% Services
    web[web: Django + Gunicorn]:::service
    api[api: DRF API]:::service
    db[db: PostgreSQL 17]:::database
    huey[huey: Consumer]:::queue
    nginx[Nginx]:::external
    mailpit[mailpit: SMTP test]:::external
    certs[certs: Init container]:::external
    init[init: chown volumes]:::external

    %% Dependencies
    web -->|API calls| api
    web -->|Queries| db
    web -->|Puts tasks| huey
    api -->|Queries/Updates| db
    huey -->|Processes| db
    nginx -->|HTTPS proxy| web
    nginx -->|HTTP proxy| api
    mailpit -->|SMTP received| web
    certs -->|Runs before| web
    init -->|Sets ownership| web

    %% Styles
    classDef service fill:#fff3e0,stroke:#f57c00,stroke-width:2px
    classDef database fill:#e8f5e9,stroke:#388e3c,stroke-width:2px
    classDef queue fill:#f3e5f5,stroke:#8e24aa,stroke-width:2px
    classDef external fill:#fffde7,stroke:#f57f17,stroke-width:2px
```

## Contenedores detallados

| Contenedor | Propósito | Entradas | Salidas |
|---|---|---|---|
| `web` | Servidor HTTP con Django + Gunicorn | Requests users, DB queries, Huey tasks | HTML, API responses, PDFs, emails |
| `api` | API REST con drf-spectacular | Authentication, DB queries | JSON responses |
| `db` | Base de datos PostgreSQL | Queries from web/api | Stored data |
| `huey` | Consumidor de colas | Tasks from web | Email sends, PDF generation |
| `nginx` | Termina TLS, sirve estáticos | TLS certs, web/api upstream | Served pages |
| `mailpit` | Captura emails de prueba | Emails from web | UI at `:8025` |
| `certs` | Genera certificado autofirmado | — | Certs for Nginx |
| `init` | Ajusta permisos de volúmenes | Mounted code | Ready volumes |

## Sources

- `docker-compose.yml` — Definición completa de servicios y redes
- `config/settings/production.py` — Configuración de producción
- `config/huey.py` — Configuración de la cola Huey
- `deploy/docker/install-docker-units.sh` — Instalador de unidades Docker
