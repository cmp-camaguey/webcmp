#!/usr/bin/env bash
# Despliegue de webcmp en el servidor de produccion.
#
# Se ejecuta EN el servidor, como root, y es la fuente unica de verdad del
# procedimiento. Lo invoca el boton "Actualizar" del panel (como el usuario
# `deploy`, via sudo); el operador tambien puede correrlo a mano por consola
# cuando hay que volver atras sin pasar por un PR. No necesita SSH entrante.
#
#   sudo /usr/local/sbin/webcmp-deploy <commit-sha> [ref-de-respaldo]
#   sudo /usr/local/sbin/webcmp-deploy --configure   # (re)escribe /etc/webcmp/deploy.env
#   sudo /usr/local/sbin/webcmp-deploy --check        # valida la config, no despliega
#   sudo /usr/local/sbin/webcmp-deploy --backup       # respaldo de la base (timer diario)
#   sudo /usr/local/sbin/webcmp-deploy --backup-manual # respaldo pedido desde el panel
#   sudo /usr/local/sbin/webcmp-deploy --backup-list   # refresca el manifiesto del panel
#   sudo /usr/local/sbin/webcmp-deploy --download-request # prepara descarga pedida por el panel
#   sudo /usr/local/sbin/webcmp-deploy --restore-request # restaura el dump pedido por el panel
#   sudo /usr/local/sbin/webcmp-deploy --restore <dump>  # restaura un dump a mano
#
# Que hace, en este orden (el orden ES la garantia):
#   1. lock, para que dos despliegues no se pisen
#   2. git checkout del SHA exacto
#   3. uv pip install --exact requirements/prod.txt
#   4. gate 1: makemigrations --check (el modelo cambio y no hay migracion)
#   5. gate 2: check --deploy con la configuracion REAL de produccion
#   6. respaldo de la base SI hay migraciones pendientes (pg_dump --format=custom).
#      Si el respaldo falla, el deploy aborta: una migracion destructiva sin dump
#      no tiene vuelta atras.
#   7. migrate  (antes de que el codigo nuevo atienda requests), y los grupos de
#      rol que dependen de los permisos recien creados
#   8. collectstatic (antes de que el codigo nuevo sirva HTML que los referencia)
#   9. restart de webcmp y webcmp-huey (reload NO sirve: ver nota de Gunicorn)
#  10. health check contra el reverse proxy que corresponda (ver HEALTHCHECK_*)
#
# Si algo falla despues del punto 7, se revierte el codigo y se reinicia. La
# base de datos NO se revierte sola: Django no genera migraciones inversas y una
# operacion destructiva (DROP COLUMN) no tiene hacia atras. El script lo dice por
# pantalla y nombra el respaldo que tomo antes de migrar.
#
# INSTALACION (una vez, y de ahi en adelante el archivo vive FUERA del checkout):
#   sudo install -o root -g root -m 0755 deploy/deploy.sh /usr/local/sbin/webcmp-deploy
#
# Fuera del checkout a proposito: este script corre como root y el checkout es
# escribible por el usuario de servicio. Si el script se ejecutara desde
# /srv/webcmp/deploy/deploy.sh con sudo, bastaria editar el archivo para obtener
# root: es una escalada de privilegios trivial. En /usr/local/sbin, propiedad de
# root, ninguno de los dos usuarios puede escribirlo.

set -Eeuo pipefail

readonly LOCKFILE=/var/lock/webcmp-deploy.lock
readonly CONFIG=/etc/webcmp/deploy.env
# Commit que quedo sirviendo, para el panel (change 025-update-web-deploy).
# Lo escribe este script y no el panel: el proceso web no puede saber con
# certeza que commit se aplico, solo lo sabe el que lo aplico.
readonly DEPLOYED_STATE=/etc/webcmp/deployed
# En que paso va el despliegue, para la barra de progreso del panel. Vive en el
# mismo directorio que la peticion y el estado del ejecutor (2775 deploy:webcmp),
# asi que el proceso web solo tiene que leerlo.
readonly PROGRESS_FILE=${PROGRESS_FILE:-/var/lib/webcmp/deploy-progress.json}

log() { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mAVISO:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

usage() { sed -n '2,/^$/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0; }

# TODO git corre como DEPLOY_USER, nunca como root.
#
# El checkout es de webcmp y este script corre como root. Git >= 2.35.2 se niega a
# trabajar sobre un repo de otro usuario ("detected dubious ownership") por una
# buena razon: un repo escribible por otro usuario puede tener un .git/config que
# ejecute comandos. El sintoma es un "fatal: dubious ownership" en el primer
# `git rev-parse`, antes de tocar nada.
#
# Correr git con el dueno del checkout es lo que pedia el bug de entrada. La
# alternativa, agregar /srv/webcmp a safe.directory de root, teaches a root a
# confiar en un repo que webcmp controla: lo mismo que hace el check, pero
# permanente y global.
gitapp() {
    sudo -u "$DEPLOY_USER" git -C "$APP_DIR" "$@"
}

# >>> TEST-BLOCK: deploy-progress
# Publica en que paso va el despliegue, para la barra del panel.
#
# El archivo lleva SOLO la clave del paso: la etiqueta y el porcentaje los pone
# el panel desde una tabla cerrada (apps/dashboard/views/dashboard/update.py).
# Asi este archivo, escrito por root y leido por el proceso web, no es un canal
# de texto hacia el navegador del administrador.
#
# Best-effort y silencioso a proposito: corre en cada seccion del deploy y un
# servidor sin el andamiaje del boton (o un deploy a mano en un host de pruebas)
# no puede abortar por un adorno. Con `set -e`, un fallo aca mataria un
# despliegue que estaba funcionando, asi que NUNCA devuelve != 0.
#
# Escritura atomica por la misma razon que el estado del ejecutor: el panel lee
# este archivo cada dos segundos y no puede encontrarse un JSON a medias.
progress() {
    local step=$1 tmp
    [ -n "$step" ] || return 0
    [ -d "$(dirname "$PROGRESS_FILE")" ] || return 0
    tmp=$(mktemp "${PROGRESS_FILE}.XXXXXX" 2>/dev/null) || return 0
    if printf '{"step": "%s", "updated_at": "%s"}\n' "$step" "$(date -Is)" \
        >"$tmp" 2>/dev/null; then
        chmod 0644 "$tmp" 2>/dev/null || true
        mv -f "$tmp" "$PROGRESS_FILE" 2>/dev/null || rm -f "$tmp" 2>/dev/null || true
    else
        rm -f "$tmp" 2>/dev/null || true
    fi
    return 0
}
# <<< TEST-BLOCK: deploy-progress

# --------------------------------------------------------------------------
# Modos: deploy (por defecto, el camino de CI) | --configure | --check | --backup
#         | --backup-manual | --backup-list | --download-request | --restore | --restore-request
# --------------------------------------------------------------------------
#
# Se resuelve ANTES de sourcear la config y antes de todo preflight, y por una
# razon que no es de estilo: los modos --configure y --check tienen que poder
# correr sobre una configuracion INCOMPLETA. Un deploy que valida su propia
# configuracion antes de dejar arreglarla deja al operador sin salida: si
# --check exigiera que el venv exista, no habria forma de preparar el servidor
# desde cero con este script.
#
# `shift` despues de cada opcion es lo que mantiene intacto el contrato de
# argumentos que el workflow ya depende: `webcmp-deploy <sha> [ref-de-respaldo]`.
MODE=deploy
BACKUP_KIND=scheduled
RESTORE_FILE=''
while [ $# -gt 0 ]; do
    case "$1" in
        -h|--help)     usage ;;
        --configure)   MODE=configure; shift; break ;;
        --check)       MODE=check; shift; break ;;
        --backup)      MODE=backup; BACKUP_KIND=scheduled; shift; break ;;
        --backup-manual) MODE=backup; BACKUP_KIND=manual; shift; break ;;
        --backup-list) MODE=backup-list; shift; break ;;
        --download-request) MODE=download-request; shift; break ;;
        --restore)
            MODE=restore
            shift
            RESTORE_FILE=${1:-}
            [ -n "$RESTORE_FILE" ] || die "Uso: $0 --restore <archivo.dump>"
            shift
            break
            ;;
        --restore-request) MODE=restore-request; shift; break ;;
        *)             break ;;
    esac
done

[ "$(id -u)" -eq 0 ] || die "Este script necesita root (systemctl, systemd-run, $CONFIG)."

# --------------------------------------------------------------------------
# Preguntas
# --------------------------------------------------------------------------
#
# Las prompts viven DUPLICADAS en install.sh y no se comparten por `source`, y
# la duplicacion es deliberada. install.sh esta en el checkout, y el checkout es
# exactamente lo que este script actualiza con `git checkout --force`: sourcear
# el instalador desde aca ejecutaria, como root, codigo recien bajadod de un
# push. El instalador es la fuente de prompts, pero no puede ser una dependencia
# de tiempo de ejecucion del deploy.
#
# Reglas de las tres funciones, iguales en ambos scripts:
#   - contestar vacio = conservar el default
#   - la validacion vive en una funcion aparte, para que el mensaje de error
#     pueda ser especifico del campo en vez de "entrada invalida"
#   - reintentos acotados y despues die: un bucle infinito de repregunta en un
#     deploy SSH deja al workflow colgado hasta que vence su timeout
MAX_PROMPT_TRIES=3

valid_hostname() {
    # Un `server_name` de Nginx o un ALLOWED_HOSTS con espacios, dos puntos o
    # barras convierte el health check en algo que no se puede parsear y el
    # `source` de deploy.env en algo que puede inyectar codigo. Se acota aca,
    # una vez, en vez de confiar en que el operador no escriba eso.
    [ -n "$1" ] || return 1
    case "$1" in
        *[!a-zA-Z0-9.-]*) return 1 ;;
        -* | .* | *..*) return 1 ;;
    esac
    printf '%s' "$1" | grep -Eq '^[a-zA-Z0-9]([a-zA-Z0-9.-]*[a-zA-Z0-9])?$'
}

