# 056 — Ejecutor de actualización para el modo contenedor

Reemplaza, **solo en modo contenedor**, al par `webcmp-autodeploy` +
`webcmp-deploy` del modo systemd. Mismo contrato de archivos, mismo botón, otro
ejecutor. Nada de `deploy/` fuera de `deploy/docker/` cambia.

## D1 — El ejecutor vive en el host, en una unidad de usuario

El proceso web escribe `deploy-request` y se desentiende; una unidad `.path` del
host la recoge y corre el ejecutor. El contenedor `web` no monta
`/var/run/docker.sock` ni recibe privilegios nuevos: esa es la propiedad de
seguridad que el diseño del botón ya tenía y que no se toca.

La unidad es de **systemd de usuario**, no del sistema. Quien despliega necesita
`docker`, y eso ya lo tiene el operador por el grupo `docker`: pedir root para
instalar el ejecutor agregaría privilegios que el trabajo no usa. El costo es que
la unidad corre mientras la sesión está abierta; en un servidor se resuelve con
`loginctl enable-linger`, que es root una vez, en el arranque.

Un modo `--system` se descartó: sería un segundo camino, con sus propias rarezas
de renderizado, que hoy no se puede probar en un host. Si alguna vez hace falta
desplegar antes de que exista sesión y linger no alcanza, esa es la pieza a
agregar, y el instalador ya tiene el punto de extensión natural.

## D2 — Mismo contrato de archivos que el panel ya lee

| Archivo | Claves que escribe el ejecutor |
| --- | --- |
| `deploy-status.json` | `status` (`running`/`ok`/`failed`), `sha`, `started_at`, `finished_at` |
| `deploy-progress.json` | `step` con las claves de `PROGRESS_STEPS` (`code`, `deps`, `checks`, `backup`, `apply`, `restart`, `healthcheck`) y `rollback` |
| `deploy.log` | texto, rotado a 512 KB |
| `deployed` | una línea con el SHA de 40 hex que quedó sirviendo |

El panel no cambia: `build_state()` lee los mismos archivos con el mismo formato.
`expected_sha` se ignora, igual que en `autodeploy.sh`: el ejecutor resuelve el
destino por su cuenta con `git ls-remote` y valida `^[0-9a-f]{40}$`.

`deployed` vive dentro de `STATE_DIR` y no en `/etc/webcmp`: así el contrato
completo es un solo directorio compartido, y el compose lo lee montando ese mismo
directorio en `/var/lib/webcmp` (`UPDATE_DEPLOYED_SHA_FILE`).

## D3 — El checkout es de despliegue, no de trabajo

`APP_DIR` es el checkout desde donde se instaló. El ejecutor exige árbol limpio
antes de tocar nada: hacer `git checkout --force` sobre la copia donde alguien
programa destruiría su trabajo. Si el árbol está sucio, falla y lo dice, sin
cambiar nada.

## D4 — Fases

Las mismas de `deploy.sh`, con los mismos pasos de progreso:

1. `code`: verificar árbol limpio, `git fetch` + `git checkout --force <sha>`.
2. `deps`: `docker compose build` de la imagen del proyecto.
3. `checks`: `manage.py deploy_check` dentro de la imagen nueva.
4. `backup`: si hay migraciones pendientes, `pg_dump` del contenedor `db` a
   `DB_BACKUP_DIR`; si falla, aborta.
5. `apply`: `manage.py deploy_apply` (migrate, `create_role_groups`,
   `collectstatic`).
6. `restart`: `docker compose up -d`.
7. `healthcheck`: `curl` a la URL configurada; acepta 2xx/3xx.
8. Éxito: escribe `DEPLOYED_FILE` con el SHA nuevo.

## D5 — Rollback

`trap` en `EXIT`, como `deploy.sh`. Si falla cualquier fase posterior al
checkout y el commit cambió, vuelve a `previous_sha`, reconstruye, levanta y
comprueba. No revierte migraciones y lo advierte nombrando el dump. El estado
`failed` lo escribe el autodeploy, no el ejecutor.

## D6 — Unidades propias para no pisar las de systemd

`webcmp-docker-autodeploy.path` y `webcmp-docker-autodeploy.service`, con el
mismo `PathExists=` sobre el archivo de petición. En modo systemd ese archivo
vive en `/var/lib/webcmp`; en modo contenedor, bajo el HOME del operador. Al no
compartir ruta, los dos modos no compiten por el mismo archivo en el caso normal.

El renderizado a unidad de usuario quita `User=`/`Group=`, las dependencias de
`network-online.target` y cambia `WantedBy=multi-user.target` por
`default.target`; ninguna de las tres existe en el gestor de usuario.

## D7 — Instalador propio, sin root

`deploy/docker/install-docker-units.sh`, no interactivo e idempotente, con
`DRY_RUN=1` para mirar antes de correr. Instala los scripts en
`~/.local/lib/webcmp` (fuera del checkout, para que sobrevivan a un `git clean`),
las unidades en `~/.config/systemd/user`, la configuración en
`~/.config/webcmp`, y crea `~/.local/state/webcmp` con `0700`.
`deploy/install.sh` (systemd) no se toca.

## D8 — Configuración

`~/.config/webcmp/deploy-docker.env`, `0600`, con defaults para:

| Variable | Default | Para qué |
| --- | --- | --- |
| `APP_DIR` | checkout de instalación | dónde hace `git checkout` |
| `REPO_URL` | `https://github.com/cmp-camaguey/webcmp.git` | `git ls-remote` |
| `BRANCH_REF` | `refs/heads/main` | rama desplegada |
| `COMPOSE_ARGS` | `-f docker-compose.yml` | archivo(s) de compose |
| `PROJECT` | `webcmp` | nombre del proyecto compose |
| `HEALTHCHECK_URL` | `https://localhost/` | comprobación final |
| `HEALTHCHECK_INSECURE` | `0` | con `1`, curl acepta certificado autofirmado |
| `STATE_DIR` | `~/.local/state/webcmp` | petición, estado, progreso, log y `deployed` |
| `DB_BACKUP_DIR` | `$STATE_DIR/backups` | dump previo a migraciones |

La ruta del archivo se pasa a la unidad con `Environment=CONFIG=`: los scripts
tienen default de servidor (`/etc/webcmp/deploy-docker.env`) y, sin esa línea,
una instalación bajo el HOME lee el archivo equivocado y cae en
`/var/lib/webcmp`, donde no puede escribir.
