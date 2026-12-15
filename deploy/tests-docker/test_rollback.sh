# Health check fallido: rollback al commit anterior (S5, tarea 2.6).
#
# El caso que justifica el rollback: el codigo nuevo esta aplicado, el stack
# levantado y el sitio no responde. Hay que volver al commit que funcionaba,
# reconstruir, levantar y dejar el estado `failed` para el panel. Las migraciones
# NO se revierten y el aviso lo dice nombrando el respaldo.
#
# Se ejecuta con `source` desde run.sh; no se corre solo.

dt_rb_dir=$(scratch_dir)
dt_setup "$dt_rb_dir"

dt_rb_out=$(dt_run "$dt_rb_dir" \
    STUB_LS_REMOTE="$DT_TARGET_SHA" \
    STUB_HTTP_CODE=503 \
    STUB_CURL_RC=22)
dt_rb_rc=$?

assert_eq 'rollback: el despliegue falla' 1 "$dt_rb_rc"
assert_contains 'rollback: el estado queda en failed' \
    '"status": "failed"' "$(dt_status "$dt_rb_dir")"
assert_contains 'rollback: el estado reporta el SHA intentado' \
    "$DT_TARGET_SHA" "$(dt_status "$dt_rb_dir")"
assert_contains 'rollback: el progreso registra el rollback' \
    '"step": "rollback"' "$(dt_progress "$dt_rb_dir")"
assert_contains 'rollback: avisa que revierte el codigo' \
    'Se revierte el codigo' "$dt_rb_out"
assert_contains 'rollback: vuelve al commit anterior' \
    "checkout --force --quiet $DT_PREVIOUS_SHA" "$(dt_commands "$dt_rb_dir")"
assert_eq 'rollback: el checkout queda en el commit anterior' \
    "$DT_PREVIOUS_SHA" "$(cat "$dt_rb_dir/app/HEAD")"
assert_no_file 'rollback: no escribe el SHA desplegado' "$dt_rb_dir/deployed"
assert_not_contains 'rollback: no inventa un respaldo que no tomo' \
    'Respaldo previo' "$dt_rb_out"

dt_rb_builds=$(grep -c 'docker compose .* build' "$dt_rb_dir/commands.log" 2>/dev/null || true)
if [ "${dt_rb_builds:-0}" -ge 2 ]; then
    ok 'rollback: reconstruye la imagen del commit anterior'
else
    fail 'rollback: reconstruye la imagen del commit anterior' \
        'al menos 2 builds' "${dt_rb_builds:-0}"
fi

dt_rb_ups=$(grep -c ' up -d' "$dt_rb_dir/commands.log" 2>/dev/null || true)
if [ "${dt_rb_ups:-0}" -ge 2 ]; then
    ok 'rollback: vuelve a levantar el stack'
else
    fail 'rollback: vuelve a levantar el stack' 'al menos 2 up -d' "${dt_rb_ups:-0}"
fi
