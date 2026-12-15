# Destino resuelto por `git ls-remote`, no por la peticion (S4, tarea 2.4).
#
# `expected_sha` es informativo: lo escribe el proceso web y no puede decidir que
# se despliega. El unico destino valido es el que devuelve `git ls-remote`, y
# tiene que tener forma de SHA de 40 hex. Si el remoto responde otra cosa, no se
# toca el checkout.
#
# Se ejecuta con `source` desde run.sh; no se corre solo.

# --- expected_sha distinto: manda el remoto ---------------------------------

dt_target_dir=$(scratch_dir)
dt_setup "$dt_target_dir"
printf '{"requested_by": "test", "expected_sha": "%s", "requested_at": "2026-01-01T00:00:00+00:00"}\n' \
    "$DT_OTHER_SHA" >"$dt_target_dir/state/deploy-request"

dt_target_out=$(dt_run "$dt_target_dir" STUB_LS_REMOTE="$DT_TARGET_SHA")
dt_target_rc=$?

assert_eq 'destino: expected_sha distinto no rompe el despliegue' 0 "$dt_target_rc"
assert_contains 'destino: hace checkout del SHA del remoto' \
    "checkout --force --quiet $DT_TARGET_SHA" "$(dt_commands "$dt_target_dir")"
assert_not_contains 'destino: NO hace checkout del expected_sha' \
    "checkout --force --quiet $DT_OTHER_SHA" "$(dt_commands "$dt_target_dir")"
assert_eq 'destino: el checkout queda en el SHA del remoto' \
    "$DT_TARGET_SHA" "$(cat "$dt_target_dir/app/HEAD")"
assert_eq 'destino: el SHA desplegado es el del remoto' \
    "$DT_TARGET_SHA" "$(tr -d '[:space:]' <"$dt_target_dir/deployed" 2>/dev/null)"
assert_contains 'destino: el estado reporta el SHA del remoto' \
    "$DT_TARGET_SHA" "$(dt_status "$dt_target_dir")"

# --- Remoto con algo que no es un SHA: no se toca nada -----------------------

dt_bad_dir=$(scratch_dir)
dt_setup "$dt_bad_dir"

dt_bad_out=$(dt_run "$dt_bad_dir" STUB_LS_REMOTE='deadbeef')
dt_bad_rc=$?

assert_eq 'destino invalido: sale con 1' 1 "$dt_bad_rc"
assert_contains 'destino invalido: explica que no se pudo resolver la rama' \
    'No se pudo resolver' "$dt_bad_out"
# Sin destino no hay intento: igual que `autodeploy.sh`, no se escribe estado.
# El panel sigue mostrando la ultima corrida real y el boton queda disponible.
assert_no_file 'destino invalido: no escribe un estado de un intento que no existio' \
    "$dt_bad_dir/state/deploy-status.json"
assert_not_contains 'destino invalido: no hace checkout' \
    'checkout' "$(dt_commands "$dt_bad_dir")"
assert_eq 'destino invalido: el checkout no se movio' \
    "$DT_PREVIOUS_SHA" "$(cat "$dt_bad_dir/app/HEAD")"
assert_no_file 'destino invalido: no escribe el SHA desplegado' "$dt_bad_dir/deployed"
