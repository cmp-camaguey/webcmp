# 052 — Entorno local con perfil de producción en Docker

## Requisitos

- **S1.** Un solo comando levanta el stack completo (`db`, `web`, `huey`,
  `nginx` y `mailpit`) y el portal responde en `https://localhost` con
  `PRODUCTION=1` y `DEBUG=False`. El comando queda documentado y es el criterio de
  aceptación del cambio. `huey` no declara healthcheck: su señal de vida es que
  procesa tareas.
- **S2.** El código de la aplicación se **monta** desde el checkout, no se copia
  en la imagen. Cambiar un `.py`, un template o un estático no exige rebuild; el
  procedimiento para que el cambio tome efecto queda documentado por proceso
  (`web`, `huey`) y por tipo de archivo, incluido `collectstatic` para los
  estáticos. La documentación declara que `runserver` sigue siendo el entorno de
  iteración y que este stack es para validar antes de publicar.
- **S3.** Las dependencias de Python salen de `requirements/prod.txt` dentro de
  la imagen y `pip check` no reporta conflictos. Un cambio en `requirements/`
  exige rebuild, y eso está documentado.
- **S4.** Las dependencias de sistema que WeasyPrint necesita están en la
  imagen; generar un PDF dentro del contenedor no falla por librerías faltantes.
- **S5.** Los estáticos se sirven por Nginx desde el mismo volumen que escribe
  `collectstatic`, y el perfil usa `CompressedManifestStaticFilesStorage`. Cargar
  el portal no produce 404 de CSS ni de JS.
- **S6.** `media/` es un volumen compartido entre `web` y `huey`: un archivo
  escrito por el worker es visible y servible desde la web.
- **S7.** Huey corre con `huey_consumer` y `config.huey_consumer_entry`, con
  `huey.db` en un volumen propio y **un solo** consumer. La ruta de la cola es la
  misma para `web` (productor) y `huey` (consumidor): si diverge, la tarea se
  encola y nunca se ejecuta. Una tarea encolada desde la web la procesa el worker.
- **S8.** PostgreSQL corre en un contenedor con volumen persistente; los datos
  sobreviven a `docker compose down` sin `-v`. `python manage.py migrate` corre
  en un paso explícito, y `makemigrations --check --dry-run` sigue sin cambios.
- **S9.** Nginx termina TLS con un certificado autofirmado y reenvía
  `X-Forwarded-Proto`. `SESSION_COOKIE_SECURE` y `CSRF_COOKIE_SECURE` **no** se
  desactivan en el perfil: el login funciona sobre `https://localhost`, sin
  bucle de logout.
- **S10.** El correo sale por SMTP contra el servicio `mailpit` del compose, que
  captura los mensajes y los muestra en `http://localhost:8025`. Mailpit es un
  servidor SMTP, no un backend de Django: el guard de `production.py` contra
  backends que descartan el mensaje sigue vigente y, con `PRODUCTION=1`, ni ese
  guard ni el check `mail.E001` se disparan. Apuntar a un SMTP real es posible por
  `docker-compose.override.yml` sin editar archivos versionados.
- **S11.** El perfil no filtra secretos: `.env`, `media/` y los dumps de base
  quedan fuera de la imagen y de git. El repo suma un `.dockerignore`.
- **S12.** `deploy/` no cambia, y la documentación declara que producción sigue
  en systemd y que este entorno es para probar, no para desplegar.

## Criterios de aceptación

- Sobre la punta de la rama, `docker compose up -d` deja el stack sano y el
  portal responde por HTTPS con estáticos servidos por Nginx.
- Un login completo funciona: entrar con un usuario del seed y navegar sin ser
  expulsado.
- Una factura de prueba genera su PDF y su correo; el PDF queda en `media/`
  visible para la web y el correo aparece en Mailpit.
- El diff no toca `apps/`, `config/settings/` ni `deploy/`.

## Verificación

| Requisito | Comprobación |
| --- | --- |
| S1 | `docker compose ps` con `db`, `mailpit`, `nginx` y `web` en `healthy`, `huey` corriendo; `curl -k https://localhost` con 200 |
| S2 | editar un template y ver el cambio sin rebuild; `compose restart web` recoge cambios de `.py` |
| S3 | `docker compose exec web pip check` |
| S4 | `docker compose exec web python -c 'from weasyprint import HTML'` y generación real de un PDF |
| S5 | `curl -k -I https://localhost/static/<archivo>` con 200 y `docker compose exec web ls staticfiles` |
| S6 | generar un PDF desde una tarea y `ls media/` desde `web` |
| S7 | encolar una tarea y ver el log del consumer procesarla; `ls -l /app/huey-data/huey.db` desde `web` y `huey` |
| S8 | `docker compose down && up -d` y los datos siguen; `makemigrations --check --dry-run` |
| S9 | login por `https://localhost` y cookie de sesión `Secure` en el navegador |
| S10 | `docker compose exec web python manage.py check --deploy --fail-level WARNING` y un envío de prueba que aparece en `http://localhost:8025` |
| S11 | `git status` limpio y `docker compose config` sin valores secretos embebidos |
| S12 | `git diff --stat dev...HEAD -- deploy/ apps/ config/settings/` vacío |
