# 052 — Diseño

## Forma del stack

Cuatro servicios, uno por proceso real de producción, más la base:

| Servicio | Proceso | Por qué separado |
| --- | --- | --- |
| `db` | PostgreSQL | Es el motor de los tres perfiles; el proyecto ya rechaza SQLite |
| `web` | Gunicorn + `config.wsgi` | Mismo entrypoint que `webcmp.service` |
| `huey` | `huey_consumer config.huey_consumer_entry.huey` | El unit real es aparte: un PDF largo no puede bloquear requests |
| `nginx` | Nginx | Termina TLS y sirve estáticos y media, como en el servidor |

El SMTP **no** es un servicio de este compose. Es un servidor externo (el que
exista en la máquina) al que `web` y `huey` llegan por red; el proyecto solo
recibe `EMAIL_HOST`, `EMAIL_PORT` y `EMAIL_USE_TLS`.

## Código montado, dependencias horneadas

El checkout se monta en `/app`. La imagen aporta Python, las librerías de
WeasyPrint y los paquetes de `requirements/prod.txt`. Consecuencias, que la
documentación tiene que decir explícitas:

| Cambio | Efecto |
| --- | --- |
| `.py` de la web | `restart web` |
| template `.html` | `restart web` |
| estático fuente (`static/`) | `collectstatic` **y** `restart web` |
| tarea de Huey | `restart huey`: el consumer no tiene watch |
| `requirements/*.txt`, `Dockerfile` | rebuild |
| `.env` | `up -d`: `restart` no relee el entorno |

El archivo está adentro en el acto, pero el proceso no lo relee. Con
`DEBUG=False` Django envuelve los loaders en `cached.Loader`
(`django/template/engine.py`) y `ManifestStaticFilesStorage` lee el manifest una
sola vez al arrancar: después de `collectstatic`, el proceso vivo sigue con el
manifest viejo hasta reiniciarse.

Montar código es correcto **aquí** porque el objetivo es probar comportamiento,
no desplegar. El día que producción use contenedores, el código va dentro de la
imagen y el artefacto es el tag; montar código en producción reintroduce el
problema que Docker resuelve.

## Dos entornos, dos propósitos

`runserver` no desaparece: queda para iterar. El compose existe para validar
antes de abrir un PR.

| Necesidad | `runserver` | `local-prod` |
| --- | --- | --- |
| Ver el portal mientras se edita | sí, autoreload | sí, con reinicio |
| Traceback completo en un 500 | sí | no: página genérica y log |
| Iterar un template o un CSS | 1 s | `restart` + `collectstatic` |
| Manifest de estáticos, cookies seguras, proxy | no | sí |
| `check --deploy` y guards de correo | no | sí |

La documentación de uso abre con esta tabla. Si el entorno diario fuera el
compose, la fricción de `restart` y `collectstatic` empujaría de vuelta a
`runserver` en una semana.

## Orden de capas del Dockerfile

1. Paquetes de sistema (WeasyPrint y compiladores que `psycopg`/`numpy` no
   necesiten como wheel).
2. `requirements/base.txt` y `requirements/prod.txt`, copiados solos.
3. Recién después el código, aunque esté montado: así un cambio de código no
   invalida la capa de `pip`.

El contenedor corre con un usuario sin privilegios, no como root. No se monta
`/var/run/docker.sock` en ningún servicio.

## TLS y cookies

Nginx usa un certificado autofirmado generado al preparar el entorno, y reenvía
`X-Forwarded-Proto`. `production.py` ya declara
`SECURE_PROXY_SSL_HEADER`; sin ese header las cookies seguras no viajan y el
login entra en bucle, que es el defecto que el propio `webcmp.conf.example`
documenta.

La decisión es **no** relajar `SESSION_COOKIE_SECURE` ni `CSRF_COOKIE_SECURE`.
Desactivarlas haría que el entorno deje de probar exactamente lo que se quiere
probar. El navegador muestra una advertencia por el certificado: se acepta una
vez.

## Volúmenes

| Volumen | Contenido | Quién escribe |
| --- | --- | --- |
| `media` | PDFs, imágenes | `web` y `huey` |
| `staticfiles` | `collectstatic` con manifest | `web` (build/entrada) y `nginx` (lectura) |
| `huey` | `huey.db` | un solo consumer |
| `pgdata` | datos de PostgreSQL | `db` |

`staticfiles` es la trampa del entorno: con `CompressedManifestStaticFilesStorage`
los nombres llevan hash. Cambiar un CSS sin `collectstatic` deja 404 sin error
en el log, porque el HTML nuevo pide un archivo que no existe. Queda documentado
como paso obligatorio.

## Correo y `PRODUCTION=1`

`production.py` rechaza backends silenciosos o sin verificación de certificado.
Un SMTP real con `EMAIL_USE_TLS=False` sobre la red del compose cumple: el guard
se refiere a la clase del backend y a TLS/SSL, no a que el tráfico local esté
cifrado. Si el servidor local solo ofrece un certificado autofirmado,
`EMAIL_USE_TLS=True` falla en la verificación; por eso el perfil local usa
`False` y producción sigue usando `True` contra el SMTP real.

`SITE_URL` es obligatorio en producción y apunta a `https://localhost`.

## Base de datos de test

Los tests crean `test_<DB_NAME>`. Dos corridas simultáneas del mismo checkout
comparten ese nombre y se pisan (`database "test_webcmp_dev" does not exist`,
observado en 051). El entorno Docker usa su propia `DB_NAME`, de modo que el
compose y el venv local pueden correr tests a la vez sin colisión.

## Si algún día producción usa contenedores

El único punto de sutura real es el paso 11 de `deploy.sh` (`systemctl restart`
de los dos units). Todo lo demás —`flock`, chequeo de árbol limpio, checkout del
SHA, `makemigrations --check`, `pg_dump` previo, `migrate`, `collectstatic`,
health check— se conserva. Este cambio no construye esa migración: solo deja la
imagen y el compose listos para que sea un cambio de `restart` por `compose up`
con tag inmutable, sin tocar el panel ni el modelo de privilegios.
