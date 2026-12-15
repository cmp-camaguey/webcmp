# Sintaxis de los scripts nuevos del modo contenedor.
#
# Barato y util: un error de sintaxis en el instalador no lo detecta ningun
# otro test porque los tests corren los ejecutores, no el instalador.
#
# Se ejecuta con `source` desde run.sh; no se corre solo.

dt_syntax_scripts=(
    "$REPO_ROOT/deploy/docker/install-docker-units.sh"
    "$REPO_ROOT/deploy/docker/webcmp-autodeploy-docker.sh"
    "$REPO_ROOT/deploy/docker/webcmp-deploy-docker.sh"
    "$REPO_ROOT/deploy/tests-docker/run.sh"
    "$REPO_ROOT/deploy/tests-docker/lib.sh"
)

for dt_syntax_script in "${dt_syntax_scripts[@]}"; do
    if dt_syntax_out=$(bash -n "$dt_syntax_script" 2>&1); then
        ok "sintaxis: ${dt_syntax_script#"$REPO_ROOT"/}"
    else
        fail "sintaxis: ${dt_syntax_script#"$REPO_ROOT"/}" 'bash -n sin errores' "$dt_syntax_out"
    fi
done