valid_abs_path() {
    [ -n "$1" ] || return 1
    case "$1" in
        /*) ;;
        *) return 1 ;;
    esac
    case "$1" in
        *[[:space:]]* | *'"'* | *"'"* | *'$'* | *'`'*) return 1 ;;
    esac
    return 0
}

valid_url() {
    # Solo esquema http/https y un host no vacio. La validacion REAL (que curl
    # pueda usarlo) la hace el health check; esta es la que evita que un valor
    # con espacio o sin esquema llegue a curl y produzca un error que no dice
    # "tu HEALTHCHECK_URL esta mal".
    local value=$1 rest
    case "$value" in
        http://* | https://*) ;;
        *) return 1 ;;
    esac
    case "$value" in
        *[[:space:]]* | *'"'* | *'$'* | *'`'*) return 1 ;;
    esac
    rest=${value#*://}
    [ -n "${rest%%/*}" ]
}

valid_socket_path() {
    valid_abs_path "$1"
}

# Formato de `curl --resolve`: host:port:ip, o la palabra `none` para decir
# "sal por DNS de verdad". Un valor mal formado aqui no lo detecta curl con un
# error util: `--resolve` se parsea al abrir la conexion y un valor raro produce
# un fallo de red que se lee como "el sitio esta caido".
valid_resolve() {
    [ "$1" = none ] && return 0
    printf '%s' "$1" | grep -Eq '^[a-zA-Z0-9*._-]+:[0-9]{1,5}:[0-9a-fA-F.:*]+$'
}

valid_unit_name() {
    [ -n "$1" ] || return 1
    case "$1" in
        *[!a-zA-Z0-9._@-]*) return 1 ;;
    esac
    return 0
}

# ask <NOMBRE_VAR> <default> <pregunta> [validador]
#
# Devuelve el valor por stdout y escribe TODO lo demas en stderr. La separacion
# no es cosmetica: el llamador hace `X=$(ask ...)`, asi que cualquier texto por
# stdout que no sea la respuesta terminaria dentro del valor, y un "[dry-run]"
# impreso a stdout se comeria el dominio.
ask() {
    local var_name=$1 default=$2 question=$3 validator=${4:-}
    local answer='' tries=0
    while :; do
        printf '%s [%s]: ' "$question" "$default" >&2
        IFS= read -r answer || die "EOF leyendo la respuesta de $var_name."
        answer=${answer:-$default}
        if [ -z "$validator" ] || "$validator" "$answer" >/dev/null 2>&1; then
            printf '%s' "$answer"
            return 0
        fi
        tries=$((tries + 1))
        printf '  Valor invalido para %s.\n' "$var_name" >&2
        if [ "$tries" -ge "$MAX_PROMPT_TRIES" ]; then
            printf '  %s intentos agotados.\n' "$MAX_PROMPT_TRIES" >&2
            return 1
        fi
        printf '  Reintentos restantes: %s\n' "$((MAX_PROMPT_TRIES - tries))" >&2
    done
}

# ask_yes_no <default si|no> <pregunta>
#
# Acepta s/si/yes/y, n/no. El default se imprime explicito para que una
# respuesta vacia sea una decision y no un descuido del operador.
#
# Reintentos ACOTADOS, y una respuesta que no sea si/no NO se asume como el
# default: un `--configure` que reescriba /etc/webcmp/deploy.env porque alguien
# escribio "dale" en vez de "si" falla en silencio, y el deploy que sigue
# despues usa una config que nadie eligio.
ask_yes_no() {
    local default=$1 question=$2 answer='' other tries=0
    other=$([ "$default" = si ] && echo no || echo si)
    while :; do
        printf '%s [%s/%s] (vacio = %s): ' "$question" "$default" "$other" "$default" >&2
        IFS= read -r answer || die "EOF leyendo la respuesta."
        answer=${answer:-$default}
        case "$answer" in
            s | S | si | SI | yes | y | Y) return 0 ;;
            n | N | no | NO) return 1 ;;
        esac
        tries=$((tries + 1))
        printf '  Se entiende si/no.\n' >&2
        if [ "$tries" -ge "$MAX_PROMPT_TRIES" ]; then
            printf '  %s intentos agotados: no se escribe nada.\n' "$MAX_PROMPT_TRIES" >&2
            return 1
        fi
    done
}

# --------------------------------------------------------------------------
# Escritura de archivos KEY=VALUE
# --------------------------------------------------------------------------
#
# El valor viaja por el ENTORNO y no por `-v` de awk a proposito: awk procesa
# escapes en el valor de `-v`, asi que una contrasena con `\n`, `\t` o `\1`
# llegaria al archivo como dos caracteres. Por ENVIRON el valor sale literal,
# que es lo unico aceptable para un archivo que contiene contrasenas.
env_set() {
    local file=$1 key=$2 value=$3 tmp
    [ -f "$file" ] || : > "$file"
    tmp=$(mktemp)
    EV_KEY=$key EV_VALUE=$value awk '
        BEGIN { key = ENVIRON["EV_KEY"]; value = ENVIRON["EV_VALUE"]; seen = 0 }
        index($0, key "=") == 1 { print key "=" value; seen = 1; next }
        { print }
        END { if (!seen) print key "=" value }
    ' "$file" > "$tmp" || { rm -f "$tmp"; return 1; }
    cat "$tmp" > "$file"
    rm -f "$tmp"
}

# --------------------------------------------------------------------------
# Configuracion
# --------------------------------------------------------------------------

# OJO: en modo --configure NO se exige que el archivo exista, porque este modo
# existe justamente para CREARLO. El guard de mas abajo mataba el flag en un host
# limpio con `No existe /etc/webcmp/deploy.env`, 167 lineas antes de llegar a la
# funcion que si sabe escribirlo (`configure_deploy_env`, con su `[ ! -f ]`).
# Los prompts de esa funcion leen $APP_DIR, $PUBLIC_HOSTNAME y las HEALTHCHECK_*,
# asi que sin `source` tienen que venir de los defaults de mas abajo, que en un
# host recien instalado son los mismos valores que install.sh escribe.
if [ "$MODE" != configure ]; then
    [ -r "$CONFIG" ] || die "No existe $CONFIG (root, 600). Vease deploy/README-deploy.md."
    # shellcheck disable=SC1090
    source "$CONFIG"
fi

# Se captura ESTA DEFINIDA antes de aplicar los defaults, y no por estilo.
# `${VAR:=}` no distingue "la clave no esta en deploy.env" de "la clave esta con
# un valor vacio a proposito", y para HEALTHCHECK_RESOLVE la diferencia es
# exactamente la que decide si el health check entra a 127.0.0.1 con SNI o sale
# por DNS de verdad. Con `${VAR+x}` si se distingue, y el default de abajo solo
# aplica al primer caso.
HEALTHCHECK_URL_DEFINED=${HEALTHCHECK_URL+si}
HEALTHCHECK_RESOLVE_DEFINED=${HEALTHCHECK_RESOLVE+si}

: "${APP_DIR:=/srv/webcmp}"
: "${DEPLOY_USER:=webcmp}"
: "${GUNICORN_UNIT:=webcmp}"
: "${HUEY_UNIT:=webcmp-huey}"
# Unidades del andamiaje del panel. Este script no las instala (ver
# `missing_units`), pero necesita sus nombres para comprobar que esten: install.sh
# los renderiza desde estas mismas variables, asi que un nombre cambiado en
# deploy.env tiene que llegar a la comprobacion o se reporta un faltante falso.
: "${AUTODEPLOY_UNIT:=webcmp-autodeploy}"
: "${APPLY_UNIT:=webcmp-apply}"
# Estado del boton "Aplicar cambios". Este script no lo instala, pero si deja la
# unidad vigilando: si el deploy no la habilita, el boton escribe su peticion en
# un directorio que nadie mira y el operador no ve nada.
: "${APPLY_STATE_DIR:=/var/lib/webcmp}"
APPLY_REQUEST_FILE=$APPLY_STATE_DIR/apply-request
# Variables solo para las pruebas, que no pueden escribir en /etc/systemd ni
# tocar los servicios de la maquina donde corren.
: "${SYSTEMD_UNIT_DIR:=/etc/systemd/system}"
: "${SYSTEMCTL:=systemctl}"
: "${ENCRYPTION_ENV:=/etc/webcmp/encryption.env}"
: "${PYTHON:=$APP_DIR/.venv/bin/python}"
# `uv` instala y poda el venv; vive fuera de el a proposito. La poda
# (`--exact`) borra lo que no este en requirements, y una herramienta instalada
# adentro seria lo primero en caer. `install.sh` provee este binario.
: "${UV:=/opt/webcmp-uv/bin/uv}"
# El venv que se sincroniza. Va aparte de `UV` porque uno es la herramienta y el
# otro el objetivo; `--python` siempre explicito, aunque el binario viva cerca
# del venv de la app.
: "${UV_PYTHON:=$PYTHON}"
# Si `PIP` quedo en un deploy.env viejo, se ignora: la instalacion corre con uv.
# Avisar en vez de fallar evita romper un deploy por una linea de configuracion
# que ya no tiene efecto, pero el operador se entera de que no se esta usando.
if [ -n "${PIP:-}" ]; then
    warn "PIP esta definido en la configuracion y ya no se usa: la instalacion corre con uv. Usa UV=/ruta/a/uv si necesitas otro binario."
fi
: "${PUBLIC_HOSTNAME:=www.meteocamaguey.cu}"
# Modo de proxy declarado por el instalador. NO decide nada en este script: el
# health check se despacha por las claves HEALTHCHECK_* de mas abajo. Se guarda
# porque es el dato que hace falta para explicar un deploy bloqueado ("no hay
# TLS porque el proxy es externo", no "el certificado esta vencido").
: "${PROXY_MODE:=}"
# Destino del health check. Vacio = comportamiento historico: 443 en 127.0.0.1
# con el SNI y el Host correctos. Ver la seccion 8 para el por que de cada clave.
: "${HEALTHCHECK_URL:=}"
# `--resolve host:port:ip`. Con HEALTHCHECK_URL vacio se usa
# "$PUBLIC_HOSTNAME:443:127.0.0.1", que es el default de siempre; con URL puesta
# y esta vacia, el health check sale por DNS de verdad.
: "${HEALTHCHECK_RESOLVE:=}"
# `curl --unix-socket`. Ya no lo usa el instalador: con proxy externo el health
# check atraviesa el Nginx local por HTTP y con nginx-local atraviesa TLS. La
# clave se conserva porque deploy.env es un archivo que el operador puede editar
# a mano, y una instalacion vieja que la tenga escrita sigue funcionando.
: "${HEALTHCHECK_UNIX_SOCKET:=}"
# Cabecera `Host:` explicita. Necesaria con socket unix: curl pone `localhost` y
# Django responde DisallowedHost, que el health check leeria como un sitio caido.
: "${HEALTHCHECK_HOST_HEADER:=}"
# Solo para servidores de prueba con certificado autofirmado. Vacio (lo normal) =
# el health check verifica el TLS de verdad. Ponerlo en produccion anula la
# unica comprobacion que detecta un certificado vencido o ajeno.
: "${HEALTHCHECK_INSECURE:=}"
# Cache de uv. Sin esto no hay ninguno: `webcmp` es una cuenta de sistema sin
# home, uv no encuentra donde escribir ~/.cache y cada deploy re-descarga las
# ruedas desde PyPI, lo que multiplica el tiempo del deploy y convierte cada
# corte de red en un deploy fallido. Todas las versiones van pinadas con `==`,
# asi que un cache no puede servir un artefacto equivocado.
: "${UV_CACHE_DIR:=/var/cache/webcmp-uv}"
# Cache de config de Matplotlib. Mismo motivo que el de pip: sin un directorio
# escribible, cada import regenera el indice de fuentes y escupe un WARNING que
# tapa el resto del log. Lo declara tambien webcmp.service.
: "${MPLCONFIGDIR:=$APP_DIR/.cache/matplotlib}"
# Respaldo de la base antes de aplicar migraciones pendientes. El deploy corre
# sin nadie mirando (boton del panel) y Django no revierte esquema: si una
# migracion destructiva llega a main, el dump es la unica vuelta atras.
: "${DB_BACKUP_DIR:=/var/backups/webcmp/db}"
: "${DB_BACKUP_KEEP:=10}"
# Nombre de la unidad que corre el respaldo diario. La instala
# `install-backup-units.sh` (o `install.sh`) y `--check` la busca con este nombre:
# una unidad instalada con otro nombre deja el respaldo sin correr y sin error.
: "${BACKUP_TIMER:=webcmp-backup}"
# Panel de respaldo/restauracion (change 040/041). Los archivos viven en
# /var/lib/webcmp, el mismo directorio que ya comparten deploy y apply. El
# ejecutor root los escribe; el proceso web solo lee el manifiesto y el estado,
# y escribe las peticiones.
: "${DB_BACKUP_MANIFEST_FILE:=/var/lib/webcmp/backup-manifest.json}"
: "${DB_BACKUP_STATUS_FILE:=/var/lib/webcmp/backup-status.json}"
: "${DB_BACKUP_REQUEST_FILE:=/var/lib/webcmp/backup-request}"
: "${DB_RESTORE_REQUEST_FILE:=/var/lib/webcmp/restore-request}"
: "${DB_DOWNLOAD_REQUEST_FILE:=/var/lib/webcmp/download-request}"
: "${DB_DOWNLOAD_STATUS_FILE:=/var/lib/webcmp/download-status.json}"
: "${DB_DOWNLOAD_STAGING_DIR:=/var/lib/webcmp/downloads}"
: "${DB_UPLOAD_STAGING_DIR:=/var/lib/webcmp/uploads}"
: "${DB_DOWNLOAD_TTL_SECONDS:=1800}"

readonly APP_DIR DEPLOY_USER GUNICORN_UNIT HUEY_UNIT ENCRYPTION_ENV PYTHON
readonly UV UV_PYTHON
readonly PUBLIC_HOSTNAME PROXY_MODE HEALTHCHECK_URL HEALTHCHECK_RESOLVE
readonly HEALTHCHECK_UNIX_SOCKET HEALTHCHECK_HOST_HEADER HEALTHCHECK_INSECURE
readonly HEALTHCHECK_URL_DEFINED HEALTHCHECK_RESOLVE_DEFINED
readonly UV_CACHE_DIR MPLCONFIGDIR
readonly DB_BACKUP_DIR DB_BACKUP_KEEP BACKUP_TIMER
readonly DB_BACKUP_MANIFEST_FILE DB_BACKUP_STATUS_FILE
readonly DB_BACKUP_REQUEST_FILE DB_RESTORE_REQUEST_FILE
readonly DB_DOWNLOAD_REQUEST_FILE DB_DOWNLOAD_STATUS_FILE
readonly DB_DOWNLOAD_STAGING_DIR DB_UPLOAD_STAGING_DIR DB_DOWNLOAD_TTL_SECONDS
# El array de pip se fue con la migracion a uv: ahora es un binario suelto, no
# un comando de dos palabras.

# --------------------------------------------------------------------------
# Panel de respaldo/restauracion: archivos de estado y manifiesto (change 040)
# --------------------------------------------------------------------------
#
# Viven aca, antes del lock, y no junto a `db_dump`, porque el rechazo por lock
# de una restauracion tambien tiene que dejar un estado legible. Una funcion
# definida despues del lock no existe en ese punto.
#
# El manifiesto y el estado los escribe root y los lee el proceso web: no
# llevan datos de la base ni credenciales, solo nombres, tamanos y fechas.

# >>> TEST-BLOCK: db-json
json_escape() {
    # Lo minimo para un string JSON: barra invertida y comilla. El nombre de un
    # dump no las lleva, pero `requested_by` viene de un archivo que escribe el
    # proceso web y no se confia en su forma.
    printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'
}
# <<< TEST-BLOCK: db-json

# >>> TEST-BLOCK: db-status
DB_OP_STARTED_AT=''
REQUESTED_BY=''

write_db_status() {
    local kind=$1 status=$2 message=${3:-} file=${4:-} safety=${5:-} tmp finished
    local dir
    dir=$(dirname "$DB_BACKUP_STATUS_FILE")
    # Sin el directorio no hay donde escribir: el modo que llama ya avisa con un
    # mensaje claro. Aca se sale en silencio para no tapar ese mensaje.
    [ -d "$dir" ] || return 0
    [ -n "$DB_OP_STARTED_AT" ] || DB_OP_STARTED_AT=$(date -Is)
    if [ "$status" = running ]; then
        finished=null
    else
        finished="\"$(date -Is)\""
    fi
    tmp=$(mktemp "${DB_BACKUP_STATUS_FILE}.XXXXXX") || return 0
    printf '{"kind": "%s", "status": "%s", "message": "%s", "file": %s, "safety_file": %s, "requested_by": "%s", "started_at": "%s", "finished_at": %s}\n' \
        "$(json_escape "$kind")" \
        "$(json_escape "$status")" \
        "$(json_escape "$message")" \
        "$([ -n "$file" ] && printf '"%s"' "$(json_escape "$file")" || printf 'null')" \
        "$([ -n "$safety" ] && printf '"%s"' "$(json_escape "$safety")" || printf 'null')" \
        "$(json_escape "$REQUESTED_BY")" \
        "$(json_escape "$DB_OP_STARTED_AT")" \
        "$finished" > "$tmp"
    chmod 0644 "$tmp"
    mv -f "$tmp" "$DB_BACKUP_STATUS_FILE"
}
# <<< TEST-BLOCK: db-status

# >>> TEST-BLOCK: db-manifest
write_db_manifest() {
    local tmp entry name size created kind first=1 dir
    dir=$(dirname "$DB_BACKUP_MANIFEST_FILE")
    [ -d "$dir" ] || return 0
    tmp=$(mktemp "${DB_BACKUP_MANIFEST_FILE}.XXXXXX") || return 0
    {
        printf '{"generated_at": "%s", "dir": "%s", "keep": %s, "backups": [' \
            "$(date -Is)" "$(json_escape "$DB_BACKUP_DIR")" "$DB_BACKUP_KEEP"
        # `ls -1t` ordena por mtime: el primero es el ultimo respaldo, que es el
        # que el operador quiere ver arriba.
        while IFS= read -r entry; do
            [ -n "$entry" ] || continue
            name=$(basename "$entry")
            size=$(stat -c %s "$entry" 2>/dev/null) || continue
            created=$(date -u -d "@$(stat -c %Y "$entry")" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null) || created=''
            case "$name" in
                *-scheduled.dump)   kind=scheduled ;;
                *-manual.dump)      kind=manual ;;
                *-pre-restore.dump) kind=pre-restore ;;
                *-uploaded.dump)    kind=uploaded ;;
                *-to-*.dump)        kind=pre-migrate ;;
                *)                  kind=unknown ;;
            esac
            [ "$first" -eq 1 ] || printf ','
            first=0
            printf '{"name": "%s", "size": %s, "created_at": %s, "kind": "%s"}' \
                "$(json_escape "$name")" "$size" \
                "$([ -n "$created" ] && printf '"%s"' "$created" || printf 'null')" \
                "$kind"
        done < <(ls -1t "$DB_BACKUP_DIR"/*.dump 2>/dev/null)
        printf ']}\n'
    } > "$tmp"
    chmod 0644 "$tmp"
    mv -f "$tmp" "$DB_BACKUP_MANIFEST_FILE"
}
# <<< TEST-BLOCK: db-manifest

# >>> TEST-BLOCK: db-request-reader
read_requested_by() {
    [ -e "$1" ] || return 0
    sed -n 's/.*"requested_by"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' \
        "$1" 2>/dev/null | head -n1
}
# <<< TEST-BLOCK: db-request-reader

# >>> TEST-BLOCK: download-status
DOWNLOAD_OP_STARTED_AT=''

write_download_status() {
    local status=$1 message=${2:-} file=${3:-} token=${4:-} download_name=${5:-} tmp finished
    local dir expires_at
    dir=$(dirname "$DB_DOWNLOAD_STATUS_FILE")
    [ -d "$dir" ] || return 0
    [ -n "$DOWNLOAD_OP_STARTED_AT" ] || DOWNLOAD_OP_STARTED_AT=$(date -Is)
    if [ "$status" = running ]; then
        finished=null
        expires_at=null
    else
        finished="\"$(date -Is)\""
        if [ "$status" = ok ]; then
            expires_at="\"$(date -u -d "+${DB_DOWNLOAD_TTL_SECONDS} seconds" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || true)\""
            [ "$expires_at" = '""' ] && expires_at=null
        else
            expires_at=null
        fi
    fi
    tmp=$(mktemp "${DB_DOWNLOAD_STATUS_FILE}.XXXXXX") || return 0
    printf '{"kind":"download","status":"%s","message":"%s","file":%s,"download_name":%s,"token":%s,"requested_by":"%s","started_at":"%s","finished_at":%s,"expires_at":%s}\n' \
        "$(json_escape "$status")" \
        "$(json_escape "$message")" \
        "$([ -n "$file" ] && printf '"%s"' "$(json_escape "$file")" || printf 'null')" \
        "$([ -n "$download_name" ] && printf '"%s"' "$(json_escape "$download_name")" || printf 'null')" \
        "$([ -n "$token" ] && printf '"%s"' "$(json_escape "$token")" || printf 'null')" \
        "$(json_escape "$REQUESTED_BY")" \
        "$(json_escape "$DOWNLOAD_OP_STARTED_AT")" \
        "$finished" \
        "$expires_at" > "$tmp"
    chmod 0644 "$tmp"
    mv -f "$tmp" "$DB_DOWNLOAD_STATUS_FILE"
}

cleanup_download_staging() {
    [ -d "$DB_DOWNLOAD_STAGING_DIR" ] || return 0
    # Borra .dump con mtime mayor al TTL; no toca otros archivos.
    find "$DB_DOWNLOAD_STAGING_DIR" -maxdepth 1 -type f -name '*.dump' \
        -mmin "+$(( (DB_DOWNLOAD_TTL_SECONDS + 59) / 60 ))" -delete 2>/dev/null || true
}
# <<< TEST-BLOCK: download-status

# >>> TEST-BLOCK: restore-validation
valid_backup_name() {
    case "$1" in
        '' | -* | */* | *..*) return 1 ;;
        *.dump) ;;
        *) return 1 ;;
    esac
    case "$1" in
        *[!A-Za-z0-9._-]*) return 1 ;;
    esac
    return 0
}

