# Helpers de las pruebas del modo contenedor (change 056). Se hace `source`
# desde run.sh.
#
# Mismo contrato que deploy/tests/lib.sh: cada `assert_*` suma a PASS o a FAIL y
# nunca aborta la corrida. Un test que no corre porque el anterior fallo es un
# test que no existe.
#
# Todo lo que estos tests tocan vive en un `mktemp -d`: el checkout real
# (/srv/webcmp), el estado del servidor (/var/lib/webcmp) y Docker no se tocan.
# `docker`, `git` y `curl` son stubs en $PATH que anotan lo que reciben.

PASS=0
FAIL=0
FAILED_NAMES=()

ok() {
    PASS=$((PASS + 1))
    printf '  ok     %s\n' "$1"
}

fail() {
    FAIL=$((FAIL + 1))
    FAILED_NAMES+=("$1")
    printf '  FALLA  %s\n' "$1"
    printf '         esperado: %s\n' "$2"
    printf '         obtenido: %s\n' "$3"
}

assert_eq() {
    if [ "$2" = "$3" ]; then
        ok "$1"
    else
        fail "$1" "$2" "$3"
    fi
}

assert_contains() {
    case "$3" in
        *"$2"*) ok "$1" ;;
        *) fail "$1" "que contenga '$2'" "$3" ;;
    esac
}

assert_not_contains() {
    case "$3" in
        *"$2"*) fail "$1" "que NO contenga '$2'" "$3" ;;
        *) ok "$1" ;;
    esac
}

assert_file() {
    if [ -f "$2" ]; then ok "$1"; else fail "$1" "que exista $2" 'no existe'; fi
}

assert_no_file() {
    if [ -e "$2" ]; then fail "$1" "que NO exista $2" 'existe'; else ok "$1"; fi
}

# --- Directorios temporales ------------------------------------------------
#
# Varios tests comparten el runner y `trap ... EXIT` solo puede tener uno: si
# cada archivo pisara la trampa, los directorios de los tests anteriores
# quedarian en /tmp. Se acumulan y los borra una sola trampa en run.sh.

SCRATCH_DIRS=()

scratch_dir() {
    local dir
    dir=$(mktemp -d)
    SCRATCH_DIRS+=("$dir")
    printf '%s\n' "$dir"
}

cleanup_scratch() {
    local dir
    for dir in "${SCRATCH_DIRS[@]}"; do
        [ -n "$dir" ] && rm -rf "$dir"
    done
}

# --- Stubs de docker, git y curl ------------------------------------------

# Los SHA de prueba, con forma valida de 40 hex. `git` y `docker` son stubs, pero
# los scripts igual validan el SHA con una expresion regular.
DT_PREVIOUS_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
DT_TARGET_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
DT_OTHER_SHA=cccccccccccccccccccccccccccccccccccccccc

dt_write_stubs() {
    local bin=$1

    # `git`: mantiene un HEAD de mentira en $STUB_HEAD y registra cada llamada.
    # Descarta las opciones globales que usa el ejecutor (-c safe.directory y
    # -C checkout), que un git real resuelve el solo.
    cat >"$bin/git" <<'GIT_STUB'
#!/usr/bin/env bash
set -u
printf 'git %s\n' "$*" >>"$STUB_LOG"

args=()
while [ $# -gt 0 ]; do
    case "$1" in
        -c | -C) shift 2 ;;
        *)
            args+=("$1")
            shift
            ;;
    esac
done
set -- ${args[@]+"${args[@]}"}

case "${1:-}" in
    status)
        [ -n "${STUB_DIRTY:-}" ] && printf ' M archivo.py\n'
        exit 0
        ;;
    fetch)
        exit 0
        ;;
    checkout)
        last=''
        for arg in "$@"; do last=$arg; done
        printf '%s\n' "$last" >"$STUB_HEAD"
        exit 0
        ;;
    rev-parse)
        cat "$STUB_HEAD"
        exit 0
        ;;
    ls-remote)
        if [ -n "${STUB_LS_REMOTE:-}" ]; then
            printf '%s\trefs/heads/main\n' "$STUB_LS_REMOTE"
        fi
        exit 0
        ;;
esac
exit 0
GIT_STUB

    # `docker`: anota la invocacion y falla donde el test lo pida. El subcomando
    # se busca en cualquier posicion porque `compose` lleva `-f` y `-p` delante.
    cat >"$bin/docker" <<'DOCKER_STUB'
#!/usr/bin/env bash
set -u
printf 'docker %s\n' "$*" >>"$STUB_LOG"
# Directorio desde el que se invoca: `-f docker-compose.yml` es relativo a el, y
# la unidad no arranca en el checkout.
printf 'cwd %s\n' "$(pwd)" >>"$STUB_LOG"
# Las variables con las que el ejecutor rearma el stack. Se anotan aparte para
# poder comprobarlas: sin ellas, `up -d` rearma el contenedor con otro uid y otro
# directorio de estado.
printf 'env HOST_UID=%s HOST_GID=%s WEBCOMP_STATE_DIR=%s\n' \
    "${HOST_UID:-}" "${HOST_GID:-}" "${WEBCOMP_STATE_DIR:-}" >>"$STUB_LOG"

