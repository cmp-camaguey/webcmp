# 052 — Tareas

## 1. Imagen y compose

- [x] 1.1 `Dockerfile` sobre Python 3.14 slim, usuario sin privilegios y capas
  ordenadas (sistema → requirements → código) (S3, S4)
- [x] 1.2 `.dockerignore` con `.venv`, `media/`, `staticfiles/`, `.git`, `huey.db`
  y los dumps de base (S11)
- [x] 1.3 `docker-compose.yml` con `db`, `web`, `huey` y `nginx`, código montado
  y volúmenes declarados (S1, S2, S6, S7, S8)
- [x] 1.4 Nginx con certificado autofirmado, `X-Forwarded-Proto` y estáticos por
  volumen (S5, S9)
- [x] 1.5 Correo por SMTP contra el servicio `mailpit` del compose; `check --deploy`
  en verde con `PRODUCTION=1` (S10)

## 2. Arranque y operación

- [x] 2.1 Entrada que corre `migrate` y `collectstatic` antes de levantar Gunicorn
  (S5, S8)
- [x] 2.2 Plantilla de entorno para Docker (sin secretos versionados) y `DB_NAME`
  propio para no chocar con el venv local (S11)
- [x] 2.3 Targets en `Makefile`: levantar, bajar, rebuild, logs, shell y tests
  (S1, S3)

## 3. Documentación y cierre

- [x] 3.1 Documento de uso: qué cambia con cada tipo de modificación y qué NO se
  toca (S2, S12)
- [x] 3.2 Verificación completa del criterio de aceptación con el daemon
  disponible: portal por HTTPS, login, PDF en `media/`, tarea procesada por Huey
  (S1, S6, S7, S9). Evidencia en `L11`
- [x] 3.3 Confirmar que el diff no toca `apps/`, `config/settings/` ni `deploy/`
  (S12)

## Log

- **L1.** Pedido: «dejame hacerte una pregunta para probar en local produccion
  podemos usar docker, que tendriamos que hacer en el proyecto para lograrlo,
  asi eliminamos las simulaciones en dev y probamos en tiempo real en mi PC con
  docker, es viable o estoy inventando». Después: «armalo en un spec aparte y si
  incluye nginx, se me ocurre poste.io que tambien funciona sobre docker para el
  correo». Y: «el SMTP de correo con poste.io que te pedi es local en mi maquina
  para usarlo aprovechando el mismo docker el correo no va en el proyecto».
- **L2.** Decisión de alcance: se construye el entorno local (`local-prod`) y
  **no** se containeriza producción. `deploy/` tiene 12 pasos ordenados, respaldo
  previo a migrar, health check y un panel que ya evita escalar privilegios;
  reescribirlo para un servidor on-prem es neutro. El agujero real es que el
  perfil de producción no se puede ejercitar en la máquina de desarrollo.
- **L3.** El código se monta y las dependencias se hornean. Consecuencia operativa
  documentada: `.py` → `restart web`; tarea de Huey → `restart huey` (el consumer
  no tiene watch); `requirements/` → rebuild; `.env` → `up -d`.
- **L4.** El compose **no** reemplaza a `runserver`: son entornos con propósitos
  distintos y la documentación lo abre con esa tabla. Con `DEBUG=False` los
  loaders van en `cached.Loader` y el manifest de estáticos se lee una vez al
  arrancar, así que un template o un CSS no se ven sin `restart` (+
  `collectstatic`). Un `.py` tampoco: el archivo montado cambia, el proceso no
  lo relee. Sin esa advertencia el entorno se abandona en la primera semana.
- **L5.** Colisión de base de test: dos corridas simultáneas del mismo `DB_NAME`
  comparten `test_<DB_NAME>` y se pisan. El compose declara su propio `DB_NAME`
  para poder correr tests al lado del venv local. Mismo criterio para dos
  worktrees en la misma máquina.
- **L6.** `.env.docker` contiene **solo** el par `SECRET_KEY`/`ENCRYPTION_KEY`, y lo
  genera `make docker-env` con `scripts/generate_env.py`. El resto de la
  configuración vive en `docker-compose.yml`: una plantilla con los mismos valores
  sería una segunda fuente que se desincroniza en la primera edición. Por eso la
  tarea 2.2 queda saldada sin un `env.example` duplicado.
