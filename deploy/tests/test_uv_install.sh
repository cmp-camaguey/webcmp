#!/usr/bin/env bash
# Pruebas de la instalacion con `uv pip install --exact` (change 053).
#
# Lo que importa no es el texto exacto del comando sino tres contratos:
#
#   1. Los TRES puntos que instalan dependencias (install.sh paso 25, deploy.sh
#      paso 2 y deploy.sh rollback) usan `--exact`. Si uno lo pierde, el venv
#      vuelve a derivar por ese camino.
#   2. deploy y rollback usan la MISMA herramienta y el MISMO interprete. Un
#      rollback que instala distinto no restaura el set anterior.
#   3. El binario de uv no vive dentro del venv que se poda, y el operador no
#      tiene que tener `pip` ni `uv` en el PATH.
#
# Se ejecuta con `source` desde run.sh; no se corre solo.

DEPLOY_SH=$REPO_ROOT/deploy/deploy.sh
INSTALL_SH=$REPO_ROOT/deploy/install.sh
DEPLOY_ENV_EXAMPLE=$REPO_ROOT/deploy/deploy.env.example

deploy_src=$(cat "$DEPLOY_SH")
install_src=$(cat "$INSTALL_SH")
example_src=$(cat "$DEPLOY_ENV_EXAMPLE")

# --- Los tres puntos podan -------------------------------------------------

assert_eq 'deploy.sh instala y revierte con --exact (dos puntos)' '2' \
    "$(grep -c '^\s*"\$UV" pip install .*--exact' "$DEPLOY_SH")"
assert_eq 'install.sh instala con --exact (un punto)' '1' \
    "$(grep -c '^\s*"\$UV" pip install .*--exact' "$INSTALL_SH")"

# --- Una sola herramienta en ambos lados ----------------------------------

assert_eq 'deploy.sh invoca uv como binario suelto en los dos puntos' '2' \
    "$(grep -c '"$UV" pip install' "$DEPLOY_SH")"
assert_contains 'install.sh invoca el mismo binario uv' \
    '"$UV" pip install' "$install_src"
assert_not_contains 'deploy.sh ya no resuelve pip por PYTHON -m pip' \
    'PIP_CMD' "$deploy_src"

# El interprete objetivo va explicito en los tres: sin `--python`, uv elige el
# venv que encuentre, que puede no ser el de la aplicacion.
assert_eq 'deploy.sh apunta al venv explicito en los dos puntos' '2' \
    "$(grep -c 'pip install .*--python "\$UV_PYTHON"' "$DEPLOY_SH")"
assert_contains 'install.sh apunta al venv explicito' \
    'pip install --exact --python "$VENV_DIR/bin/python"' "$install_src"

# --- Diagnostico despues de instalar --------------------------------------

assert_eq 'deploy.sh corre uv pip check en los dos puntos' '2' \
    "$(grep -c 'pip check --python' "$DEPLOY_SH")"
assert_contains 'install.sh corre uv pip check' \
    'pip check --python' "$install_src"

# --- El rollback no se degrada --------------------------------------------

# Un rollback que aborta por un fallo de instalacion o de diagnostico deja el
# servidor en el estado que intentaba evitar: tiene que avisar y seguir.
rollback_block=$(sed -n '/^rollback()/,/^}/p' "$DEPLOY_SH")
assert_contains 'el rollback avisa si falla la instalacion' \
    'Falló el uv pip install del rollback' "$rollback_block"
assert_contains 'el rollback avisa si el venv queda incompatible' \
    'dependencias incompatibles' "$rollback_block"
assert_not_contains 'el rollback no aborta por uv pip check' \
    'pip check --python "$UV_PYTHON" || die' "$rollback_block"

# --- El binario vive fuera del venv que se poda ---------------------------

assert_contains 'install.sh define el venv de herramientas' \
    'UV_DIR=${UV_DIR:-/opt/webcmp-uv}' "$install_src"
assert_contains 'install.sh fija la version de uv' \
    'uv==' "$install_src"
assert_contains 'deploy.sh trae el mismo default de binario' \
    'UV:=/opt/webcmp-uv/bin/uv' "$deploy_src"
assert_contains 'deploy.sh avisa si PIP quedo en la configuracion' \
    'ya no se usa' "$deploy_src"

# --- La configuracion no ofrece pip ---------------------------------------

assert_not_contains 'deploy.env.example ya no define PIP' 'PIP=' "$example_src"
assert_not_contains 'deploy.env.example ya no define PIP_CACHE_DIR' \
    'PIP_CACHE_DIR=' "$example_src"
assert_contains 'deploy.env.example documenta UV' 'UV=' "$example_src"
assert_contains 'deploy.env.example documenta UV_CACHE_DIR' \
    'UV_CACHE_DIR=' "$example_src"

# --- El instalador de uv es idempotente -----------------------------------

assert_contains 'install.sh no reinstala uv si ya responde la version' \
    'UV_INSTALLED_VERSION' "$install_src"
assert_contains 'install.sh hace legible el venv de herramientas' \
    'chmod -R a+rX "$UV_DIR"' "$install_src"
