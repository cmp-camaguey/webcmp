# 054 — Diseño

## Qué se va y qué queda

| Archivo | Cambio |
| --- | --- |
| `requirements/dev.txt`, `requirements/test.txt` | se quita el pin |
| `config/settings/dev.py` | se van las cuatro settings, la app y el middleware; queda el filtro de WhiteNoise |
| `config/settings/testing.py`, `production.py` | se va `DEBUG_TOOLBAR_ENABLED = False` |
| `config/urls.py` | la rama pasa de `DEBUG_TOOLBAR_ENABLED` a `settings.DEBUG` y pierde `__debug__/` |
| `apps/core/tests/test_debug_toolbar.py` | se borra |
| `apps/core/tests/test_settings_profiles.py` | se borra el mixin de aserciones y sus usos |
| `openspec/specs/009-debug-toolbar/` | se borra: el requisito deja de existir |

## Por qué el filtro de WhiteNoise se queda en `dev.py`

`MIDDLEWARE` en `dev.py` era:

```python
MIDDLEWARE = [mw for mw in MIDDLEWARE if mw != whitenoise_middleware] + [
    'debug_toolbar.middleware.DebugToolbarMiddleware'
]
```

Las dos mitades eran independientes: `runserver` sirve los estáticos y `dev`
usa `StaticFilesStorage`, sin manifiesto, así que WhiteNoise no tiene nada que
hacer ahí. Se conserva el filtro tal cual y se va solo el sumando de la toolbar.

## Por qué `settings.DEBUG` en `urls.py`

`django.conf.urls.static.static()` devuelve una lista vacía cuando `DEBUG` es
`False`, así que la condición no cambia el comportamiento: deja escrito dónde se
sirve `MEDIA_URL`. En producción lo sirve Nginx desde el mismo `MEDIA_ROOT`.

## Riesgo

Toca `requirements/` (item 5) y los settings de los tres perfiles: un perfil que
no cargue se ve en `manage.py check` y en la suite, no en producción. La
verificación incluye los tres perfiles y la resolución de `/media/` con
`DEBUG=True`.
