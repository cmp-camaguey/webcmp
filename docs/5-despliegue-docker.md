---
title: 5 · Despliegue con Docker
owner: TBD
sources:
  - deploy/docker/
  - deploy/README-deploy.md
verified: 1fe89846
status: current
---

# 5 · Despliegue con Docker

Producción se entrega con systemd: ver [Despliegue](../deploy/README-deploy.md).
Este documento describe la otra vía, la que corre el sitio en contenedores, y la
pieza que no comparte con ella: el ejecutor del botón «Actualizar» del panel.

El botón es el mismo en las dos vías y usa el mismo contrato de archivos; lo que
cambia es quién lo ejecuta.

| Pieza | systemd | Docker |
| --- | --- | --- |
| Proceso web | Gunicorn en `webcmp.service` | contenedor `web` |
| Ejecutor | `deploy/autodeploy.sh` + `deploy/deploy.sh` | `deploy/docker/webcmp-autodeploy-docker.sh` + `webcmp-deploy-docker.sh` |
| Unidad que dispara | `webcmp-autodeploy.path` (sistema) | `webcmp-docker-autodeploy.path` (de usuario) |
| Instalador | `deploy/install.sh`, como root | `deploy/docker/install-docker-units.sh`, sin root |
| Configuración | `/etc/webcmp/deploy.env` | `~/.config/webcmp/deploy-docker.env` |

## Requisitos

- Docker con Compose v2. El operador tiene que estar en el grupo `docker`.
- `git` y `curl` en el host: los usa el ejecutor, no la imagen.
- El stack del compose levantado con `make docker-up`, que es quien monta el
  directorio de estado compartido.
- Un checkout de despliegue que sea un repositorio git del proyecto. El ejecutor
  hace `git fetch` y `git checkout --force` ahí: no es una copia de trabajo y con
  cambios versionados sin commitear se niega a desplegar.

## Instalación

```bash
DRY_RUN=1 bash deploy/docker/install-docker-units.sh   # mirar qué haría
bash deploy/docker/install-docker-units.sh             # instalarlo
```

No pide contraseña: instala unidades de **systemd de usuario** y todo queda bajo
el HOME.

| Qué | Dónde |
| --- | --- |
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

Las unidades de usuario corren mientras la sesión está abierta. En un servidor no
hay nadie logueado, así que el gestor de usuario tiene que arrancar igual:

```bash
sudo loginctl enable-linger <usuario>
```

Es root una vez, en el arranque del servidor. No hay un instalador `--system`: con
linger el mismo instalador cubre los dos casos, y una unidad del sistema sería un
segundo camino con su propio mantenimiento.

## Por qué el contenedor no actualiza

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

## Configuración

`~/.config/webcmp/deploy-docker.env`, `0600`, con los valores de
[`deploy/docker/deploy-docker.env.example`](../deploy/docker/deploy-docker.env.example).
El instalador lo crea solo si no existe y le escribe las rutas reales de
`STATE_DIR`, `APP_DIR` y `DB_BACKUP_DIR`: los scripts y este ejemplo tienen
defaults de servidor (`/var/lib/webcmp`, `/srv/webcmp`, `/var/backups/webcmp`)
y este archivo es lo que los apunta al HOME.

| Variable | Default | Para qué |
| --- | --- | --- |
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
| `WEBCOMP_STATE_DIR` | `$STATE_DIR` (derivado en el ejecutor) | lado host del bind `/var/lib/webcmp` que pasa a cada `docker compose`; declararlo aparte solo si el compose se corre a mano contra otra ruta |
| `DB_BACKUP_DIR` | `$STATE_DIR/backups` (default del instalador); `/var/backups/webcmp` (default del script) | respaldo previo a migraciones |

`HEALTHCHECK_INSECURE=1` solo tiene sentido con un certificado autofirmado, como
el del [entorno local](4-entorno-docker.md). Con un certificado válido se deja en
`0`: verificar el certificado es lo que detecta uno vencido o de otro dominio.

Los reintentos existen porque `docker compose up -d` recrea los contenedores y
`web` arranca con migraciones y `collectstatic` antes de levantar Gunicorn: el
primer `curl` llega mientras Nginx responde 502, con el sitio sano. 60 × 5 s da
cinco minutos; si el sitio no levanta en esa ventana, el despliegue se revierte.

La unidad pasa `CONFIG=` con la ruta de este archivo. Sin eso, los scripts caen en
su default de servidor y no encuentran la petición.

## El botón «Actualizar»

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

### Fases

| Paso | Qué hace |
| --- | --- |
| `code` | `git fetch` y `git checkout --force` del commit; antes, exige árbol limpio |
| `deps` | `docker compose build` de la imagen |
| `checks` | `manage.py deploy_check` dentro de la imagen nueva |
| `backup` | `pg_dump` del servicio `db`, solo si hay migraciones pendientes |
| `apply` | `manage.py deploy_apply`: migraciones, grupos y estáticos |
| `restart` | `docker compose up -d` |
| `healthcheck` | `curl` a `HEALTHCHECK_URL` con reintentos; acepta 2xx y 3xx |
| `rollback` | solo si algo falló: vuelve al commit anterior |

Si el respaldo falla, no se aplican migraciones. Si falla cualquier fase
posterior al checkout y el commit cambió, el ejecutor vuelve al anterior,
reconstruye la imagen, levanta el stack y comprueba que responde. **No** revierte
migraciones: Django no genera rollback automático, así que el log advierte y
nombra el respaldo previo con el comando para restaurarlo.

### Archivos que comparte con el panel

| Archivo | Claves |
| --- | --- |
| `deploy-status.json` | `status` (`running`/`ok`/`failed`), `sha`, `started_at`, `finished_at` |
| `deploy-progress.json` | `step` con la clave de la fase y `updated_at` |
| `deploy.log` | texto, rotado a 512 KB |
| `deployed` | una línea con el SHA de 40 hex que quedó sirviendo |

El panel no cambia entre las dos vías: lee estos archivos con el mismo formato.

## Operación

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

Correr el ejecutor a mano toma el lock por su cuenta; dentro de la unidad el lock
ya lo tiene el wrapper.

## Qué queda fuera

- Las unidades del modo systemd, sus timers, `deploy.sh` y `deploy/autodeploy.sh`:
  no cambian y no se instalan acá.
- Publicar la imagen en un registro: el ejecutor reconstruye en el host desde el
  checkout.
- El respaldo programado y la descarga de respaldos del panel: en modo contenedor
  no los instala este ejecutor.
