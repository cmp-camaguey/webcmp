# 049-retiro-grupo-clientes — diseño

## Predicado

`apps/commercial/scope.py`:

- `client_customer(user)` → `Customer.objects.filter(user=user).first()`.
- `is_client(user)` → `client_customer(user) is not None`.

`Customer.delete()` es lógico (`SoftDeleteModel`), así que un cliente desactivado sigue siendo cliente: conserva el acceso a su historial, igual que hoy con el grupo. No se filtra por `record_active`.

## Reemplazos

| Archivo | Hoy | Después |
|---|---|---|
| `apps/commercial/views/subscriptions.py:80-96` | rama por grupo + rama por `Customer` | una sola rama: staff → todo; titular → lo suyo; sin `Customer` → `PermissionDenied` |
| `apps/commercial/views/list_status.py:91` | `@permission_required('commercial.view_subscription')` | `@login_required` + el queryset compartido acota y niega |
| `apps/dashboard/views/dashboard/client.py:16` | `groups.filter(name='Clientes').exists()` | `is_client(user)` |
| `apps/dashboard/views/dashboard/dashboard.py:69,91,107` | idem | idem |
| `apps/dashboard/services/{commercial,meteo,system,legal}_dashboard.py` | idem | idem |
| `templates/includes/dashboard/menu/_dashboard.html:2`, `_comercial.html:2,28` | `has_group:'Clientes'` | filtro `is_client` |
| `templates/includes/dashboard/superuser_kpis.html:197` | `has_group:'Clientes'` | filtro `is_client` |
| `apps/user_auth/views/groups.py:212` | caso especial de `Clientes` | se elimina |
| `apps/user_auth/forms/users.py:600-607` | crea el grupo y le agrega el permiso | se elimina; el `Customer` ya es el hecho |

`apps/core/templatetags/perm_filters.py` gana `is_client` y `my_filters` lo reexporta.

## El grupo como dato

- Migración de datos: borrar las membresías de `Clientes`, borrar el `Group` (su `GroupProfile` cae por CASCADE) y avisar por consola de los usuarios que tenían el grupo sin `Customer`. No pierden acceso: nunca tuvieron uno.
- `groups.py` deja de tener un caso especial: el grupo no existe, no hay nada que proteger.

## Permisos

- `commercial.view_subscription` sigue en los grupos `Comercial - *` y en el staff; los clientes no lo usan.
- `ajax_pending_subscriptions` (facturación por lote) conserva el permiso: es staff-only.
- `SubscriptionListView.has_permission` queda como permiso o titular.

## Riesgo

- Item 2 (permisos): cambia quién entra a cada endpoint. Tests por camino:
  - titular con `Customer` y sin grupo: dashboard, menú, lista, polling, certificado y factura.
  - usuario sin `Customer` y sin permiso: 403.
  - staff con `view_subscription`: todo.
- Item 6: cada reemplazo lleva un test que falla si vuelve la consulta por nombre.

## Fuera de alcance

- No cambia el menú de staff ni el permiso `commercial.view_subscription`.
- No cambia la forma en que se crea un `Customer`.
