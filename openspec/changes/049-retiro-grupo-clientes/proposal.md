# 049-retiro-grupo-clientes — propuesta

## Motivación

`Clientes` duplica un hecho que ya existe: `Customer.user` (`apps/commercial/models.py:175`). El grupo se mantiene a mano en tres caminos (`apps/commercial/views/customers.py:57`, `:207`, `apps/user_auth/forms/users.py:600`), pero solo el autorregistro le agrega `commercial.view_subscription` y solo `if created`. Un cliente creado desde el panel queda con el grupo vacío: su propia lista de suscripciones exige ese permiso en el polling (`apps/commercial/views/list_status.py:91`) y recibe 403.

Además el grupo se consulta por nombre literal en el enrutado de dashboards (`apps/dashboard/views/dashboard/*.py`, `apps/dashboard/services/*.py`), en los menús (`templates/includes/dashboard/menu/*.html`) y en `queryset_de_suscripciones_con_estado`, donde la rama es redundante: con y sin grupo el filtro es el mismo `customer=`.

El resto del portal ya usa la relación como criterio (`apps/core/middleware.py:54`, `apps/core/context_processors.py:138`, `apps/home/views/servicios/comerciales/views.py:124`, `apps/commercial/views/certificates.py:87`, `apps/commercial/views/invoices.py:782`).

## Solución

1. `apps/commercial/scope.py` con `client_customer(user)` e `is_client(user)`, derivados del `Customer`.
2. Reemplazar las consultas por nombre de grupo y los `has_group:'Clientes'` de los templates por el predicado.
3. Los endpoints del cliente se autorizan por titularidad; `commercial.view_subscription` queda como permiso del staff.
4. Migración de datos que retira el grupo y sus membresías.
5. `UserUpdateForm` no ofrece el grupo; la card «Cliente del portal» de 048 sigue siendo el acceso para crear el perfil.

## Criterios de aceptación

- Un usuario con `Customer` accede a su dashboard, su menú y sus suscripciones sin pertenecer a `Clientes`.
- Un usuario sin `Customer` recibe 403 en los endpoints del cliente.
- El polling de la lista de suscripciones responde al titular, tenga o no el grupo.
- No queda ninguna consulta por `name='Clientes'` ni `has_group:'Clientes'` en código.
- `check`, suite completa, `ruff`, `djlint` y `makemigrations --check --dry-run` en verde.
