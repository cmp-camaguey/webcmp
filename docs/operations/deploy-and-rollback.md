---
title: Deploy and Rollback — Centro Meteorológico Provincial Camagüey
owner: TBD
sources:
  - deploy/README-deploy.md
  - deploy/docker/**
  - deploy/systemd/**
  - openspec/specs/056-deploy-docker/spec.md
verified: 8a4fed9a
status: current
---

# Deploy and Rollback — Centro Meteorológico Provincial Camagüey

Procedimiento completo de despliegue y rollback del sistema. Dos modos: systemd (producción) y Docker (laboratorio).

## Modo systemd (producción)

El despliegue en producción usa systemd como gestor de unidades. Los archivos de despliegue viven en `deploy/` y las unidades en `deploy/systemd/`.

### Flujo normal

1. El panel escribe `/var/lib/webcmp/deploy-request` con los datos del despliegue.
2. La unidad `webcmp.service` (systemd de sistema) captura el evento.
3. Se ejecuta `deploy.sh` o `autodeploy.sh` según el contrato.
4. El despliegue avanza por fases: code, deps, checks, backup, apply, restart, healthcheck.
5. Si todo OK, se escribe el SHA en `/var/lib/webcmp/deployed`.
6. Si falla alguna fase posterior al checkout, se hace rollback a `previous_sha`.

### Fases del despliegue (deploy.sh)

Iguales que el modo Docker, definidas en D4 del ADR 056:

1. **code**: Verificar árbol limpio, `git fetch` + `git checkout --force <sha>`.
2. **deps**: Build de dependencias (recolectar statics, etc.).
3. **checks**: `manage.py deploy_check` validaciones varias.
4. **backup**: `pg_dump` backup de la base de datos.
5. **apply**: `manage.py deploy_apply` (migrate + collectstatic).
6. **restart**: Reiniciar Gunicorn/servicio.
7. **healthcheck**: `curl` a URL configurada, aceptar 2xx/3xx.

### Rollback (systemd)

- `trap` en EXIT: si falla cualquier fase posterior al checkout y el commit cambió,
  vuelve a `previous_sha`, reconstruye, levanta y comprueba.
- No revierte migraciones; lo advierte nombrando el dump.
- El estado `failed` lo escribe el autodeploy, no el ejecutor.

## Modo Docker (laboratorio / contenedor)

Igual que el modo systemd, pero el ejecutor vive en `deploy/docker/`. Véase el ADR 056 para los detalles completos.

### Flujo normal

1. El panel escribe `/var/lib/webcmp/deploy-request` (bind mountado en el contenedor `web` y en el host).
2. La unidad `webcmp-docker-autodeploy.path` (systemd de usuario) o el arnés de Docker la captura.
3. Se ejecuta `webcmp-deploy-docker.sh` o `webcmp-autodeploy-docker.sh`.
4. El ejecutor avanza por las 7 fases definidas en D4.
5. Si todo OK, escribe el SHA en `deployed`.
6. Si falla, rollback a `previous_sha`.

### Fases del despliegue (modo Docker)

Mismas 7 fases que el modo systemd (ver D4 del ADR 056):

1. **code**: Verificar árbol limpio, `git fetch` + `git checkout --force <sha>`.
2. **deps**: `docker compose build` de la imagen.
3. **checks**: `manage.py deploy_check` dentro de la imagen nueva.
4. **backup**: `pg_dump` del contenedor `db` a `DB_BACKUP_DIR`.
5. **apply**: `manage.py deploy_apply` (migrate, create_role_groups, collectstatic).
6. **restart**: `docker compose up -d`.
7. **healthcheck**: `curl` a la URL configurada; acepta 2xx/3xx.

### Rollback (modo Docker)

- `trap` en EXIT, como deploy.sh.
- Si falla cualquier fase posterior al checkout y el commit cambió, vuelve a
  `previous_sha`, reconstruye, levanta y comprueba.
- No revierte migraciones y lo advierte nombrando el dump.
- El estado `failed` lo escribe el autodeploy, no el ejecutor.

## Contrato de archivos (compartido por ambos modos)

| Archivo | Descripción | Escritura |
|---|---|---|
| `deploy-status.json` | Estado, SHA, timestamps | Ejecutor del despliegue |
| `deploy-progress.json` | Paso actual + metadatos `PROGRESS_STEPS` | Ejecutor del despliegue |
| `deploy.log` | Log texto, rotado a 512 KB | Ejecutor del despliegue |
| `deployed` | Una línea con el SHA de 40 hex sirviendo | Ejecutor del despliegue |
| `/var/lib/webcmp/deploy-request` | Petición de despliegue desde el panel | Panel Web |

## Fuentes

- `deploy/README-deploy.md` —README general de despliegue
- `deploy/docker/webcmp-deploy-docker.sh` — Executor modo contenedor
- `deploy/docker/webcmp-autodeploy-docker.sh` — Autoconsumidor modo contenedor
- `deploy/systemd/webcmp.service` — Unidad systemd de sistema
- `deploy/systemd/webcmp-user.service` — Unidad systemd de usuario
- `openspec/changes/056-deploy-docker/design.md` — Diseño del ADR 056
