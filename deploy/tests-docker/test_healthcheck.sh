# Health check con reintentos (S2, S5).
#
# `docker compose up -d` recrea Nginx, y el primer curl puede llegar mientras el
# puerto todavia no escucha: en el laboratorio eso dio `Send failure: Tuberia
# rota` y el despliegue se marco fallido con el sitio ya arriba. El modo systemd
# no lo veia porque no reinicia Nginx.
#
# Se ejecuta con `source` desde run.sh; no se corre solo.

# --- Un `000` seguido de `200` no es un fallo -------------------------------

dt_hc_dir=$(scratch_dir)
dt_setup "$dt_hc_dir"

dt_hc_out=$(dt_run "$dt_hc_dir" \
    STUB_LS_REMOTE="$DT_TARGET_SHA" \
    STUB_CURL_SEQUENCE='000 200' \
    HEALTHCHECK_RETRIES=3)
dt_hc_rc=$?

assert_eq 'healthcheck: un 000 inicial no tumba el despliegue' 0 "$dt_hc_rc"
assert_contains 'healthcheck: el estado queda en ok' '"status": "ok"' "$(dt_status "$dt_hc_dir")"
assert_eq 'healthcheck: el SHA desplegado es el nuevo' \
    "$DT_TARGET_SHA" "$(tr -d '[:space:]' <"$dt_hc_dir/deployed" 2>/dev/null)"
assert_contains 'healthcheck: el log dice que reintento' \
    'se reintenta' "$(dt_log "$dt_hc_dir")"

dt_hc_calls=$(grep -c '^curl ' "$dt_hc_dir/commands.log" 2>/dev/null)
assert_eq 'healthcheck: hizo dos consultas' 2 "$dt_hc_calls"

# --- Agotar los intentos si es un fallo ------------------------------------

dt_hcdown_dir=$(scratch_dir)
dt_setup "$dt_hcdown_dir"

dt_hcdown_out=$(dt_run "$dt_hcdown_dir" \
    STUB_LS_REMOTE="$DT_TARGET_SHA" \
    STUB_CURL_SEQUENCE='000 000 000' \
    HEALTHCHECK_RETRIES=3)
dt_hcdown_rc=$?

assert_eq 'healthcheck caido: el despliegue falla' 1 "$dt_hcdown_rc"
assert_contains 'healthcheck caido: el estado queda en failed' \
    '"status": "failed"' "$(dt_status "$dt_hcdown_dir")"
assert_contains 'healthcheck caido: el log nombra el destino' \
    'https://localhost/' "$(dt_log "$dt_hcdown_dir")"
assert_eq 'healthcheck caido: volvio al commit anterior' \
    "$DT_PREVIOUS_SHA" "$(tr -d '[:space:]' <"$dt_hcdown_dir/app/HEAD" 2>/dev/null)"
assert_no_file 'healthcheck caido: no escribe el SHA desplegado' "$dt_hcdown_dir/deployed"

# Tres del despliegue + una del rollback: despues de revertir, el ejecutor
# comprueba que el sitio volvio. La secuencia ya se agoto, asi que esa cuarta
# consulta recibe el default (200) y el rollback no se queja.
dt_hcdown_calls=$(grep -c '^curl ' "$dt_hcdown_dir/commands.log" 2>/dev/null)
assert_eq 'healthcheck caido: tres intentos y la comprobacion del rollback' 4 \
    "$dt_hcdown_calls"
