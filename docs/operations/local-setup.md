---
title: Local Setup — Centro Meteorológico Provincial Camagüey
owner: TBD
sources:
  - Makefile
  - requirements/**
  - manage.py
  - docker-compose.yml
  - .env.docker
  - config/settings/**
  - run_huey.sh
verified: 06153b6e
status: current
---

# Local Setup — Centro Meteorológico Provincial Camagüey

De un clon vacío a `runserver` en la máquina local, y al entorno local con
perfil de producción (Docker) para validar lo que `runserver` no muestra:
manifest de estáticos, cookies seguras detrás de proxy, timeouts de PDF y
`check --deploy`.

## Requisitos

| Componente | Nota |
|---|---|
| Python | 3.14. El CI la fija y ruff apunta a `py314` |
| PostgreSQL | Servidor local y cliente `psql`. Django 6.1 exige 15 o superior |
| Docker | Opcional, solo para el entorno local con perfil de producción |
| Docker Compose v2 | `docker compose version` debe decir `v2.x` |

En Debian/Ubuntu:

```bash
sudo apt install build-essential pkg-config python3-dev python3.14-venv \
  libcairo2-dev libpango1.0-dev postgresql
```

| Paquete | Para qué |
|---|---|
| `build-essential` | Compila los pins que no tienen rueda para Python 3.14 |
| `python3.14-venv` | Sin él `python3 -m venv` falla y `make setup` no puede crear `.venv` |
| `libpango1.0-dev` | WeasyPrint lo carga por cffi. El nombre no es `libpango-1.0-dev` |

## Perfiles de configuración

`config/settings/` es un paquete con perfiles. El dispatcher
(`config/settings/__init__.py`) elige uno antes de importar nada:

| Condición | Perfil | Para qué |
|---|---|---|
| `PRODUCTION` en el entorno | `production` | Servidor |
| `DEBUG=True` | `dev` | Desarrollo con `.env` |
| sin `.env` | `testing` | Suite de tests |

`PRODUCTION` gana sobre `DEBUG`. Los tres perfiles importan `base.py` y solo
declaran sus diferencias.

## Claves y `.env`

El generador de claves es un script suelto: `manage.py` importa los settings
antes de despachar el comando y no puede arrancar sin `.env`.

```bash
python scripts/generate_env.py --development                 # PostgreSQL local, correo a consola
python scripts/generate_env.py --production                  # PostgreSQL, SMTP, fail-closed
python scripts/generate_env.py --production --rotate-keys    # invalida las sesiones
```

`base.load_secret_key()` levanta `ImproperlyConfigured` si no hay material
descifrable: no hay fallback a una clave aleatoria. El perfil `testing` inyecta
un par determinista, así que la suite no necesita `.env` para las claves. La base
sí la necesita: el CI le pasa `DB_ENGINE`, `DB_NAME`, `DB_USER`, `DB_PASS` y
`DB_HOST` como variables de entorno, contra el servicio `postgres` del workflow.

`make env` genera el `.env` solo si falta; `make env-force` lo regenera
conservando el par de claves.

### La `ENCRYPTION_KEY` no va en el `.env`

El `.env` guarda la `SECRET_KEY` cifrada con `ENCRYPTION_KEY`. En producción la
clave de descifrado va aparte, en `/etc/webcmp/encryption.env` (`600`, root), y
systemd la carga con `EnvironmentFile=-`. Un `.env` filtrado no entrega nada por
sí solo.

## 1. Entorno y dependencias (sin Docker)

```bash
git clone https://github.com/cmp-camaguey/webcmp.git
cd webcmp
make setup
```

`make setup` crea `.venv`, instala `requirements/dev.txt` y `requirements/test.txt`,
genera el `.env` de desarrollo y activa los hooks de git. Si el `.env` ya existe
no lo toca.

El mismo resultado a mano:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements/dev.txt
python scripts/generate_env.py --development
git config core.hooksPath .githooks
```

## 2. Base de datos

El rol necesita `CREATEDB`: la suite de tests crea y destruye su propia base.

```bash
sudo -u postgres psql <<'SQL'
CREATE USER webcmp_dev WITH PASSWORD 'CAMBIAR_ESTA_CLAVE' CREATEDB;  -- pragma: allowlist secret
CREATE DATABASE webcmp_dev OWNER webcmp_dev;
SQL
```

El `.env` que generó `make setup` ya apunta a esa base:

```dotenv
DB_ENGINE=postgresql
DB_NAME=webcmp_dev
DB_USER=webcmp_dev
DB_PASS=CAMBIAR_ESTA_CLAVE
DB_HOST=127.0.0.1
DB_PORT=5432
DB_SSL_MODE=prefer
```

Si usás otra contraseña, cambiala en los dos lados: en el rol y en `DB_PASS`. En
uno solo, cada consulta falla con `password authentication failed`.

## 3. Preparar la base

```bash
python manage.py migrate             # las migraciones vienen versionadas
python manage.py add_stations_data   # provincias, municipios y estaciones
python manage.py create_observation_groups
python manage.py create_role_groups
python manage.py createsuperuser
```

`add_stations_data` acepta `--tipo municipios|estaciones|todo` y `--provincia`;
sin argumentos carga todo lo de Camagüey.

`create_observation_groups` crea el grupo `Estacion <número> - <rol>` de cada
estación (jefe, revisor y observador) con los permisos de observaciones que
corresponden. Se puede volver a correr tras agregar estaciones: no duplica
grupos ni quita permisos agregados a mano.

`create_role_groups` crea los 18 grupos `<Módulo> - <Ver|Editar|Gestionar>` de
todos los modelos, con la jerarquía acumulativa dentro de cada módulo: `Ver` es
solo lectura, `Editar` agrega alta y corrección, `Gestionar` agrega eliminación.
Un módulo no hereda permisos de otro, así que un usuario que necesita dos áreas
va en dos grupos. El instalador y cada deploy ya lo corren; a mano sirve para
reparar una base restaurada. También es idempotente y acepta `--dry-run`.

## 4. Arrancar (sin Docker)

```bash
python manage.py runserver
```

En `http://127.0.0.1:8000/`. El perfil de desarrollo usa PostgreSQL y manda el
correo a la consola. El worker de Huey, que genera los PDFs y envía los correos,
corre en otra terminal:

```bash
./run_huey.sh
```

## Entorno local con perfil de producción (Docker)

`runserver` no muestra el manifest de estáticos, las cookies seguras detrás de un
proxy, los timeouts de PDF ni `check --deploy`. Este stack levanta el entorno de
producción completo en la máquina de desarrollo para verlo antes del despliegue.

**No es el deploy.** Producción sigue en systemd y `deploy/` no cambia: ver
[Despliegue](../architecture/deployment.md).

| Necesidad | `runserver` | Docker (`local-prod`) |
|---|---|---|
| Ver el portal mientras editás | sí, autoreload | sí, con reinicio |
| Traceback completo en un 500 | sí | no: página genérica y log |
| Iterar un template o un CSS | 1 s | `collectstatic` + `restart` |
| Manifest de estáticos, cookies seguras, proxy | no | sí |
| `check --deploy` y guards de correo | no | sí |

### Qué es cada servicio

| Servicio | Imagen | Qué hace | Puerto en el host |
|---|---|---|---|
| `db` | `postgres:17-alpine` | Base de datos, volumen `pgdata` | ninguno: solo lo ve el compose |
| `web` | la imagen del repo | Gunicorn con 3 workers; migra y recolecta estáticos al arrancar | ninguno |
| `huey` | la misma imagen | Ejecuta las tareas encoladas (correos, PDF) | ninguno |
| `nginx` | `nginxinc/nginx-unprivileged:alpine` | Termina TLS, sirve `/static/` y `/media/`, proxya al `web` | `80` y `443` |
| `mailpit` | `axllent/mailpit:v1.35.1` | Receptor SMTP de pruebas con interfaz web | `8025` |
| `certs` | la imagen del repo | Genera el certificado autofirmado y termina | — |
| `init` | la imagen del repo | Deja los volúmenes de escritura con tu uid y termina | — |

`certs` e `init` son de un solo uso: `docker compose ps -a` los muestra como
`Exited (0)`. Un `Exited (1)` ahí sí es un problema.

El proyecto de Compose se llama `webcmp` (`name:` en `docker-compose.yml`), así
que los contenedores son `webcmp-*` y los volúmenes `webcmp_*`. Ese nombre se
fija cuando Docker **crea** el contenedor: si cambiás `name:`, `docker compose`
no renombra el stack existente, crea uno nuevo con volúmenes vacíos y el
anterior sigue corriendo con su propia base. `docker compose ls -a` lista los dos
y deja ver cuál está atendiendo.

La imagen se llama `webcmp:local` —el mismo nombre que el proyecto, para que
`docker image ls` y `docker compose ls` no muestren dos entornos distintos cuando
hay uno solo— y se construye **una sola vez**, en `web`. Los demás servicios la
referencian: con el `build` en el ancla compartida, Compose construía la misma
imagen por servicio y dos builds peleaban por el tag.

### Requisitos

| Componente | Cómo se comprueba |
|---|---|
| Docker Engine + Compose v2 | `docker compose version` (tiene que decir `v2.x`) |
| Usuario en el grupo `docker` | `id -nG | grep -q docker` |
| `.venv` | `make setup`. El generador de claves necesita `cryptography` |

### En una máquina limpia

| Sistema | Cómo |
|---|---|
| Linux | `docker.io` y `docker-compose-v2` del repositorio de la distribución, o el repositorio oficial de Docker |
| Windows / macOS | Docker Desktop |

Después, en Linux, siempre:

```bash
sudo usermod -aG docker "$USER"
```

y **cerrar la sesión y volver a entrar**. El grupo se lee al abrir la sesión:
sin eso, Docker responde `permission denied` contra `/var/run/docker.sock`
aunque `id -nG` en otra terminal ya lo muestre.

En Docker Desktop conviene darle 4 GB de memoria: con 2 GB el build de la imagen
y los cinco procesos quedan justos.

### Puesta en marcha desde cero

El orden importa, y cada paso se puede verificar antes de pasar al siguiente.

**1. Clonar y preparar el entorno de Python del host.**

```bash
git clone https://github.com/cmp-camaguey/webcmp.git
cd webcmp
make setup
```

`make setup` crea `.venv`, instala las dependencias de desarrollo y test,
genera el `.env` del host y activa los hooks de pre-commit. El stack no usa ese
`.venv` para correr, pero sí necesita `cryptography` para generar el par de
claves del paso siguiente. El `.env` que crea es el del host: el contenedor
monta `.env.docker` encima de `/app/.env`, así que no se mezclan.

**2. Verificar que Docker está disponible.**

```bash
docker compose version
```

Si falla con `permission denied`, falta el grupo `docker` del apartado anterior.
No sigas: el resto de los pasos van a fallar con mensajes menos claros.

**3. Levantar el stack.**

```bash
make docker-up
```

Es el único comando que hace falta. Detrás, en este orden:

1. genera `.env.docker` con un par `SECRET_KEY`/`ENCRYPTION_KEY` nuevo si no
   existe (`chmod 600`; solo trae el par, ningún otro secreto);
2. construye la imagen con las dependencias de `requirements/prod.txt`
   (la primera vez tarda varios minutos: son wheels de Python, WeasyPrint y
   fuentes);
3. levanta `db` y espera a que responda;
4. corre `certs` e `init`;
5. `web` migra, recolecta estáticos y siembra los datos base: estaciones,
   grupos de rol y el superusuario `admin`; recién ahí arranca Gunicorn;
6. arrancan `huey`, `nginx` y `mailpit`.

**4. Confirmar que quedó arriba.**

```bash
docker compose ps
```

Lo esperado, en la columna `STATUS`:

| Servicio | Estado |
|---|---|
| `db` | `Up ... (healthy)` |
| `web` | `Up ... (healthy)` |
| `nginx` | `Up ... (healthy)` |
| `mailpit` | `Up ... (healthy)` |
| `huey` | `Up ...` (sin healthcheck: el consumer no expone uno) |

Si `web` tarda en pasar a `healthy`, es normal la primera vez: el
`start_period` de 90 s cubre `migrate` + `collectstatic` antes de que Gunicorn
empiece a responder.

**5. Abrir el portal.**

<https://localhost> — el certificado es autofirmado, así que el navegador pide
aceptarlo una vez. El `80` solo redirige a `443`. Los correos que envía la
aplicación se leen en <http://localhost:8025>.

**6. Entrar al panel.**

<https://localhost/accounts/login/>, con el usuario que dejó el primer arranque:

| Campo | Valor |
|---|---|
| Usuario | `admin` |
| Contraseña | `admin` |

Son las de un entorno desechable que solo escucha en `localhost`. Para otro
usuario, o si alguna vez cambiás la contraseña y la olvidás:

```bash
make docker-superuser
```

Pide `Username`, `Email` (opcional) y contraseña. El `Profile` se crea solo por
la señal `post_save`, no hay que hacer nada más.

### Cómo saber que quedó bien

El `docker compose ps` dice que los procesos están vivos, no que la aplicación
responda. Estas cuatro comprobaciones son las que prueban lo que `runserver` no
puede:

```bash
# 1. HTTPS responde
curl -sk -o /dev/null -w '%{http_code}\n' https://localhost/        # 200

# 2. el 80 redirige, no sirve el sitio
curl -s -o /dev/null -w '%{http_code}\n' http://localhost/          # 301

# 3. Nginx sirve un estático con hash desde el manifest
asset=$(curl -skL https://localhost/ | grep -o '/static/dist/css/[^"]*\.css' | head -1)
curl -skI "https://localhost$asset" | head -1                        # HTTP/1.1 200 OK

# 4. la configuración real pasa los guards de producción
docker compose exec web python manage.py check --deploy --fail-level WARNING
```

El punto 3 es el que más se rompe: si el estático da 404, el HTML nuevo pide un
nombre con hash que el manifest todavía no tiene, y la página se ve sin estilos
sin ninguna línea en el log.

### Ciclo de vida

| Querés | Comando | Qué pasa |
|---|---|---|
| Levantar o actualizar tras un cambio de entorno | `make docker-up` | Idempotente: reconstruye solo si cambió algo |
| Ver logs de todo | `make docker-logs` | Sigue la salida de los cinco servicios |
| Ver logs de uno | `docker compose logs -f web` | |
| Bajar sin perder datos | `make docker-down` | Los volúmenes quedan |
| Reconstruir tras tocar `requirements/` o el `Dockerfile` | `make docker-rebuild` | `--no-cache` y recrea `web` y `huey` |
| Borrar todo, incluida la base | `docker compose down -v` | El próximo `up` migra de cero |
| Rotar el par de claves | `make docker-env-force` | Invalida sesiones y cookies del sitio |

`make docker-down` conserva datos y claves. `down -v` borra los volúmenes y con
ellos la base, los PDFs, los estáticos recolectados y el certificado (que se
regenera solo).

Los targets de `make` son la entrada soportada: pasan tu uid y gid al compose.
Por qué, y qué hacer si querés usar `docker compose` a mano, en
[Permisos y uid](#permisos-y-uid).

#### Permisos y uid

Los contenedores corren con **tu uid y gid**, no con un usuario fijo de la
imagen, porque el checkout se monta desde el host y tiene tus permisos
(`750`/`640`). Con otro uid, `manage.py` y `config/` dan `PermissionError` en
medio de un traceback que no dice nada.

`make` pasa los valores solos, así que funciona en cualquier máquina sin
configurar nada. Los comandos que **crean** un contenedor (`up` y `run`) y se
invocan a mano no los conocen y asumen `1000`; en una máquina con otro uid el
contenedor no puede leer `/app`, y el `entrypoint` lo detecta **antes** de
arrancar y lo dice:

```text
[entrada] No puedo leer /app: este contenedor corre como 1001:1001 y el
checkout pertenece a 1000:1000. `docker compose` sin HOST_UID asume 1000.
```

La salida es usar `make`, o exportarlos:

```bash
HOST_UID=$(id -u) HOST_GID=$(id -g) docker compose up -d
```

El entrypoint vive en la imagen (`/usr/local/bin/entrypoint.sh`), no en el
checkout montado: por eso puede avisar incluso cuando `/app` no se puede leer.

`init` usa los mismos dos valores para dejar `media`, `staticfiles` y
`huey-data` a nombre del usuario del contenedor. Si arrancás con `docker compose
up` a mano en una máquina cuyo uid no es `1000`, esos tres volúmenes quedan de
`1000` y `collectstatic` falla después, con el mismo `PermissionError`.

`exec` es distinto: actúa sobre un contenedor que ya existe y usa el uid con el
que se creó, así que `docker compose exec web ...` funciona aunque tu entorno no
tenga `HOST_UID`. Por eso `make docker-shell`, `make docker-superuser` y
`make docker-test` son atajos, no un requisito.

#### Qué hacer después de cada cambio

El código está montado en `/app`, pero el proceso no relee lo que ya tiene en
memoria. `DEBUG=False` envuelve los loaders en `cached.Loader` y
`ManifestStaticFilesStorage` lee el manifest una sola vez al arrancar.

| Cambiaste | Hace falta |
|---|---|
| Un `.py` de la web | `docker compose restart web` |
| Un template | `docker compose restart web` |
| Un estático de `static/` | `docker compose exec web python manage.py collectstatic --noinput` y `restart web` |
| Una tarea de Huey | `docker compose restart huey` (el consumer no vigila archivos) |
| `requirements/*.txt` o el `Dockerfile` | `make docker-rebuild` |
| `.env.docker` | `docker compose up -d`: `restart` no relee el entorno |
| `docker-compose.yml` | `make docker-up` |

Solo los comandos que **crean** un contenedor (`up`, `run`) necesitan el uid:
`restart` y `exec` actúan sobre uno que ya existe. `make docker-rebuild` y
`make docker-up` lo pasan por vos.

#### Gunicorn: mismas banderas que el servidor

El arranque de `web` imita al unit de producción a propósito: si el lab corre
otra configuración, lo que se ve acá no es lo que pasa en el servidor.

| Ajuste | Servidor (`deploy/systemd/webcmp.service`) | Lab |
|---|---|---|
| Workers | `--workers 3` | `--workers 3` |
| Timeout | 30 s (default de Gunicorn) | 30 s (default de Gunicorn) |
| Control socket | `/run/webcmp/gunicorn.ctl` | `/tmp/gunicorn.ctl` |
| Conexión a Nginx | socket unix `/run/webcmp/gunicorn.sock` | TCP `0.0.0.0:8000` |
| `umask` | `007`, para que `www-data` lea `/media/` | default |

Las dos últimas son diferencias deliberadas, no descuidos:

- **TCP en vez de socket.** Compartir un socket entre contenedores obliga a que
  los dos procesos coincidan en UID; es un problema de permisos que no aporta
  nada a lo que este entorno quiere probar.
- **Sin `--umask 007`.** En el servidor `www-data` está en el grupo `webcmp` y
  por eso los archivos pueden salir en `660`. Acá Nginx corre con otro uid y no
  comparte grupo: con `umask 007` no podría leer lo que sube el portal.

El control socket va con ruta explícita en los dos lados. Sin ella, Gunicorn lo
intenta en `$XDG_RUNTIME_DIR` o en `$HOME/.gunicorn/` y, como ni el servicio ni
el contenedor tienen `HOME` escribible, cada arranque deja
`[ERROR] Control server error: Permission denied` en el log.

#### Correo

El envío va a `mailpit`, un receptor SMTP de pruebas con interfaz web: acepta todo
lo que se le manda, lo guarda y lo muestra en <http://localhost:8025> con HTML,
texto, cabeceras y adjuntos.

**Captura, no entrega.** Un correo que aparece en Mailpit nunca salió a la red.
El stack sirve para comprobar que la aplicación envía el mensaje correcto al
destino correcto, no para probar la entrega real: SPF, DKIM, rebotes y TLS contra
un servidor ajeno se prueban en otro lado.

Mailpit no es un backend de Django: es un servidor SMTP, así que el perfil de
producción le habla igual que al servidor real y el guard de `production.py` —que
rechaza `console`, `filebased` y `locmem`— conserva todo su valor. TLS va en
`False` porque Mailpit no lo ofrece.

Dentro de los contenedores, `/app/.env` es `.env.docker`, no tu `.env` personal.
`config/settings/base.py` hace `load_dotenv(BASE_DIR / '.env')` y el checkout se
monta entero, así que sin ese bind las credenciales SMTP de tu máquina se colaban
al contenedor y el envío contra Mailpit fallaba con `SMTP AUTH extension not
supported`. El compose monta `.env.docker` encima y así el entorno deja de
depender de lo que tengas configurado en el host. Por eso también: **no pongas
variables de la aplicación en un `.env` suelto dentro del checkout**; van en el
compose o en el override.

Para apuntar a un servidor de verdad, no edites `docker-compose.yml`: creá un
`docker-compose.override.yml`, que Compose carga solo y que git ignora.

```yaml
services:
  web:
    environment:
      EMAIL_HOST: 192.168.1.10
      EMAIL_PORT: "587"
      EMAIL_USE_TLS: "True"
  huey:
    environment:
      EMAIL_HOST: 192.168.1.10
      EMAIL_PORT: "587"
      EMAIL_USE_TLS: "True"
```

En Docker Desktop `host.docker.internal` ya resuelve al host; en Linux lo aporta
el `extra_hosts: host-gateway` del compose. Ese archivo es de cada máquina y no
se versiona.

### Tests

```bash
make docker-test            # suite completa
make docker-test T=apps.meteo
```

Corren con el perfil `testing` dentro del contenedor y usan `test_webcmp_docker`,
así que no chocan con una corrida en el `.venv` local. `make docker-test` no
levanta el stack: usa `run --rm` y borra el contenedor al terminar.

### El botón «Actualizar»

El tablero compara la versión desplegada con la rama configurada. En este stack
la consulta funciona —la imagen trae `git` y `ca-certificates`—, pero el botón
solo muestra el estado: no hay nadie recogiendo la petición dentro del compose.
Para que además actualice, se instala el ejecutor del modo contenedor en el
host:

```bash
DRY_RUN=1 bash deploy/docker/install-docker-units.sh   # qué va a hacer
bash deploy/docker/install-docker-units.sh             # instalarlo
```

No pide contraseña: son unidades de systemd de usuario y todo queda bajo el HOME.
Requisitos, fases, rollback y configuración en
[Despliegue](../architecture/deployment.md).

Al instalarlo, el checkout de despliegue no puede ser una copia de trabajo: el
ejecutor hace `git checkout --force` y se niega a correr con cambios versionados
sin commitear. Con `APP_DIR` apuntando a este checkout y cambios sin commitear,
el botón responde con ese error en lugar de tocar nada.

### Qué trae la base

El primer `up` deja la base lista para usarse, no solo migrada. El entrypoint de
`web` corre, en este orden: `migrate`, `collectstatic`, `add_stations_data`,
`create_observation_groups`, `create_role_groups` y `ensure_dev_admin`. Todos son
idempotentes, así que un `up` sobre una base con datos no duplica nada ni cambia
la contraseña de un usuario que ya existe.

| Comando | Qué deja |
|---|---|
| `add_stations_data` | la provincia de Camagüey, sus 13 municipios y sus 6 estaciones |
| `create_observation_groups` | los grupos `Estacion <número> - <Jefe\|Revisor\|Observador>` |
| `create_role_groups` | los 18 grupos `<Módulo> - <Ver\|Editar\|Gestionar>` con sus permisos |
| `ensure_dev_admin` | el superusuario `admin` con la contraseña de `DJANGO_SUPERUSER_PASSWORD` |

Sin eso, el dashboard abre sin estaciones y sin grupos: el sitio responde, pero
no hay con qué trabajar. No es un defecto del stack, es la base vacía.

El sembrado se activa con `RUN_DEV_SEED=1`, que define **solo** este compose. No
se decide por el perfil: el stack corre `PRODUCTION=1` a propósito para mostrar
el comportamiento real, y eso no lo vuelve un servidor. Un compose de producción
no define la variable, y ahí el superusuario lo crea una persona con
`createsuperuser`. Las credenciales viajan por `DJANGO_SUPERUSER_*` en el compose,
que es el único lugar donde existen.

`RUN_DJANGO_SETUP=1` y `RUN_DEV_SEED=1` son mandatos distintos a propósito:
el primero hace lo que haría un servidor (migrar y recolectar); el segundo
siembra datos de un entorno desechable.

`create_role_groups` corre también en producción, en el paso de migraciones del
instalador. Los otros dos no: en producción `add_stations_data` es manual y está
documentado en [Despliegue](../architecture/deployment.md). Acá se corren solos
porque este stack existe para tener un entorno representativo desde el primer
arranque, y la base es desechable.

### Datos y volúmenes

`pgdata`, `media`, `staticfiles`, `huey` y `certs` son volúmenes nombrados. Viven
fuera del checkout: no ensucian `git status` y sobreviven a `make docker-down`.

El volumen `huey` guarda la cola en `/app/huey-data/huey.db`. `web` encola y
`huey` desencola: los dos apuntan a la misma ruta por el ancla `x-django-env`.
Si un servicio quedara con la ruta por defecto (`/app/huey.db`), la tarea se
encola y **nunca se ejecuta**, sin ningún error a la vista.

`certs` guarda el certificado autofirmado, que se genera una vez y no se
versiona. Si se borra, se vuelve a generar en el próximo `up`.

`mailpit` no tiene volumen: los mensajes viven en memoria y se pierden al
recrear el contenedor. Es lo esperado en un receptor de pruebas.

### Problemas frecuentes

| Síntoma | Causa | Solución |
|---|---|---|
| `permission denied` contra `/var/run/docker.sock` | Tu sesión no tiene el grupo `docker` | `sudo usermod -aG docker $USER` y volver a entrar |
| `Bind for 0.0.0.0:80 failed: port is already allocated` | Un Nginx o Apache del host ocupa el `80`/`443` | Pararlo, o cambiar el mapeo en `docker-compose.override.yml` |
| `[entrada] No puedo leer /app` y el contenedor sale con 1 | `docker compose` a mano en una máquina con uid ≠ 1000 | `make docker-up`, o exportar `HOST_UID`/`HOST_GID` |
| `502 Bad Gateway` en el navegador | `web` no arrancó: un error de settings o de migración | `docker compose logs web`: el traceback está ahí |
| Un estático recién cambiado da 404 | El manifest no tiene ese nombre con hash todavía | `collectstatic` y `restart web` |
| Una tarea se encola y nunca se ejecuta | `huey` no está consumiendo, o apunta a otra cola | `docker compose logs huey` |
| `SMTP AUTH extension not supported` | Un `.env` personal en el checkout se filtró al contenedor | No pongas ese archivo: el compose monta `.env.docker` encima |
| `SECRET_KEY no descifra con ENCRYPTION_KEY` | `.env.docker` vino de otra instalación | `make docker-env-force` (invalida sesiones y cookies) |
| `Exited (1)` en `certs` o `init` | El bind del checkout o los volúmenes no están accesibles | `docker compose logs certs` (o `init`) |

Para cualquier otro caso, el log del servicio es el punto de partida:
`docker compose logs -f web`. Los errores de arranque de Django aparecen ahí
completos, aunque el navegador solo muestre el 502.

### Qué queda fuera a propósito

- **Mailpit es de pruebas, no un servidor de correo.** Captura y no entrega; no
  tiene buzones, dominios ni certificados. Para validar entrega real se apunta a
  un SMTP de verdad con el override.
- **No se monta `/var/run/docker.sock`** en ningún servicio.
- **No hay Redis.** La caché y Huey usan lo que ya trae el proyecto.
- **El código va montado**, no horneado. El día que producción use contenedores,
  el código va dentro de la imagen y el artefacto es el tag.

## Worker y correos (sin Docker)

El flujo de factura (PDF + correo) depende de dos cosas que fallan en silencio:
el worker corriendo y el backend de correo. Si falta alguna, Huey reintenta y la
factura queda con `email_sent=True` sin haber salido.

```bash
./run_huey.sh     # el worker, en su propia terminal
```

`send_test_invoice` valida esas dependencias antes de tocar la base:

| Comando | Qué hace |
|---|---|
| `python manage.py send_test_invoice --demo --escribir-en-dev` | Crea cliente, factura e item de prueba y ejecuta la tarea en este proceso |
| `python manage.py send_test_invoice --demo --escribir-en-dev --encolar` | Deja la tarea en la cola para que la tome `./run_huey.sh` |
| `python manage.py send_test_invoice <uuid>` | Procesa una factura que ya existe |
| `python manage.py send_test_invoice --purge-demo` | Borra lo que dejaron las corridas con `--demo` |

`--demo` escribe en la base de verdad: sin `--escribir-en-dev` se niega a correr.
`--encolar` deja trabajo pendiente en la cola compartida, así que se usa solo para
probar el camino del worker.

El PDF lo genera WeasyPrint dentro de Python, sin binario externo. Necesita la pila
de Pango instalada en el sistema (ver [Requisitos](#requisitos)):
`require_pdf_renderer()` hace un renderizado real antes de escribir el archivo y
falla con un mensaje explícito si falta.

### Ver el correo, no un "enviado" falso

El backend por defecto en desarrollo es `console`: imprime el mensaje y devuelve
éxito igual, así que `email_sent=True` no significa que el correo haya salido. Para
verlo de verdad, poné en tu `.env`:

```dotenv
EMAIL_BACKEND=django.core.mail.backends.filebased.EmailBackend
```

Cada correo queda como archivo en `tmp/emails/` (ignorado por git, porque lleva
datos de clientes). Para cambiar la ruta: `EMAIL_FILE_PATH=...`.

Con SMTP real usá las variables de producción y el `EMAIL_BACKEND` de Django que
corresponda. `dev` acepta cualquiera; `production` rechaza `console`, `filebased`
y `locmem` (los tres aceptan el mensaje y lo descartan) y pide regenerar el `.env`
con `python scripts/generate_env.py --production`.

### Respaldo de BD en desarrollo

El panel **Sistema → Respaldo de BD** usa el mismo contrato en dev y prod
(peticiones/estado/manifiesto). En producción lo ejecuta systemd como root; en
desarrollo lo consume un worker:

```bash
# .env (rutas escribibles por tu usuario)
DB_BACKUP_DIR=tmp/db-backups
DB_BACKUP_MANIFEST_FILE=tmp/db-backups/backup-manifest.json
DB_BACKUP_STATUS_FILE=tmp/db-backups/backup-status.json
DB_BACKUP_REQUEST_FILE=tmp/db-backups/backup-request
DB_RESTORE_REQUEST_FILE=tmp/db-backups/restore-request
DB_DOWNLOAD_REQUEST_FILE=tmp/db-backups/download-request
DB_DOWNLOAD_STATUS_FILE=tmp/db-backups/download-status.json
DB_DOWNLOAD_STAGING_DIR=tmp/db-backups/downloads
DB_UPLOAD_STAGING_DIR=tmp/db-backups/uploads

mkdir -p tmp/db-backups/downloads tmp/db-backups/uploads
./run_db_backup_worker.sh   # o: python manage.py db_backup_worker --watch
```

Necesitas `pg_dump` y `pg_restore` en el PATH y una base PostgreSQL accesible con
la configuración de Django. El worker no detiene servicios; la restauración es
destructiva y deja un dump `-pre-restore`. La descarga prepara un token temporal
en staging y la subida valida con `pg_restore --list` antes de restaurar.

## Tests

```bash
python manage.py test                    # suite completa
python manage.py test apps.meteo         # una app
python manage.py test apps.meteo.tests.test_forecasts
```

`make test` corre la suite completa más los tests de los scripts de deploy
(`deploy/tests/`). `make test-deploy` corre solo esos últimos.

Qué corre el CI en cada PR y qué cambios fuerzan la suite completa está en
[AGENTS.md](../../AGENTS.md#ci).

Antes de abrir un PR:

```bash
python manage.py check && python manage.py test
```

Los hooks de pre-commit (`ruff`, `djlint`, `detect-secrets`) corren solos en cada
commit. Cómo se activan y por qué `pre-commit install` y `core.hooksPath` no se
combinan está en [AGENTS.md](../../AGENTS.md#pre-commit).

## Open questions

| Question | Owner | Status |
|---|---|---|
| Límite de tasa detallado por endpoint API | `api-team` | `TBD` |
| Política de retención de logs de despliegue | `ops-team` | `TBD` |
| Umbrales de healthcheck personalizables por entorno | `devops-team` | `TBD` |
| Estrategia de migración cero-downtime | `dev-team` | `TBD` |