sub=''
for arg in "$@"; do
    case "$arg" in
        build | run | exec | up | down | stop | ps)
            sub=$arg
            break
            ;;
    esac
done

case "$sub" in
    build)
        if [ "${STUB_FAIL_SUB:-}" = build ]; then
            printf 'build simulado fallido\n' >&2
            exit 1
        fi
        ;;
    run)
        case "$*" in
            *deploy_check*)
                if [ "${STUB_FAIL_SUB:-}" = checks ]; then
                    printf 'deploy_check simulado fallido\n' >&2
                    exit 1
                fi
                ;;
            *migrate*)
                [ "${STUB_PENDING:-0}" = 1 ] && exit 1
                ;;
            *deploy_apply*)
                if [ "${STUB_FAIL_SUB:-}" = apply ]; then
                    printf 'deploy_apply simulado fallido\n' >&2
                    exit 1
                fi
                ;;
        esac
        ;;
    exec)
        case "$*" in
            *pg_dump*)
                if [ "${STUB_PGDUMP_FAIL:-0}" = 1 ]; then
                    printf 'pg_dump simulado fallido\n' >&2
                    exit 1
                fi
                printf 'PGDUMP'
                ;;
        esac
        ;;
    up)
        if [ "${STUB_FAIL_SUB:-}" = up ]; then
            printf 'up simulado fallido\n' >&2
            exit 1
        fi
        ;;
esac
exit 0
DOCKER_STUB

    # `curl`: imprime el codigo que pide el test. El ejecutor lee stdout con
    # `-w '%{http_code}'`; el stub no interpreta flags.
    cat >"$bin/curl" <<'CURL_STUB'
#!/usr/bin/env bash
set -u
printf 'curl %s\n' "$*" >>"$STUB_LOG"
# Secuencia de codigos, uno por invocacion: es lo que prueba que el health check
# reintenta despues de un `000` y no marca el despliegue como fallido.
if [ -n "${STUB_CURL_SEQUENCE:-}" ]; then
    _count=$(cat "$STUB_LOG.count" 2>/dev/null || printf '0')
    _count=$((_count + 1))
    printf '%s' "$_count" >"$STUB_LOG.count"
    _code=$(printf '%s\n' "$STUB_CURL_SEQUENCE" | awk -v n="$_count" '{print $n}')
    printf '%s' "${_code:-200}"
    exit 0
fi
printf '%s' "${STUB_HTTP_CODE:-200}"
if [ "${STUB_CURL_RC:-0}" -ne 0 ]; then
    printf 'curl: (22) simulado\n' >&2
    exit "${STUB_CURL_RC}"
fi
exit 0
CURL_STUB

    chmod +x "$bin/git" "$bin/docker" "$bin/curl"
}

# dt_setup <dir>
#
# Arma un checkout falso con .git, un compose vacio, el directorio de estado y
# los stubs. El HEAD arranca en DT_PREVIOUS_SHA, que es el "commit que quedo
# sirviendo" antes del intento.
dt_setup() {
    local dir=$1
    mkdir -p "$dir/app/.git" "$dir/state" "$dir/stubs" "$dir/backups"
    printf '%s\n' "$DT_PREVIOUS_SHA" >"$dir/app/HEAD"
    : >"$dir/app/docker-compose.yml"
    : >"$dir/commands.log"
    dt_write_stubs "$dir/stubs"
}

# dt_run <dir> [VAR=valor ...]
#
# Corre el wrapper completo con el sandbox de `dir`. Todo lo que los scripts
# leen por defecto se apunta al sandbox: sin esto, un CONFIG real del host se
# colaria en el test. Las variables extra van al final, que es lo que `env`
# acepta, y son las que eligen el caso (STUB_DIRTY, STUB_HTTP_CODE, ...).
dt_run() {
    local dir=$1
    shift
    env \
        CONFIG="$dir/no-config.env" \
        PATH="$dir/stubs:$PATH" \
        STATE_DIR="$dir/state" \
        APP_DIR="$dir/app" \
        DEPLOY_SCRIPT="$REPO_ROOT/deploy/docker/webcmp-deploy-docker.sh" \
        REPO_URL="$dir/remote.git" \
        BRANCH_REF=refs/heads/main \
        COMPOSE_ARGS='-f docker-compose.yml' \
        PROJECT=webcmp \
        HEALTHCHECK_URL='https://localhost/' \
        HEALTHCHECK_INSECURE=0 \
        HEALTHCHECK_RETRIES=1 \
        HEALTHCHECK_INTERVAL=0 \
        DEPLOYED_FILE="$dir/deployed" \
        DB_BACKUP_DIR="$dir/backups" \
        STUB_LOG="$dir/commands.log" \
        STUB_HEAD="$dir/app/HEAD" \
        "$@" \
        bash "$REPO_ROOT/deploy/docker/webcmp-autodeploy-docker.sh" 2>&1
}

dt_commands() { cat "$1/commands.log" 2>/dev/null; }
dt_status() { cat "$1/state/deploy-status.json" 2>/dev/null; }
dt_progress() { cat "$1/state/deploy-progress.json" 2>/dev/null; }
dt_log() { cat "$1/state/deploy.log" 2>/dev/null; }
