# 049-retiro-grupo-clientes — requisitos delta

## S1 - El cliente es su `Customer`

- `is_client(user)` es verdadero si y solo si el usuario tiene un `Customer`.
- Un `Customer` desactivado (`record_active=False`) sigue contando como cliente: conserva su historial.
- El sistema no consulta el grupo `Clientes` en ningún camino de autorización.

## S2 - Acceso del cliente

- Un usuario con `Customer` accede a su dashboard, su menú de cliente y sus suscripciones sin pertenecer a ningún grupo de cliente.
- El polling de estado de suscripciones responde al titular sin exigir `commercial.view_subscription`.
- Un usuario sin `Customer` y sin `commercial.view_subscription` recibe 403 en los endpoints del cliente.

## S3 - Acceso del staff

- Quien tiene `commercial.view_subscription` sigue viendo todas las suscripciones y su polling.
- `ajax_pending_subscriptions` conserva su permiso de staff.

## S4 - El grupo ya no existe

- La migración de datos borra las membresías y el grupo `Clientes`.
- El formulario de usuario no ofrece `Clientes`.
- `groups.py` no tiene un caso especial para `Clientes`.

## S5 - Verificación

- `check`, suite completa, `ruff`, `djlint` y `makemigrations --check --dry-run` en verde.
- Cada camino de acceso tiene un test que falla si vuelve la consulta por nombre de grupo.
