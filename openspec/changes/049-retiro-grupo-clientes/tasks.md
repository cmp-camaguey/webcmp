# 049-retiro-grupo-clientes — tareas

## Fase 1 — Predicado

- [x] 1.1 `apps/commercial/scope.py` con `client_customer(user)` e `is_client(user)`; test unitario de ambos con y sin cliente, y con cliente desactivado.

## Fase 2 — Reemplazo de la consulta por nombre

- [x] 2.1 `subscriptions.py`: un solo queryset. Staff (`commercial.view_subscription`) ve todo; el titular ve lo suyo; sin ninguno de los dos, `PermissionDenied`.
- [x] 2.2 `list_status.py`: `@login_required` y el queryset compartido como autoridad; el polling responde al titular sin el grupo.
- [x] 2.3 `apps/dashboard/views/dashboard/client.py`, `dashboard.py` y `apps/dashboard/services/*_dashboard.py`: `is_client(user)`.
- [x] 2.4 `templates/includes/dashboard/menu/_dashboard.html`, `_comercial.html` y `superuser_kpis.html`: filtro `is_client` en `perm_filters.py`, reexportado por `my_filters`.
- [x] 2.5 `apps/user_auth/views/groups.py`: se elimina el caso especial de `Clientes`.
- [x] 2.6 `apps/user_auth/forms/users.py`: el autorregistro deja de crear el grupo y de agregarle el permiso.

## Fase 3 — Datos

- [x] 3.1 Migración de datos: borra membresías de `Clientes`, borra el grupo y avisa por consola de usuarios que lo tenían sin `Customer`.
- [x] 3.2 Test de la migración: corre hacia adelante sobre una base con el grupo y verifica que no queda ni el grupo ni las membresías.

## Fase 4 — Verificación

- [x] 4.1 Tests por camino de acceso: titular con `Customer` y sin grupo (dashboard, menú, lista, polling, certificado, factura); usuario sin `Customer` y sin permiso (403); staff con `view_subscription` (todo).
- [x] 4.2 `check`, suite completa, `ruff`, `djlint` y `makemigrations --check --dry-run` en verde.
