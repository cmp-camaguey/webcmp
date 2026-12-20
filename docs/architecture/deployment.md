---
title: Deployment & Upgrade Flow — Centro Meteorológico Provincial Camagüey
owner: TBD
sources:
  - deploy/README-deploy.md
  - deploy/docker/
  - deploy/systemd/
  - deploy/docker/install-docker-units.sh
  - openspec/changes/056-deploy-docker/design.md
  - openspec/changes/056-deploy-docker/proposal.md
verified: 7d34c59a
status: current
---

# Deployment & Upgrade Flow — Centro Meteorológico Provincial Camagüey

Diagrama del flujo de despliegue y actualización del sistema. Incluye ambos modos:
systemd (producción) y Docker (laboratorio). Comparten el mismo contrato de
archivos y las mismas fases.

```mermaid
flowchart TD
    %% Users
    panel[Panel Web<br/>botón "Actualizar"]:::client
    user_ssh[Usuario vía SSH]:::client

    %% Systemd mode (producción)
    systemd_mode[Modo systemd]:::service
    systemd_btn[botón systemd]:::client
    systemd_path[webcmp.service]<br/>systemd de sistema:::service
    systemd_user_path[webcmp.service]<br/>systemd de usuario:::service
    deploy_sh[deploy.sh / autodeploy.sh]:::function

    %% Docker mode (laboratorio)
    docker_mode[Modo Docker]:::service
    docker_btn[botón Docker]:::client
    docker_path[webcmp-docker-autodeploy.path]<br/>systemd de usuario:::service
    docker_exec[webcmp-deploy-docker.sh / autodeploy-docker.sh]:::function

    %% File contract
    files[Contrato de archivos compartidos]:::data
    deploy_request[deploy-request]:::data
    deployed[deployed]:::data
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
    systemd_path -->|Watch deploy-request| deploy_sh
    deploy_sh -->|Escribe status/progress/log| files
    deploy_sh -->|Escribe deployed| deployed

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

## Dos modos, un contrato

| Pieza | systemd (producción) | Docker (laboratorio) |
|---|---|---|
| Proceso web | Gunicorn en `webcmp.service` | contenedor `web` |
| Ejecutor | `deploy/autodeploy.sh` + `deploy/deploy.sh` | `deploy/docker/webcmp-autodeploy-docker.sh` + `webcmp-deploy-docker.sh` |
| Unidad que dispara | `webcmp-autodeploy.path` (sistema) | `webcmp-docker-autodeploy.path` (de usuario) |
| Instalador | `deploy/install.sh`, como root | `deploy/docker/install-docker-units.sh`, sin root |
| Configuración | `/etc/webcmp/deploy.env` | `~/.config/webcmp/deploy-docker.env` |

El botón es el mismo en las dos vías y usa el mismo contrato de archivos; lo que
cambia es quién lo ejecuta.

## Flujo normal

1. El panel escribe el archivo de petición (`deploy-request`) con los datos del
   despliegue.
2. La unidad correspondiente captura el evento.
3. Se ejecuta el ejecutor de cada modo.
4. El despliegue avanza por fases: `code`, `deps`, `checks`, `backup`, `apply`,
   `restart`, `healthcheck`.
5. Si todo OK, se escribe el SHA en `deployed`.
6. Si falla alguna fase posterior al checkout, se hace rollback a `previous_sha`.

## Fases del despliegue (D4 del ADR 056)

| Fase | Qué hace |
|---|---|
| `code` | Verificar árbol limpio, `git fetch` + `git checkout --force <sha>`. |
| `deps` | Build de dependencias: `uv pip install --exact` en systemd; `docker compose build` en Docker. |
| `checks` | `manage.py deploy_check` validaciones varias. |
| `backup` | `pg_dump` de la base de datos, solo si hay migraciones pendientes. |
| `apply` | `manage.py deploy_apply` (migrate + `create_role_groups` + `collectstatic`). |
| `restart` | Reiniciar Gunicorn/servicio (`systemctl restart`) o `docker compose up -d`. |
| `healthcheck` | `curl` a la URL configurada; aceptar 2xx y 3xx. |

### Respaldo antes de migrar

`deploy.sh` toma un `pg_dump` **antes** de migrar, y solo cuando hay algo que
migrar:

- Hay pendientes → `pg_dump --format=custom` en `DB_BACKUP_DIR`
  (`/var/backups/webcmp/db`), `root:root` 0600 dentro de un directorio 0700.
  Ni `webcmp` ni `deploy` pueden leer un respaldo completo de la base.
- Si `pg_dump` falla, **el deploy aborta sin migrar**. Un dump a medias se
  borra; no queda un archivo con fecha de hoy que no sirve.
- Se conservan `DB_BACKUP_KEEP` (10 por defecto); los más viejos se borran en
  cada deploy que respalda.
- Sin migraciones pendientes no se respalda: un deploy que solo cambia HTML no
  llena el disco.

## Rollback

- `trap` en `EXIT`: si falla cualquier fase posterior al checkout y el commit
  cambió, vuelve a `previous_sha`, reconstruye, levanta y comprueba.
- **No revierte migraciones**; Django no genera migraciones inversas. Lo
  advierte nombrando el dump con el comando para restaurarlo.
- El estado `failed` lo escribe el autodeploy, no el ejecutor.

### Restaurar un respaldo (como root, sitio parado)

```bash
sudo systemctl stop webcmp webcmp-huey
sudo pg_restore -h 127.0.0.1 -U <usuario-de-la-base> -W -d <base> \
    --clean --if-exists /var/backups/webcmp/db/<archivo>.dump
