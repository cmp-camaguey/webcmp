#!/usr/bin/env bash
#
# Wrapper del boton "Actualizar" del panel en MODO CONTENEDOR (change 056).
#
# Lo arranca la unidad `webcmp-docker-autodeploy.service` cuando aparece
# /var/lib/webcmp/deploy-request. Hace lo mismo que `deploy/autodeploy.sh` en el
# modo systemd —consumir la peticion, tomar el lock, resolver el commit, escribir
# estado y log— y despues llama a `webcmp-deploy-docker`, que es quien despliega.
#
# Decision que importa, igual que en systemd: el contenido de la peticion NO se
# usa como destino. El commit se resuelve aca con `git ls-remote` contra la rama
# configurada, asi que aunque el proceso web este comprometido y escriba cualquier
# cosa, lo maximo que consigue es desplegar lo que ya esta en esa rama.
#
# Estado que escribe (JSON) para que el panel lo muestre:
#   {"status": "running|ok|failed", "sha": "<sha|null>", "started_at": "<iso>", "finished_at": "<iso|null>"}
#
set -Eeuo pipefail

CONFIG=${CONFIG:-/etc/webcmp/deploy-docker.env}
# Un `source` de un archivo ausente es un error con `set -e`: la unidad tiene que
# arrancar igual, con los defaults.
#
# El archivo se lee como shell, asi que un valor con espacios sin comillas es un
# error de sintaxis que mata el script ANTES de consumir la peticion: el panel
# queda bloqueado por un archivo que ya nadie mira. Por eso el fallo se registra y
# sigue: la peticion se consume y el estado se escribe `failed` con el motivo.
config_error=''
if [ -r "$CONFIG" ]; then
    set +e
    # shellcheck disable=SC1090
    . "$CONFIG"
    config_rc=$?
    set -e
    if [ "$config_rc" -ne 0 ]; then
        config_error="El archivo de entorno $CONFIG no se pudo leer: error de sintaxis (revisa el journal de la unidad para la linea)."
    fi
fi

: "${APP_DIR:=/srv/webcmp}"
: "${REPO_URL:=https://github.com/cmp-camaguey/webcmp.git}"
: "${BRANCH_REF:=refs/heads/main}"
: "${COMPOSE_ARGS:=-f docker-compose.yml}"
: "${PROJECT:=webcmp}"
: "${STATE_DIR:=/var/lib/webcmp}"
# El ejecutor se instala al lado del wrapper (ver install-docker-units.sh en
# deploy/docker/): la ruta se deriva de la ubicacion de este script para que un
# BIN_DIR distinto no obligue a editar el archivo de entorno. Se puede forzar con
# DEPLOY_SCRIPT si alguna vez no viven juntos.
#
# El fallback con `.sh` cubre las pruebas y cualquier corrida desde el checkout:
# ahi el wrapper conserva el nombre del repositorio, mientras que el instalador
# copia los dos sin extension.
_self_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
: "${DEPLOY_SCRIPT:=$_self_dir/webcmp-deploy-docker}"
if [ ! -x "$DEPLOY_SCRIPT" ] && [ -x "$_self_dir/webcmp-deploy-docker.sh" ]; then
    DEPLOY_SCRIPT=$_self_dir/webcmp-deploy-docker.sh
fi
: "${STATUS_FILE:=$STATE_DIR/deploy-status.json}"
: "${PROGRESS_FILE:=$STATE_DIR/deploy-progress.json}"
: "${REQUEST_FILE:=$STATE_DIR/deploy-request}"
: "${LOCKFILE:=$STATE_DIR/autodeploy.lock}"
: "${DEPLOY_LOG:=$STATE_DIR/deploy.log}"
: "${DEPLOY_LOG_MAX_BYTES:=524288}"

log() {
    local line
    line="$(date -Is) autodeploy-docker: $*"
    printf '%s\n' "$line"
    # `|| true` y no mas: el log es una ayuda, no una dependencia. Un disco lleno
    # no puede tumbar el despliegue por no poder anotar que empezo.
    printf '%s\n' "$line" >>"$DEPLOY_LOG" 2>/dev/null || true
}
die() { log "ERROR: $*"; exit 1; }

