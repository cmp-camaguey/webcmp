#!/usr/bin/env bash
# Pruebas del ejecutor del boton "Actualizar" en MODO CONTENEDOR (change 056).
#
# Que cubre: el contrato de archivos que lee el panel (estado, progreso, log,
# SHA desplegado), las precondiciones (lock, arbol limpio, destino resuelto por
# `git ls-remote`), el orden de las fases, el respaldo previo a migraciones y el
# rollback cuando el health check falla.
#
# Que NO cubre: el despliegue real. `docker`, `git` y `curl` son stubs en $PATH,
# y todo vive en un `mktemp -d`: no se toca el checkout real, ni el estado del
# servidor, ni la red, ni Docker.
#
# Uso:
#   bash deploy/tests-docker/run.sh
set -uo pipefail

TESTS_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT=$(cd -- "$TESTS_DIR/../.." && pwd)
export TESTS_DIR REPO_ROOT

# shellcheck source=lib.sh
. "$TESTS_DIR/lib.sh"

# Una sola trampa para todos los archivos: los tests se hacen `source` y no
# pueden pisarse el EXIT entre ellos.
trap cleanup_scratch EXIT

for test_file in "$TESTS_DIR"/test_*.sh; do
    printf '\n== %s ==\n' "$(basename "$test_file")"
    # shellcheck source=/dev/null
    . "$test_file"
done

printf '\n%d ok, %d falla(s)\n' "$PASS" "$FAIL"
if [ "$FAIL" -gt 0 ]; then
    printf 'fallaron:\n'
    printf '  - %s\n' "${FAILED_NAMES[@]}"
    exit 1
fi
