#!/usr/bin/env bash
#
# Ejecutor del boton "Actualizar" del panel en MODO CONTENEDOR (change 056).
#
# Reemplaza, solo en modo contenedor, al par `webcmp-autodeploy` + `webcmp-deploy`
# del modo systemd: mismo contrato de archivos, mismo boton, otro ejecutor. Ningun
# archivo de `deploy/` fuera de `deploy/docker/` cambia.
#
# Lo llama `webcmp-autodeploy-docker`, disparado por la unidad `.path` del host y
# corriendo como root, con el SHA que ese wrapper resolvio por `git ls-remote`.
# Este script no decide el destino: si el argumento no es un commit, no hay nada
# que hacer. `expected_sha` de la peticion no se lee siquiera.
#
# Fases, en este orden y con las mismas claves de progreso que el modo systemd:
#   code, deps, checks, backup, apply, restart, healthcheck
#
# Si algo falla despues del checkout se vuelve al commit anterior y se avisa. El
# estado `failed` del panel lo escribe el autodeploy, no este script.
#
set -Eeuo pipefail

CONFIG=${CONFIG:-/etc/webcmp/deploy-docker.env}
# Un `source` de un archivo ausente es un error con `set -e`, y este script tiene
# que arrancar tambien en un host donde el archivo de entorno todavia no se creo:
# los defaults de abajo alcanzan.
if [ -r "$CONFIG" ]; then
    # shellcheck disable=SC1090
    . "$CONFIG"
fi

: "${APP_DIR:=/srv/webcmp}"
: "${COMPOSE_ARGS:=-f docker-compose.yml}"
: "${PROJECT:=webcmp}"
: "${HEALTHCHECK_URL:=https://localhost/}"
: "${HEALTHCHECK_INSECURE:=0}"
# `docker compose up -d` recrea los contenedores y `web` arranca con migrate y
# collectstatic antes de levantar Gunicorn: en el laboratorio eso pasa del minuto,
# y con 60 s de margen Nginx respondia 502 durante toda la ventana. El modo
# systemd no lo veia porque reinicia Gunicorn, no el contenedor.
# Reintentos acotados: 60 x 5 s = 5 min, muy por debajo del TimeoutStartSec de la
# unidad (45 min) y suficiente para un arranque en frio.
: "${HEALTHCHECK_RETRIES:=60}"
: "${HEALTHCHECK_INTERVAL:=5}"
: "${STATE_DIR:=/var/lib/webcmp}"
: "${DEPLOYED_FILE:=$STATE_DIR/deployed}"
: "${DB_BACKUP_DIR:=/var/backups/webcmp}"
: "${PROGRESS_FILE:=$STATE_DIR/deploy-progress.json}"

# El compose decide dos cosas con variables de entorno: el uid del contenedor
# (`HOST_UID`/`HOST_GID`) y el lado del host del directorio de estado
# (`WEBCOMP_STATE_DIR`). Sin pasarlas, un `up -d` desde aca rearma el contenedor
# `web` con `1000:1000` y montando `/var/lib/webcmp`: el panel seguiria
# escribiendo la peticion en el directorio configurado y el contenedor en otro, y
# el boton se romperia despues del primer despliegue exitoso.
#
# Se derivan del checkout y no de `id`: en un host donde el ejecutor corre como
# root, `id -u` seria 0 y el contenedor quedaria sirviendo como root. El checkout
# es de quien despliega, y es el uid con el que el compose tiene que correr.
: "${HOST_UID:=$(stat -c '%u' "$APP_DIR" 2>/dev/null || id -u)}"
: "${HOST_GID:=$(stat -c '%g' "$APP_DIR" 2>/dev/null || id -g)}"
: "${WEBCOMP_STATE_DIR:=$STATE_DIR}"
export HOST_UID HOST_GID WEBCOMP_STATE_DIR