# Resuelve el nombre a una ruta REAL dentro de DB_BACKUP_DIR, o falla.
#
# El nombre viene de un archivo que escribe el proceso web. Se valida dos veces
# a proposito: el patron descarta traversal y rutas absolutas, y `realpath`
# confirma que el resultado sigue dentro del directorio. Un symlink plantado no
# pasa: se rechaza antes de resolver.
resolve_backup_file() {
    local name=$1 dir file
    valid_backup_name "$name" || return 1
    dir=$(realpath -e "$DB_BACKUP_DIR" 2>/dev/null) || return 1
    file=$(realpath -e "$DB_BACKUP_DIR/$name" 2>/dev/null) || return 1
    [ "$(dirname "$file")" = "$dir" ] || return 1
    [ -f "$file" ] || return 1
    [ ! -L "$DB_BACKUP_DIR/$name" ] || return 1
    [ "$(stat -c %U "$file" 2>/dev/null)" = root ] || return 1
    printf '%s\n' "$file"
}

read_restore_file() {
    [ -e "$1" ] || return 0
    sed -n 's/.*"file"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' \
        "$1" 2>/dev/null | head -n1
}

read_restore_source() {
    [ -e "$1" ] || return 0
    sed -n 's/.*"source"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' \
        "$1" 2>/dev/null | head -n1
}

read_restore_original_name() {
    [ -e "$1" ] || return 0
    sed -n 's/.*"original_name"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' \
        "$1" 2>/dev/null | head -n1
}
# <<< TEST-BLOCK: restore-validation

# Validacion del destino del health check, en el arranque y NO solo en el punto
# 8: en --check tiene que ser el reporte, y en un deploy fallar aqui con un
# mensaje sobre la config es mil veces mas util que un curl que responde 000
# veinte segundos despues.
validate_healthcheck_target() {
    if [ -n "$HEALTHCHECK_UNIX_SOCKET" ]; then
        valid_socket_path "$HEALTHCHECK_UNIX_SOCKET" \
            || die "HEALTHCHECK_UNIX_SOCKET='$HEALTHCHECK_UNIX_SOCKET' no es una ruta absoluta limpia (sin espacios, comillas ni \$)."
    fi
    if [ -n "$HEALTHCHECK_HOST_HEADER" ]; then
        valid_hostname "$HEALTHCHECK_HOST_HEADER" \
            || die "HEALTHCHECK_HOST_HEADER='$HEALTHCHECK_HOST_HEADER' no es un hostname valido."
    fi
    [ -z "$HEALTHCHECK_URL" ] && return 0
    valid_url "$HEALTHCHECK_URL" || die "HEALTHCHECK_URL invalida: '$HEALTHCHECK_URL'.
  Tiene que empezar por http:// o https:// y traer un host no vacio, sin espacios.
  Ejemplos validos:  https://www.meteocamaguey.cu/   o   http://localhost/
  O borrar la variable y dejar el default (443 en 127.0.0.1 con SNI)."
    if [ -n "$HEALTHCHECK_RESOLVE" ] && ! valid_resolve "$HEALTHCHECK_RESOLVE"; then
        die "HEALTHCHECK_RESOLVE invalido: '$HEALTHCHECK_RESOLVE'.
  Formato de curl --resolve: host:port:ip. Ejemplo: www.meteocamaguey.cu:443:127.0.0.1
  O la palabra 'none' para que el health check salga por DNS de verdad."
    fi
}

# --------------------------------------------------------------------------
# Modo --configure
# --------------------------------------------------------------------------
#
# Reescribe SOLO las claves que administra este script y deja intactas las que
# haya agregado a mano. Un reescritura total de la config perderia justo los
# campos que el operador ajusto por su cuenta (un proxy distinto, un
# HEALTHCHECK_TIMEOUT, un APP_DIR raro), y perderlos sin avisar es la razon por la
# que el install.sh original se negaba a pisar el archivo.
configure_deploy_env() {
    [ -t 0 ] || die "--configure necesita una terminal: va a preguntar cosas. En un pipeline, pasalas por variable de entorno o edita $CONFIG a mano."

    log "Configuracion de $CONFIG (proxy: ${PROXY_MODE:-sin declarar})"

    cfg_app_dir=$(ask APP_DIR "$APP_DIR" 'Directorio del checkout' valid_abs_path) || die 'Valor invalido.'
    cfg_deploy_user=$(ask DEPLOY_USER "$DEPLOY_USER" 'Usuario dueno del checkout (el que corre git)' valid_unit_name) || die 'Valor invalido.'
    cfg_gunicorn_unit=$(ask GUNICORN_UNIT "$GUNICORN_UNIT" 'Unit de Gunicorn' valid_unit_name) || die 'Valor invalido.'
    cfg_huey_unit=$(ask HUEY_UNIT "$HUEY_UNIT" 'Unit de Huey' valid_unit_name) || die 'Valor invalido.'
    cfg_encryption_env=$(ask ENCRYPTION_ENV "$ENCRYPTION_ENV" 'Archivo con ENCRYPTION_KEY' valid_abs_path) || die 'Valor invalido.'
    cfg_public_hostname=$(ask PUBLIC_HOSTNAME "$PUBLIC_HOSTNAME" 'Hostname publico (server_name de Nginx, EXTERNAL_HOSTNAME del .env)' valid_hostname) || die 'Valor invalido.'

    log "Destino del health check"
    cat >&2 <<'EOF'
  Proxy local (Nginx en esta maquina, TLS aqui):
      HEALTHCHECK_URL=https://<host>/  y  HEALTHCHECK_RESOLVE=<host>:443:127.0.0.1
      Asi entra a 127.0.0.1:443 con el SNI correcto, sin salir del servidor.
  Proxy externo (Nginx Proxy Manager en otra maquina, TLS alla):
      HEALTHCHECK_URL=http://<host>/  y  HEALTHCHECK_RESOLVE=<host>:80:127.0.0.1
      Asi atraviesa el Nginx local por HTTP (que sirve /media/ y /static/ y hace
      proxy al socket) y detecta un vhost roto, cosa que ir directo al socket
      no detecta. El 443 de esta maquina no lo escucha nadie en esa topologia.
EOF
    # El default depende del modo. En `external` el 443 de esta maquina no lo
    # escucha nadie: proponer https://...:443 obligaria al operador a corregir a
    # mano cada vez, y en no-interactivo instalaria un health check que no puede
    # pasar nunca.
    if [ "$PROXY_MODE" = external ]; then
        hc_default_url="http://${cfg_public_hostname:-$PUBLIC_HOSTNAME}/"
        hc_default_resolve="${cfg_public_hostname:-$PUBLIC_HOSTNAME}:80:127.0.0.1"
    else
        hc_default_url="https://${cfg_public_hostname:-$PUBLIC_HOSTNAME}/"
        hc_default_resolve="${cfg_public_hostname:-$PUBLIC_HOSTNAME}:443:127.0.0.1"
    fi
    cfg_hc_url=$(ask HEALTHCHECK_URL "${HEALTHCHECK_URL:-$hc_default_url}" "URL del health check (vacio = default: $hc_default_url)" valid_url) || die 'Valor invalido.'
    cfg_hc_resolve=$(ask HEALTHCHECK_RESOLVE "${HEALTHCHECK_RESOLVE:-$hc_default_resolve}" "curl --resolve host:port:ip (none = sin --resolve; vacio = $hc_default_resolve)" valid_resolve) || die 'Valor invalido.'
    cfg_hc_socket=$(ask HEALTHCHECK_UNIX_SOCKET "$HEALTHCHECK_UNIX_SOCKET" 'Socket unix de Gunicorn (vacio = ninguno)' valid_socket_path) || die 'Valor invalido.'
    cfg_hc_host=$(ask HEALTHCHECK_HOST_HEADER "$HEALTHCHECK_HOST_HEADER" 'Cabecera Host: del health check (vacio = la de la URL)' valid_hostname) || die 'Valor invalido.'

    if ask_yes_no "$([ -n "$HEALTHCHECK_INSECURE" ] && echo si || echo no)" \
        'El certificado es autofirmado y el health check debe NO verificar el TLS?'
    then
        cfg_hc_insecure=1
    else
        cfg_hc_insecure=
    fi

    cfg_proxy_mode=$(ask PROXY_MODE "${PROXY_MODE:-nginx-local}" 'Modo de proxy (nginx-local | external)' valid_unit_name) || die 'Valor invalido.'

    if [ ! -f "$CONFIG" ] || ask_yes_no no "Escribir los cambios en $CONFIG?"; then
        [ -f "$CONFIG" ] || cat > "$CONFIG" <<'EOF'
# /etc/webcmp/deploy.env: configuracion de webcmp-deploy. root:root 600.
# Lo escribe `webcmp-deploy --configure`; se puede editar a mano entre corridas.
# NO tiene secretos: por eso puede viver fuera del .env del sitio.
EOF
        env_set "$CONFIG" APP_DIR "$cfg_app_dir"
        env_set "$CONFIG" DEPLOY_USER "$cfg_deploy_user"
        env_set "$CONFIG" GUNICORN_UNIT "$cfg_gunicorn_unit"
        env_set "$CONFIG" HUEY_UNIT "$cfg_huey_unit"
        env_set "$CONFIG" ENCRYPTION_ENV "$cfg_encryption_env"
        env_set "$CONFIG" PUBLIC_HOSTNAME "$cfg_public_hostname"
        env_set "$CONFIG" HEALTHCHECK_URL "$cfg_hc_url"
        env_set "$CONFIG" HEALTHCHECK_RESOLVE "$cfg_hc_resolve"
        env_set "$CONFIG" HEALTHCHECK_UNIX_SOCKET "$cfg_hc_socket"
        env_set "$CONFIG" HEALTHCHECK_HOST_HEADER "$cfg_hc_host"
        env_set "$CONFIG" HEALTHCHECK_INSECURE "$cfg_hc_insecure"
        env_set "$CONFIG" PROXY_MODE "$cfg_proxy_mode"
        # `install "$CONFIG" "$CONFIG"` NO: GNU install se niega con "are the same
        # file". Y el modo importa de verdad: 0600 es lo unico que impide que el
        # usuario de despliegue (que tiene sudo para este script) lea la config.
        chown root:root "$CONFIG"
        chmod 0600 "$CONFIG"
        echo "  $CONFIG actualizado."
        grep -E '^[A-Z_]+=' "$CONFIG" | sed 's/^/    /' >&2
    else
        warn "$CONFIG queda como estaba."
    fi

    log "Sin desplegar. Verificá con: $0 --check"
    exit 0
}

