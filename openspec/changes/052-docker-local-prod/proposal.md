# 052 — Entorno local con perfil de producción en Docker

Reproducir en la máquina de desarrollo el perfil `production` real (Gunicorn,
Huey, PostgreSQL, Nginx, estáticos con manifest) dentro de Docker, para ver los
defectos que `runserver` no muestra. Rama `chore/052-docker-local-prod`, PR a
`dev`. Runner: `python manage.py test` (PostgreSQL, perfil de test).

## Motivación

El proyecto solo se puede ejercitar hoy de dos maneras: `runserver` con
`DEBUG=True`, o el servidor real. Todo lo que aparece únicamente en producción
queda sin probar hasta el despliegue: el manifest de estáticos de WhiteNoise,
las cookies seguras detrás de un proxy, los timeouts de PDF, `check --deploy` y
el checks de correo de Django 6.1 (`mail.E001`). La migración 051 encontró tres
de esos defectos ya en verde local; no hay razón para esperar al servidor.

## Alcance

- `Dockerfile` con las dependencias de sistema que WeasyPrint necesita.
- `docker-compose.yml` con `db` (PostgreSQL), `web` (Gunicorn), `huey`
  (`huey_consumer`) y `nginx` (TLS autofirmado, estáticos y media).
- Código **montado**, no horneado: editar un archivo no exige rebuild.
- Volúmenes para `media/`, `staticfiles/`, `huey.db` y los datos de PostgreSQL.
- Un SMTP real alcanzable en la red del compose para que `PRODUCTION=1` arranque.
- Documentación de uso y un `Makefile` con los atajos.

## Fuera de alcance

- **Producción no se containeriza.** `deploy/` no se toca: ni units, ni panel de
  actualización, ni respaldo/restauración, ni el flujo de 12 pasos de
  `deploy.sh`.
- No se monta el socket de Docker en ningún contenedor del proyecto.
- El servidor de correo no forma parte del proyecto: es un servicio externo al
  compose, que se configura por variable de entorno.
- CI no levanta Docker en este cambio.
- Cero cambios en el código de la aplicación: si un requisito exige tocar
  `apps/`, el requisito está mal planteado y se revisa.
