#!/bin/sh
# Genera el certificado autofirmado que Nginx presenta en https://localhost.
#
# Corre en un servicio de un solo uso (`certs`) antes de Nginx y escribe en un
# volumen nombrado: el certificado no queda en el checkout, asi que no hay nada
# que ignorar en git ni que alguien pueda commitear por accidente.
set -e

if [ -f /certs/localhost.crt ] && [ -f /certs/localhost.key ]; then
    echo "[certs] ya existe: no se regenera"
    exit 0
fi

openssl req -x509 -nodes -newkey rsa:2048 -days 3650 \
    -keyout /certs/localhost.key \
    -out /certs/localhost.crt \
    -subj '/CN=localhost' \
    -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1'

# Nginx corre sin privilegios y en otro contenedor: con el archivo en 600 no puede
# leerlo y el error que muestra es de TLS, no de permisos. Es una clave de un
# certificado autofirmado local, no un secreto.
chmod 644 /certs/localhost.crt /certs/localhost.key
echo "[certs] certificado autofirmado para localhost escrito"
