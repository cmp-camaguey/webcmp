# 055 — Diseño

## El defecto

`docker-compose.yml` declara:

```yaml
user: "${HOST_UID:-1000}:${HOST_GID:-1000}"
```

`make` define `COMPOSE = HOST_UID=$$(id -u) HOST_GID=$$(id -g) docker compose`, así
que todo target pasa los valores reales. `docker compose` a mano no: interpola el
default `1000`. En una máquina con uid `1001` el contenedor arranca como `1000`,
no puede leer `/app` (`750`, de `1001`) y Django muere en el import de `config/`
con un `PermissionError` que no menciona ni el uid ni el checkout.

## D1 — Guard en el entrypoint, no en el compose

El entrypoint se copia a `/usr/local/bin/entrypoint.sh` dentro de la imagen
(`COPY docker/entrypoint.sh`), no se monta desde el checkout. Por eso puede
correr y avisar **antes** de que nada intente leer `/app`.

```sh
if [ ! -r /app/manage.py ]; then
    owner=$(stat -c '%u:%g' /app 2>/dev/null || echo 'desconocido')
    ...
    exit 1
fi
```

`stat -c` es de GNU coreutils, presente en `python:3.14-slim-bookworm`. La rama
`|| echo 'desconocido'` cubre el caso en que `/app` ni siquiera exista.

Se comprueba `manage.py` y no `/app` a secas: el archivo es lo que el entrypoint
va a leer en la línea siguiente, así que la comprobación y el fallo real miden lo
mismo.

## D2 — `make docker-superuser`

Es el mismo `createsuperuser` con el uid resuelto por `make`:

```make
docker-superuser: ## Create a Django superuser in the web container
	$(COMPOSE) exec web python manage.py createsuperuser
```

`exec` actúa sobre un contenedor ya creado y usa el uid con el que se creó, no el
que interpole el entorno en ese momento (verificado: `HOST_UID=1234 docker compose
exec web id` responde `uid=1000`). Es decir que `exec` ya era portátil sobre un
stack levantado con `make`; el target existe para que la entrada documentada sea
una y no dependa de recordar el comando largo.

## D3 — La guía

`docs/4-entorno-docker.md` pasa de describir el stack a permitir levantarlo:

| Sección | Por qué |
| --- | --- |
| Qué es cada servicio | `docker compose ps` sin esto es una lista de nombres |
| Requisitos | el grupo `docker` se lee al abrir sesión, no al agregarlo |
| Puesta en marcha numerada | seis pasos, cada uno con su resultado esperado |
| Cómo saber que quedó bien | cuatro comprobaciones que prueban lo que `runserver` no puede |
| Ciclo de vida | `down` conserva datos, `down -v` no |
| Permisos y uid | el motivo del guard de D1 |
| Problemas frecuentes | síntoma → causa → solución |

## D4 — El arranque siembra datos, y eso es una variable

Un `up` sobre una base vacía dejaba el portal sin estaciones ni grupos: los
comandos de siembra existían, pero nadie los corría en el contenedor. El
entrypoint los ejecuta cuando `RUN_DJANGO_SETUP=1`, en el mismo orden que
`deploy.sh`: `migrate`, `collectstatic`, `add_stations_data`,
`create_observation_groups`, `create_role_groups`. Todos son idempotentes.

El superusuario va en una variable aparte, `RUN_DEV_SEED=1`, y no detrás del
perfil. Este stack corre `PRODUCTION=1` a propósito para mostrar el
comportamiento real, así que el perfil no distingue un laboratorio de un
servidor. Un compose de producción no define `RUN_DEV_SEED` y ahí el
superusuario lo crea una persona con `createsuperuser`.

## D5 — Gunicorn con las mismas banderas que el unit

Si el lab corre otra configuración, lo que se ve en él no es lo que pasa en el
servidor. Se alinean `--workers 3`, el default de 30 s (sin `--timeout`) y el
`--control-socket` con ruta explícita; se mantienen TCP en vez de socket unix y
el `umask` por defecto, que son diferencias con motivo (UID compartido y grupo de
Nginx).

## D6 — Un solo nombre

`name:` y el tag de la imagen son `webcmp`. Cambiar `name:` no renombra un stack
ya creado: Docker arranca uno nuevo con volúmenes vacíos y el anterior sigue
sirviendo el puerto. El stack viejo se elimina con `down -v` y el tag anterior se
borra, para que `docker compose ls -a` y `docker image ls` no sugieran dos
entornos.

## Alternativas descartadas

- **Quitar `user:` y correr como root.** El checkout se lee, pero `media/`,
  `staticfiles/` y `huey.db` quedan escritos por root en volúmenes que después
  lee Nginx como `101`. Habría que agregar `chown` en cada arranque para
  deshacer lo que el propio contenedor hizo.
- **Escribir `HOST_UID` en un `.env` de la raíz.** Compose interpola desde el
  `.env` del proyecto, pero ese archivo es el `.env` personal del host
  (`config/settings/base.py` lo lee con `load_dotenv`). Mezclar configuración de
  la aplicación con la del compose rompe el aislamiento que el stack ya tiene.
- **Solo documentarlo.** El mensaje que llega hoy no nombra el uid ni el
  checkout; quien no leyó la guía no tiene con qué relacionarlo.

## Riesgo

`docker/entrypoint.sh` corre en `web` y `huey`, que son el arranque del stack: un
guard mal escrito los dejaría sin levantar. La condición solo bloquea cuando
`/app/manage.py` no se puede leer, que es exactamente el caso que hoy falla más
adelante. Se verifica en los dos sentidos: uid correcto (el stack arranca y
responde) y uid incorrecto (sale con 1 y el mensaje esperado).
