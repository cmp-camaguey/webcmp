# 056 — Ejecutor de actualización para el modo contenedor

Reemplaza, **solo en modo contenedor**, al par `webcmp-autodeploy` +
`webcmp-deploy` del modo systemd. Mismo contrato de archivos, mismo botón, otro
ejecutor. Nada de `deploy/` fuera de `deploy/docker/` cambia.

## D1 — El ejecutor vive en el host, no en el contenedor

El proceso web escribe `/var/lib/webcmp/deploy-request` y se desentiende; una
unidad `.path` del host la recoge y arranca el ejecutor como root. El contenedor
`web` no monta `/var/run/docker.sock` ni recibe privilegios nuevos: esa es la
propiedad de seguridad que el diseño del botón ya tenía y que no se toca.

## D2 — Mismo contrato de archivos que el panel ya lee

| Archivo | Claves que escribe el ejecutor |
| --- | --- |
| `deploy-status.json` | `status` (`running`/`ok`/`failed`), `sha`, `started_at`, `finished_at` |
| `deploy-progress.json` | `step` con las claves de `PROGRESS_STEPS` (`code`, `deps`, `checks`, `backup`, `apply`, `restart`, `healthcheck`) y `rollback` |
| `deploy.log` | texto, rotado a 512 KB |
| `/etc/webcmp/deployed` | una línea con el SHA de 40 hex que quedó sirviendo |

El panel no cambia: `build_state()` lee los mismos archivos con el mismo
formato. `expected_sha` se ignora, igual que en `autodeploy.sh`: el ejecutor
resuelve el destino por su cuenta con `git ls-remote` y valida `^[0-9a-f]{40}$`.

## D3 — El checkout es de despliegue, no de trabajo

`APP_DIR` (default `/srv/webcmp`) es un checkout dedicado. El ejecutor exige
árbol limpio antes de tocar nada: hacer `git checkout --force` sobre la copia
donde alguien programa destruiría su trabajo. Si el árbol está sucio, falla y lo
dice, sin cambiar nada.

## D4 — Fases

Las mismas de `deploy.sh`, con los mismos pasos de progreso:

1. `code`: `git fetch` + `git checkout --force <sha>`.
2. `deps`: `docker compose build` de la imagen del proyecto.
3. `checks`: `manage.py deploy_check` dentro de la imagen nueva.
4. `backup`: si hay migraciones pendientes, `pg_dump` del contenedor `db` a
   `DB_BACKUP_DIR`; si falla, aborta.
5. `apply`: `manage.py deploy_apply` (migrate, `create_role_groups`,
   `collectstatic`).
6. `restart`: `docker compose up -d`.
7. `healthcheck`: `curl` a la URL configurada; acepta 2xx/3xx.
8. Éxito: escribe `/etc/webcmp/deployed` con el SHA nuevo.

## D5 — Rollback

`trap` en `EXIT`, como `deploy.sh`. Si falla cualquier fase posterior al
checkout y el commit cambió, vuelve a `previous_sha`, reconstruye, levanta y
comprueba. No revierte migraciones y lo advierte nombrando el dump. El estado
`failed` lo escribe el autodeploy, no el ejecutor.

## D6 — Unidades propias para no pisar las de systemd

`webcmp-docker-autodeploy.path` y `webcmp-docker-autodeploy.service`, con el
mismo `PathExists=/var/lib/webcmp/deploy-request`. Un host tiene uno de los dos
modos instalado, nunca los dos: los dos `.path` sobre el mismo archivo se
pisarían.

## D7 — Instalador propio

`deploy/docker/install-docker-units.sh`, no interactivo e idempotente, al estilo
de `deploy/install-apply-units.sh`: instala los scripts en `/usr/local/sbin`, las
unidades, el archivo de entorno `/etc/webcmp/deploy-docker.env` (0600) y habilita
el `.path`. `deploy/install.sh` (systemd) no se toca.

## D8 — Configuración

`/etc/webcmp/deploy-docker.env`, 0600, con defaults:

| Variable | Default | Para qué |
| --- | --- | --- |
| `APP_DIR` | `/srv/webcmp` | checkout de despliegue |
| `REPO_URL` | `https://github.com/cmp-camaguey/webcmp.git` | `git ls-remote` |
| `BRANCH_REF` | `refs/heads/main` | rama desplegada |
| `COMPOSE_ARGS` | `-f docker-compose.yml` | archivo(s) de compose |
| `PROJECT` | `webcmp` | nombre del proyecto compose |
| `HEALTHCHECK_URL` | `https://localhost/` | comprobación final |
| `STATE_DIR` | `/var/lib/webcmp` | petición, estado, progreso, log |
| `DEPLOYED_FILE` | `/etc/webcmp/deployed` | SHA desplegado |
| `DB_BACKUP_DIR` | `/var/backups/webcmp` | dump previo a migraciones |
