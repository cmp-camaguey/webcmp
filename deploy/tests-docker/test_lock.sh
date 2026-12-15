# Lock tomado: sale 0 sin desplegar y consume la peticion (S4, tarea 2.3).
#
# Dos cosas se prueban juntas porque el orden entre ellas es la decision:
#
#   1. Un segundo intento no despliega ni escribe estado: el primero sigue en
#      curso y el commit a desplegar es el mismo.
#   2. La peticion se consume ANTES del lock. Si quedara en disco, el `O_EXCL`
#      del panel bloquearia todas las peticiones siguientes hasta que alguien la
#      borrara a mano, y `PathExists=` no volveria a dispararse.
#
# Se ejecuta con `source` desde run.sh; no se corre solo.

dt_lock_dir=$(scratch_dir)
dt_setup "$dt_lock_dir"
printf '{"requested_by": "test", "expected_sha": null, "requested_at": "2026-01-01T00:00:00+00:00"}\n' \
    >"$dt_lock_dir/state/deploy-request"

# El lock lo toma este shell con un fd propio; el wrapper lo encuentra tomado.
exec 8>"$dt_lock_dir/state/autodeploy.lock"
flock -n 8 || printf 'AVISO: no se pudo tomar el lock de prueba\n'

dt_lock_out=$(dt_run "$dt_lock_dir" STUB_LS_REMOTE="$DT_TARGET_SHA")
dt_lock_rc=$?

exec 8>&-

assert_eq 'lock tomado: sale 0 (no es un fallo)' 0 "$dt_lock_rc"
assert_contains 'lock tomado: avisa que ya hay un ejecutor' \
    'Ya hay un ejecutor corriendo' "$dt_lock_out"
assert_no_file 'lock tomado: consume la peticion antes de rendirse' \
    "$dt_lock_dir/state/deploy-request"
assert_no_file 'lock tomado: no escribe estado' "$dt_lock_dir/state/deploy-status.json"
assert_not_contains 'lock tomado: no consulta el remoto' \
    'ls-remote' "$(dt_commands "$dt_lock_dir")"
assert_eq 'lock tomado: no mueve el checkout' \
    "$DT_PREVIOUS_SHA" "$(cat "$dt_lock_dir/app/HEAD")"
