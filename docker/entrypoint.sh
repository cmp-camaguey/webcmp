#!/bin/sh
# Entrada comun de `web` y `huey`.
#
# `RUN_DJANGO_SETUP=1` la usa solo el servicio `web`: migra y recolecta estaticos
# antes de ceder el proceso. El worker no toca ninguno de los dos: dos procesos
# corriendo `migrate` a la vez sobre la misma base es la forma mas rapida de
# quedarse con una migracion a medias.
set -e

# El checkout se monta desde el host y solo lo puede leer su dueno. Si el
# contenedor arranco con otro uid —`docker compose` sin `HOST_UID` usa 1000—,
# Django falla con `PermissionError` al importar `config/`, lejos de la causa y
# en medio de un traceback. Se detecta aca, antes de arrancar nada, y se dice que
# hacer. Este script vive en la imagen (`/usr/local/bin/entrypoint.sh`), no en el
# checkout, asi que corre aunque `/app` no se pueda leer.
if [ ! -r /app/manage.py ]; then
    owner=$(stat -c '%u:%g' /app 2>/dev/null || echo 'desconocido')
    cat >&2 <<EOF
[entrada] No puedo leer /app: este contenedor corre como $(id -u):$(id -g) y el
checkout pertenece a $owner. \`docker compose\` sin HOST_UID asume 1000.

Arrancalo con make, que pasa los valores reales de esta maquina:

    make docker-up

O exportalos vos antes de usar docker compose a mano:

    HOST_UID=\$(id -u) HOST_GID=\$(id -g) docker compose up -d
EOF
    exit 1
fi

if [ "${RUN_DJANGO_SETUP:-0}" = "1" ]; then
    echo "[entrada] migrate"
    python manage.py migrate --noinput
    echo "[entrada] collectstatic"
    python manage.py collectstatic --noinput
fi

# Sembrado de desarrollo: estaciones, grupos y superusuario con contrasena
# conocida. Va aparte de `RUN_DJANGO_SETUP` a proposito. Este stack corre con
# `PRODUCTION=1` para usar el perfil real, asi que sin una variable propia el
# sembrado se colaria en cualquier despliegue que reusara este entrypoint. Un
# deploy de verdad corre `manage.py deploy_apply` y crea su superusuario con
# `createsuperuser`.
if [ "${RUN_DEV_SEED:-0}" = "1" ]; then
    echo "[entrada] add_stations_data"
    python manage.py add_stations_data --tipo todo
    echo "[entrada] create_observation_groups"
    python manage.py create_observation_groups
    echo "[entrada] create_role_groups"
    python manage.py create_role_groups
    echo "[entrada] ensure_dev_admin"
    python manage.py ensure_dev_admin
fi

exec "$@"
