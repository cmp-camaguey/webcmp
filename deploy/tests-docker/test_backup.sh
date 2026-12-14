# Migraciones pendientes y respaldo (S6, tarea 2.7).
#
# Dos caras de la misma regla:
#
#   1. Si hay migraciones pendientes y el `pg_dump` falla, NO se aplica nada:
#      migrar sin respaldo deja el esquema sin vuelta atras.
#   2. Si el respaldo sale bien, queda un archivo 0600 en DB_BACKUP_DIR y se
#      aplica despues de el, no antes.
#
# Se ejecuta con `source` desde run.sh; no se corre solo.

# --- Respaldo fallido: aborta antes de apply --------------------------------

dt_bk_bad_dir=$(scratch_dir)
dt_setup "$dt_bk_bad_dir"

dt_bk_bad_out=$(dt_run "$dt_bk_bad_dir" \
    STUB_LS_REMOTE="$DT_TARGET_SHA" \
    STUB_PENDING=1 \
    STUB_PGDUMP_FAIL=1)
dt_bk_bad_rc=$?

assert_eq 'respaldo fallido: el despliegue falla' 1 "$dt_bk_bad_rc"
assert_contains 'respaldo fallido: lo dice con el motivo' \
    'respaldo de la base fallo' "$dt_bk_bad_out"
assert_not_contains 'respaldo fallido: NO aplica migraciones' \
    'deploy_apply' "$(dt_commands "$dt_bk_bad_dir")"
assert_contains 'respaldo fallido: el estado queda en failed' \
    '"status": "failed"' "$(dt_status "$dt_bk_bad_dir")"
assert_contains 'respaldo fallido: el progreso registra el rollback' \
    '"step": "rollback"' "$(dt_progress "$dt_bk_bad_dir")"
assert_eq 'respaldo fallido: el checkout vuelve al commit anterior' \
    "$DT_PREVIOUS_SHA" "$(cat "$dt_bk_bad_dir/app/HEAD")"
assert_no_file 'respaldo fallido: no escribe el SHA desplegado' "$dt_bk_bad_dir/deployed"
dt_bk_leftovers=$(find "$dt_bk_bad_dir/backups" -name '*.dump' 2>/dev/null | wc -l)
assert_eq 'respaldo fallido: no deja un dump a medias' 0 "$dt_bk_leftovers"

# --- Respaldo correcto: dump 0600 y apply despues ----------------------------

dt_bk_ok_dir=$(scratch_dir)
dt_setup "$dt_bk_ok_dir"

dt_bk_ok_out=$(dt_run "$dt_bk_ok_dir" \
    STUB_LS_REMOTE="$DT_TARGET_SHA" \
    STUB_PENDING=1)
dt_bk_ok_rc=$?

assert_eq 'respaldo correcto: el despliegue sale 0' 0 "$dt_bk_ok_rc"
assert_contains 'respaldo correcto: el estado queda en ok' \
    '"status": "ok"' "$(dt_status "$dt_bk_ok_dir")"
assert_eq 'respaldo correcto: deployed lleva el SHA nuevo' \
    "$DT_TARGET_SHA" "$(tr -d '[:space:]' <"$dt_bk_ok_dir/deployed" 2>/dev/null)"

dt_bk_dump=$(find "$dt_bk_ok_dir/backups" -name '*.dump' 2>/dev/null | head -1)
assert_file 'respaldo correcto: deja un dump en DB_BACKUP_DIR' "$dt_bk_dump"
assert_eq 'respaldo correcto: el dump queda 0600' \
    600 "$(stat -c '%a' "$dt_bk_dump" 2>/dev/null)"

dt_bk_order=$(
    dt_commands "$dt_bk_ok_dir" | awk '
        /pg_dump/ && !d { d = NR }
        /deploy_apply/ && !a { a = NR }
        END { if (d && a && d < a) print "en orden" }
    '
)
assert_eq 'respaldo correcto: respalda antes de aplicar' 'en orden' "$dt_bk_order"
