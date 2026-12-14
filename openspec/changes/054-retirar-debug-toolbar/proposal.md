# 054 — Retirar `django-debug-toolbar`

## Motivación

`django-debug-toolbar` está instalado en `dev.txt` y en `test.txt`, se registra
en `INSTALLED_APPS` y `MIDDLEWARE` del perfil `dev`, monta `__debug__/` en las
URLs y sostiene tres settings propios (`DEBUG_TOOLBAR_ENABLED`,
`DEBUG_TOOLBAR_CONFIG`, `INTERNAL_IPS`) más dos tests. Nadie lo usa.

El costo no es el paquete: es el hilo que hay que seguir en cada cambio de
settings. Un flag que existe en tres perfiles y un middleware condicional que
nadie ejercita se lee como si algo dependiera de él.

## Solución

Se retira completo: dependencia, apps, middleware, settings, rutas, los tests
que lo fijaban y el spec `009-debug-toolbar`.

El servicio de `MEDIA_URL` en desarrollo se conserva. Hoy vive dentro del mismo
`if` que montaba la toolbar; pasa a depender de `settings.DEBUG`, que es su
condición real.

## Criterios de aceptación

- `debug_toolbar` no aparece en `INSTALLED_APPS` ni `MIDDLEWARE` de ningún
  perfil, y no queda ningún `DEBUG_TOOLBAR_*` ni `INTERNAL_IPS` en `config/`.
- El perfil `dev` arranca y sigue sirviendo `/media/` con `DEBUG=True`.
- `pip install -r requirements/dev.txt` y `-r requirements/test.txt` ya no
  instalan el paquete.
- `python manage.py test` en verde.

## Fuera de alcance

- Herramientas de depuración en general: no se agrega ninguna en su lugar.
