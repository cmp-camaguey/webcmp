# 054-retirar-debug-toolbar — requisitos

## S1 — La dependencia no se instala

`requirements/dev.txt` y `requirements/test.txt` NO DEBEN listar
`django-debug-toolbar`.

## S2 — Ningún perfil lo configura

Ningún módulo de `config/settings/` DEBE nombrar `debug_toolbar` en
`INSTALLED_APPS` o `MIDDLEWARE`, ni definir `DEBUG_TOOLBAR_ENABLED`,
`DEBUG_TOOLBAR_CONFIG` o `INTERNAL_IPS`.

## S3 — Las URLs de desarrollo no cambian salvo por la toolbar

`config/urls.py` NO DEBE montar `__debug__/` ni importar `debug_toolbar.urls`.
`MEDIA_URL` DEBE seguir sirviéndose por Django cuando `DEBUG` es verdadero, que
es lo único que esa rama hacía además de la toolbar.

## S4 — Los tests que lo fijaban desaparecen con él

`apps/core/tests/test_debug_toolbar.py` y las aserciones del toolbar en
`test_settings_profiles.py` NO DEBEN existir. La suite DEBE quedar en verde.

## S5 — El requisito retirado no sobrevive en la documentación

`openspec/specs/009-debug-toolbar/` DEBE eliminarse junto con sus referencias en
`AGENTS.md` y `docs/1-instalacion.md`.