if [ "$MODE" = configure ]; then
    configure_deploy_env
fi

# --------------------------------------------------------------------------
# Modo --check
# --------------------------------------------------------------------------
#
# Reporta, no repara. La razon de que sea un reporte y no un `die` en el primer
# problema: un `--check` que se corta en el primer fallo deja al operador con un
# error por vez y sin la lista completa, que es exactamente lo que hace lento
# configurar un servidor desde cero.
CHECK_FAILED=0

check_ok()   { printf '  \033[1;32mOK\033[0m     %s\n' "$*"; }
check_fail() { printf '  \033[1;31mFALLA\033[0m  %s\n' "$*"; CHECK_FAILED=1; }
check_skip() { printf '  \033[1;33mSIN DATOS\033[0m %s\n' "$*"; }

check_files() {
    log "Archivos"
    if [ -d "$APP_DIR/.git" ]; then
        check_ok "$APP_DIR es un checkout de git."
    else
        check_fail "$APP_DIR no es un checkout de git."
    fi
    if [ -x "$PYTHON" ]; then
        if sudo -u "$DEPLOY_USER" "$PYTHON" -c 'import django' 2>/dev/null; then
            check_ok "venv en $PYTHON (import django funciona)."
        else
            check_fail "El venv de $PYTHON no puede importar django como $DEPLOY_USER."
        fi
    else
        check_skip "No hay venv en $PYTHON todavia (normal antes de la primera instalacion)."
    fi
    if [ -r "$ENCRYPTION_ENV" ]; then
        if grep -q '^ENCRYPTION_KEY=' "$ENCRYPTION_ENV"; then
            check_ok "$ENCRYPTION_ENV tiene ENCRYPTION_KEY."
        else
            check_fail "$ENCRYPTION_ENV no define ENCRYPTION_KEY=."
        fi
    else
        check_fail "No se puede leer $ENCRYPTION_ENV. Sin el, systemd arranca sin descifrar SECRET_KEY."
    fi
}

# >>> TEST-BLOCK: missing-units
# Unidades que este commit necesita y que el deploy NO instala.
#
# No las instala a proposito. `deploy.sh` corre como root, y la regla del
# proyecto es que no ejecuta codigo del checkout con ese privilegio (ver la nota
# de las prompts, mas arriba): el checkout lo escribe $DEPLOY_USER, asi que un
# `deploy/systemd/*.service` escrito ahi seria un unit root-ejecutable bajo el
# control del proceso web. Instalarlas sigue siendo trabajo de root, a mano o con
# `deploy/install-apply-units.sh`.
#
# Lo que si puede hacer el deploy es negarse a seguir cuando falta una. Sin esta
# comprobacion el deploy reinicia, escribe "ok" en el panel, y el servidor queda
# corriendo un commit que depende de una pieza que no existe: el boton "Aplicar
# cambios" del panel de entorno escribe su peticion en un directorio que nadie
# vigila, y el operador ve que no pasa nada.
missing_units() {
    local dir=${SYSTEMD_UNIT_DIR:-/etc/systemd/system} f base
    for f in "$APP_DIR"/deploy/systemd/*.service "$APP_DIR"/deploy/systemd/*.path; do
        [ -e "$f" ] || continue
        base=${f##*/}
        # Solo estas cuatro pueden instalarse con otro nombre, porque install.sh
        # las renderiza desde GUNICORN_UNIT, HUEY_UNIT, AUTODEPLOY_UNIT y
        # APPLY_UNIT. El resto se instala con el nombre del archivo.
        case "$base" in
            webcmp.service) base=$GUNICORN_UNIT.service ;;
            webcmp-huey.service) base=$HUEY_UNIT.service ;;
            webcmp-autodeploy.service | webcmp-autodeploy.path)
                base=${base/webcmp-autodeploy/$AUTODEPLOY_UNIT}
                ;;
            webcmp-apply.service | webcmp-apply.path) base=${base/webcmp-apply/$APPLY_UNIT} ;;
            # El timer del respaldo NO bloquea el deploy. Dos razones, y la
            # segunda es la que importa: el sitio sirve igual sin respaldo diario
            # (es una red de seguridad, no una dependencia), y este guard corre
            # DESPUES del checkout con el rollback armado — abortar devuelve el
            # arbol al commit anterior, o sea que el runbook que el mensaje
            # imprime deja de existir en el mismo instante en que lo lees.
            # `--check` reporta el faltante con el comando exacto, que es donde el
            # operador lo mira sin que el deploy falle.
            webcmp-backup.service) continue ;;
        esac
        [ -f "$dir/$base" ] || printf '%s\n' "$base"
    done
}
# <<< TEST-BLOCK: missing-units

# >>> TEST-BLOCK: ensure-apply-path
# Deja el boton "Aplicar cambios" operativo, sin instalar nada.
#
# Este script no puede copiar units desde el checkout (ver `missing_units`), pero
# si puede habilitar una que ya esta instalada: es `systemctl` con un nombre que
# sale de la configuracion, igual que el `restart` de mas abajo, no codigo del
# checkout. Sin esto, un servidor actualizado por el boton "Actualizar" queda con
# el boton "Aplicar cambios" escribiendo en un directorio que nadie vigila: el
# sintoma que este cambio vino a cerrar.
ensure_apply_path() {
    if [ ! -f "$SYSTEMD_UNIT_DIR/$APPLY_UNIT.path" ]; then
        log "Sin $SYSTEMD_UNIT_DIR/$APPLY_UNIT.path: el boton 'Aplicar cambios' no esta instalado."
        return 0
    fi

    # Una peticion en disco dispara el reinicio en el instante en que el .path
    # queda activo. El deploy acaba de reiniciar los dos servicios, que es
    # exactamente lo que la peticion pedia, asi que se da por cumplida: dejarla
    # solo agrega un segundo reinicio en medio del health check.
    if [ -e "$APPLY_REQUEST_FILE" ]; then
        log "Peticion de 'Aplicar cambios' pendiente: el reinicio de este deploy ya la cumple."
        rm -f "$APPLY_REQUEST_FILE"
    fi

    # `enable` sobre una unidad ya habilitada es un no-op; el silencio evita que
    # el log del deploy se llene de "Created symlink" en cada corrida.
    "$SYSTEMCTL" enable "$APPLY_UNIT.path" >/dev/null 2>&1 || true
    "$SYSTEMCTL" start "$APPLY_UNIT.path" \
        || die "No se pudo activar $APPLY_UNIT.path. El boton 'Aplicar cambios' no va a reiniciar."

    "$SYSTEMCTL" is-active --quiet "$APPLY_UNIT.path" \
        || die "$APPLY_UNIT.path quedo inactivo. El boton 'Aplicar cambios' no va a reiniciar.\n  Revisa: $SYSTEMCTL status $APPLY_UNIT.path"
    log "Boton 'Aplicar cambios' operativo ($APPLY_UNIT.path vigilando $APPLY_REQUEST_FILE)."
}
# <<< TEST-BLOCK: ensure-apply-path

check_units() {
    log "Unidades systemd"
    for unit in "$GUNICORN_UNIT" "$HUEY_UNIT"; do
        if [ -f "/etc/systemd/system/$unit.service" ]; then
            check_ok "/etc/systemd/system/$unit.service instalado."
        else
            check_fail "Falta /etc/systemd/system/$unit.service (deploy/install.sh lo instala)."
        fi
    done
    if [ ! -d "$APP_DIR/deploy/systemd" ]; then
        check_skip "No hay $APP_DIR/deploy/systemd: no se puede comparar contra el checkout."
    else
        local missing
        missing=$(missing_units)
        if [ -z "$missing" ]; then
            check_ok 'Todas las unidades de deploy/systemd/ estan instaladas.'
        else
            check_fail "Faltan unidades que el codigo necesita: $(printf '%s ' $missing)(deploy/install-apply-units.sh o deploy/install.sh)."
        fi
    fi
    # Instalada no es lo mismo que operativa: una unidad presente y deshabilitada
    # es justo el estado en el que el boton "Aplicar cambios" escribe su peticion
    # y no pasa nada. `--check` es el momento de verlo.
    if [ -f "/etc/systemd/system/$APPLY_UNIT.path" ]; then
        if systemctl is-enabled --quiet "$APPLY_UNIT.path" 2>/dev/null \
            && systemctl is-active --quiet "$APPLY_UNIT.path" 2>/dev/null
        then
            check_ok "El boton 'Aplicar cambios' esta operativo ($APPLY_UNIT.path activo)."
        else
            check_fail "El boton 'Aplicar cambios' no va a reiniciar: $APPLY_UNIT.path esta instalado pero no habilitado. Lo deja habilitado el proximo deploy, o: sudo systemctl enable --now $APPLY_UNIT.path"
        fi
    fi
    if [ -n "$PROXY_MODE" ]; then
        case "$PROXY_MODE" in
            nginx-local) check_ok "PROXY_MODE=$PROXY_MODE (Nginx local: el health check necesita 443 en 127.0.0.1)." ;;
            external)    check_ok "PROXY_MODE=$PROXY_MODE (proxy externo: el health check deberia apuntar a http://<host>/ en 127.0.0.1:80, via el Nginx local)." ;;
            *)           check_fail "PROXY_MODE='$PROXY_MODE' no es un modo conocido (nginx-local | external)." ;;
        esac
    else
        check_skip "PROXY_MODE no declarado. Solo informativo."
    fi
}

check_sudoers() {
    log "Sudoers"
    local sudoers=/etc/sudoers.d/webcmp-deploy grantees grantee covered=0
    if [ ! -r "$sudoers" ]; then
        check_fail "No existe $sudoers."
        return
    fi
    if visudo -c -f "$sudoers" >/dev/null 2>&1; then
        check_ok "$sudoers es valido."
    else
        check_fail "$sudoers no es valido (visudo -c -f)."
        return
    fi

    # El usuario que concede el sudoers NO es $DEPLOY_USER, y compararlo contra
    # el era el defecto. $DEPLOY_USER es el dueno del checkout (webcmp), que
    # corre git y gunicorn con shell nologin; el sudoers concede a quien INVOCA
    # webcmp-deploy (deploy), que es un usuario distinto y con shell. Comparado
    # contra $DEPLOY_USER, este chequeo daba FALLA en una instalacion correcta y
    # mandaba a buscar un problema que no existia.
    #
    # Se leen los concedidos del propio archivo en vez de fijar `deploy` a mano:
    # asi el chequeo sigue valiendo si alguien cambia el usuario de despliegue, y
    # un sudoers que no concede el comando a NADIE se reporta como lo que es.
    grantees=$(awk '/^[[:space:]]*#/ { next } /\/usr\/local\/sbin\/webcmp-deploy/ { print $1 }' "$sudoers" | sort -u)
    if [ -z "$grantees" ]; then
        check_fail "$sudoers no concede /usr/local/sbin/webcmp-deploy a ningun usuario."
        return
    fi
    check_ok "Concede /usr/local/sbin/webcmp-deploy a: $(printf '%s' "$grantees" | tr '\n' ' ' | sed 's/ $//')"

    # Si el chequeo lo corre alguien por sudo, ese es justamente el usuario que
    # despues invoca el deploy por SSH. Comprobarlo es la prueba que importa, y
    # evita el falso verde de "el archivo nombra a alguien".
    if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ]; then
        while IFS= read -r grantee; do
            [ -n "$grantee" ] || continue
            case "$grantee" in
            %*)
                id -nG "$SUDO_USER" 2>/dev/null | tr ' ' '\n' |
                    grep -qxF "${grantee#%}" && covered=1
                ;;
            *)
                [ "$grantee" = "$SUDO_USER" ] && covered=1
                ;;
            esac
        done <<<"$grantees"
        if [ "$covered" -eq 1 ]; then
            check_ok "'$SUDO_USER' esta cubierto: puede invocar webcmp-deploy."
        else
            check_fail "'$SUDO_USER' NO figura en $sudoers: invocar webcmp-deploy desde ese usuario va a fallar con 'command not allowed'."
        fi
    fi
}

