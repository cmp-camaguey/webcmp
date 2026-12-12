# 051 — Tareas

## 1. Subida y verificación base

- [ ] 1.1 Pin `Django==6.1.4` en `requirements/base.txt` e instalación (S1)
- [ ] 1.2 `manage.py check` y `makemigrations --check --dry-run` (S2)
- [ ] 1.3 Suite completa con Django 6.1 (S3)
- [ ] 1.4 Avisos de deprecación con `-Wd`, separando proyecto de terceros (S4)

## 2. Áreas con cambio de comportamiento

- [ ] 2.1 CSP: decidir vía única, implementar y fijar el header con test (S6)
- [ ] 2.2 Correo: backends propios contra la API moderna y deprecaciones (S5)
- [ ] 2.3 PostgreSQL 15+: verificar local y declarar en despliegue (S7)

## 3. Cierre

- [ ] 3.1 `AGENTS.md` y documentos a Django 6.1 (S8)
- [ ] 3.2 Gates del repo en verde (`ruff`, `djlint`, `bandit`, `pip-audit`)
- [ ] 3.3 PR a `dev` y cierre del #362 como superseded (S9)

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
