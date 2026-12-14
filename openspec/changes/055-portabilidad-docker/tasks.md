# 055 — Tareas

## 1. Guard de arranque

- [x] 1.1 `docker/entrypoint.sh`: comprobar `/app/manage.py` antes de arrancar y
  avisar con uid, dueño del checkout y comando (S1)
- [x] 1.2 Verificar que el arranque normal no cambia (S2)
- [x] 1.3 Verificar el guard con un uid que no puede leer `/app` (S1)

## 2. Entrada soportada

- [x] 2.1 `make docker-superuser` y su entrada en `.PHONY` (S3)

## 3. Documentación

- [x] 3.1 Reescribir `docs/4-entorno-docker.md`: servicios, puesta en marcha,
  comprobaciones, ciclo de vida, permisos y problemas frecuentes (S4)
- [x] 3.2 Comprobar contra el `Makefile` y el `docker-compose.yml` cada target,
  puerto, healthcheck y nombre de base que la guía nombra (S5)

## 4. Datos base

- [x] 4.1 Entrypoint siembra en orden migrate → collectstatic → estaciones →
  grupos de observación → grupos de rol (S6)
- [x] 4.2 Verificado en el stack recreado: 1 provincia, 13 municipios, 6
  estaciones, 36 grupos y 209 permisos (S6)
- [x] 4.3 Guía: qué deja la base y en qué difiere de producción (S4, S6)

- [x] 4.4 Comando `ensure_dev_admin` idempotente, con `DJANGO_SUPERUSER_*`, que
  exige `RUN_DEV_SEED=1` (S7). El perfil no sirve como guarda: el stack corre
  `PRODUCTION=1` a propósito y la primera versión bloqueaba el sembrado
- [x] 4.5 Sesión en `COMPOSE` y paso en el entrypoint (S7). `apps.user_auth.tests.
  test_ensure_dev_admin`: 4 tests en verde
- [x] 4.6 Guía: credenciales del primer arranque y `make docker-superuser` para
  otro usuario (S4, S7)

## 5. Paridad con el servidor

- [x] 5.1 `--control-socket` explícito en el compose y en el `CMD` del Dockerfile
  (S8). Verificado: `/tmp/gunicorn.ctl` con `srw-------` y 0 errores
- [x] 5.2 `--timeout` del lab alineado al default de producción (S8)
- [x] 5.3 Imagen `webcmp:local`, tag viejo borrado y un solo stack en
  `docker compose ls -a` (S9)

## Log

- **L1.** Pedido textual: «deja documentado todo lo de docker y el proceso para
  levantarlo correctamente, en mi caso lo hiciste tu pero lo normal es que lo haga
  un humano, de paso muestrame los pasos a seguir para aprender yo jj».
- **L2.** Evidencia del guard, uid `1001` contra checkout de `1000`: sale con 1 y
  el mensaje nombra ambos uid y el comando. Con el uid correcto el stack arranca,
  `curl -sk https://localhost/` da `200` y el estático con hash da `200`.
- **L3.** Corrección medida: `docker compose exec` usa el uid del contenedor ya
  creado (`HOST_UID=1234 docker compose exec web id` → `uid=1000`), así que solo
  `up` y `run` necesitan `HOST_UID`. La guía quedó escrita con esa distinción.
- **L4.** Síntoma reportado: «en la BD que se levanto en docker no veo las
  estaciones ni los Roles, Grupos etc». Causa: el contenedor `web` corría una
  imagen anterior a este cambio y nunca ejecutó el entrypoint con el sembrado; la
  guía tampoco lo documentaba. `install.sh` de producción ya corre
  `create_role_groups` en su paso de migraciones, así que el entrypoint replica
  ese paso y agrega las estaciones para que el stack sea representativo.
- **L5.** Conteos medidos en el stack tras el arranque: 1 provincia, 13
  municipios, 6 estaciones, 36 grupos, 209 permisos.
- **L6.** Pedido textual: «elimina los contenedores y recrealos de cero, esto es
  lo que quiero que quede: al levantar webcmp, su entrypoint siembra migraciones,
  estaticos, estaciones y grupos ademas de agregar un usuario admin». Se agrega
  `ensure_dev_admin` como sexto paso del entrypoint.
- **L7.** El stack tenia dos proyectos (`webcmp` y `webcmp-local-prod`) porque el
  `name:` del compose no renombra contenedores ya creados: Docker crea uno nuevo
  con volumenes vacios y el anterior sigue sirviendo `localhost`. Se documenta en
  la guia y se elimina el stack viejo.
- **L8.** Bug medido: la primera versión de `ensure_dev_admin` se negaba con
  `IS_PRODUCTION`, que en este stack es `True` porque corre `production.py` para
  mostrar el comportamiento real. Resultado: `web` en bucle de reinicio y 502. El
  discriminador pasa a ser `RUN_DEV_SEED=1`, que el compose de desarrollo define
  explícitamente y uno de producción no.
- **L9.** Bug medido: el compose del lab no pasaba `--control-socket`, así que
  Gunicorn 27 dejaba `[ERROR] Control server error: Permission denied: /.gunicorn`
  en cada arranque. El unit de systemd ya lo resolvía y hasta lo documentaba. Se
  agrega ruta explícita en `/tmp` (escribible con cualquier uid) y se quita
  `--timeout 300`: producción usa el default de 30 s y el render de un PDF tarda
  del orden de un segundo (16 tests con renders reales en 8,2 s).
- **L10.** El nombre viejo seguía apareciendo en el tag de la imagen
  (`webcmp-local-prod:local`). Se renombra a `webcmp:local`, igual que el
  proyecto, para que no parezca que hay un segundo entorno.
