---
title: Deployment & Upgrade Flow — Centro Meteorológico Provincial Camagüey
owner: TBD
sources:
  - deploy/docker/webcmp-deploy-docker.sh
  - deploy/docker/webcmp-autodeploy-docker.sh
  - deploy/docker/deploy-docker.env.example
  - deploy/docker/install-docker-units.sh
  - openspec/changes/056-deploy-docker/design.md
  - openspec/changes/056-deploy-docker/proposal.md
verified: 1fe89846
status: current
---

# Deployment & Upgrade Flow — Centro Meteorológico Provincial Camagüey

Diagrama del flujo de despliegue y actualización del sistema. Incluye ambos modos: systemd (entregado) y Docker (laboratorio).

```mermaid
flowchart TD
    %% Users
    panel[Panel Web<br/>botón "Actualizar"]:::client
    user_ssh[Usuario vía SSH]:::client

    %% Systemd mode (existing)
    systemd_mode[Modo systemd]:::service
    systemd_btn[botón systemd]:::client
    systemd_path[webcmp.service]<br/>systemd de sistema:::service
    systemd_user_path[webcmp.service]<br/>systemd de usuario:::service

    %% Docker mode (this ADR)
    docker_mode[Modo Docker]:::service
    docker_btn[botón Docker]:::client
    docker_path[webcmp-docker-autodeploy.path]<br/>systemd usuario:::service
    docker_exec[webcmp-deploy-docker.sh / autodeploy-docker.sh]:::function

    %% File contract
    files[Contrato de archivos compartidos]:::data
    deploy_request[/var/lib/webcmp/deploy-request]:::data
    deployed[/var/lib/webcmp/deployed]:::data
    status[deploy-status.json]:::data
    progress[deploy-progress.json]:::data
    log[deploy.log]:::data

    %% Rollback
    rollback[Rollback a previous_sha]:::function

    %% Connections
    panel -->|Clic "Actualizar"| deploy_request
    user_ssh -->|SSH command| systemd_mode
    panel -->|Escribe request| files
    systemd_mode -->|Lee request| files
    docker_mode -->|Lee request| files

    %% Systemd flow
    systemd_btn -->|Systemctl| systemd_path
    systemd_path -->|Watch deploy-request| systemd_exec
    systemd_exec -->|Escribe status/progress/log| files
    systemd_exec -->|Escribe deployed| deployed

    %% Docker flow
    docker_btn -->|Escribe request| files
    docker_path -->|PathExists watch| docker_exec
    docker_exec -->|Fases code/deps/checks/backup/apply/restart/healthcheck| files
    docker_exec -->|Éxito: escribe deployed| deployed
    docker_exec -->|Falló: rollback| rollback

    %% File contract details
    files -->|Lee/escribe| status
    files -->|Lee/escribe| progress
    files -->|Lee/escribe| log
    files -->|Lee/escribe| deployed

    style deploy-request fill:#e8f5e9,stroke:#388e3c,stroke-dasharray: 5 5
    style deployed fill:#e8f5e9,stroke:#388e3c,stroke-dasharray: 5 5
```

## Fases del despliegue (modo Docker)

Las mismas fases que `deploy.sh`, descritas en D4 del ADR 056:

1. **code**: Verificar árbol limpio, `git fetch` + `git checkout --force <sha>`.
2. **deps**: `docker compose build` de la imagen del proyecto.
3. **checks**: `manage.py deploy_check` dentro de la imagen nueva.
4. **backup**: `pg_dump` del contenedor `db` a `DB_BACKUP_DIR`; si falla, aborta.
5. **apply**: `manage.py deploy_apply` (migrate, `create_role_groups`, `collectstatic`).
6. **restart**: `docker compose up -d`.
7. **healthcheck**: `curl` a la URL configurada; acepta 2xx/3xx.
8. **Éxito**: escribe `DEPLOYED_FILE` con el SHA nuevo.

## Rollback

- `trap` en `EXIT`, como `deploy.sh`.
- Si falla cualquier fase posterior al checkout y el commit cambió, vuelve a `previous_sha`, reconstruye, levanta y comprueba.
- No revierte migraciones y lo advierte nombrando el dump.
- El estado `failed` lo escribe el autodeploy, no el ejecutor.

## Contrato de archivos compartidos (D2 del ADR 056)

| Archivo | Claves que escribe el ejecutor |
|---|---|
| `deploy-status.json` | `status` (`running`/`ok`/`failed`), `sha`, `started_at`, `finished_at` |
| `deploy-progress.json` | `step` con claves de `PROGRESS_STEPS` (`code`, `deps`, `checks`, `backup`, `apply`, `restart`, `healthcheck`) y `rollback` |
| `deploy.log` | Texto, rotado a 512 KB |
| `deployed` | Una línea con el SHA de 40 hex que quedó sirviendo |

## Sources

- `deploy/docker/webcmp-deploy-docker.sh` — Executor del modo contenedor
- `deploy/docker/webcmp-autodeploy-docker.sh` — Autoconsumidor del request
- `deploy/docker/deploy-docker.env.example` — Variables de entorno con defaults
- `deploy/docker/install-docker-units.sh` — Instalador sin root
- `openspec/changes/056-deploy-docker/design.md` — Diseño detallado del ADR 056
- `openspec/changes/056-deploy-docker/proposal.md` — Propuesta del ADR 056
