# Camino feliz: fases en orden, estado ok y SHA desplegado (S2, tarea 2.5).
#
# El panel necesita tres cosas ciertas al terminar: el estado `ok`, el SHA que
# quedo sirviendo en `deployed`, y el progreso en la ultima fase. Y el orden de
# las fases es contrato: los gates antes de tocar la base, las migraciones antes
# de levantar el stack, el health check al final.
#
# Se ejecuta con `source` desde run.sh; no se corre solo.

dt_ok_dir=$(scratch_dir)
dt_setup "$dt_ok_dir"

dt_ok_out=$(dt_run "$dt_ok_dir" STUB_LS_REMOTE="$DT_TARGET_SHA")
dt_ok_rc=$?

assert_eq 'exito: sale 0' 0 "$dt_ok_rc"
assert_contains 'exito: el estado queda en ok' '"status": "ok"' "$(dt_status "$dt_ok_dir")"
assert_contains 'exito: el estado reporta el SHA desplegado' \
    "$DT_TARGET_SHA" "$(dt_status "$dt_ok_dir")"
assert_not_contains 'exito: el estado no queda abierto' \
    '"finished_at": null' "$(dt_status "$dt_ok_dir")"
assert_eq 'exito: deployed lleva el SHA nuevo' \
    "$DT_TARGET_SHA" "$(tr -d '[:space:]' <"$dt_ok_dir/deployed" 2>/dev/null)"
assert_contains 'exito: el progreso queda en el ultimo paso' \
    '"step": "healthcheck"' "$(dt_progress "$dt_ok_dir")"
assert_contains 'exito: el log del panel lleva la salida del ejecutor' \
    'Desplegado' "$(dt_log "$dt_ok_dir")"
assert_not_contains 'exito: sin migraciones pendientes no respalda' \
    'pg_dump' "$(dt_commands "$dt_ok_dir")"

# Orden de las fases, por numero de linea de cada comando en el registro.
dt_ok_order=$(
    dt_commands "$dt_ok_dir" | awk '
        /git .* checkout/ && !g { g = NR }
        /docker compose .* build/ && !b { b = NR }
        /deploy_check/ && !c { c = NR }
        /deploy_apply/ && !a { a = NR }
        /docker compose .* up -d/ && !u { u = NR }
        END {
            if (g && b && c && a && u && g < b && b < c && c < a && a < u) {
                print "en orden"
            }
        }
    '
)
assert_eq 'exito: code, deps, checks, apply, restart en orden' 'en orden' "$dt_ok_order"

assert_file 'exito: el log del intento existe' "$dt_ok_dir/state/deploy.log"
assert_eq 'exito: el log queda legible para el proceso web' \
    644 "$(stat -c '%a' "$dt_ok_dir/state/deploy.log" 2>/dev/null)"
assert_eq 'exito: el estado queda legible para el proceso web' \
    644 "$(stat -c '%a' "$dt_ok_dir/state/deploy-status.json" 2>/dev/null)"
assert_not_contains 'exito: por defecto curl verifica el certificado' \
    '--insecure' "$(dt_commands "$dt_ok_dir")"

# --- HEALTHCHECK_INSECURE=1: laboratorio con certificado autofirmado ---------
#
# El lab sirve https://localhost/ con un certificado propio; sin `-k` el health
# check falla por TLS y el despliegue se revertiria solo. La opcion tiene que
# llegar a curl solo cuando el operador la pide.

dt_insecure_dir=$(scratch_dir)
dt_setup "$dt_insecure_dir"

dt_insecure_out=$(dt_run "$dt_insecure_dir" \
    STUB_LS_REMOTE="$DT_TARGET_SHA" \
    HEALTHCHECK_INSECURE=1)
dt_insecure_rc=$?

assert_eq 'healthcheck inseguro: el despliegue sale 0' 0 "$dt_insecure_rc"
assert_contains 'healthcheck inseguro: curl lleva -k' \
    '--insecure' "$(dt_commands "$dt_insecure_dir")"
assert_eq 'healthcheck inseguro: el SHA desplegado es el nuevo' \
    "$DT_TARGET_SHA" "$(tr -d '[:space:]' <"$dt_insecure_dir/deployed" 2>/dev/null)"