check_healthcheck() {
    log "Health check"
    local resolved=${HEALTHCHECK_URL:-https://$PUBLIC_HOSTNAME/}
    if [ -n "$HEALTHCHECK_UNIX_SOCKET" ]; then
        if [ -S "$HEALTHCHECK_UNIX_SOCKET" ]; then
            check_ok "Socket $HEALTHCHECK_UNIX_SOCKET existe."
        else
            check_fail "HEALTHCHECK_UNIX_SOCKET=$HEALTHCHECK_UNIX_SOCKET no es un socket. El servicio corre?"
        fi
    else
        # `SIN DATOS` era enganoso. Con PROXY_MODE=external el instalador escribe
        # HEALTHCHECK_URL + HEALTHCHECK_RESOLVE y NO un socket, a proposito: el
        # transporte es HTTP contra el Nginx local, que es el unico que sirve
        # /media/ y /staticfiles/ desde este filesystem. No falta nada, asi que
        # reportarlo como dato faltante manda a buscar una clave que no debe
        # existir, y en la unica topologia que hay hoy.
        check_ok "Sin socket (correcto en esta topologia): el health check va por red."
    fi
    if [ -n "$HEALTHCHECK_URL" ]; then
        check_ok "Destino: $resolved"
        if [ -n "$HEALTHCHECK_UNIX_SOCKET" ]; then
            check_ok "El transporte es el socket: --resolve no aplica y no se manda."
        elif [ -z "$HEALTHCHECK_RESOLVE" ] && [ -z "$HEALTHCHECK_RESOLVE_DEFINED" ]; then
            check_ok "Sin HEALTHCHECK_RESOLVE: se usa el default $PUBLIC_HOSTNAME:443:127.0.0.1."
        elif [ "$HEALTHCHECK_RESOLVE" = none ]; then
            check_skip "HEALTHCHECK_RESOLVE=none: la URL se resuelve por DNS desde este servidor. Si el DNS es interno y no resuelve, el health check falla sin que el sitio este caido."
        else
            check_ok "--resolve $HEALTHCHECK_RESOLVE."
        fi
    else
        check_ok "Destino: default https://$PUBLIC_HOSTNAME/ con --resolve $PUBLIC_HOSTNAME:443:127.0.0.1."
    fi
    if [ -n "$HEALTHCHECK_INSECURE" ]; then
        check_fail "HEALTHCHECK_INSECURE esta activo: el health check ya no detecta un certificado vencido o de otro dominio. Solo para servidores de prueba."
    fi
    # El estado del servicio se consulta, no se modifica: `is-active` es de solo
    # lectura y es la unica forma de decir "todo bien" sin desplegar nada.
    if command -v systemctl >/dev/null 2>&1; then
        if systemctl is-active --quiet "$GUNICORN_UNIT"; then
            check_ok "$GUNICORN_UNIT esta activo."
        else
            check_fail "$GUNICORN_UNIT no esta activo (systemctl is-active)."
        fi
    fi
}

# Corre un comando en una unidad transitoria y vuelca su salida al log.
#
# Por que NO se usa `--pipe` (que es lo que hacia esto antes): `--pipe` le pide
# al gestor que pase descriptores por D-Bus al arrancar la unidad, y en systemd
# 259 eso falla de forma INTERMITENTE con
#
#     Failed to start transient service unit: Connection reset by peer
#
# En el deploy del 2026-11-11 funciono tres veces (makemigrations, check
# --deploy, pg_dump) y murio en la cuarta: `migrate`. Un fallo intermitente en el
# paso que no admite "casi" es peor que uno limpio, porque el deploy ya hizo
# checkout y ya respaldo la base antes de morir.
#
# La salida se captura con `append:` a un archivo y se vuelca despues: el
# operador la sigue viendo en el log del deploy, que es el unico sitio donde se
# mira un deploy fallido, sin pasar descriptores por D-Bus. El archivo lo abre
# el gestor como root, asi que el drop a DEPLOY_USER no cambia nada.
#
# Devuelve el codigo del COMANDO, no el de `cat`: un `migrate` que falla tiene
# que seguir abortando el deploy.
# >>> TEST-BLOCK: run-in-unit
run_in_unit() {
    local out rc=0
    out=$(mktemp "${TMPDIR:-/tmp}/webcmp-unit.XXXXXX") || return 1
    systemd-run --quiet --wait \
        -p "StandardOutput=append:$out" \
        -p "StandardError=append:$out" \
        "$@" || rc=$?
    cat "$out" 2>/dev/null || true
    rm -f "$out"
    return "$rc"
}
# <<< TEST-BLOCK: run-in-unit

check_django() {
    log "Configuracion de Django"
    if [ ! -x "$PYTHON" ]; then
        check_skip "Sin venv no se puede correr manage.py."
        return
    fi
    if ! command -v systemd-run >/dev/null 2>&1 || [ ! -d /run/systemd/system ]; then
        check_skip "systemd no disponible: no se puede correr manage.py en el contexto de produccion (PRODUCTION=1 + ENCRYPTION_KEY)."
        return
    fi
    # check --deploy sin --fail-level: es un reporte, no un gate. El gate es el
    # punto 4 del deploy.
    local output status=0
    output=$(run_in_unit \
        --uid="$DEPLOY_USER" --gid="$DEPLOY_USER" \
        -p "EnvironmentFile=$ENCRYPTION_ENV" \
        -p Environment=PRODUCTION=1 \
        -p "Environment=MPLCONFIGDIR=$MPLCONFIGDIR" \
        --working-directory="$APP_DIR" \
        "$PYTHON" manage.py check --deploy 2>&1) || status=$?
    printf '%s\n' "$output" | sed 's/^/    /' >&2
    if [ "$status" -eq 0 ]; then
        check_ok "manage.py check --deploy."
    else
        check_fail "manage.py check --deploy salio con $status."
    fi
}

check_sync_state() {
    log "Sync de artefactos root"
    local sync_state=/var/lib/webcmp/deploy-sync.json
    if [ ! -f "$sync_state" ]; then
        check_skip "Sin estado de sync: el servidor no tiene el sync instalado."
        check_skip '  Instalar: sudo bash deploy/install-deploy-sync.sh'
        return
    fi
    local sha installed_at status failed_at
    sha=$(grep -o '"sha":"[^"]*"' "$sync_state" | cut -d'"' -f4 || true)
    installed_at=$(grep -o '"installed_at":"[^"]*"' "$sync_state" | cut -d'"' -f4 || true)
    status=$(grep -o '"status":"[^"]*"' "$sync_state" | cut -d'"' -f4 || true)
    failed_at=$(grep -o '"failed_at":"[^"]*"' "$sync_state" | cut -d'"' -f4 || true)
    # `status: failed` lo escribe el helper cuando murio (espejo sin el SHA,
    # red caida, render roto). El deploy no aborto por eso (fail-open), pero el
    # timer ya no esta dejando el servidor al dia: avisar, no esconder.
    if [ "$status" = "failed" ]; then
        check_fail "Sync: el ultimo intento fallo el ${failed_at:-desconocido}"
        check_fail "  Instalado sigue en ${sha:-desconocido} (${installed_at:-desconocido})"
        return
    fi
    if [ -n "$sha" ]; then
        check_ok "Sync: SHA $(printf '%.7s' "$sha") instalado el ${installed_at:-desconocido}"
    else
        check_fail "deploy-sync.json existe pero no tiene SHA."
    fi
}

check_db_backup() {
    log "Respaldo de la base"
    if command -v pg_dump >/dev/null 2>&1; then
        check_ok "pg_dump disponible ($(command -v pg_dump))."
    else
        check_fail "No hay pg_dump: un deploy con migraciones no podria respaldar la base antes de migrar."
    fi
    if [ -d "$DB_BACKUP_DIR" ]; then
        local count
        count=$(find "$DB_BACKUP_DIR" -maxdepth 1 -type f -name '*.dump' 2>/dev/null | wc -l)
        check_ok "Directorio de respaldos: $DB_BACKUP_DIR ($count guardados; se conservan $DB_BACKUP_KEEP)."
    else
        check_skip "Todavia no existe $DB_BACKUP_DIR: se crea en el primer deploy con migraciones."
    fi
    # Instalada no es lo mismo que activa: un timer presente y detenido deja la
    # base sin respaldo diario, y no falla nada a la vista.
    if [ -f "$SYSTEMD_UNIT_DIR/$BACKUP_TIMER.timer" ]; then
        if "$SYSTEMCTL" is-enabled --quiet "$BACKUP_TIMER.timer" 2>/dev/null \
            && "$SYSTEMCTL" is-active --quiet "$BACKUP_TIMER.timer" 2>/dev/null
        then
            check_ok "Respaldo diario activo ($BACKUP_TIMER.timer)."
        else
            check_fail "Hay $BACKUP_TIMER.timer pero no esta habilitado y activo: el respaldo diario no corre."
        fi
    else
        # Falla y no aviso: sin timer la base solo se respalda cuando hay un
        # deploy con migraciones, y un mes sin deploys es un mes sin respaldo.
        # No bloquea el deploy (ver `missing_units`), asi que este es el aviso.
        check_fail "Respaldo diario no instalado ($BACKUP_TIMER.timer): la base solo se respalda antes de migrar. Instalalo con: sudo bash deploy/install-backup-units.sh"
    fi
    if command -v pg_restore >/dev/null 2>&1; then
        check_ok "pg_restore disponible ($(command -v pg_restore))."
    else
        check_fail "No hay pg_restore: el panel no podria restaurar un respaldo."
    fi
    # Las unidades del panel (040/041) se instalan aparte del timer. Sin
    # ellas el boton escribe una peticion que nadie recoge.
    local panel_unit
    for panel_unit in webcmp-backup.path webcmp-restore.path webcmp-download.path; do
        if [ -f "$SYSTEMD_UNIT_DIR/$panel_unit" ]; then
            check_ok "Panel de respaldo: $panel_unit instalado."
        else
            check_fail "Falta $panel_unit: los botones de respaldo/restauracion/descarga del panel no funcionan. Instalalo con: sudo bash deploy/install-backup-units.sh"
        fi
    done
}

if [ "$MODE" = check ]; then
    validate_healthcheck_target
    log "Chequeo de $CONFIG (no se despliega nada)"
    check_files
    check_units
    check_sudoers
    check_sync_state
    check_healthcheck
    check_django
    check_db_backup
    echo
    if [ "$CHECK_FAILED" -eq 0 ]; then
        log "Todo lo chequeado esta bien."
        exit 0
    fi
    die "Hay chequeos en FALLA. Arriba esta el detalle; no se toco nada."
fi

[ -d "$APP_DIR/.git" ] || die "$APP_DIR no es un checkout de git."
[ -x "$PYTHON" ] || die "No existe el venv: $PYTHON"
validate_healthcheck_target
valid_abs_path "$DB_BACKUP_DIR" \
    || die "DB_BACKUP_DIR='$DB_BACKUP_DIR' no es una ruta absoluta limpia (sin espacios, comillas ni \$)."

# El cache es de DEPLOY_USER, no de root: si fuera de root, los artefactos
# cacheados serian ilegibles para el uv del deploy y el cache no serviria de
# nada, que es exactamente el problema que vino a resolver.
install -d -o "$DEPLOY_USER" -g "$DEPLOY_USER" -m 0700 "$UV_CACHE_DIR"
export UV_CACHE_DIR
install -d -o "$DEPLOY_USER" -g "$DEPLOY_USER" -m 0700 "$MPLCONFIGDIR"

target_sha=${1:-}
# `--backup` no despliega: no hay SHA que desplegar. Pedirlo igual haria que el
# timer fallara todas las noches con un mensaje de uso.
if [ "$MODE" = deploy ]; then
    [ -n "$target_sha" ] || die "Uso: $0 <commit-sha> [ref-de-respaldo]"
fi

# --------------------------------------------------------------------------
# Lock: dos pushes seguidos no pueden migrar a la vez
# --------------------------------------------------------------------------
#
# El respaldo diario toma el mismo lock pero ESPERA: un `pg_dump` que corre
# mientras `migrate` cambia el esquema no es un respaldo. Abortar en cambio
# perderia el respaldo del dia por un deploy que estaba terminando; el tope queda
# por debajo del TimeoutStartSec de webcmp-backup.service, asi que la unidad
# reporta el motivo en vez de morir por timeout.

exec 9>"$LOCKFILE"
if [ "$MODE" = backup ]; then
    flock -w 900 9 \
        || die "Hay un despliegue en curso (lock $LOCKFILE) desde hace mas de 15 minutos. No se respalda mientras se migra."
elif [ "$MODE" = backup-list ] || [ "$MODE" = download-request ]; then
    # Leer/copiar respaldos no compite con un deploy: no se toma el lock.
    :
elif [ "$MODE" = restore ] || [ "$MODE" = restore-request ]; then
    # Una restauracion NO espera a un deploy: si hay uno en curso, se aborta.
    # Restaurar mientras se migra es la peor combinacion posible.
    if ! flock -n 9; then
        if [ "$MODE" = restore-request ]; then
            REQUESTED_BY=$(read_requested_by "$DB_RESTORE_REQUEST_FILE")
            DB_OP_STARTED_AT=$(date -Is)
            write_db_status restore failed 'Hay un despliegue en curso; no se restauro nada.'
            rm -f "$DB_RESTORE_REQUEST_FILE"
        fi
        die "Ya hay un despliegue en curso (lock $LOCKFILE). No se restaura nada."
    fi
else
    flock -n 9 || die "Ya hay un despliegue en curso (lock $LOCKFILE). No se toca nada."
fi

# --------------------------------------------------------------------------
# Estado previo, para el rollback
# --------------------------------------------------------------------------

previous_sha=$(gitapp rev-parse HEAD)
previous_sha=${2:-$previous_sha}
migrated=0
current_sha="$previous_sha"
db_dump_file=''

# OJO: aca NO se hace `rev-parse --short "$target_sha"`. Ese comando solo resuelve
# objetos que ya estan en el repo local, y el `fetch` de mas abajo todavia no
# corrio: desplegar un commit recien pusheado fallaria con un "unknown revision"
# antes de haber tocado nada, con un error que no dice nada del deploy. Se loguea
# el SHA crudo y el corto se resuelve despues del checkout.
#
# En modo --backup no hay deploy que anunciar: el bloque de ese modo (mas abajo)
# termina el script antes del primer paso que toca el servidor.
if [ "$MODE" = deploy ]; then
    log "Deploy $target_sha sobre $(gitapp rev-parse --short "$previous_sha")"
fi

# --------------------------------------------------------------------------
# Rollback
# --------------------------------------------------------------------------

rollback() {
    local status=$?
    # Se desarma EXIT y ERR: el `exit` del final de esta funcion no tiene que
    # volver a entrar aca.
    trap - ERR EXIT

    if [ "$status" -eq 0 ] || [ "$current_sha" = "$previous_sha" ]; then
        exit "$status"
    fi

    # La barra del panel vuelve a indeterminada: un porcentaje congelado en el
    # paso que fallo miente sobre lo que esta pasando ahora (se esta volviendo
    # atras, no avanzando).
    progress rollback

    warn "El despliegue fallo (status $status). Se revierte el codigo a $(gitapp rev-parse --short "$previous_sha")."
    warn "NO se tocan la base de datos ni los archivos de media/."

    if [ "$migrated" -eq 1 ]; then
        warn "Las migraciones YA se aplicaron. Django no genera rollback automatico:"
        warn "si una migracion fue destructiva, la base quedo con el esquema nuevo."
        warn "Revisala a mano antes de volver a exponer el sitio."
        if [ -n "$db_dump_file" ]; then
            warn "Respaldo previo a las migraciones: $db_dump_file"
            warn "Restaurar: pg_restore -d <base> --clean --if-exists $db_dump_file"
        fi
    fi

    gitapp fetch --quiet origin || true
    gitapp checkout --force --quiet "$previous_sha" || {
        warn "No se pudo volver al commit anterior. El servidor quedo en $current_sha."
        warn "Corrigilo a mano: sudo -u $DEPLOY_USER git -C $APP_DIR checkout $previous_sha && systemctl restart $GUNICORN_UNIT"
        exit 1
    }

    # `env UV_CACHE_DIR=...` no es opcional ni cosmetico. `sudo` aplica env_reset y
    # descarta las variables del entorno del llamador, asi que un `export
    # UV_CACHE_DIR=...` de este script NO llega al uv que corre como DEPLOY_USER:
    # el cache sigue sin existir y cada deploy vuelve a descargar todo desde PyPI.
    # Pasandola por `env` queda en el entorno del comando, que es el que si hereda.
    # Con un prefix simple (`sudo -u user VAR=val cmd`) sudo tambien la respeta, pero
    # `env` es explicito y no depende de la configuracion de sudoers del servidor.
    #
    # La misma herramienta y el mismo `--exact` que el deploy, a proposito: el
    # rollback tiene que reconstruir el set que habia antes, no uno parecido.
    sudo -u "$DEPLOY_USER" env "UV_CACHE_DIR=$UV_CACHE_DIR" \
        "$UV" pip install --quiet --exact --python "$UV_PYTHON" \
        -r "$APP_DIR/requirements/prod.txt" \
        || warn "Falló el uv pip install del rollback; se reinicia igual."
    sudo -u "$DEPLOY_USER" env "UV_CACHE_DIR=$UV_CACHE_DIR" \
        "$UV" pip check --python "$UV_PYTHON" \
        || warn "El venv del rollback quedo con dependencias incompatibles; se reinicia igual."

    manage collectstatic --no-input || warn "Falló collectstatic en el rollback."
    systemctl restart "$GUNICORN_UNIT" || warn "Falló el restart de $GUNICORN_UNIT."
    systemctl restart "$HUEY_UNIT" || warn "Falló el restart de $HUEY_UNIT."

    warn "Codigo revertido a $(gitapp rev-parse --short "$previous_sha"). El sitio vuelve al estado anterior."
    exit "$status"
}

# Corre `manage.py` en el MISMO contexto que corre Gunicorn.
#
# systemd-run crea una unidad transitoria con el EnvironmentFile de
# la clave de descifrado y PRODUCTION=1, exactamente igual que webcmp.service. Sin
# esto, un `manage.py` corrido a mano sin PRODUCTION cae en el perfil de DESARROLLO
# (ver config/settings/__init__.py): migra con las credenciales del entorno en vez
# de con las de produccion, y el deploy "pasa" contra la base equivocada.
#
# --uid webcmp: los archivos los escribe el usuario de servicio, que es el dueno
# del venv, de media/ y de staticfiles/. Como root quedarian con dueno root y el
# servicio dejaria de poder escribir en ellos.
manage() {
    # Por que systemd-run y no un shell normal: `manage.py` necesita leer la
    # ENCRYPTION_KEY de /etc/webcmp/encryption.env (600, root) y correr como
    # DEPLOY_USER, que no puede leerla. systemd resuelve las dos cosas: lee el
    # EnvironmentFile como root antes de hacer el drop de privilegios.
    #
    # Un `sudo -u webcmp manage.py ...` a secas no descifra nada y cae al perfil
    # de desarrollo (SQLite, DEBUG, EMAIL_BACKEND de consola), que es el modo de
    # fallo mas caro: el deploy "pasa" y migra la base equivocada.
    #
    # OJO: systemd-run NO hereda el entorno de quien llama. Un
    # `DJANGO_SUPERUSER_PASSWORD=... systemd-run ... createsuperuser --noinput`
    # crea la cuenta con una contrasena inservible y sin avisar, porque la
    # variable se queda en la shell del operador. Para pasar algo, va con
    # -p Environment=NOMBRE=valor.
    #
    # `run_in_unit` y no `systemd-run` directo: ver el comentario de esa funcion
    # (el pipe de systemd 259 tumba la unidad de forma intermitente).
    run_in_unit \
        --uid="$DEPLOY_USER" --gid="$DEPLOY_USER" \
        -p "EnvironmentFile=$ENCRYPTION_ENV" \
        -p Environment=PRODUCTION=1 \
        -p "Environment=MPLCONFIGDIR=$MPLCONFIGDIR" \
        --working-directory="$APP_DIR" \
        "$PYTHON" manage.py "$@"
}

# Hay migraciones sin aplicar?
#
# `migrate --check` sale 1 si queda algo pendiente y 0 si el esquema esta al dia.
# Es la unica forma de decidir sin aplicar nada. Cualquier otro fallo (base
# inalcanzable, venv roto) tambien cae aca: se trata como "pendiente" y el
# respaldo posterior falla cerrado, que es el lado correcto para equivocarse.
# >>> TEST-BLOCK: pending-migrations
pending_migrations() {
    ! manage migrate --check >/dev/null 2>&1
}
# <<< TEST-BLOCK: pending-migrations

# Respaldo de la base antes de migrar.
#
# Corre como root a proposito: el archivo queda root:root 0600 dentro de un
# directorio 0700, asi que el usuario del sitio no puede leerlo ni tocarlo. La
# conexion se toma de settings.DATABASES --la misma que usa Django-- en vez de
# parsear el .env aca: duplicar ese parseo es exactamente como se termina
# respaldando otra base.
db_dump() {
    local dest=$1
    install -d -m 0700 -o root -g root "$DB_BACKUP_DIR"
    # `-B`: sin escribir .pyc. Root puede leer el checkout, pero si escribiera
    # __pycache__ dentro de /srv/webcmp dejaria archivos con dueno root en un
    # arbol que es de DEPLOY_USER y que el proximo deploy tiene que poder
    # reemplazar con `git checkout -f`. Un respaldo no tiene por que dejar
    # huella en el codigo.
    #
    # `run_in_unit` y no `systemd-run` directo: ver el comentario de esa funcion.
    # El respaldo no lee stdout, pero un `pg_dump` que falla escribe el motivo en
    # stderr y sin captura ese texto se queda en el journal de la unidad, que es
    # justo el que nadie mira cuando el deploy aborta aca.
    run_in_unit \
        --uid=root --gid=root \
        -p "EnvironmentFile=$ENCRYPTION_ENV" \
        -p Environment=PRODUCTION=1 \
        -p Environment=MPLCONFIGDIR=/root/.cache/matplotlib \
        -p "Environment=WEBCOMP_DUMP_DEST=$dest" \
        --working-directory="$APP_DIR" \
        "$PYTHON" -B manage.py shell -c '
import os
import subprocess
import sys

from django.conf import settings

db = settings.DATABASES["default"]
engine = str(db.get("ENGINE", ""))
if "postgresql" not in engine:
    sys.exit(f"El respaldo solo soporta PostgreSQL (ENGINE={engine}).")

# La conexion sale de settings.DATABASES, o sea del mismo .env que acaba de usar
# `manage.py check --deploy`. Parsear el .env otra vez aca es como se termina
# respaldando otra base: no falla, guarda algo y parece que funciono.
env = dict(os.environ)
env.update(
    PGHOST=str(db.get("HOST") or ""),
    PGPORT=str(db.get("PORT") or ""),
    PGUSER=db.get("USER") or "",
    PGPASSWORD=db.get("PASSWORD") or "",
    PGDATABASE=db.get("NAME") or "",
)
cmd = [
    "pg_dump",
    "--format=custom",
    "--file",
    os.environ["WEBCOMP_DUMP_DEST"],
]
sys.exit(subprocess.run(cmd, env=env).returncode)
'
}

# Restauracion de la base desde un dump. Misma conexion y mismas credenciales
# que `db_dump`: se leen de settings.DATABASES, no se parsea el .env otra vez.
#
# `--clean --if-exists` borra los objetos antes de recrearlos: sobre una base
# que ya tiene el esquema nuevo, sin `--clean` el restore falla a mitad.
# `--single-transaction` lo hace atomico: si algo falla, la base queda como
# estaba. El dump de seguridad se toma igual antes, porque el `--clean` puede
# haber borrado objetos cuando el restore falla.
db_restore() {
    local src=$1
    run_in_unit \
        --uid=root --gid=root \
        -p "EnvironmentFile=$ENCRYPTION_ENV" \
        -p Environment=PRODUCTION=1 \
        -p Environment=MPLCONFIGDIR=/root/.cache/matplotlib \
        -p "Environment=WEBCOMP_RESTORE_SRC=$src" \
        --working-directory="$APP_DIR" \
        "$PYTHON" -B manage.py shell -c '
import os
import subprocess
import sys

from django.conf import settings

db = settings.DATABASES["default"]
engine = str(db.get("ENGINE", ""))
if "postgresql" not in engine:
    sys.exit(f"La restauracion solo soporta PostgreSQL (ENGINE={engine}).")

env = dict(os.environ)
env.update(
    PGHOST=str(db.get("HOST") or ""),
    PGPORT=str(db.get("PORT") or ""),
    PGUSER=db.get("USER") or "",
    PGPASSWORD=db.get("PASSWORD") or "",
    PGDATABASE=db.get("NAME") or "",
)
cmd = [
    "pg_restore",
    "--clean",
    "--if-exists",
    "--single-transaction",
    "--dbname",
    str(db.get("NAME") or ""),
    os.environ["WEBCOMP_RESTORE_SRC"],
]
sys.exit(subprocess.run(cmd, env=env).returncode)
'
}

# Rotacion: conserva los N mas nuevos. `ls -1t` ordena por mtime, asi que el
# primero es el ultimo respaldo; `tail -n +N` salta los N que se conservan.
# >>> TEST-BLOCK: prune-db-backups
prune_db_backups() {
    local keep=$DB_BACKUP_KEEP
    case "$keep" in '' | *[!0-9]*) keep=10 ;; esac
    [ "$keep" -ge 1 ] || keep=1
    ls -1t "$DB_BACKUP_DIR"/*.dump 2>/dev/null \
        | tail -n "+$((keep + 1))" \
        | xargs -r rm -f
}
# <<< TEST-BLOCK: prune-db-backups

# --------------------------------------------------------------------------
# Modo --backup: el respaldo que dispara el timer diario
# --------------------------------------------------------------------------
#
# Vive aca —despues de `db_dump` y `prune_db_backups`, antes del `trap
# rollback` y antes del primer paso que toca el servidor— y no en un script
# aparte, para no tener dos implementaciones del respaldo: `db_dump` resuelve las
# credenciales desde `settings.DATABASES` —el mismo .env con el que se
# despliega— y `prune_db_backups` aplica la misma retencion. Una copia en otro
# archivo se desincronizaria sin que nada falle.
#
# Toma el lock del deploy (ver la seccion "Lock", arriba) y espera en vez de
# abortar: un `pg_dump` que corre mientras `migrate` cambia el esquema no es un
# respaldo, pero perder el respaldo del dia por un deploy que estaba terminando
# tampoco sirve.
# `--backup` (timer) y `--backup-manual` (boton del panel) comparten TODO salvo
# el sufijo del archivo y el origen que se reporta: una segunda implementacion
# del respaldo se desincronizaria del `db_dump` sin que nada falle.
# >>> TEST-BLOCK: backup-mode
if [ "$MODE" = backup ]; then
    REQUESTED_BY=''
    if [ "$BACKUP_KIND" = manual ]; then
        REQUESTED_BY=$(read_requested_by "$DB_BACKUP_REQUEST_FILE")
        # Se borra ANTES de respaldar: mientras el archivo exista, el panel lo
        # reporta como "peticion sin recoger". El ejecutor ya la tomo.
        rm -f "$DB_BACKUP_REQUEST_FILE"
        backup_label='Respaldo manual'
    else
        backup_label='Respaldo programado'
    fi
    DB_OP_STARTED_AT=$(date -Is)
    write_db_status backup running "$backup_label en curso."

    if ! command -v pg_dump >/dev/null 2>&1; then
        write_db_status backup failed 'No hay pg_dump en el servidor.'
        write_db_manifest
        die "No hay pg_dump en el PATH: sin pg_dump no hay respaldo.
  Instalalo con: apt-get install -y postgresql-client"
    fi

    log "$backup_label de la base"
    backup_file="$DB_BACKUP_DIR/webcmp-$(date -u +%Y%m%dT%H%M%SZ)-${BACKUP_KIND}.dump"
    if ! db_dump "$backup_file"; then
        rm -f "$backup_file"
        write_db_status backup failed 'El respaldo fallo. Revise el journal.'
        write_db_manifest
        die "El respaldo de la base fallo."
    fi
    chmod 0600 "$backup_file"
    log "Respaldo: $backup_file ($(du -h "$backup_file" | cut -f1))"
    # La rotacion va antes del manifiesto: si fuera despues, el panel listaria
    # un archivo que ya no existe y el boton de restaurar fallaria.
    prune_db_backups
    write_db_manifest
    write_db_status backup ok 'Respaldo completado.' "$(basename "$backup_file")"
    exit 0
fi
# <<< TEST-BLOCK: backup-mode

# --------------------------------------------------------------------------
# Modo --backup-list: refresca el manifiesto sin respaldar
# --------------------------------------------------------------------------
#
# Reconstruye el manifiesto si se perdio o quedo desactualizado: el directorio
# de dumps es la fuente de verdad y el panel solo puede listar lo que hay aca.
# >>> TEST-BLOCK: backup-list-mode
if [ "$MODE" = backup-list ]; then
    [ -d "$(dirname "$DB_BACKUP_MANIFEST_FILE")" ] \
        || die "No existe $(dirname "$DB_BACKUP_MANIFEST_FILE"): el panel no tiene donde leer el manifiesto."
    write_db_manifest
    exit 0
fi
# <<< TEST-BLOCK: backup-list-mode

# --------------------------------------------------------------------------
# Modo --download-request: prepara una copia temporal para descargar (041)
# --------------------------------------------------------------------------
# >>> TEST-BLOCK: download-mode
if [ "$MODE" = download-request ]; then
    [ -e "$DB_DOWNLOAD_REQUEST_FILE" ] \
        || die "No existe $DB_DOWNLOAD_REQUEST_FILE: no hay nada que descargar."
    REQUESTED_BY=$(read_requested_by "$DB_DOWNLOAD_REQUEST_FILE")
    download_name=$(read_restore_file "$DB_DOWNLOAD_REQUEST_FILE")
    rm -f "$DB_DOWNLOAD_REQUEST_FILE"
    DOWNLOAD_OP_STARTED_AT=$(date -Is)
    cleanup_download_staging

    write_download_status running 'Preparando descarga.' "$download_name"
    if ! download_file=$(resolve_backup_file "$download_name"); then
        write_download_status failed 'El respaldo pedido no existe o no es valido.' "$download_name"
        die "Respaldo invalido para descarga: '$download_name'."
    fi

    install -d -m 0770 -o root -g "$DEPLOY_USER" "$DB_DOWNLOAD_STAGING_DIR"
    token=$(python3 -c 'import secrets; print(secrets.token_hex(32))') \
        || { write_download_status failed 'No se pudo generar el token.' "$download_name"; die 'No se pudo generar token de descarga.'; }
    staging_file="$DB_DOWNLOAD_STAGING_DIR/${token}.dump"
    if ! cp -- "$download_file" "$staging_file"; then
        rm -f "$staging_file"
        write_download_status failed 'No se pudo preparar la copia de descarga.' "$download_name"
        die "No se pudo copiar $download_file a staging."
    fi
    chmod 0640 "$staging_file"
    chown root:"$DEPLOY_USER" "$staging_file"
    write_download_status ok 'Descarga lista.' "$download_name" "$token" "$download_name"
    log "Descarga preparada: $download_name (token temporal)"
    exit 0
fi
# <<< TEST-BLOCK: download-mode

# --------------------------------------------------------------------------
# Modos --restore y --restore-request: restaurar un dump
# --------------------------------------------------------------------------
#
# `--restore-request` es el que dispara el boton del panel: lee el nombre de un
# archivo que escribe el proceso web, o sea ENTRADA NO CONFIABLE. Por eso el
# nombre se valida dos veces (patron y `realpath` dentro de `DB_BACKUP_DIR`) y
# se exige archivo regular, sin symlink y de root. Cualquier fallo escribe el
# estado y sale SIN ejecutar `pg_restore`.
#
# El sitio se reinicia en un `trap EXIT` y no al final del camino feliz: si el
# restore falla a mitad, el panel tiene que volver para que el operador vea el
# error y restaure el respaldo de seguridad. Dejarlo caido convierte un fallo
# recuperable en una salida por SSH.
# >>> TEST-BLOCK: restore-mode
restore_services_stopped=0
upload_staged_file=''

restart_stopped_services() {
    [ "$restore_services_stopped" -eq 1 ] || return 0
    restore_services_stopped=0
    "$SYSTEMCTL" start "$GUNICORN_UNIT" "$HUEY_UNIT" \
        || warn "No se pudieron levantar $GUNICORN_UNIT y $HUEY_UNIT. Levantalos a mano: systemctl start $GUNICORN_UNIT $HUEY_UNIT"
}

resolve_upload_staged_file() {
    local name=$1 dir file
    valid_backup_name "$name" || return 1
    dir=$(realpath -e "$DB_UPLOAD_STAGING_DIR" 2>/dev/null) || return 1
    file=$(realpath -e "$DB_UPLOAD_STAGING_DIR/$name" 2>/dev/null) || return 1
    [ "$(dirname "$file")" = "$dir" ] || return 1
    [ -f "$file" ] || return 1
    [ ! -L "$DB_UPLOAD_STAGING_DIR/$name" ] || return 1
    printf '%s\n' "$file"
}

if [ "$MODE" = restore ] || [ "$MODE" = restore-request ]; then
    REQUESTED_BY=''
    restore_source=''
    restore_original_name=''
    if [ "$MODE" = restore-request ]; then
        [ -e "$DB_RESTORE_REQUEST_FILE" ] \
            || die "No existe $DB_RESTORE_REQUEST_FILE: no hay nada que restaurar."
        REQUESTED_BY=$(read_requested_by "$DB_RESTORE_REQUEST_FILE")
        restore_name=$(read_restore_file "$DB_RESTORE_REQUEST_FILE")
        restore_source=$(read_restore_source "$DB_RESTORE_REQUEST_FILE" 2>/dev/null || true)
        restore_original_name=$(read_restore_original_name "$DB_RESTORE_REQUEST_FILE" 2>/dev/null || true)
        rm -f "$DB_RESTORE_REQUEST_FILE"
    else
        restore_name=$(basename "$RESTORE_FILE")
    fi

    DB_OP_STARTED_AT=$(date -Is)

    if ! command -v pg_restore >/dev/null 2>&1; then
        write_db_status restore failed 'No hay pg_restore en el servidor.'
        write_db_manifest
        die "No hay pg_restore en el PATH: sin pg_restore no hay restauracion.
  Instalalo con: apt-get install -y postgresql-client"
    fi

    if [ "$restore_source" = upload ]; then
        if ! upload_staged_file=$(resolve_upload_staged_file "$restore_name"); then
            write_db_status restore failed 'El dump subido no es valido.'
            write_db_manifest
            die "Dump subido invalido: '$restore_name'."
        fi
        if ! pg_restore --list "$upload_staged_file" >/dev/null 2>&1; then
            rm -f "$upload_staged_file"
            write_db_status restore failed 'El archivo subido no es un dump PostgreSQL valido.'
            write_db_manifest
            die "El archivo subido no es un dump PostgreSQL custom valido."
        fi
        install -d -m 0700 -o root -g root "$DB_BACKUP_DIR"
        restore_file="$DB_BACKUP_DIR/webcmp-$(date -u +%Y%m%dT%H%M%SZ)-uploaded.dump"
        mv -f "$upload_staged_file" "$restore_file"
        chown root:root "$restore_file"
        chmod 0600 "$restore_file"
        upload_staged_file=''
        restore_name=$(basename "$restore_file")
        log "Dump subido validado: ${restore_original_name:-$restore_name}"
    else
        if ! restore_file=$(resolve_backup_file "$restore_name"); then
            write_db_status restore failed 'El respaldo pedido no existe o no es valido.'
            write_db_manifest
            die "Respaldo invalido: '$restore_name'. Tiene que ser un .dump de root dentro de $DB_BACKUP_DIR."
        fi
    fi

    write_db_status restore running 'Restauracion en curso: el sitio se reinicia y vuelve solo.' "$restore_name"
    log "Restauracion de $(basename "$restore_file")"

    safety_file="$DB_BACKUP_DIR/webcmp-$(date -u +%Y%m%dT%H%M%SZ)-pre-restore.dump"
    if ! db_dump "$safety_file"; then
        rm -f "$safety_file"
        [ -n "$upload_staged_file" ] && rm -f "$upload_staged_file"
        write_db_status restore failed 'No se pudo tomar el respaldo de seguridad; no se restauro nada.' "$restore_name"
        write_db_manifest
        die "Fallo el respaldo de seguridad. No se toco la base."
    fi
    chmod 0600 "$safety_file"
    log "Respaldo de seguridad: $safety_file"

    trap restart_stopped_services EXIT

    log "Parando $GUNICORN_UNIT y $HUEY_UNIT"
    "$SYSTEMCTL" stop "$GUNICORN_UNIT" "$HUEY_UNIT" || warn "Algun servicio no estaba corriendo."
    restore_services_stopped=1

    if db_restore "$restore_file"; then
        restore_status=ok
        restore_message='Restauracion completada.'
        restore_rc=0
    else
        restore_status=failed
        restore_message='La restauracion fallo. El sitio se levanto igual.'
        restore_rc=1
    fi

    restart_stopped_services
    write_db_manifest
    write_db_status restore "$restore_status" "$restore_message" \
        "$(basename "$restore_file")" "$(basename "$safety_file")"
    exit "$restore_rc"
fi
# <<< TEST-BLOCK: restore-mode

# La trampa es EXIT y no ERR. No es indistinto: `trap ... ERR` NO se dispara
# cuando el script hace `exit`, y `die()` -que es como termina practicamente todo
# el deploy, incluido el health check- justamente hace `exit 1`. Con ERR, un deploy
# que migraba y despues fallaba en el health check se dejaba el servidor en el
# commit roto: el rollback era inalcanzable justo en el caso para el que existe.
# Verificado en el servidor de prueba: fallo forzado del health check, el codigo
# se quedo en el commit nuevo y el aviso de revertido nunca apareció.
#
# EXIT cubre las dos salidas: un comando que falla (set -e mata el script y el
# status es el del comando) y un `exit` explicito de `die`. El caso status==0
# esta contemplado mas abajo y no hace nada.
trap rollback EXIT

# --------------------------------------------------------------------------
# 1. Codigo
# --------------------------------------------------------------------------

progress code

if [ -n "$(gitapp status --porcelain --untracked-files=no)" ]; then
    die "El checkout tiene cambios versionados sin commitear. Se aborta para no perderlos:
  sudo -u $DEPLOY_USER git -C $APP_DIR status
  sudo -u $DEPLOY_USER git -C $APP_DIR diff

El \`sudo -u\` no es decorativo: el checkout es de $DEPLOY_USER y git se niega a
operar sobre un repo de otro usuario."
fi

gitapp fetch --quiet origin
gitapp checkout --force --quiet "$target_sha"
current_sha=$(gitapp rev-parse HEAD)

# 1a. Sync de artefactos root
#
# Extrae los scripts y unidades del manifest (root-bundle.manifest) del SHA que
# acabo de checkout, y los instala atómicamente en /usr/local/sbin/ y
# /etc/systemd/system/. No lee el working tree del checkout (es de $DEPLOY_USER):
# solo git show contra el espejo root (root:root). Si el sync falla, no aborta el
# deploy: el script instalado sigue siendo root-owned y conocido, y
# `missing_units` detecta la unidad que faltó como red de seguridad.
#
# El espejo se actualiza con `webcmp-sync.timer` (diario, 04:30). El sync que
# corre aca solo extrae; no hace fetch. Si el SHA no esta en el espejo (deploy
# a un commit muy reciente), el sync lo reporta y `missing_units` sigue cubriendo.
if [ -x /usr/local/sbin/webcmp-deploy-sync.sh ]; then
    # `--refresh`: el commit que acabo de checkout puede ser el mas reciente de
    # main, y el espejo (diario a las 04:30) no lo tiene todavia. El fetch del
    # espejo es barato (solo refs/heads/main) y evita un sync que falle por no
    # encontrar el SHA.
    /usr/local/sbin/webcmp-deploy-sync.sh --quiet --refresh --sha "$current_sha" \
        || warn "Sync de artefactos root fallo (fail-open; missing_units cubre el hueco)."
fi

# 1b. Unidades systemd que este commit necesita
#
# Justo aca: despues del checkout, porque una unidad que agrega este mismo commit
# recien aparece en el arbol nuevo, y antes de pip/migrate, porque el rollback
# devuelve el codigo y no deshace nada de lo que se haya aplicado despues.
missing=$(missing_units)
if [ -n "$missing" ]; then
    die "Este commit necesita unidades systemd que no estan instaladas:
$(printf '  %s\n' $missing)

El deploy no las instala a proposito: corre como root y el checkout lo escribe
$DEPLOY_USER, asi que copiar units desde ahi seria ejecutar como root un archivo
que el proceso web puede editar.

Instalalas como root y volve a desplegar:
  sudo bash $APP_DIR/deploy/install-apply-units.sh   # boton 'Aplicar cambios'
  sudo bash $APP_DIR/deploy/install.sh               # el resto de las unidades"
fi

# 2. Dependencias
progress deps
log "Instalando requirements/prod.txt"
# `--exact`: instala el archivo y elimina lo que ya no esta listado. Es lo que
# evita que el venv derive (`pip install -r` nunca desinstala). Mismo comando que
# `install.sh` y que el rollback: si difieren, el set reconstruido no es el mismo.
sudo -u "$DEPLOY_USER" env "UV_CACHE_DIR=$UV_CACHE_DIR" \
    "$UV" pip install --quiet --exact --python "$UV_PYTHON" -r "$APP_DIR/requirements/prod.txt"
# La poda puede dejar un venv sin un paquete que algo importa sin declararlo.
# `pip check` no ve imports, pero si ve conflictos de version, que es el otro modo
# de romperse. Es fatal aca: el rollback todavía puede revertirlo.
sudo -u "$DEPLOY_USER" env "UV_CACHE_DIR=$UV_CACHE_DIR" \
    "$UV" pip check --python "$UV_PYTHON"

# 3. Gates: migraciones versionadas y configuracion REAL de produccion
#
# Los dos gates se corren como un solo comando de negocio (`manage deploy_check`)
# en lugar de dos llamadas sueltas. Si un cambio de modelo llega sin su migracion,
# el deploy aborta ACA, antes de tocar la base. El `--check` de configuracion
# verifica que la SECRET_KEY se descifra, que DB_* apunta al PostgreSQL real y
# que EMAIL_BACKEND no es el de consola.
#
# `security.W008` (SECURE_SSL_REDIRECT) NO aparece: production.py lo silencia a
# proposito, porque el TLS y el redirect los termina el proxy. Ese silencio esta
# en SILENCED_SYSTEM_CHECKS, no en el --fail-level del comando.
progress checks
log "Gates: migraciones y configuracion"
manage deploy_check

# 5. Respaldo: solo si hay migraciones pendientes
#
# Va DESPUES de los dos gates a proposito. Un commit que no pasa
# `makemigrations --check` o `check --deploy` no toca la base, asi que respaldar
# ahi seria llenar el disco por deploys que abortan antes de migrar.
progress backup
if pending_migrations; then
    log "Migraciones pendientes: respaldando la base antes de aplicar"
    command -v pg_dump >/dev/null 2>&1 \
        || die "No hay pg_dump en el PATH: sin respaldo no se aplican migraciones.
  Instalalo con: apt-get install -y postgresql-client"
    # Los dos SHA cortos se resuelven aca: `$2` puede venir como nombre de ref
    # (es el "ref-de-respaldo" del uso), y cortarle los primeros 7 caracteres a
    # "main" da "main", que en el nombre del archivo no dice nada.
    dump_from=$(gitapp rev-parse --short "$previous_sha" 2>/dev/null || printf 'prev')
    db_dump_file="$DB_BACKUP_DIR/webcmp-$(date -u +%Y%m%dT%H%M%SZ)-${dump_from}-to-${current_sha:0:7}.dump"
    if ! db_dump "$db_dump_file"; then
        rm -f "$db_dump_file"
        die "El respaldo de la base fallo. NO se aplicaron migraciones."
    fi
    chmod 0600 "$db_dump_file"
    log "Respaldo: $db_dump_file ($(du -h "$db_dump_file" | cut -f1))"
    printf '  Restaurar: pg_restore -d <base> --clean --if-exists %s\n' "$db_dump_file"
    prune_db_backups
else
    log "Sin migraciones pendientes: no se respalda la base"
fi

# 6. Aplicar: migraciones, grupos de rol y estaticos
#
# Antes de que el codigo nuevo atienda un solo request. El comando
# `manage deploy_apply` ejecuta en orden: `migrate`, `migrate --check`,
# `create_role_groups` (idempotente, los permisos de un modelo nuevo existen
# recien despues de migrate) y `collectstatic`. Si un paso falla, aborta con el
# paso nombrado en el mensaje, no un exit 1 anonimo.
progress apply
log "Aplicando migraciones, grupos y estaticos"
manage deploy_apply
migrated=1

# 7. Reinicio
#
# `systemctl reload` (SIGHUP) NO alcanza para un despliegue: Gunicorn hace que el
# master recargue su configuracion y los workers se re-forkean desde el master.
# El master tiene el codigo viejo en memoria, asi que los workers nuevos tambien.
# El sitio serviria el template viejo con los estaticos nuevos.
progress restart
log "Reiniciando $GUNICORN_UNIT y $HUEY_UNIT"
systemctl restart "$GUNICORN_UNIT"
systemctl restart "$HUEY_UNIT"

systemctl is-active --quiet "$GUNICORN_UNIT" || die "$GUNICORN_UNIT quedo inactivo."
systemctl is-active --quiet "$HUEY_UNIT" || die "$HUEY_UNIT quedo inactivo."

# 7b. Boton "Aplicar cambios"
#
# Antes del health check: si la unidad no arranca, el deploy aborta y revierte
# igual que con cualquier otro servicio caido, y el health check no verifica un
# sitio que no va a tener el boton operativo.
ensure_apply_path

# --------------------------------------------------------------------------
# 8. Health check
# --------------------------------------------------------------------------
#
# Por defecto (HEALTHCHECK_URL vacio) sale al puerto 443 de 127.0.0.1 con el SNI
# y el Host correctos: atraviesa Nginx, TLS y el socket de Gunicorn, o sea el
# camino completo, sin salir del servidor y sin depender de que DNS resuelva
# desde aca. Es el comportamiento de siempre y no se toca.
#
# Con proxy EXTERNO (Nginx Proxy Manager) ese recorrido no existe: el 443 de
# esta maquina no lo escucha nadie. Por eso el destino es parametrizable:
#
#   HEALTHCHECK_URL (que se consulta) + HEALTHCHECK_RESOLVE (--resolve) +
#   HEALTHCHECK_UNIX_SOCKET (--unix-socket) + HEALTHCHECK_HOST_HEADER (Host:)
#
# Las cuatro estan validadas en el arranque (validate_healthcheck_target): un
# valor mal formado tiene que morir con un mensaje que diga cual es, no con un
# `000` veinte segundos mas tarde.
#
# Un sitio en modo de mantenimiento contesta 503 a proposito, y ese es el estado
# en el que se despliega: "Aplicar cambios" del panel exige la ventana de
# mantenimiento abierta. `health_verdict` distingue ese 503 de una caida real.
progress healthcheck
log "Health check"

hc_url=${HEALTHCHECK_URL:-https://$PUBLIC_HOSTNAME/}
hc_args=(--silent --show-error --output /dev/null --write-out '%{http_code}' --max-time 15)

if [ -n "$HEALTHCHECK_UNIX_SOCKET" ]; then
    hc_args+=(--unix-socket "$HEALTHCHECK_UNIX_SOCKET")
elif [ -z "$HEALTHCHECK_URL" ]; then
    # Sin URL explicita: el comportamiento de siempre, 443 en 127.0.0.1 con SNI.
    hc_args+=(--resolve "$PUBLIC_HOSTNAME:443:127.0.0.1")
elif [ "$HEALTHCHECK_RESOLVE" = none ]; then
    : # el operador escribio la palabra `none`: salir por DNS de verdad
elif [ -n "$HEALTHCHECK_RESOLVE" ]; then
    hc_args+=(--resolve "$HEALTHCHECK_RESOLVE")
elif [ -z "$HEALTHCHECK_RESOLVE_DEFINED" ]; then
    # La clave no estaba en deploy.env y hay una URL: el default razonable es el
    # mismo --resolve de siempre, para no depender del DNS del servidor.
    hc_args+=(--resolve "$PUBLIC_HOSTNAME:443:127.0.0.1")
fi
# Con socket unix NO se pone --resolve ni aunque este definido: cuando el
# transporte es el socket, curl no resuelve ningun nombre y el flag queda como
# ruido. Un `--resolve` colado ahi en un deploy con proxy externo es la clase de
# cosa que hace que un health check falle por una opcion que no aplica.
[ -n "$HEALTHCHECK_HOST_HEADER" ] && hc_args+=(--header "Host: $HEALTHCHECK_HOST_HEADER")
# `--insecure` solo si el operador lo pidio explicitamente en deploy.env.
[ -n "$HEALTHCHECK_INSECURE" ] && hc_args+=(--insecure)

printf '  destino: %s' "$hc_url"
[ -n "$HEALTHCHECK_UNIX_SOCKET" ] && printf ' (socket %s)' "$HEALTHCHECK_UNIX_SOCKET"
printf '\n'

# `|| true`, no `|| echo 000`. `--write-out '%{http_code}'` YA imprime `000` cuando
# curl no logra conectarse, asi que un `|| echo 000` anade un segundo 000 y la
# variable queda con `000000`. Ese valor no matchea el patron `000` del case de
# `health_verdict`: un deploy con el sitio caido caia en el `*)` y decia "El sitio
# responde 000000, se esperaba 2xx o 3xx", que no dice nada. El `000)` con el
# mensaje del certificado autofirmado, que es el diagnostico util, era
# inalcanzable.
code=$(curl "${hc_args[@]}" "$hc_url" || true)

# >>> TEST-BLOCK: health-verdict
# El modo de mantenimiento deja el sitio en 503 a proposito: el middleware
# responde la pagina de mantenimiento a todo visitante anonimo y solo deja
# pasar /login/ para que el operador pueda restaurarlo. Ese 503 no es una
# caida, pero tampoco se puede dar por bueno sin comprobar nada: si el flag
# esta encendido, se verifica que la aplicacion siga atendiendo en la ruta
# exenta antes de dar el deploy por bueno.
#
# La pregunta al flag va por `manage`, en el mismo transient unit que el resto
# del deploy (ENCRYPTION_KEY, PRODUCTION=1 y el usuario del sitio). Si no se
# puede leer —base caida, venv roto— el resultado es "no se pudo confirmar" y
# se aborta como antes: sin evidencia de que sea mantenimiento, un 503 sigue
# siendo una caida.
#
# Sin redirigir el stderr a `/dev/null`: el de `systemd-run` —por que no arranco
# la unidad— es la mitad de ese diagnostico y tiene que llegar al journal. El
# stderr de la unidad no entra aca (`run_in_unit` lo manda al stdout) y el
# filtro de la respuesta es `grep -qx True`.
site_in_maintenance() {
    manage shell -c \
        'from apps.core.models import SiteConfiguration as S; c = S.objects.first(); print(c is not None and c.maintenance_mode)' \
        | grep -qx True
}

# La ruta exenta con los mismos argumentos de transporte que el health check
# principal: mismo proxy, mismo Host, mismo TLS. Si /login/ no contesta 2xx o
# 3xx el problema no es el modo de mantenimiento y el deploy aborta.
health_probe_login() {
    curl "${hc_args[@]}" "${hc_url%/}/login/" || true
}

# health_verdict <codigo>
#
# La decision del health check, separada del curl: las pruebas la ejercitan sin
# tocar la red ni el sistema.
health_verdict() {
    local code=$1 code_login
    case "$code" in
        2* | 3*) log "El sitio responde $code." ;;
        503)
            if site_in_maintenance; then
                code_login=$(health_probe_login)
                case "$code_login" in
                    2* | 3*)
                        log "El sitio responde 503 con el modo de mantenimiento encendido."
                        log "  La pagina publica no se verifica en esa ventana; /login/ responde $code_login."
                        ;;
                    *)
                        die "El modo de mantenimiento esta encendido pero /login/ responde ${code_login:-sin respuesta}.
La aplicacion no esta atendiendo: mira journalctl -u $GUNICORN_UNIT."
                        ;;
                esac
            else
                die "El sitio responde 503 y el modo de mantenimiento no lo explica, se esperaba 2xx o 3xx.
Mira journalctl -u $GUNICORN_UNIT: un 503 aca puede ser la pagina de
mantenimiento con el flag apagado, o una caida real de la aplicacion."
            fi
            ;;
        000)
            if [ -n "${HEALTHCHECK_INSECURE:-}" ]; then
                die "Sin respuesta aun con --insecure (ver journalctl -u $GUNICORN_UNIT)."
            fi
            if [ -n "$HEALTHCHECK_UNIX_SOCKET" ]; then
                die "Sin respuesta de $hc_url por el socket $HEALTHCHECK_UNIX_SOCKET.
El health check configurado va directo a Gunicorn, no al sitio: si contesta 000,
el problema esta en el servicio. Mira journalctl -u $GUNICORN_UNIT y que exista
$HEALTHCHECK_UNIX_SOCKET con el servicio arriba."
            fi
            die "Sin respuesta de $hc_url.
Si el servidor tiene un certificado autofirmado, poné
HEALTHCHECK_INSECURE=1 en $CONFIG para este servidor de prueba.
NUNCA en produccion: --insecure deja de detectar un certificado vencido o de otro
dominio, que es exactamente lo que el health check deberia estar mirando.
Si el proxy es externo, revisá que el Nginx local de esta maquina este arriba
(systemctl status nginx) y que HEALTHCHECK_RESOLVE apunte a 127.0.0.1 en el
puerto HTTP del instalador, no al 443: el 443 de esta maquina no lo escucha nadie."
            ;;
        *) die "El sitio responde $code, se esperaba 2xx o 3xx." ;;
    esac
}
# <<< TEST-BLOCK: health-verdict

health_verdict "$code"

# Desarma la trampa antes de imprimir el resumen: si fallara un `git rev-parse`
# aca, el rollback intentaria volver al commit anterior... que es este mismo.
trap - ERR EXIT

# Estado para el panel: el commit que quedo sirviendo. Se escribe al final y de
# forma atomica porque el panel lo lee en cada visita al dashboard; un archivo a
# medias haria que "hay actualizacion" parpadee sin motivo.
install -d -m 0755 "$(dirname "$DEPLOYED_STATE")"
gitapp rev-parse HEAD > "$DEPLOYED_STATE.tmp"
chmod 0644 "$DEPLOYED_STATE.tmp"
mv -f "$DEPLOYED_STATE.tmp" "$DEPLOYED_STATE"

log "Desplegado $(gitapp rev-parse --short HEAD)."
printf '  Web:  %s\n' "$hc_url"
printf '  Logs: journalctl -u %s -f\n' "$GUNICORN_UNIT"
printf '  Huey: journalctl -u %s -f\n' "$HUEY_UNIT"
printf '  Volver atras: sudo %s %s\n' "$0" "$previous_sha"
