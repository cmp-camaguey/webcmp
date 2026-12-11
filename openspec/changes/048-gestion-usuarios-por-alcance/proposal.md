# 048-gestion-usuarios-por-alcance — propuesta

## Motivación

Hoy la gestión de usuarios es superusuario-only de hecho: `UserUpdateView.test_func` solo deja editar a otros a un superusuario, `UserUpdateForm.groups` usa `Group.objects.all()` sin alcance y el menú Autenticación se muestra con `is_superuser`. El centro necesita delegar el alta de usuarios y la asignación de permisos por módulo (Comercial, Meteorología, …) y por estación, sin que un manager pueda salirse de su alcance.

El problema no se resuelve agregando permisos: los permisos de Django son globales. El alcance es una decisión de autorización sobre **qué grupos puede repartir** el actor y **a quién puede tocar**.

## Solución

1. `apps/user_auth/scopes.py`: única interfaz para preguntar quién puede delegar qué y sobre qué estación. Ninguna vista vuelve a interpretar nombres de grupo.
2. **Fase 0**: `scopes.py` resuelve desde los grupos actuales (`apps.user_auth.roles`, `apps.meteo.station_roles`). `scoped_observations` y el formulario de observaciones pasan a usarla. Sin cambios de comportamiento.
3. **Fase 1**: `ModuleGrant` y `StationGrant` como fuente de alcance y procedencia, más un backend de permisos *permissions-only*.
4. **Fase 2**: vistas y formularios de usuarios acotados, guardas de destino, auditoría de cada otorgamiento.
5. **Fase 3**: retirar los grupos de rol/estación como fuente y arreglar la propiedad de estación.

## Criterios de aceptación

- Un manager de módulo crea usuarios y otorga solo permisos de su módulo.
- Un jefe de estación crea usuarios y otorga solo roles de su estación.
- `Usuarios` no se delega nunca.
- Un manager no edita superusuarios ni staff, y no desactiva ni borra usuarios con alcance fuera del suyo.
- Los intentos por POST fuera de alcance se rechazan en el servidor, no solo en la UI.
- Guardar el formulario de un usuario no borra sus grupos/grants fuera del alcance del actor.
- Fase 0 no cambia el comportamiento observable: `scopes.granted_permissions` coincide con `user.get_all_permissions()` para usuarios con grupos de rol.
- `check`, `ruff`, `djlint` y la suite completa en verde.
