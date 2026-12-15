# 054 — Tareas

## 1. Dependencias y settings

- [x] 1.1 Pin fuera de `dev.txt` y `test.txt` (S1)
- [x] 1.2 `dev.py`, `testing.py` y `production.py` sin rastro del toolbar (S2)
- [x] 1.3 `urls.py`: solo `MEDIA_URL` bajo `DEBUG`, sin `__debug__/` (S3)

## 2. Tests y documentación

- [x] 2.1 Borrar `test_debug_toolbar.py` y el mixin de `test_settings_profiles.py` (S4)
- [x] 2.2 Borrar `openspec/specs/009-debug-toolbar/` y actualizar `AGENTS.md` y
  `docs/1-instalacion.md` (S5)

## 3. Verificación

- [x] 3.1 `manage.py check` en los tres perfiles y `/media/` resuelto con
  `DEBUG=True` (S3)
- [x] 3.2 `python manage.py test` en verde (S4)

## Log

- **L1.** Pedido textual: «el debugtoolbars no se como usarlo y nunca lo he usado
  quitalo de dev».
- **L2.** Suite completa con el toolbar fuera: `Ran 2491 tests`, `OK`, `EXIT=0`.
  `manage.py check` limpio en los tres perfiles y `makemigrations --check` sin
  cambios. `test_settings_profiles`: 56 tests en verde.
- **L3.** Confirmado que no queda ninguna referencia viva: `grep` de
  `debug_toolbar` no encuentra nada fuera de `openspec/changes/051`, que es
  documento historico de otro cambio. `openspec/specs/009-debug-toolbar/` no
  existia en git.