log() { printf '\n==> %s\n' "$*"; }
warn() { printf 'AVISO: %s\n' "$*" >&2; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# El checkout de despliegue lo escribe otro usuario y este script corre como
# root. Git se niega a operar sobre un repo de otro dueno ("dubious ownership"),
# y agregar la ruta al safe.directory GLOBAL de root ensenaria a root a confiar
# para siempre en un repo que controla el proceso web. La opcion por invocacion
# hace lo mismo y no deja rastro en la configuracion de nadie.
gitapp() {
    git -c "safe.directory=$APP_DIR" -C "$APP_DIR" "$@"
}

# `docker compose` con el archivo y el proyecto configurados. COMPOSE_ARGS se
# expande sin comillas a proposito: es una lista de argumentos (-f ... -f ...),
# no un valor unico.
#
# El `cd` no es cosmetico: `-f docker-compose.yml` es relativo al directorio
# actual, y la unidad arranca en `$HOME` (o en `/` si algun dia corre como
# servicio del sistema). Sin el, compose no encuentra el archivo aunque exista en
# APP_DIR. El subshell deja al resto del script donde estaba.
compose() {
    (
        cd "$APP_DIR" || exit 1
        # shellcheck disable=SC2086
        docker compose $COMPOSE_ARGS -p "$PROJECT" "$@"
    )
}

# Publica el paso en curso para la barra del panel.
#
# El archivo lleva SOLO la clave del paso: la etiqueta y el porcentaje los pone
# el panel desde una tabla cerrada (apps/dashboard/views/dashboard/update.py).
# Best-effort: corre en cada fase y un adorno no puede tumbar un despliegue que
# estaba funcionando, asi que nunca devuelve != 0.
progress() {
    local step=$1 tmp
    [ -n "$step" ] || return 0
    [ -d "$(dirname "$PROGRESS_FILE")" ] || return 0
    tmp=$(mktemp "${PROGRESS_FILE}.XXXXXX" 2>/dev/null) || return 0
    if printf '{"step": "%s", "updated_at": "%s"}\n' "$step" "$(date -Is)" >"$tmp" 2>/dev/null; then
        chmod 0644 "$tmp" 2>/dev/null || true
        mv -f "$tmp" "$PROGRESS_FILE" 2>/dev/null || rm -f "$tmp" 2>/dev/null || true
    else
        rm -f "$tmp" 2>/dev/null || true
    fi
    return 0
}

# Acepta 2xx y 3xx, con reintentos. `-f` ya descarta 4xx/5xx, pero el codigo se
# comprueba igual: un `000` (sin respuesta) tambien puede llegar por aca, y el
# mensaje tiene que nombrar el destino para que el fallo se vea en el log del
# panel.
#
# Los reintentos son por el modo contenedor: `up -d` recrea Nginx y el primer
# curl puede llegar mientras el puerto todavia no escucha. Reintentar es lo que
# distingue "el sitio tarda en levantar" de "el sitio no responde".
#
# `-k` solo si el operador lo pidio en el archivo de entorno: produccion tiene un
# certificado valido y verificarlo es justamente lo que detecta un certificado
# vencido o de otro dominio. El laboratorio sirve `https://localhost/` con un
# certificado autofirmado y sin esta opcion el deploy se revertiria solo por TLS.
healthcheck() {
    local attempt=1 code
    local -a hc_args=(--fail --silent --show-error --max-time 15 --output /dev/null --write-out '%{http_code}')
    [ "$HEALTHCHECK_INSECURE" = 1 ] && hc_args+=(--insecure)
    printf '  destino: %s\n' "$HEALTHCHECK_URL"
    while :; do
        if code=$(curl "${hc_args[@]}" "$HEALTHCHECK_URL"); then
            case "$code" in
                2* | 3*)
                    printf '  El sitio responde %s.\n' "$code"
                    return 0
                    ;;
            esac
        fi
        if [ "$attempt" -ge "$HEALTHCHECK_RETRIES" ]; then
            warn "Sin respuesta 2xx o 3xx en $HEALTHCHECK_URL ($attempt intentos)."
            return 1
        fi
        printf '  Intento %s sin respuesta; se reintenta en %s s.\n' "$attempt" "$HEALTHCHECK_INTERVAL"
        attempt=$((attempt + 1))
        sleep "$HEALTHCHECK_INTERVAL"
    done
}

