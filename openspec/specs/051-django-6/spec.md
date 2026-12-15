# 051 — Migrar a Django 6.1

## Requisitos

- **S1.** `requirements/base.txt` fija `Django==6.1.4`. Ningún otro pin cambia
  sin que la resolución lo exija, y cuando cambie queda registrado el motivo.
- **S2.** `python manage.py check` sin issues y
  `python manage.py makemigrations --check --dry-run` sin cambios pendientes con
  Django 6.1.
- **S3.** `python manage.py test` completo en verde: sin fallas ni errores.
- **S4.** La suite no emite `DeprecationWarning` de Django originados en el
  código del proyecto. Los avisos de terceros se documentan y no bloquean.
- **S5.** El correo se configura con `MAILERS` (los `EMAIL_*` como settings están
  deprecados y no conviven con él). Los backends propios
  (`config/mail_backends.py`, `config/custom_email_backend.py`) funcionan con la
  API moderna de email y no pasan argumentos desconocidos a `BaseEmailBackend`.
  Las `OPTIONS` se arman según la familia del backend (SMTP, filebased o sin
  opciones). El envío con adjuntos y la validación de puerto/TLS conservan el
  comportamiento observable.
- **S6.** El CSP emite el mismo conjunto de directivas que hoy, por una sola
  vía: o `django-csp` o el `ContentSecurityPolicyMiddleware` nativo, nunca las
  dos. `CSP_REPORT_ONLY=True` sigue enviando el header de reporte y no el
  aplicado. Un test fija el header resultante.
- **S7.** La documentación de despliegue declara PostgreSQL 15+ (mínimo de
  Django 6.1) y el entorno local lo cumple.
- **S8.** `AGENTS.md` y la documentación describen Django 6.1, no 5.2.
- **S9.** El PR #362 de Dependabot queda cerrado como superseded, con el motivo
  escrito en el PR de la migración.

## Criterios de aceptación

- Las nueve verificaciones de arriba se observan sobre la punta de la rama, no
  sobre un entorno distinto al del CI.
- El diff no incluye migraciones nuevas: el salto no cambia el esquema.

## Verificación

| Requisito | Comprobación |
| --- | --- |
| S1 | `grep Django requirements/base.txt`, `pip install --dry-run -r` |
| S2 | `manage.py check`, `manage.py makemigrations --check --dry-run` |
| S3 | `manage.py test` (suite completa) |
| S4 | `python -Wd manage.py test` revisando el origen de cada aviso |
| S5 | tests de `apps/core/tests` y `config/tests` sobre envío y adjuntos |
| S6 | test de header CSP en `apps/core/tests` |
| S7 | `psql --version` local y `deploy/README-deploy.md` |
| S8 | `grep -rn 'Django 5.2' AGENTS.md docs deploy` |
| S9 | `gh pr view 362` en estado `CLOSED` |
