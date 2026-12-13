# 4 · Entorno local con perfil de producción (Docker)

`runserver` no muestra el manifest de estáticos, las cookies seguras detrás de un
proxy, los timeouts de PDF ni `check --deploy`. Este stack levanta el entorno de
producción completo en la máquina de desarrollo para verlo antes del despliegue.

**No es el deploy.** Producción sigue en systemd y `deploy/` no cambia: ver
[Despliegue](../deploy/README-deploy.md).

| Necesidad | `runserver` | Docker (`local-prod`) |
| --- | --- | --- |
| Ver el portal mientras editás | sí, autoreload | sí, con reinicio |
| Traceback completo en un 500 | sí | no: página genérica y log |
| Iterar un template o un CSS | 1 s | `collectstatic` + `restart` |
| Manifest de estáticos, cookies seguras, proxy | no | sí |
| `check --deploy` y guards de correo | no | sí |

## Requisitos

| Componente | Nota |
| --- | --- |
| Docker Engine + Compose v2 | `docker compose version` |
| Usuario en el grupo `docker` | `sudo usermod -aG docker $USER` y volver a entrar: el grupo se lee al abrir la sesión |
| `.venv` | `make setup`. El generador de claves necesita `cryptography` |

### En una máquina limpia

| Sistema | Cómo |
| --- | --- |
| Linux | `docker.io` y `docker-compose-v2` del repositorio de la distribución, o el repositorio oficial de Docker |
| Windows / macOS | Docker Desktop |

Después, en Linux, siempre:

```bash
sudo usermod -aG docker "$USER"
```

y **cerrar la sesión y volver a entrar**. El grupo se lee al abrir la sesión: sin
eso, Docker responde `permission denied` contra `/var/run/docker.sock` aunque
`id -nG` en otra terminal ya lo muestre.

Con Docker disponible:

```bash
git clone https://github.com/cmp-camaguey/webcmp.git
cd webcmp
make setup       # crea .venv; `make docker-env` necesita cryptography
make docker-up
```

El stack publica `80`, `443` y `8025`. Si hay un Nginx o Apache en el host, hay
que pararlo antes. Los puertos `1025` (SMTP de pruebas) y `5432` (PostgreSQL) **no**
se publican: solo los ven los servicios del compose. En Docker Desktop conviene
darle 4 GB de memoria: con 2 GB el build de la imagen y los cinco procesos quedan
justos.

## Arranque

```bash
make docker-up
```

Construye la imagen, genera `.env.docker` si falta, migra, corre `collectstatic`
y levanta `db`, `web`, `huey`, `nginx` y `mailpit`. El portal queda en
<https://localhost>: el certificado es autofirmado y el navegador pide aceptarlo
una vez. El `80` solo redirige a `443`. Los correos que envía la aplicación se
leen en <http://localhost:8025>.

Para un usuario con el que entrar:

```bash
docker compose exec web python manage.py createsuperuser
```

Los contenedores corren con **tu uid y gid**, no con un usuario fijo de la
imagen. El checkout se monta desde el host y tiene tus permisos (`750`/`640`): con
otro uid, `manage.py` y `config/` dan `PermissionError`. `make` pasa los valores
reales; si corrés `docker compose` a mano en una máquina cuyo uid no es `1000`,
exportalos antes: `HOST_UID=$(id -u) HOST_GID=$(id -g) docker compose up -d`.

## Qué hacer después de cada cambio

El código está montado en `/app`, pero el proceso no relee lo que ya tiene en
memoria. `DEBUG=False` envuelve los loaders en `cached.Loader` y
`ManifestStaticFilesStorage` lee el manifest una sola vez al arrancar.

| Cambiaste | Hace falta |
| --- | --- |
| Un `.py` de la web | `docker compose restart web` |
| Un template | `docker compose restart web` |
| Un estático de `static/` | `docker compose exec web python manage.py collectstatic --noinput` y `restart web` |
| Una tarea de Huey | `docker compose restart huey` (el consumer no vigila archivos) |
| `requirements/*.txt` o el `Dockerfile` | `make docker-rebuild` |
| `.env.docker` | `docker compose up -d`: `restart` no relee el entorno |

Un estático sin `collectstatic` da 404 sin línea en el log: el HTML nuevo pide un
nombre con hash que todavía no existe.

## Correo

El envío va a `mailpit`, un receptor SMTP de pruebas con interfaz web: acepta todo
lo que se le manda, lo guarda y lo muestra en <http://localhost:8025> con HTML,
texto, cabeceras y adjuntos.

**Captura, no entrega.** Un correo que aparece en Mailpit nunca salió a la red. El
stack sirve para comprobar que la aplicación envía el mensaje correcto al destino
correcto, no para probar la entrega real: SPF, DKIM, rebotes y TLS contra un
servidor ajeno se prueban en otro lado.

Mailpit no es un backend de Django: es un servidor SMTP, así que el perfil de
producción le habla igual que al servidor real y el guard de `production.py` —que
rechaza `console`, `filebased` y `locmem`— conserva todo su valor. TLS va en
`False` porque Mailpit no lo ofrece.

El remitente lo fija el compose en `DEFAULT_FROM_EMAIL`: `.env.docker` trae solo el
par `SECRET_KEY`/`ENCRYPTION_KEY`, y sin esa variable el mensaje saldría sin `From`.

Dentro de los contenedores, `/app/.env` es `.env.docker`, no tu `.env` personal.
`config/settings/base.py` hace `load_dotenv(BASE_DIR / '.env')` y el checkout se
monta entero, así que sin ese bind las credenciales SMTP de tu máquina se colaban al
contenedor y el envío contra Mailpit fallaba con `SMTP AUTH extension not supported`.
El compose monta `.env.docker` encima y así el entorno deja de depender de lo que
tengas configurado en el host. Por eso también: **no pongas variables de la
aplicación en un `.env` suelto dentro del checkout**; van en el compose o en el
override.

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
el `extra_hosts: host-gateway` del compose. Ese archivo es de cada máquina y no se
versiona.

## Tests

```bash
make docker-test            # suite completa
make docker-test T=apps.meteo
```

Corren con el perfil `testing` dentro del contenedor y usan `test_webcmp_docker`,
así que no chocan con una corrida en el `.venv` local.

## Datos y volúmenes

`pgdata`, `media`, `staticfiles`, `huey` y `certs` son volúmenes nombrados. Viven
fuera del checkout: no ensucian `git status` y sobreviven a `make docker-down`.

El volumen `huey` guarda la cola en `/app/huey-data/huey.db`. `web` encola y
`huey` desencola: los dos apuntan a la misma ruta por el ancla `x-django-env`. Si un
servicio quedara con la ruta por defecto (`/app/huey.db`), la tarea se encola y
**nunca se ejecuta**, sin ningún error a la vista.

```bash
docker compose down -v      # borra también los datos
```

`certs` guarda el certificado autofirmado, que se genera una vez y no se
versiona. Si se borra, se vuelve a generar en el próximo `up`.

`mailpit` no tiene volumen: los mensajes viven en memoria y se pierden al
recrear el contenedor. Es lo esperado en un receptor de pruebas.

## Qué queda fuera a propósito

- **Mailpit es de pruebas, no un servidor de correo.** Captura y no entrega; no
  tiene buzones, dominios ni certificados. Para validar entrega real se apunta a un
  SMTP de verdad con el override.
- **No se monta `/var/run/docker.sock`** en ningún servicio.
- **No hay Redis.** La caché y Huey usan lo que ya trae el proyecto.
- **El código va montado**, no horneado. El día que producción use contenedores,
  el código va dentro de la imagen y el artefacto es el tag.
