# 051 — Diseño

## Contexto medido

- Django 5.2.17 instalado; la resolución de `Django==6.1.4` no obliga a mover
  `asgiref` (3.13.0 ≥ 3.9.1) ni `sqlparse` (0.6.1 ≥ 0.5.0). El salto es de un
  solo paquete.
- Terceros con margen declarado: DRF 3.18.3 (`django>=5.2`), debug-toolbar 8.0.0
  (`django>=5.2`), `django-csp` 4.0 (`django>=4.2`), model-utils 5.0.0,
  cors-headers 4.9.0, spectacular 0.30.0.
- PostgreSQL local 18.7; el despliegue ya exige 15+ en `deploy/README-deploy.md`.

## D1 — Salto directo 5.2 → 6.1.4

No hay escalón intermedio. Los cambios incompatibles de 6.0 y 6.1 son
acumulativos y ninguno depende de estar en 6.0 primero. Se sube al pin final y se
verifica contra la suite completa.

## D2 — CSP: una sola vía

Django 6.0 incorpora `ContentSecurityPolicyMiddleware`, `SECURE_CSP` y, en 6.1,
`csp_nonce_attr` y el check `security.W027`. Hoy el proyecto usa `django-csp` con
`CONTENT_SECURITY_POLICY` y un interruptor `CSP_REPORT_ONLY`.

Regla: nunca dos middlewares de CSP.

Decisión (confirmada en L4): se migra al nativo. `django-csp` sale de
`INSTALLED_APPS`, de `MIDDLEWARE` y de `requirements/base.txt`; las directivas
se declaran una sola vez en `SECURE_CSP` (o `SECURE_CSP_REPORT_ONLY` cuando
`CSP_REPORT_ONLY=True`) y las emite `ContentSecurityPolicyMiddleware`. El header
nativo no agrega directivas propias: es el mismo conjunto de antes. Se gana el
nonce para cuando haga falta y el stack pierde una dependencia que Django ya
cubre.

## D3 — Correo sobre `MAILERS`

6.0 cambia la implementación interna a la API moderna de email y 6.1 depreca los
settings `EMAIL_*` en favor de `MAILERS`. Los `EMAIL_*` se eliminan en Django
2028 y no pueden convivir con `MAILERS`: declarar ambos lanza
`ImproperlyConfigured`.

Decisión (confirmada en L4): adoptar `MAILERS` ahora, no dejar la deuda.
`config/settings/base.py` sigue leyendo `EMAIL_*` del `.env` — son variables de
entorno del proyecto, no settings de Django — y las traduce a un único mailer
`default` con `BACKEND` y `OPTIONS`. Las `OPTIONS` se arman según la familia del
backend: los backends SMTP reciben `host`/`port`/credenciales/TLS, el `filebased`
recibe `file_path`, y consola/locmem no reciben opciones (un `OPTIONS` ajeno
lanza `InvalidMailer`). Las validaciones de puerto y TLS de `production.py` se
conservan leyendo los mismos valores.

Los backends propios (`config/mail_backends.py`, `config/custom_email_backend.py`)
heredan `__init__` de `EmailBackend`, así que aceptan `alias` y las `OPTIONS` sin
cambios. El atributo `self.fail_silently` del backend sigue siendo válido; lo
deprecado es pasarlo como argumento a `send()`/`get_connection()`, que el
proyecto no hace.

`django-cron`/Huey, adjuntos y cola no cambian: el contrato visible del envío es
el mismo.

## D4 — Funciones nuevas que no se adoptan ahora

- **Tasks (6.0).** Huey ya corre el worker de correos y PDF; el framework de
  Django no trae worker y duplicaría la cola.
- **Fetch modes (6.1).** Se usan cuando una consulta concreta lo pida.
- **Template partials (6.0).** Útil para recortar plantillas, pero no es parte de
  la migración.

## D5 — Verificación empírica primero

Antes de decidir D2 y D3 se corre la suite con Django 6.1 y con `-Wd` para ver
qué avisos aparecen. Las decisiones se confirman o se corrigen con esa evidencia,
y el log de `tasks.md` guarda el resultado.

## Riesgos

- **PostgreSQL.** 6.1 no soporta 14. Si el servidor de producción corre 14, el
  despliegue falla. Se declara el requisito y se verifica antes de publicar.
- **Correo en producción.** Un cambio de comportamiento silencioso en el envío
  es el peor escenario: se cubre con tests de envío y adjuntos.
- **Admin.** 6.1 cambia el layout de formularios y las migas de pan. El proyecto
  no personaliza el admin, así que solo se verifica que sus vistas respondan.