target_sha=${1:-}
[[ "$target_sha" =~ ^[0-9a-f]{40}$ ]] \
    || die "Uso: $0 <commit-sha> (40 hex). Se recibio: '${target_sha}'."

[ -d "$STATE_DIR" ] \
    || die "No existe $STATE_DIR: corre deploy/docker/install-docker-units.sh."
command -v git >/dev/null 2>&1 || die "git no esta instalado."
command -v docker >/dev/null 2>&1 || die "docker no esta instalado."
command -v curl >/dev/null 2>&1 || die "curl no esta instalado."
[ -d "$APP_DIR/.git" ] || die "$APP_DIR no es un checkout de git."

# El autodeploy ya tiene el lock de la peticion mientras corre este script.
# Volver a pedirlo aca con `flock -n` sobre el MISMO archivo fallaria siempre: el
# fd del wrapper sigue abierto y flock distingue por apertura. `DEPLOY_LOCK_HELD`
# marca ese caso; corriendo el ejecutor a mano no hay padre y este es el unico
# punto de serializacion.
if [ -z "${DEPLOY_LOCK_HELD:-}" ]; then
    exec 9>"$STATE_DIR/autodeploy.lock"
    if ! flock -n 9; then
        log "Ya hay un despliegue en curso ($STATE_DIR/autodeploy.lock)."
        exit 0
    fi
fi

previous_sha=$(gitapp rev-parse HEAD)
current_sha=$previous_sha
db_dump_file=''
migrated=0

# Rollback en EXIT y no en ERR, igual que `deploy.sh`: un health check fallido
# hace `exit 1`, y con ERR el caso para el que existe este bloque quedaba
# inalcanzable. EXIT cubre las dos salidas (comando que falla y `die`).
rollback() {
    local status=$?
    trap - EXIT

    if [ "$status" -eq 0 ] || [ "$current_sha" = "$previous_sha" ]; then
        exit "$status"
    fi

    # La barra vuelve a indeterminada: un porcentaje congelado en la fase que
    # fallo miente sobre lo que pasa ahora (se esta volviendo atras).
    progress rollback

    warn "El despliegue fallo (status $status). Se revierte el codigo a ${previous_sha:0:7}."
    warn "NO se tocan la base de datos ni media/."

    if [ "$migrated" -eq 1 ] && [ -n "$db_dump_file" ]; then
        warn "Las migraciones YA se aplicaron. Django no genera rollback automatico:"
        warn "si una migracion fue destructiva, la base quedo con el esquema nuevo."
        warn "Respaldo previo a las migraciones: $db_dump_file"
        warn "Restaurar: pg_restore -d <base> --clean --if-exists $db_dump_file"
    fi

    gitapp fetch --quiet origin || warn "Fallo el fetch durante el rollback; se intenta el checkout igual."
    if ! gitapp checkout --force --quiet "$previous_sha"; then
        warn "No se pudo volver a $previous_sha. El checkout quedo en $current_sha."
        warn "Corrigelo a mano: git -C $APP_DIR checkout $previous_sha"
        exit 1
    fi
    current_sha=$previous_sha

    compose build || warn "Fallo el build del rollback; se levanta igual."
    compose up -d || warn "Fallo el 'up -d' del rollback."
    healthcheck || warn "El sitio no responde tras el rollback."

    exit "$status"
}
trap rollback EXIT

# ---------------------------------------------------------------------------
# 1. Codigo
# ---------------------------------------------------------------------------

progress code

# El checkout es de despliegue, no de trabajo (D3): un `git checkout --force`
# sobre la copia donde alguien programa destruiria su trabajo. Si hay cambios,
# se falla y se dice como mirarlos, sin tocar nada.
if [ -n "$(gitapp status --porcelain --untracked-files=no)" ]; then
    die "El checkout $APP_DIR tiene cambios versionados sin commitear.
Este ejecutor hace 'git checkout --force' y los perderia, asi que no toca nada.
Revisalos con:
  git -C $APP_DIR status
  git -C $APP_DIR diff
