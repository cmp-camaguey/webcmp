# 055-portabilidad-docker — requisitos

## S1 — El arranque falla con un mensaje accionable

Cuando el contenedor no puede leer `/app/manage.py`, el entrypoint DEBE salir con
código distinto de 0 y escribir en stderr: el uid:gid con el que corre, el
uid:gid al que pertenece el checkout y el comando con el que arrancarlo bien.

## S2 — El arranque normal no cambia

Cuando el contenedor puede leer `/app/manage.py`, el entrypoint DEBE seguir sin
escribir nada y ceder el proceso con `exec "$@"`. `RUN_DJANGO_SETUP=1` DEBE
seguir migrando y recolectando estáticos como hasta ahora.

## S3 — Crear el primer usuario no depende del uid del host

`make docker-superuser` DEBE invocar `createsuperuser` dentro del servicio `web`
con los valores de `HOST_UID`/`HOST_GID` que `make` resuelve, y DEBE aparecer en
`make help` y en `.PHONY`.

## S4 — La guía se puede seguir en una máquina limpia

`docs/4-entorno-docker.md` DEBE describir cada servicio y su puerto, la puesta en
marcha paso a paso con el resultado esperado de cada uno, las comprobaciones que
prueban que el stack responde, el ciclo de vida (`up`, `down`, `down -v`,
`rebuild`, rotación de claves), el modelo de permisos por uid y una tabla de
problemas frecuentes. NO DEBE afirmar nada que el compose no haga.

## S5 — La documentación y el código coinciden

Toda afirmación de la guía sobre un target de `make`, un puerto, un healthcheck o
un nombre de base de datos DEBE corresponder al `Makefile` y al
`docker-compose.yml` del repositorio.

## S6 — El primer arranque deja una base utilizable

Con `RUN_DJANGO_SETUP=1` el entrypoint DEBE correr `migrate` y `collectstatic`.
Con `RUN_DEV_SEED=1` DEBE correr además `add_stations_data`,
`create_observation_groups`, `create_role_groups` y `ensure_dev_admin`. Son dos
variables porque el stack local ejecuta el perfil de producción y aun así
siembra: lo que distingue un entorno desechable es la variable, no el perfil. Los cinco DEBEN ser idempotentes: un segundo arranque NO
DEBE duplicar provincias, estaciones, permisos ni grupos.

## S7 — El primer arranque deja un superusuario

El entrypoint DEBE correr `ensure_dev_admin`, que crea el superusuario a partir de
`DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_EMAIL` y
`DJANGO_SUPERUSER_PASSWORD`. El comando DEBE ser idempotente: si el usuario ya
existe NO DEBE cambiarle la contraseña. DEBE exigir `RUN_DEV_SEED=1` —el perfil
no alcanza como discriminador, porque el stack local corre `PRODUCTION=1` a
propósito— y DEBE fallar con un error legible cuando falta la contraseña.

## S8 — Gunicorn del lab con las mismas banderas que el servidor

El compose DEBE arrancar Gunicorn con `--workers 3` y sin `--timeout` (default de
30 s), igual que `deploy/systemd/webcmp.service`. DEBE pasar `--control-socket`
con ruta explícita, porque sin ella Gunicorn la busca en `$XDG_RUNTIME_DIR` o en
`$HOME/.gunicorn/`, que el contenedor no puede escribir. El arranque NO DEBE
dejar `Control server error` en el log.

## S9 — Un solo entorno y un solo nombre

El compose DEBE fijar el proyecto y la imagen con el mismo nombre, `webcmp`, para
que `docker compose ls -a` y `docker image ls` no muestren un segundo entorno. Un
stack anterior con otro nombre DEBE eliminarse con sus volúmenes (`down -v`) y no
quedar conviviendo.
