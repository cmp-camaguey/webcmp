# Archivo de entorno: lectura, errores y la ruta que le pasa la unidad (S7, S9).
#
# Este archivo se lee con `source`, o sea que es shell. Dos cosas se rompieron de
# verdad en el laboratorio y por eso estan cubiertas aca:
#
#   1. `COMPOSE_ARGS=-f docker-compose.yml` sin comillas es una asignacion
#      seguida de un comando inexistente. El error de sintaxis mataba el wrapper
#      ANTES de consumir la peticion: el panel quedaba bloqueado, con el
#      `deploy-request` en disco y el `.path` sin reaccionar (PathExists= solo
#      mira la transicion ausente->presente).
#   2. La unidad no pasaba `CONFIG=`, asi que una instalacion bajo el HOME leia
#      `/etc/webcmp/deploy-docker.env` y caia en `/var/lib/webcmp`.
#
# Se ejecuta con `source` desde run.sh; no se corre solo.

# --- Un archivo roto no bloquea el panel ------------------------------------

dt_cfg_dir=$(scratch_dir)
dt_setup "$dt_cfg_dir"

printf 'COMPOSE_ARGS=-f docker-compose.yml\n' >"$dt_cfg_dir/roto.env"
printf '{"requested_by": "prueba"}\n' >"$dt_cfg_dir/state/deploy-request"

dt_cfg_out=$(dt_run "$dt_cfg_dir" STUB_LS_REMOTE="$DT_TARGET_SHA" CONFIG="$dt_cfg_dir/roto.env")
dt_cfg_rc=$?

assert_eq 'config roto: el intento falla' 1 "$dt_cfg_rc"
assert_contains 'config roto: el estado queda en failed' '"status": "failed"' "$(dt_status "$dt_cfg_dir")"
assert_no_file 'config roto: la peticion se consume' "$dt_cfg_dir/state/deploy-request"
assert_contains 'config roto: el log dice que el archivo no se pudo leer' \
    'no se pudo leer' "$(dt_log "$dt_cfg_dir")"
assert_not_contains 'config roto: no se resuelve el destino' \
    'git ls-remote' "$(dt_commands "$dt_cfg_dir")"

# --- Un archivo valido se usa -------------------------------------------------

dt_cfgok_dir=$(scratch_dir)
dt_setup "$dt_cfgok_dir"
: >"$dt_cfgok_dir/app/otro.yml"

printf 'COMPOSE_ARGS="-f otro.yml"\nHEALTHCHECK_URL="https://localhost/salud/"\n' \
    >"$dt_cfgok_dir/bueno.env"

dt_cfgok_out=$(dt_run "$dt_cfgok_dir" STUB_LS_REMOTE="$DT_TARGET_SHA" CONFIG="$dt_cfgok_dir/bueno.env")
dt_cfgok_rc=$?

assert_eq 'config valido: el despliegue sale 0' 0 "$dt_cfgok_rc"
assert_contains 'config valido: COMPOSE_ARGS sale del archivo' \
    '-f otro.yml' "$(dt_commands "$dt_cfgok_dir")"
assert_contains 'config valido: la URL del health check sale del archivo' \
    'https://localhost/salud/' "$(dt_commands "$dt_cfgok_dir")"

# El ejecutor rearma el stack con `docker compose up -d`. Si no exporta el lado
# del host del estado, el contenedor reaparece montando `/var/lib/webcmp` y el
# panel escribe la peticion en un directorio que nadie mira.
assert_contains 'compose: exporta WEBCOMP_STATE_DIR con STATE_DIR' \
    "WEBCOMP_STATE_DIR=$dt_cfgok_dir/state" "$(dt_commands "$dt_cfgok_dir")"
assert_not_contains 'compose: el uid no queda vacio' \
    'HOST_UID= HOST_GID= ' "$(dt_commands "$dt_cfgok_dir")"
assert_contains 'compose: corre desde el checkout (COMPOSE_ARGS es relativo)' \
    "cwd $dt_cfgok_dir/app" "$(dt_commands "$dt_cfgok_dir")"

# --- El ejecutor se resuelve al lado del wrapper -----------------------------
#
# La unidad pasa `CONFIG=` pero no `DEPLOY_SCRIPT=`: el wrapper tiene que
# encontrar al ejecutor en su propio directorio. Con la ruta de servidor
# hardcodeada, una instalacion bajo el HOME fallaba en el preflight.

dt_sib_dir=$(scratch_dir)
dt_setup "$dt_sib_dir"
dt_sib_out=$(dt_run "$dt_sib_dir" STUB_LS_REMOTE="$DT_TARGET_SHA" DEPLOY_SCRIPT=)
dt_sib_rc=$?

assert_eq 'wrapper: sin DEPLOY_SCRIPT encuentra el ejecutor de al lado' 0 "$dt_sib_rc"
assert_contains 'wrapper: el despliegue termina en ok' \
    '"status": "ok"' "$(dt_status "$dt_sib_dir")"

# --- La unidad pasa la ruta del archivo de entorno --------------------------
#
# Estatico a proposito: el `Environment=CONFIG=` es lo unico que impide que una
# instalacion bajo el HOME lea el archivo de servidor. Un cambio en el unit que lo
# borre no lo detecta ningun otro test, porque los tests le pasan `CONFIG=` a mano.

dt_unit_service=$(cat "$REPO_ROOT/deploy/docker/units/webcmp-docker-autodeploy.service" 2>/dev/null)
assert_contains 'unidad: declara Environment=CONFIG=' \
    'Environment=CONFIG=' "$dt_unit_service"

dt_installer=$(cat "$REPO_ROOT/deploy/docker/install-docker-units.sh" 2>/dev/null)
assert_contains 'instalador: reescribe CONFIG con la ruta real' \
    'Environment=CONFIG=/etc/webcmp/deploy-docker.env<>Environment=CONFIG=$CONFIG_FILE' \
    "$dt_installer"
# El ejemplo y los scripts tienen rutas de servidor. Si el instalador deja de
# renderizarlas, una instalacion bajo el HOME leeria el checkout de produccion.
assert_contains 'instalador: reescribe APP_DIR' \
    'APP_DIR=/srv/webcmp<>APP_DIR=$APP_DIR' "$dt_installer"
assert_contains 'instalador: reescribe DB_BACKUP_DIR' \
    'DB_BACKUP_DIR=/var/backups/webcmp<>DB_BACKUP_DIR=$DB_BACKUP_DIR' "$dt_installer"