sudo systemctl start webcmp webcmp-huey
```

`--clean` borra los objetos antes de recrearlos: sobre una base que ya tiene el
esquema nuevo, sin `--clean` el restore falla a mitad.

## Contrato de archivos compartidos (D2 del ADR 056)

| Archivo | Claves que escribe el ejecutor |
|---|---|
| `deploy-status.json` | `status` (`running`/`ok`/`failed`), `sha`, `started_at`, `finished_at` |
| `deploy-progress.json` | `step` con claves de `PROGRESS_STEPS` (`code`, `deps`, `checks`, `backup`, `apply`, `restart`, `healthcheck`) y `rollback` |
| `deploy.log` | Texto, rotado a 512 KB |
| `deployed` | Una línea con el SHA de 40 hex que quedó sirviendo |

El panel lee estos archivos con el mismo formato en las dos vías.

## Modo Docker (laboratorio / contenedor)

### Instalación

```bash
DRY_RUN=1 bash deploy/docker/install-docker-units.sh   # mirar qué haría
bash deploy/docker/install-docker-units.sh             # instalarlo
```

No pide contraseña: instala unidades de **systemd de usuario** y todo queda bajo
el HOME.

| Qué | Dónde |
|---|---|
| los dos scripts | `~/.local/lib/webcmp/` |
| las unidades | `~/.config/systemd/user/` |
| la configuración | `~/.config/webcmp/deploy-docker.env` (0600) |
| petición, estado, progreso, log y `deployed` | `~/.local/state/webcmp/` |

El instalador es idempotente y se niega a correr si hay una petición sin
recoger: habilitar el `.path` con un archivo en disco dispararía ese despliegue
en el acto.

Las unidades versionadas en `deploy/docker/units/` son plantillas con defaults
de servidor (`User=root`, `/usr/local/sbin/...`, `/etc/webcmp/...`,
`WantedBy=multi-user.target`). El instalador las reescribe al instalarlas como
unidades de usuario: quita `User=`/`Group=` y `network-online.target`, apunta
`ExecStart` y `Environment=CONFIG=` a las rutas bajo el HOME, y deja
`WantedBy=default.target`. Lo que corre en el host es la versión reescrita, no
el archivo tal cual está en el repo.

En un host que ya tiene instalado el modo systemd no se instala este: el panel
lee el estado de un solo directorio (`UPDATE_STATUS_FILE`) y mostraría el de un
ejecutor mientras el otro despliega.

### En un servidor, sin sesión abierta

Las unidades de usuario corren mientras la sesión está abierta. En un servidor
no hay nadie logueado, así que el gestor de usuario tiene que arrancar igual:

```bash
sudo loginctl enable-linger <usuario>
```

Es root una vez, en el arranque del servidor. No hay un instalador `--system`:
con linger el mismo instalador cubre los dos casos.

### Por qué el contenedor no actualiza

El proceso web no reinicia nada ni pide privilegios: cuando alguien pulsa
«Actualizar», escribe un archivo de petición y se desentiende. Manejar
contenedores equivale a root, así que el servicio `web` no monta
`/var/run/docker.sock` y no recibe permisos nuevos. Quien despliega es una unidad
de systemd del host, igual que en el modo systemd.

Esa separación impone una condición: el directorio de estado tiene que estar
compartido entre el contenedor y el host. El `docker-compose.yml` monta
`${WEBCOMP_STATE_DIR:-/var/lib/webcmp}` en `/var/lib/webcmp`. `make` pasa
`~/.local/state/webcmp`, que es donde el instalador deja la petición. Sin ese
montaje el panel escribe en la capa del contenedor y el ejecutor del host nunca
la ve: el botón queda en «solicitado» para siempre.

Por eso `UPDATE_DEPLOYED_SHA_FILE` apunta a `/var/lib/webcmp/deployed` dentro del
contenedor: un solo directorio compartido alcanza para todo el contrato.

### Configuración

`~/.config/webcmp/deploy-docker.env`, `0600`, con los valores de
`deploy/docker/deploy-docker.env.example`. El instalador lo crea solo si no
existe y le escribe las rutas reales de `STATE_DIR`, `APP_DIR` y `DB_BACKUP_DIR`.

| Variable | Default | Para qué |
|---|---|---|
| `APP_DIR` | el checkout desde donde se instaló | dónde hace `git checkout` |
| `REPO_URL` | el repositorio del proyecto | de dónde se resuelve el commit |
| `BRANCH_REF` | `refs/heads/main` | rama desplegada |
| `COMPOSE_ARGS` | `-f docker-compose.yml` | archivos de compose |
| `PROJECT` | `webcmp` | nombre del proyecto compose |
| `HEALTHCHECK_URL` | `https://localhost/` | comprobación final |
| `HEALTHCHECK_INSECURE` | `0` | con `1`, curl no verifica el certificado |
| `HEALTHCHECK_RETRIES` | `60` | intentos antes de dar el despliegue por fallido |
| `HEALTHCHECK_INTERVAL` | `5` | segundos entre intentos |
| `STATE_DIR` | `~/.local/state/webcmp` | petición, estado, progreso, log y `deployed` |
| `WEBCOMP_STATE_DIR` | `$STATE_DIR` (derivado en el ejecutor) | lado host del bind `/var/lib/webcmp` que pasa a cada `docker compose` |
| `DB_BACKUP_DIR` | `$STATE_DIR/backups`; `/var/backups/webcmp` (default del script) | respaldo previo a migraciones |

