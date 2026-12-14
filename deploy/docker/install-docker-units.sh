#!/usr/bin/env bash
#
# Instala el ejecutor del boton "Actualizar" del panel en MODO CONTENEDOR
# (change 056).
#
# Un solo modo: unidades de systemd DE USUARIO. No necesita root, igual que
# `docker` no lo necesita para quien esta en el grupo `docker`. Todo lo que
# instala vive bajo el HOME:
#
#   ~/.local/lib/webcmp/            los dos scripts
#   ~/.config/systemd/user/         las unidades
#   ~/.config/webcmp/               deploy-docker.env (0600)
#   ~/.local/state/webcmp/          peticion, estado, progreso, log y `deployed`
#
# Un servidor sin sesion abierta usa el mismo instalador y una linea mas para que
# el gestor de usuario arranque sin login:
#
#   sudo loginctl enable-linger <usuario>
#
# Por que no hay un modo `--system`: en modo systemd las unidades las instala
# `deploy/install.sh`, que es completo (pips, migraciones, .env, preguntas) y no
# se vuelve a correr en un servidor que ya sirve. Aca no hace falta: systemd de
# usuario ya sostiene el mecanismo, y un segundo modo con root solo agregaria un
# camino que hoy no se puede probar en un host. Si el dia de manana hiciera falta
# desde el arranque, sin depender de linger, esa es la pieza a agregar.
#
# Uso:
#   bash deploy/docker/install-docker-units.sh              # instalar
#   DRY_RUN=1 bash deploy/docker/install-docker-units.sh   # ver sin tocar nada
#   bash deploy/docker/install-docker-units.sh --help
#
# Variables: APP_DIR, STATE_DIR, STATE_GID, DB_BACKUP_DIR, CONFIG_FILE, UNIT_DIR,
# BIN_DIR, DRY_RUN.
#
set -Eeuo pipefail

case "${1:-}" in
    '') ;;
    -h | --help)
        sed -n '2,30p' "$0" | sed 's/^# \{0,1\}//'
        exit 0
        ;;
    *) printf 'ERROR: opcion desconocida: %s (--help para el uso).\n' "$1" >&2; exit 1 ;;
esac

: "${DRY_RUN:=0}"
: "${APP_DIR:=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
: "${STATE_DIR:=$HOME/.local/state/webcmp}"
: "${DB_BACKUP_DIR:=$STATE_DIR/backups}"
: "${CONFIG_FILE:=$HOME/.config/webcmp/deploy-docker.env}"
: "${UNIT_DIR:=$HOME/.config/systemd/user}"
: "${BIN_DIR:=$HOME/.local/lib/webcmp}"

OWNER_UID=$(id -u)
OWNER_GID=$(id -g)
: "${STATE_GID:=$OWNER_GID}"

# Nombres de INSTALACION. Los de origen son los del repositorio y no cambian.
AUTODEPLOY_UNIT=webcmp-docker-autodeploy
AUTODEPLOY_SCRIPT=$BIN_DIR/webcmp-autodeploy-docker
DEPLOY_SCRIPT=$BIN_DIR/webcmp-deploy-docker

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
  rm -f %s\n' "$REQUEST_FILE" >&2
    return 1
}