Y despues volve a pedir la actualizacion desde el panel."
fi

log "Actualizando $APP_DIR a $target_sha"
gitapp fetch --quiet origin
gitapp checkout --force --quiet "$target_sha"
current_sha=$(gitapp rev-parse HEAD)
[ "$current_sha" = "$target_sha" ] \
    || die "El checkout quedo en $current_sha en vez de $target_sha."

# ---------------------------------------------------------------------------
# 2. Dependencias: la imagen nueva
# ---------------------------------------------------------------------------

progress deps
log "Construyendo la imagen del proyecto"
compose build

# ---------------------------------------------------------------------------
# 3. Gates, DENTRO de la imagen nueva
# ---------------------------------------------------------------------------

# Los dos gates juntos en `manage deploy_check`: migraciones versionadas y
# configuracion REAL de produccion. Corren antes de tocar la base, asi que un
# commit sin su migracion aborta aca.
progress checks
log "Gates: migraciones y configuracion"
compose run --rm --no-deps --entrypoint "" web python manage.py deploy_check

# ---------------------------------------------------------------------------
# 4. Respaldo: solo si hay migraciones pendientes
# ---------------------------------------------------------------------------

progress backup
if compose run --rm --no-deps --entrypoint "" web python manage.py migrate --check >/dev/null 2>&1; then
    log "Sin migraciones pendientes: no se respalda la base"
else
    log "Migraciones pendientes: respaldando la base antes de aplicar"
    [ -d "$DB_BACKUP_DIR" ] || install -d -m 0700 "$DB_BACKUP_DIR"
    db_dump_file="$DB_BACKUP_DIR/webcmp-$(date -u +%Y%m%dT%H%M%SZ)-${previous_sha:0:7}-to-${current_sha:0:7}.dump"
    # `-T` porque stdin no es una terminal: el dump sale por stdout, que se
    # redirige al archivo. Sin `-T`, compose intenta abrir un TTY y falla en una
    # unidad de systemd, que no tiene terminal.
    #
    # El usuario y la base salen del entorno del contenedor `db` y no de una
    # variable nueva: es la unica fuente que no se puede desincronizar del
    # compose que realmente esta corriendo.
    if ! compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' >"$db_dump_file"; then
        rm -f "$db_dump_file"
        die "El respaldo de la base fallo. NO se aplicaron migraciones."
    fi
    chmod 0600 "$db_dump_file"
    log "Respaldo: $db_dump_file"
fi

# ---------------------------------------------------------------------------
# 5. Aplicar: migraciones, grupos y estaticos
# ---------------------------------------------------------------------------

progress apply
log "Aplicando migraciones, grupos y estaticos"
compose run --rm --no-deps --entrypoint "" web python manage.py deploy_apply
migrated=1

# ---------------------------------------------------------------------------
# 6. Levantar el stack
# ---------------------------------------------------------------------------

progress restart
log "Levantando el stack"
compose up -d

# ---------------------------------------------------------------------------
# 7. Health check
# ---------------------------------------------------------------------------

progress healthcheck
log "Health check"
healthcheck || die "El sitio no respondio 2xx o 3xx en $HEALTHCHECK_URL.
Mira:
  docker compose $COMPOSE_ARGS -p $PROJECT ps
  docker compose $COMPOSE_ARGS -p $PROJECT logs --tail=50 web"

# ---------------------------------------------------------------------------
# 8. Exito: el commit que quedo sirviendo, para el panel
# ---------------------------------------------------------------------------

# Escritura atomica: el panel lee este archivo en cada visita y un archivo a
# medias haria que "hay actualizacion" parpadee sin motivo.
[ -d "$(dirname "$DEPLOYED_FILE")" ] || install -d -m 0755 "$(dirname "$DEPLOYED_FILE")"
tmp=$(mktemp "${DEPLOYED_FILE}.XXXXXX")
printf '%s\n' "$current_sha" >"$tmp"
chmod 0644 "$tmp"
mv -f "$tmp" "$DEPLOYED_FILE"

trap - EXIT
log "Desplegado ${current_sha:0:7}"