`HEALTHCHECK_INSECURE=1` solo tiene sentido con un certificado autofirmado, como
el del entorno local. Con un certificado válido se deja en `0`: verificar el
certificado es lo que detecta uno vencido o de otro dominio.

Los reintentos existen porque `docker compose up -d` recrea los contenedores y
`web` arranca con migraciones y `collectstatic` antes de levantar Gunicorn: el
primer `curl` llega mientras Nginx responde 502, con el sitio sano. 60 × 5 s da
cinco minutos; si el sitio no levanta en esa ventana, el despliegue se revierte.

La unidad pasa `CONFIG=` con la ruta de este archivo. Sin eso, los scripts caen
en su default de servidor y no encuentran la petición.

### El botón «Actualizar» (modo Docker)

1. El panel escribe `deploy-request` con `O_EXCL`; si el archivo ya existe,
   responde «ya hay una actualización en curso».
2. systemd dispara `webcmp-docker-autodeploy.service` al ver el archivo.
3. El wrapper consume la petición, toma el lock y resuelve el commit con
   `git ls-remote` sobre `BRANCH_REF`. El `expected_sha` de la petición es
   informativo: aunque el proceso web esté comprometido, lo máximo que consigue
   es desplegar lo que ya está en esa rama.
4. Escribe `deploy-status.json` en `running` y llama al ejecutor.
5. El ejecutor recorre las fases y escribe `deploy-progress.json`.
6. Al terminar, el wrapper escribe `ok` o `failed` con `finished_at`.

### Operación (modo Docker)

```bash
# estado del disparador
systemctl --user status webcmp-docker-autodeploy.path

# log del despliegue, también visible desde el panel
journalctl --user -u webcmp-docker-autodeploy -n 200

# correr el ejecutor a mano con un commit concreto
~/.local/lib/webcmp/webcmp-deploy-docker <sha-de-40-hex>

# desinstalar
systemctl --user disable --now webcmp-docker-autodeploy.path
```

Correr el ejecutor a mano toma el lock por su cuenta; dentro de la unidad el
lock ya lo tiene el wrapper.

### Qué queda fuera (modo Docker)

- Las unidades del modo systemd, sus timers, `deploy.sh` y `deploy/autodeploy.sh`:
  no cambian y no se instalan acá.
- Publicar la imagen en un registro: el ejecutor reconstruye en el host desde
  el checkout.
- El respaldo programado y la descarga de respaldos del panel: en modo
  contenedor no los instala este ejecutor.

## Macros de `make` relacionados

| Target | Qué hace |
|---|---|
| `make docker-up` | Levanta el stack local con perfil de producción |
| `make docker-down` | Baja el stack sin perder datos (volúmenes quedan) |
| `make docker-test` | Ejecuta la suite dentro del contenedor |
| `make test-deploy` | Corre solo los tests de `deploy/` y `run_huey.sh` |

## Open questions

| Question | Owner | Status |
|---|---|---|
| Penetration-test cadence and scope | `security-team` | `TBD` |
| WAF / DDoS protection beyond DRF throttling | `ops-team` | `TBD` |
| Política de retención de logs de despliegue | `ops-team` | `TBD` |
| Estrategia de migración cero-downtime | `dev-team` | `TBD` |