# Crea el log con permisos legibles para el proceso web y lo recorta si se paso
# del tope. Corre ANTES del primer `log`: si no, ese `log` lo crearia con el umask
# de root y el panel no podria leerlo.
prepare_log() {
    if [ ! -f "$DEPLOY_LOG" ]; then
        : >>"$DEPLOY_LOG" 2>/dev/null || return 0
    fi
    chmod 0644 "$DEPLOY_LOG" 2>/dev/null || true

    local size
    size=$(wc -c <"$DEPLOY_LOG" 2>/dev/null || printf '0')
    [ "$size" -gt "$DEPLOY_LOG_MAX_BYTES" ] || return 0

    # `tail -c` y no un recorte por lineas: el tope es de bytes y la salida de un
    # build puede traer lineas largas.
    if tail -c "$((DEPLOY_LOG_MAX_BYTES / 2))" "$DEPLOY_LOG" >"$DEPLOY_LOG.tmp" 2>/dev/null; then
        mv -f "$DEPLOY_LOG.tmp" "$DEPLOY_LOG" 2>/dev/null || rm -f "$DEPLOY_LOG.tmp" 2>/dev/null
    else
        rm -f "$DEPLOY_LOG.tmp" 2>/dev/null
    fi
    chmod 0644 "$DEPLOY_LOG" 2>/dev/null || true
}

prepare_log

# Instante en que este intento empezo. Va en las TRES escrituras de estado, no
# solo en `running`: asi el panel distingue un despliegue en curso de uno que
# quedo huerfano (`RUN_STALE_SECONDS` en apps/dashboard/views/dashboard/update.py).
STARTED_AT=$(date -Is)

# Escritura atomica: el panel lee este archivo en cada visita y no puede
# encontrarse con un JSON a medias.
write_status() {
    local status=$1 sha=${2:-} tmp
    tmp=$(mktemp "${STATUS_FILE}.XXXXXX")
    printf '{"status": "%s", "sha": %s, "started_at": "%s", "finished_at": %s}\n' \
        "$status" \
        "$([ -n "$sha" ] && printf '"%s"' "$sha" || printf 'null')" \
        "$STARTED_AT" \
        "$([ "$status" = running ] && printf 'null' || printf '"%s"' "$(date -Is)")" \
        >"$tmp"
    chmod 0644 "$tmp"
    mv -f "$tmp" "$STATUS_FILE"
}

# La peticion se consume ANTES de tomar el lock, y esto es deliberado.
#
# Si se consumiera despues, un segundo disparo mientras el primero despliega
# moriria en el `flock` y dejaria el archivo en disco. Como `PathExists=` solo
# reacciona a la transicion ausente->presente, ese archivo no volveria a disparar
# nada y, con el `O_EXCL` del panel, bloquearia TODAS las peticiones siguientes
# hasta que alguien lo borrara a mano.
if [ -e "$REQUEST_FILE" ]; then
    log "Peticion recibida: $(head -c 500 "$REQUEST_FILE" 2>/dev/null | tr -d '\n')"
    rm -f "$REQUEST_FILE"
else
    log "Sin peticion en $REQUEST_FILE; se comprueba igual."
fi

# Un solo ejecutor. Si ya hay uno desplegando, la peticion se descarta: el panel
# sigue en `running` por el otro y el commit a desplegar es el mismo. Sale 0 a
# proposito: para systemd esto no es un fallo.
exec 9>"$LOCKFILE"
if ! flock -n 9; then
    log "Ya hay un ejecutor corriendo ($LOCKFILE). Peticion descartada."
    exit 0
fi

# El archivo de entorno roto se reporta DESPUES de consumir la peticion y de
# tomar el lock: el panel no puede quedar bloqueado por un archivo que ya nadie
# mira. El motivo va al log, que es lo que el panel ofrece abrir.
if [ -n "$config_error" ]; then
    if [ -d "$STATE_DIR" ]; then
        write_status failed
    fi
    die "$config_error"
