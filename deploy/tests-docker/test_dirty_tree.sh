# Arbol sucio: el ejecutor se niega y no toca nada (S4, tarea 2.2).
#
# El checkout de despliegue no es una copia de trabajo. Un `git checkout
# --force` sobre cambios sin commitear los destruye, y esa es la unica forma en
# que este boton puede perder trabajo de alguien.
#
# Se ejecuta con `source` desde run.sh; no se corre solo.

dt_dirty_dir=$(scratch_dir)
dt_setup "$dt_dirty_dir"

dt_dirty_out=$(dt_run "$dt_dirty_dir" STUB_DIRTY=1 STUB_LS_REMOTE="$DT_TARGET_SHA")
dt_dirty_rc=$?

assert_eq 'arbol sucio: sale con 1' 1 "$dt_dirty_rc"
assert_contains 'arbol sucio: el mensaje dice que hay cambios sin commitear' \
    'sin commitear' "$dt_dirty_out"
assert_contains 'arbol sucio: el mensaje dice como revisarlos' \
    'git -C' "$dt_dirty_out"
assert_contains 'arbol sucio: el estado queda en failed' \
    '"status": "failed"' "$(dt_status "$dt_dirty_dir")"
assert_not_contains 'arbol sucio: no hace checkout' \
    'checkout' "$(dt_commands "$dt_dirty_dir")"
assert_not_contains 'arbol sucio: no construye la imagen' \
    'docker ' "$(dt_commands "$dt_dirty_dir")"
assert_eq 'arbol sucio: el checkout sigue en el commit anterior' \
    "$DT_PREVIOUS_SHA" "$(cat "$dt_dirty_dir/app/HEAD")"
assert_no_file 'arbol sucio: no escribe el SHA desplegado' "$dt_dirty_dir/deployed"
