# 051 — Tareas

## 1. Subida y verificación base

- [x] 1.1 Pin `Django==6.1.4` en `requirements/base.txt` e instalación (S1) — `a0831944`
- [x] 1.2 `manage.py check` y `makemigrations --check --dry-run` (S2) — sin issues, sin cambios
- [x] 1.3 Suite completa con Django 6.1 (S3) — 2486 tests, `OK` en 1170 s, `-Wd`, exit 0
- [x] 1.4 Avisos de deprecación con `-Wd`, separando proyecto de terceros (S4) — un
  `RemovedInDjango2028Warning` propio (`MIMEBase`, QR de la factura), corregido

## 2. Áreas con cambio de comportamiento

- [x] 2.1 CSP: vía única nativa, header fijado por test (S6) — `29635e38`
- [x] 2.2 Correo: `MAILERS` en perfiles, comando y tests (S5) — `8cdb628b`
- [x] 2.3 PostgreSQL 15+: local 18.7, requisito declarado en despliegue (S7) — `ec2a4302`

## 3. Cierre

- [x] 3.1 `AGENTS.md` y documentos a Django 6.1 (S8) — `ec2a4302`
- [x] 3.2 Gates del repo en verde (`ruff`, `djlint`, `bandit`, `pip-audit`) — pre-commit
  sobre `9ad24689`
- [x] 3.3 PR a `dev` y cierre del #362 como superseded (S9) — PR #369; #362 cerrado

## Log

- **L1 (2026-12-11).** Pedido: «vamos con el PR #362 django, revisa que no se
  rompa nada al migrar a la v6 de django esto es un cambio que hay que hacer bien
  para dejar el proyecto corriendo sobre django 6 y aprovechar bien sus nuevas
  funciones».
- **L2.** Medición: 5.2.17 → 6.1.4 resuelve sin mover otras dependencias.
  PostgreSQL local 18.7. Sin usos de API removida en 6.0 detectados por grep
  (`format_html()` sin args, `CheckConstraint(check=)`, `save()` posicional,
  `ADMINS`/`MANAGERS` con tuplas, `querystring`, `urlize`).
- **L3.** Suite completa con 6.1.4: 2472 tests, 2 fallas y 164 errores. Las 166
  eran **una sola causa**: `LogEntry.objects.log_action()` se eliminó en 6.0 y
  el helper `apps.core.utils.log_action` lo llamaba; como las vistas de
  publicaciones envuelven `form_valid` en `try/atomic`, el `AttributeError`
  hacía rollback y el test veía «no se creó». Se reemplazó por
  `LogEntry.objects.create()` con `object_repr` recortado a 200. Verificado:
  `apps.publications` y `test_activity_log` en verde.
- **L4.** Pedido del usuario: «corrige todo lo que haga falta para adoptar lo que
  quedó deprecado, no tiene sentido usar algo que ya en versiones nuevas no
  tiene soporte». Se adopta `MAILERS` (los `EMAIL_*` salen en 2028) y la CSP
  nativa de Django 6.0. `django-csp` sale del stack y del `requirements`.
- **L5.** Decisión sobre el framework de tareas de Django (6.0): **no se adopta**.
  En 6.1 los únicos backends del paquete son `immediate` y `dummy`: no hay
  worker, cola persistente, scheduler ni reintentos. El proyecto usa 2 tareas
  con `retry_backoff`, 6 periódicas con `crontab`, señales de Huey, panel de
  monitoreo y unit systemd. Se reevalúa cuando exista un backend con worker.
- **L6.** `MAILERS` no convive con `EMAIL_*`: definir ambos lanza
  `ImproperlyConfigured: Deprecated email settings are not allowed when MAILERS
  is defined`. Las `OPTIONS` son específicas de cada backend —pasar `host`/`port`
  a consola, locmem o filebased lanza `InvalidMailer`—, así que `base.py` arma
  las opciones por familia (`_mailer_options`). Los tests siguen el mismo
  contrato (`MAILERS={'default': {'BACKEND': ...}}`).
- **L7.** CSP: una sola vía. Se instala
  `django.middleware.csp.ContentSecurityPolicyMiddleware` y se declara
  `SECURE_CSP` con `CSP.SELF`/`CSP.UNSAFE_INLINE`. Nunca dos middlewares
  emitiendo el mismo header; la directiva `frame-ancestors` se verifica leyendo
  `settings.SECURE_CSP`, no una constante del paquete.
- **L8.** Suite con 6.1: 2486 tests y 2 errores, ambos en `deploy_check`. Causa:
  el check nuevo `mail.E001` rechaza backends de correo de desarrollo en
  `check --deploy`, y `setup_test_environment()` reemplaza **todos** los alias de
  `MAILERS` por locmem durante la suite. No es un problema de configuración: en
  el perfil de producción real el gate pasa. El test declara un mailer SMTP
  (`PRODUCTION_MAILERS`) y los dos casos pasan aislados (`9ad24689`).
- **L9.** PostgreSQL: local 18.7 cumple el mínimo de Django 6.1. El requisito
  (15+) queda declarado en `docs/1-instalacion.md` y `deploy/README-deploy.md`;
  `get_database_config()` ya rechaza SQLite en los tres perfiles.
- **L10.** Suite completa con `-Wd`: 2486 tests, `OK`, exit 0. De todos los
  avisos, **uno solo** es del proyecto y de Django:
  `RemovedInDjango2028Warning: MIMEBase attachments are deprecated`, disparado
  al adjuntar el QR inline de la factura (`MIMEImage` hereda de `MIMEBase`).
  Se reemplaza por `email.message.EmailMessage` —que en la stdlib es un
  `MIMEPart`— con `set_content(..., disposition='inline', cid='<qr_pago.png>')`,
  y el test del QR convierte ese aviso en fallo. Los demás avisos son de
  terceros (`ldap3`/`pyasn1`, `tagMap`/`typeMap`) o preexistentes y ajenos a la
  migración (`RuntimeWarning` de `datetime` naive en datos de test,
  `ResourceWarning` de archivos y de la base de test).
- **L11.** Verificación independiente sobre `5646d4d5...HEAD`: `S1`, `S2`, `S4`,
  `S5`, `S6` y `S7` **pass**; `S3` quedó como reportado por el escritor (el
  verificador no pudo repetir la suite completa) y `S9` pendiente por diseño.
  Huecos encontrados y corregidos: `SECURITY.md` y la skill `django-expert`
  todavía decían Django 5.2 (`ee9c272f`); `send_test_invoice` imprimía una ruta
  vacía cuando el backend no declara `file_path` (`f39c320a`); la fila de
  `LogEntry` no estaba fijada por test (`c5c3cd4c`). Avisos aceptados sin
  cambio: `EMAIL_PORT` no numérico ahora falla al arrancar con mensaje propio
  (antes fallaba al enviar), y `test_deploy_check_modelos_de_test_no_gatean` es
  dependiente del orden de imports, defecto preexistente y ajeno a la
  migración. Nota operativa: dos corridas de test simultáneas comparten
  `test_webcmp_dev` y se pisan.
