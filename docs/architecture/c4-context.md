---
title: C4 Context Diagram — Centro Meteorológico Provincial Camagüey
owner: TBD
sources:
  - config/settings/base.py
  - apps/meteo/models.py
  - apps/commercial/models.py
  - deploy/docker/webcmp-deploy-docker.sh
  - config/huey.py
verified: 65d38aa2
status: current
---

# C4 Context Diagram — Centro Meteorológico Provincial Camagüey

Este diagrama muestra el sistema en su contexto de negocio, identificando los usuarios/roles externos y los sistemas con los que se comunica.

```mermaid
flowchart TD
    %% Users/Actors
    user_web[Usuario Web<br/>portal público]:::client
    user_dashboard[Usuario Dashboard<br/>administrativo]:::client
    user_api[Terceros / API externa]:::client
    ldap[Servidor LDAP<br/>authentication]:::external

    %% System containers
    web_app[Aplicación Web (Django + Gunicorn)<br/>`apps/`, `config/`]:::service
    api_rest[API REST / DRF]<br/>`apps/api/`:::service
    db[Base de datos PostgreSQL]:::database
    huey[Cola Huey]<br/>`config/huey.py`:::queue
    nginx[Servidor Nginx]:::external
    mailpit[Mailpit (SMTP test)]:::external
    docker_host[Host Docker]:::external

    %% Relationships
    user_web -->|HTTPS requests| web_app
    user_dashboard -->|HTTPS requests| web_app
    user_api -->|HTTPS requests| api_rest
    ldap -->|Auth queries| web_app
    web_app -->|Queries/Updates| db
    web_app -->|Puts messages| huey
    api_rest -->|Queries/Updates| db
    nginx -->|Terminates TLS| web_app
    nginx -->|Proxy to API| api_rest
    mailpit -->|SMTP received| web_app
    docker_host -->|Builds/deploys| web_app

    %% Styles
    classDef client fill:#e3f2fd,stroke:#1976d2,stroke-width:2px
    classDef service fill:#fff3e0,stroke:#f57c00,stroke-width:2px
    classDef database fill:#e8f5e9,stroke:#388e3c,stroke-width:2px
    classDef queue fill:#f3e5f5,stroke:#8e24aa,stroke-width:2px
    classDef external fill:#fffde7,stroke:#f57f17,stroke-width:2px
```

## Legend

| Símbolo | Significado |
|---|---|
| `user_*` | Personas o roles que interactúan con el sistema |
| `service` | Contenedor o servicio interno (Django, API, Huey) |
| `database` | Persistencia (PostgreSQL) |
| `queue` | Colas de procesamiento (Huey) |
| `external` | Sistemas externos (LDAP, Nginx, Mailpit, Docker host) |

## Sources

- `config/settings/base.py` — Configuración del proyecto, settings globales
- `apps/meteo/models.py` — Modelos de dominio (Forecast, Warning, WeatherReport)
- `apps/commercial/models.py` — Modelos comerciales (Customer, Service, Invoice)
- `deploy/docker/webcmp-deploy-docker.sh` — Executor de actualización para modo contenedor
- `config/huey.py` — Configuración de la cola de tareas
