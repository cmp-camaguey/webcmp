# 4 · Entorno local con perfil de producción (Docker)

`runserver` no muestra el manifest de estáticos, las cookies seguras detrás de un
proxy, los timeouts de PDF ni `check --deploy`. Este stack levanta los cuatro
procesos de producción en la máquina de desarrollo para verlos antes del
despliegue.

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
| SMTP alcanzable | Opcional para arrancar; obligatorio para que salga un correo |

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

El stack publica `80` y `443`. Si hay un Nginx o Apache en el host, hay que
pararlo antes. En Docker Desktop conviene darle 4 GB de memoria: con 2 GB el build
de la imagen y los cuatro procesos quedan justos.

`host.docker.internal` funciona sin configuración en Docker Desktop; en Linux lo
aporta `extra_hosts: host-gateway` del compose. Si el correo de pruebas no está en
el host, se ajusta en `docker-compose.override.yml` sin tocar archivos
versionados.

## Arranque

```bash
make docker-up
```

Construye la imagen, genera `.env.docker` si falta, migra, corre `collectstatic`
y levanta `db`, `web`, `huey` y `nginx`. El portal queda en
<https://localhost>: el certificado es autofirmado y el navegador pide aceptarlo
una vez. El `80` solo redirige a `443`.

Para un usuario con el que entrar:

```bash
docker compose exec web python manage.py createsuperuser
```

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

`production.py` rechaza los backends que aceptan el mensaje y lo descartan, y
también los que no verifican el certificado. El SMTP es un servidor externo al
proyecto: el que exista en la máquina, en otro container o en la red.

Los valores por defecto están en `docker-compose.yml` y sirven cuando el servidor
escucha en el host: `EMAIL_HOST=host.docker.internal`, puerto 25 y
`EMAIL_USE_TLS=False`. TLS va en `False` porque un servidor local suele tener
certificado autofirmado y la verificación fallaría; contra el SMTP real producción
usa `True`.

Si en tu máquina el servidor no está ahí, no edites `docker-compose.yml`: creá un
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

Ese archivo es de cada máquina. El repo no asume dónde está el correo: ni un host,
ni un container, ni un puerto concreto.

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

```bash
docker compose down -v      # borra también los datos
```

`certs` guarda el certificado autofirmado, que se genera una vez y no se
versiona. Si se borra, se vuelve a generar en el próximo `up`.

## Qué queda fuera a propósito

- **El SMTP no es un servicio del compose.** `web` y `huey` lo alcanzan por red;
  el proyecto solo aporta `EMAIL_HOST`, `EMAIL_PORT` y `EMAIL_USE_TLS`.
- **No se monta `/var/run/docker.sock`** en ningún servicio.
- **No hay Redis.** La caché y Huey usan lo que ya trae el proyecto.
- **El código va montado**, no horneado. El día que producción use contenedores,
  el código va dentro de la imagen y el artefacto es el tag.
