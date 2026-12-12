#!/bin/sh
# Entrada comun de `web` y `huey`.
#
# `RUN_DJANGO_SETUP=1` la usa solo el servicio `web`: migra y recolecta estaticos
# antes de ceder el proceso. El worker no toca ninguno de los dos: dos procesos
# corriendo `migrate` a la vez sobre la misma base es la forma mas rapida de
# quedarse con una migracion a medias.
set -e

if [ "${RUN_DJANGO_SETUP:-0}" = "1" ]; then
    echo "[entrada] migrate"
    python manage.py migrate --noinput
    echo "[entrada] collectstatic"
    python manage.py collectstatic --noinput
fi

exec "$@"