- **L7.** `config/huey.py` acepta `HUEY_DB_PATH`. Con el código montado en `/app`, el
  `huey.db` por defecto caería dentro del checkout; el compose lo mueve a un
  volumen. Es el único archivo de `config/` que el cambio toca, y no es
  `config/settings/`.
- **L8.** El compose suma dos servicios de un solo uso: `certs` (certificado
  autofirmado en un volumen) e `init` (dueño de los volúmenes de escritura). Sin el
  `chown` de `init`, con `/app` montado el copiado inicial del volumen puede quedar
  de root y `collectstatic` falla con un permiso denegado que no nombra la causa.
- **L9.** La verificación de aceptación (3.2) no se corrió: el daemon de Docker
  rechaza la sesión actual porque el grupo `docker` se lee al abrir la sesión. El
  compose valida con `docker compose config`, los scripts con `sh -n`, el YAML
  parsea y `config.tests.test_test_runner` sigue en verde.
- **L10.** Cambio de requisito: «si crees que poste.io es mucho dame otra
  alternativa para probar los correos en mi pc?» y después «entonces que crees de
  incluir el correo en el docker, ya que este será usado para pruebas, decime como
  lo hacemos o seguimos» → «si, continua». El SMTP deja de ser externo al
  proyecto: **S10** se reescribe. `mailpit` entra como servicio del compose y el
  correo se lee en `http://localhost:8025`. Razón: el flujo factura → PDF → correo
  no se podía ejercitar sin infraestructura propia en cada máquina, y eso obligó a
  armar y luego descartar un poste.io externo. Mailpit es un SMTP real, así que el
  guard de `production.py` sigue valiendo; lo que se pierde es la entrega real, y
  queda documentado junto al nombre del servicio. El 1025 no se publica en el
  host: solo lo ven `web` y `huey` por la red del compose.
- **L11.** Verificación real corrida con el daemon accesible. Los cuatro bugs que
  siguen **no se ven** en `docker compose config`: aparecen solo al levantar el
  stack, y quedaron corregidos.
  1. `build:` estaba en el ancla `x-app`, así que Compose construía la misma
     imagen una vez por servicio y dos builds peleaban por el tag
     (`image already exists`). Se construye solo en `web`.
  2. El contenedor corría con uid `10001` contra un checkout `yoe:yoe` `750/640`:
     `manage.py` y `config/` daban `PermissionError`. Ahora corre con el uid/gid
     del host, que `make` pasa por `HOST_UID`/`HOST_GID`.
  3. `nginx` resolvía `web` una sola vez al arrancar y se quedaba con la IP: cada
     `restart web` dejaba 502 permanente. Pasó a `proxy_pass` con variable y
     `resolver 127.0.0.11`.
  4. `HUEY_DB_PATH` estaba solo en el servicio `huey`: `web` encolaba en
     `/app/huey.db` y el worker leía `/app/huey-data/huey.db`. La tarea se
     encolaba y nunca se ejecutaba. La ruta y el volumen pasaron al ancla.
  Además, `/app/.env` ahora es `.env.docker`: el checkout montado traía el `.env`
     del host y sus credenciales SMTP rompían el correo contra Mailpit.
  Evidencia observada: `db`/`mailpit`/`nginx`/`web` en `healthy` y `huey` corriendo;
  `https://localhost/` 200 y el 80 → 301; estático con hash por Nginx 200
  `text/css`; `check --deploy --fail-level WARNING` sin issues; `send_test_invoice
  --demo --encolar` dejó dos PDFs en `media/pdf/invoice/` y el worker ejecutó
  `generate_invoice_pdf_and_email_task` (Mailpit pasó de 2 a 4 mensajes); login por
  HTTPS 302 con `sessionid` `Secure`+`HttpOnly` y la sesión sostenida (el 302 a
  `/accounts/profile/update/` es `CheckUserProfileMiddleware`, no un bucle). Los
  datos del demo y el usuario de prueba se borraron con `--purge-demo`.
  Primer arranque completo: unos 9 minutos de build con la caché de capas vacía.
