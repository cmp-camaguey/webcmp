#!/usr/bin/env bash
#
# Instala el ejecutor del boton "Actualizar" del panel en MODO CONTENEDOR
# (change 056).
#
# Por que existe un instalador aparte: en modo systemd las unidades las instala
# `deploy/install.sh`, que es un instalador completo (pips, migraciones, .env,
# preguntas) y no se vuelve a correr en un servidor que ya sirve. El modo
# contenedor necesita las mismas piezas pero en unidades propias, porque los dos
# `.path` miran el mismo archivo de peticion y no pueden convivir.
#
# Instala tres piezas fuera del checkout, recarga systemd y habilita el `.path`.
# No toca el `.env`, la base, el compose ni el codigo: es no interactivo e
# idempotente.
#
# Uso:
#   sudo bash deploy/docker/install-docker-units.sh
#   sudo bash deploy/docker/install-docker-units.sh --help
#
# Variables: APP_DIR, STATE_DIR, STATE_GID, DEPLOYED_FILE, DB_BACKUP_DIR,
# CONFIG_FILE, UNIT_DIR, SBIN_DIR, SYSTEMCTL, DRY_RUN.
#
set -Eeuo pipefail

: "${APP_DIR:=/srv/webcmp}"
: "${STATE_DIR:=/var/lib/webcmp}"
: "${DEPLOYED_FILE:=/etc/webcmp/deployed}"
: "${DB_BACKUP_DIR:=/var/backups/webcmp}"
: "${CONFIG_FILE:=/etc/webcmp/deploy-docker.env}"
: "${UNIT_DIR:=/etc/systemd/system}"
: "${SBIN_DIR:=/usr/local/sbin}"
: "${SYSTEMCTL:=systemctl}"
: "${DRY_RUN:=0}"

# gid con el que el compose corre el contenedor `web`. `make docker-up` pasa
# HOST_GID=$(id -g) del usuario que lo invoca; este instalador corre con sudo y
# hereda ese gid en SUDO_GID. Corriendo como root directo no hay SUDO_GID y se
# usa el gid del usuario actual. STATE_GID permite forzar otro valor cuando el
# contenedor corre con un gid que no es el del operador.
if [ -z "${STATE_GID:-}" ]; then
    if [ -n "${SUDO_GID:-}" ]; then
        STATE_GID=$SUDO_GID
    else
        STATE_GID=$(id -g)
    fi
fi

# Nombres de INSTALACION. Los de origen son los del repositorio y no cambian.
AUTODEPLOY_UNIT=webcmp-docker-autodeploy
AUTODEPLOY_SCRIPT=$SBIN_DIR/webcmp-autodeploy-docker
DEPLOY_SCRIPT=$SBIN_DIR/webcmp-deploy-docker
# Unidad del modo systemd. Su `.path` mira el mismo archivo que el nuevo: si
# estuviera habilitada, habria dos ejecutores compitiendo por cada peticion.
SYSTEMD_AUTODEPLOY_UNIT=webcmp-autodeploy

REQUEST_FILE=$STATE_DIR/deploy-request

log() { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

# Una peticion en disco se dispara en el instante en que el `.path` se habilita:
# PathExists= reacciona a "el archivo esta". Habilitar con una peticion vieja
# desplegaria sin que nadie lo haya pedido ahora, asi que se aborta.
refuse_pending_request() {
    [ -e "$REQUEST_FILE" ] || return 0
    printf '\033[1;31mERROR:\033[0m Hay una peticion de despliegue sin recoger en %s.\n' \
        "$REQUEST_FILE" >&2
    printf 'Habilitar el .path ahora dispararia ese despliegue de inmediato. Si es lo
que queres, borrala y volve a correr:
  sudo rm -f %s\n' "$REQUEST_FILE" >&2
    return 1
}

# Renderiza `src` en `dest` sustituyendo pares `viejo<>nuevo`. Las rutas de
# /srv/webcmp y /var/lib/webcmp estan escritas en los unit a proposito (systemd
# no expande variables ahi), asi que un STATE_DIR o un checkout distinto
# necesitan reescribir el archivo. El reemplazo es literal, no un regex.
render_unit() {
    local src=$1 dest=$2 line out pair old new
    shift 2
    : >"$dest"
    while IFS= read -r line || [ -n "$line" ]; do
        out=$line
        for pair in "$@"; do
            old=${pair%%<>*}
            new=${pair#*<>}
            out=${out//"$old"/"$new"}
        done
        printf '%s\n' "$out" >>"$dest"
    done <"$src"
}

# Todo lo que muta el sistema pasa por aca: con DRY_RUN se imprime y no se
# ejecuta.
run() {
    if [ "$DRY_RUN" -eq 1 ]; then
        printf '  [dry-run] %s\n' "$*"
    else
        "$@"
    fi
}

# `install`, pero solo si el destino no es ya identico. Reescribir un archivo
# identico cambia su mtime sin motivo y hace que "no cambio nada" sea imposible
# de comprobar desde la salida.
#
# La comparacion es NUMERICA (`%u:%g`), no por nombre: el grupo del directorio de
# estado tiene que ser el gid con el que corre el contenedor, y ese gid puede no
# tener nombre en este host.
install_if_changed() {
    local src=$1 dest=$2 mode=$3 owner=${4:-0} group=${5:-0}
    # `10#` quita los ceros de la izquierda: se pide `0755` y `stat -c %a`
    # devuelve `755`.
    if [ -f "$dest" ] && cmp -s "$src" "$dest" \
        && [ "$(stat -c '%u:%g %a' "$dest")" = "$owner:$group $((10#$mode))" ]; then
        printf '  %s ya esta al dia (%s:%s %s)\n' "$dest" "$owner" "$group" "$((10#$mode))"
        return 0
    fi
    run install -o "$owner" -g "$group" -m "$mode" "$src" "$dest"
}

ensure_dir() {
    local dir=$1 mode=$2 owner=$3 group=$4
    if [ -d "$dir" ] && [ "$(stat -c '%u:%g %a' "$dir")" = "$owner:$group $((10#$mode))" ]; then
        printf '  %s ya esta al dia (%s:%s %s)\n' "$dir" "$owner" "$group" "$((10#$mode))"
        return 0
    fi
    run install -d -o "$owner" -g "$group" -m "$mode" "$dir"
}

# Renderiza un unit del checkout y lo instala con su modo definitivo.
install_unit() {
    local src=$1 dest=$2 tmp
    shift 2
    tmp=$(mktemp)
    render_unit "$src" "$tmp" "$@"
    install_if_changed "$tmp" "$dest" 0644
    rm -f "$tmp"
}

usage() {
    cat <<'EOF'
Instala el boton "Actualizar" del panel para el modo contenedor.

  sudo bash deploy/docker/install-docker-units.sh

Instala /usr/local/sbin/webcmp-autodeploy-docker y
/usr/local/sbin/webcmp-deploy-docker, las unidades
webcmp-docker-autodeploy.path y .service, el archivo de entorno
/etc/webcmp/deploy-docker.env (solo si no existe), recarga systemd y habilita el
.path. No toca el .env, la base, el compose ni el codigo. Idempotente: una
segunda corrida no reescribe nada.

Variables: APP_DIR, STATE_DIR, STATE_GID, DEPLOYED_FILE, DB_BACKUP_DIR,
CONFIG_FILE, UNIT_DIR, SBIN_DIR, SYSTEMCTL, DRY_RUN=1.

STATE_GID es el gid con el que corre el contenedor `web` (HOST_GID del compose).
Por defecto toma el gid de quien invoca sudo, que es lo que pasa `make docker-up`.
El directorio de estado queda 2775 root:STATE_GID: sin ese grupo el panel no
puede escribir la peticion desde el contenedor.
EOF
}

if [ "${1:-}" = '--help' ] || [ "${1:-}" = '-h' ]; then
    usage
    exit 0
fi
[ $# -eq 0 ] || die "Opcion desconocida: $1 (--help para el uso)."

# `DRY_RUN=1` se permite sin root: el modo de vista previa existe justamente para
# mirar que haria antes de correrlo, y exigir privilegios para eso obliga a
# confiar en un script que todavia no se leyo.
if [ "$DRY_RUN" -eq 0 ]; then
    [ "$(id -u)" -eq 0 ] || die "Este script necesita root: escribe en /etc y habilita unidades."
fi

# El modo systemd ya instalado gana el archivo de peticion a este. Dos `.path`
# sobre el mismo PathExists= se pisan y el boton dispara el que no es.
if [ "$DRY_RUN" -eq 0 ] \
    && "$SYSTEMCTL" is-enabled --quiet "$SYSTEMD_AUTODEPLOY_UNIT.path" 2>/dev/null; then
    die "El modo systemd ya esta instalado ($SYSTEMD_AUTODEPLOY_UNIT.path habilitado).
Los dos ejecutores miran $REQUEST_FILE: habilitar este dejaria dos compitiendo por
la misma peticion. Desinstala el otro modo primero:
  sudo systemctl disable --now $SYSTEMD_AUTODEPLOY_UNIT.path"
fi

install_docker_units() {
    local piece
    local -a pieces=(
        "$APP_DIR/deploy/docker/webcmp-deploy-docker.sh"
        "$APP_DIR/deploy/docker/webcmp-autodeploy-docker.sh"
        "$APP_DIR/deploy/docker/deploy-docker.env.example"
        "$APP_DIR/deploy/docker/units/webcmp-docker-autodeploy.path"
        "$APP_DIR/deploy/docker/units/webcmp-docker-autodeploy.service"
    )
    for piece in "${pieces[@]}"; do
        [ -f "$piece" ] \
            || die "No existe $piece. Corre el script desde el checkout (APP_DIR=$APP_DIR)."
    done

    refuse_pending_request || exit 1

    log "Boton 'Actualizar' en modo contenedor (ejecutor: root)"

    # El directorio de estado lo escribe el proceso web DENTRO del contenedor, con
    # el uid/gid que el compose pasa como HOST_UID/HOST_GID, y ademas lo escribe
    # este ejecutor como root. Por eso el modo es 2775 (setgid) y el grupo tiene
    # que ser exactamente el gid del contenedor: 2775 deja escribir al DUENO y al
    # GRUPO, no a "otros". Con root:root y un contenedor que corre como 1000:1000,
    # el panel no puede crear `deploy-request` y el boton queda muerto sin decir
    # por que.
    log 'Directorios'
    ensure_dir "$STATE_DIR" 2775 0 "$STATE_GID"
    ensure_dir "$(dirname "$DEPLOYED_FILE")" 0755 0 0
    ensure_dir "$DB_BACKUP_DIR" 0700 0 0

    log 'Ejecutores'
    # root:root en /usr/local/sbin, NUNCA dentro del checkout: ese directorio lo
    # escribe el usuario del sitio, y un script que corre como root y vive en un
    # directorio escribible por el proceso web es la escalada mas directa que
    # existe.
    install_if_changed "$APP_DIR/deploy/docker/webcmp-deploy-docker.sh" \
        "$DEPLOY_SCRIPT" 0755 0 0
    install_if_changed "$APP_DIR/deploy/docker/webcmp-autodeploy-docker.sh" \
        "$AUTODEPLOY_SCRIPT" 0755 0 0

    log 'Unidades systemd'
    install_unit "$APP_DIR/deploy/docker/units/webcmp-docker-autodeploy.path" \
        "$UNIT_DIR/$AUTODEPLOY_UNIT.path" \
        "/var/lib/webcmp<>$STATE_DIR" \
        "Unit=webcmp-docker-autodeploy.service<>Unit=$AUTODEPLOY_UNIT.service" \
        "/srv/webcmp<>$APP_DIR"
    install_unit "$APP_DIR/deploy/docker/units/webcmp-docker-autodeploy.service" \
        "$UNIT_DIR/$AUTODEPLOY_UNIT.service" \
        "/usr/local/sbin/webcmp-autodeploy-docker<>$AUTODEPLOY_SCRIPT" \
        "/srv/webcmp<>$APP_DIR"

    log 'Archivo de entorno'
    # Se copia solo si no existe: pisarlo borraria la configuracion del servidor
    # (URL del health check, ruta del compose) en cada reinstalacion. 0600 porque
    # el ejecutor corre como root y nadie mas lo necesita.
    if [ -f "$CONFIG_FILE" ]; then
        printf '  %s ya existe; no se toca\n' "$CONFIG_FILE"
    else
        run install -o root -g root -m 0600 \
            "$APP_DIR/deploy/docker/deploy-docker.env.example" "$CONFIG_FILE"
    fi

    log 'systemd'
    run "$SYSTEMCTL" daemon-reload
    # `enable --now` sobre el `.path` y no sobre el `.service`: el servicio se
    # dispara cuando aparece la peticion, no ahora.
    run "$SYSTEMCTL" enable --now "$AUTODEPLOY_UNIT.path"

    if [ "$DRY_RUN" -eq 0 ]; then
        "$SYSTEMCTL" is-active --quiet "$AUTODEPLOY_UNIT.path" \
            || die "El .path no quedo activo. Revisa: $SYSTEMCTL status $AUTODEPLOY_UNIT.path"
    fi

    log 'Listo'
    printf '  peticion:  %s\n' "$REQUEST_FILE"
    printf '  ejecutor:  %s (usuario root)\n' "$AUTODEPLOY_SCRIPT"
    printf '  entorno:   %s\n' "$CONFIG_FILE"
    printf '  estado:    %s/deploy-status.json\n' "$STATE_DIR"
    printf '  logs:      journalctl -u %s\n' "$AUTODEPLOY_UNIT"
}

install_docker_units