# Renderiza `src` en `dest` sustituyendo pares `viejo<>nuevo`. Las rutas estan
# escritas en los unit a proposito (systemd no expande variables ahi), asi que un
# STATE_DIR o un checkout distinto necesitan reescribir el archivo. El reemplazo
# es literal, no un regex.
render_file() {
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

# Todo lo que muta el HOME pasa por aca: con DRY_RUN se imprime y no se ejecuta.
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
install_if_changed() {
    local src=$1 dest=$2 mode=$3
    # `10#` quita los ceros de la izquierda: se pide `0755` y `stat -c %a`
    # devuelve `755`.
    if [ -f "$dest" ] && cmp -s "$src" "$dest" \
        && [ "$(stat -c '%u:%g %a' "$dest")" = "$OWNER_UID:$OWNER_GID $((10#$mode))" ]; then
        printf '  %s ya esta al dia\n' "$dest"
        return 0
    fi
    run install -o "$OWNER_UID" -g "$OWNER_GID" -m "$mode" "$src" "$dest"
}

ensure_dir() {
    local dir=$1 mode=$2
    if [ -d "$dir" ] && [ "$(stat -c '%u:%g %a' "$dir")" = "$OWNER_UID:$OWNER_GID $((10#$mode))" ]; then
        printf '  %s ya esta al dia\n' "$dir"
        return 0
    fi
    run install -d -o "$OWNER_UID" -g "$OWNER_GID" -m "$mode" "$dir"
}

# Renderiza un unit del checkout y lo instala. Un unit de usuario necesita tres
# ajustes que no son cosmeticos:
#   - sin `User=`/`Group=`: una unidad de usuario corre con ese usuario y systemd
#     rechaza el cambio de identidad.
#   - sin `network-online.target`: el gestor de usuario no tiene ese target y un
#     `Wants=` hacia algo inexistente nunca se satisface.
#   - `WantedBy=default.target` en vez de `multi-user.target`, que tampoco existe
#     ahi: sin esto el `enable` deja un symlink a una unidad inexistente y el
#     `.path` no arranca al iniciar sesion.
install_unit() {
    local src=$1 dest=$2 tmp
    shift 2
    tmp=$(mktemp)
    render_file "$src" "$tmp" "$@"
    grep -Ev '^(User|Group)=|network-online\.target|^WantedBy=multi-user\.target$' \
        "$tmp" >"$tmp.user" || true
    if grep -q '^\[Install\]' "$tmp.user" && ! grep -q '^WantedBy=' "$tmp.user"; then
        printf 'WantedBy=default.target\n' >>"$tmp.user"
    fi
    install_if_changed "$tmp.user" "$dest" 0644
    rm -f "$tmp" "$tmp.user"
}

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
            || die "No existe $piece. Corre el script desde el checkout."
    done

    refuse_pending_request || exit 1

    log "Boton 'Actualizar' en modo contenedor"

    log 'Directorios'
    # 0700: el proceso web del contenedor corre con este mismo uid, asi que alcanza
    # el dueno y no hace falta compartir con un grupo.
    ensure_dir "$STATE_DIR" 0700
    ensure_dir "$DB_BACKUP_DIR" 0700
    ensure_dir "$BIN_DIR" 0755
    ensure_dir "$UNIT_DIR" 0755
    ensure_dir "$(dirname "$CONFIG_FILE")" 0755

    log 'Ejecutores'
    # Fuera del checkout para que sobrevivan a un `git clean` del arbol de trabajo
    # y para que la unidad tenga una ruta estable.
    install_if_changed "$APP_DIR/deploy/docker/webcmp-deploy-docker.sh" \
        "$DEPLOY_SCRIPT" 0755
    install_if_changed "$APP_DIR/deploy/docker/webcmp-autodeploy-docker.sh" \
        "$AUTODEPLOY_SCRIPT" 0755

    log 'Unidades systemd'
    install_unit "$APP_DIR/deploy/docker/units/webcmp-docker-autodeploy.path" \
        "$UNIT_DIR/$AUTODEPLOY_UNIT.path" \
        "/var/lib/webcmp<>$STATE_DIR" \
        "Unit=webcmp-docker-autodeploy.service<>Unit=$AUTODEPLOY_UNIT.service" \
        "/srv/webcmp<>$APP_DIR"
    install_unit "$APP_DIR/deploy/docker/units/webcmp-docker-autodeploy.service" \
        "$UNIT_DIR/$AUTODEPLOY_UNIT.service" \
        "/usr/local/sbin/webcmp-autodeploy-docker<>$AUTODEPLOY_SCRIPT" \
        "/srv/webcmp<>$APP_DIR" \
        "Environment=CONFIG=/etc/webcmp/deploy-docker.env<>Environment=CONFIG=$CONFIG_FILE"

    log 'Archivo de entorno'
    # Se crea solo si no existe: pisarlo borraria la configuracion del servidor
    # (URL del health check, ruta del compose) en cada reinstalacion. 0600 porque
    # solo lo lee el ejecutor.
    #
    # Las tres rutas se renderizan a las reales: los scripts y el ejemplo tienen
    # defaults de servidor (`/srv/webcmp`, `/var/lib/webcmp`,
    # `/var/backups/webcmp`) y aca todo vive bajo el HOME. Sin esta sustitucion
    # el ejecutor leería el checkout o el respaldo de produccion.
    if [ -f "$CONFIG_FILE" ]; then
        printf '  %s ya existe; no se toca\n' "$CONFIG_FILE"
    else
        tmp_env=$(mktemp)
        render_file "$APP_DIR/deploy/docker/deploy-docker.env.example" "$tmp_env" \
            "STATE_DIR=/var/lib/webcmp<>STATE_DIR=$STATE_DIR" \
            "APP_DIR=/srv/webcmp<>APP_DIR=$APP_DIR" \
            "DB_BACKUP_DIR=/var/backups/webcmp<>DB_BACKUP_DIR=$DB_BACKUP_DIR"
        run install -o "$OWNER_UID" -g "$OWNER_GID" -m 0600 "$tmp_env" "$CONFIG_FILE"
        rm -f "$tmp_env"
    fi

    log 'systemd'
    run systemctl --user daemon-reload
    # `enable --now` sobre el `.path` y no sobre el `.service`: el servicio se
    # dispara cuando aparece la peticion, no ahora.
    run systemctl --user enable --now "$AUTODEPLOY_UNIT.path"

    if [ "$DRY_RUN" -eq 0 ]; then
        systemctl --user is-active --quiet "$AUTODEPLOY_UNIT.path" \
            || die "El .path no quedo activo. Revisa: systemctl --user status $AUTODEPLOY_UNIT.path"
    fi

    log 'Listo'
    printf '  peticion:  %s\n' "$REQUEST_FILE"
    printf '  ejecutor:  %s\n' "$AUTODEPLOY_SCRIPT"
    printf '  entorno:   %s\n' "$CONFIG_FILE"
    printf '  estado:    %s/deploy-status.json\n' "$STATE_DIR"
    printf '  logs:      journalctl --user -u %s\n' "$AUTODEPLOY_UNIT"
    printf '\n  Las unidades de usuario corren mientras la sesion esta abierta.\n'
    printf '  En un servidor, para que corran sin login:\n'
    printf '    sudo loginctl enable-linger %s\n' "$(id -un)"
}

install_docker_units