fi

# Preflight: sin estas piezas el fallo real quedaria enterrado en un error de
# shell dentro del log. Se dice que falta y se termina.
[ -d "$STATE_DIR" ] \
    || die "No existe $STATE_DIR: corre deploy/docker/install-docker-units.sh."
command -v docker >/dev/null 2>&1 || die "docker no esta instalado."
command -v git >/dev/null 2>&1 || die "git no esta instalado."
command -v curl >/dev/null 2>&1 || die "curl no esta instalado."
[ -x "$DEPLOY_SCRIPT" ] \
    || die "No existe $DEPLOY_SCRIPT: corre deploy/docker/install-docker-units.sh."

# El archivo de compose tiene que existir antes de que un build falle por el
# motivo equivocado. COMPOSE_ARGS es una lista (`-f a.yml -f b.yml`), asi que se
# recorre buscando los `-f`.
compose_file_count=0
while IFS= read -r compose_file; do
    compose_file_count=$((compose_file_count + 1))
    case "$compose_file" in
        /*) [ -f "$compose_file" ] || die "No existe $compose_file (COMPOSE_ARGS)." ;;
        *) [ -f "$APP_DIR/$compose_file" ] || die "No existe $APP_DIR/$compose_file (COMPOSE_ARGS)." ;;
    esac
done < <(
    # shellcheck disable=SC2086
    set -- $COMPOSE_ARGS
    while [ $# -gt 0 ]; do
        case "$1" in
            -f | --file)
                [ $# -ge 2 ] || exit 1
                printf '%s\n' "$2"
                shift 2
                ;;
            *) shift ;;
        esac
    done
)
[ "$compose_file_count" -gt 0 ] \
    || die "COMPOSE_ARGS='$COMPOSE_ARGS' no nombra ningun archivo (-f)."

# GIT_TERMINAL_PROMPT=0: sin terminal, un pedido de credenciales colgaria la
# unidad hasta el TimeoutStartSec.
# El `|| true` no sobra: con `set -e` y `pipefail`, un `git ls-remote` que falle
# mataria el script en la asignacion, sin log y sin estado escrito.
target=$(GIT_TERMINAL_PROMPT=0 git ls-remote "$REPO_URL" "$BRANCH_REF" \
    | awk 'NR==1 {print $1}') || true
[[ "$target" =~ ^[0-9a-f]{40}$ ]] || die "No se pudo resolver $BRANCH_REF en $REPO_URL."

# El progreso del intento anterior no describe este: se borra ANTES de escribir
# `running`, o el panel abriria la barra en el ultimo paso del deploy viejo.
rm -f "$PROGRESS_FILE" 2>/dev/null || true

write_status running "$target"
log "Desplegando $target"

# El lock ya esta tomado por este proceso; el ejecutor no tiene que volver a
# pedirlo (fallaria siempre) y lo sabe por esta marca.
export DEPLOY_LOCK_HELD=1

# La salida del ejecutor va al journal Y al archivo, en vivo: `tee` divide la
# misma corriente. `PIPESTATUS[0]` y no el `pipefail` del script: lo que decide
# es el codigo del ejecutor, no el de `tee`. Un `tee` que no puede escribir no
# puede tumbar un despliegue que salio bien.
set +e
"$DEPLOY_SCRIPT" "$target" 2>&1 | tee -a "$DEPLOY_LOG"
deploy_rc=${PIPESTATUS[0]}
set -e
chmod 0644 "$DEPLOY_LOG" 2>/dev/null || true

if [ "$deploy_rc" -eq 0 ]; then
    write_status ok "$target"
    log "Despliegue OK: $target"
else
    write_status failed "$target"
    die "El despliegue fallo. Ver el log en el panel (Actualizar, 'Ver log del despliegue') o: journalctl -u webcmp-docker-autodeploy"
fi
