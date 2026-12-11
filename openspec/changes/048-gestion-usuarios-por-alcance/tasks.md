# 048-gestion-usuarios-por-alcance — tareas

## Fase 0 — interfaz de alcance (sin cambios de comportamiento)

- [x] 1.1 Crear `apps/user_auth/scopes.py` con `module_grants`, `station_grants`, `granted_permissions`, `granted_station_numbers`, `delegable_modules`, `delegable_station_numbers`, `delegable_station_roles`, `can_delegate_module`, `can_delegate_station`, `can_manage_grants`, `can_manage_profile`, `can_delete_user`.
- [x] 1.2 Migrar `scoped_observations` y `ObservationForm` a `granted_station_numbers`; quitar el uso directo de `user_station_numbers`.
- [x] 1.3 Tests de contrato (`granted_permissions == get_all_permissions`), niveles acumulativos, exclusión de `Usuarios`, jefe de estación y guardas de alcance.
- [x] 1.4 Verificación: `manage.py check`, `test apps.user_auth apps.meteo`, `ruff`.

## Fase 1 — datos y backend

- [x] 2.1 Modelos `ModuleGrant` y `StationGrant` + migración + índices únicos parciales.
- [x] 2.2 `GrantBackend` permissions-only y `AUTHENTICATION_BACKENDS` en ambas ramas.
- [x] 2.3 Comando `migrate_role_groups_to_grants` con `--dry-run`, idempotente y con reporte de divergencias.
- [x] 2.4 Tests de backend (superusuario, inactivo, staff, LDAP) y del comando.

## Fase 2 — admin de usuarios acotado

- [x] 3.1 `DelegatedUserAdminMixin` + guardas de destino en listado, alta, edición, borrado y contraseña.
- [x] 3.2 `UserUpdateForm` acotado que preserva el alcance ajeno; validación server-side de ids.
- [x] 3.3 `is_active` y borrado solo con `can_manage_profile` / `can_delete_user`.
- [x] 3.4 Auditoría con `log_action` de altas y otorgamientos.
- [x] 3.5 Menú Autenticación → Usuarios por alcance; Grupos y Permisos siguen superusuario-only.
- [x] 3.6 Tests de escalada: POST con módulo/estación fuera de alcance, superusuario, staff, usuario mixto.

## Fase 3 — retiro y propiedad de estación

- [x] 4.1 Sumar los grants activos al alcance en `scopes.py` (grupos ∪ grants, gana el más alto) y correr la suite completa.
- [x] 4.2 Comandos de paridad/retiro (`retire_role_groups`, dry-run por defecto) y rollback (`regenerate_role_groups_from_grants`), con tests.
- [x] 4.3 `StationGrant`/rol `Jefe` define la edición de la ficha; `StationListView` filtra y `StationUpdateView` deja de usar `station.user`.
- [x] 4.4 Verificación final: `check`, suite completa, `ruff`, `djlint`, `makemigrations --check --dry-run`.

## Fase 4 — UX de administración de usuarios

- [x] 5.1 El alta pide solo credenciales; permisos y estación viven en el paso de edición. `Profile.created_by` conserva la tutoría del creador mientras el usuario no tiene alcance.
- [x] 5.2 Una sola card de permisos con un nivel elegible por módulo (`Sin acceso`, `Ver`, `Editar`, `Gestionar`); `Observaciones` deja de ser módulo y sus permisos salen solo del rol de estación.
- [x] 5.3 Card única de estación: una estación y un rol por usuario. Un jefe conserva la estación y cambia el rol; mover de estación es del superusuario.
- [x] 5.4 Al guardar se sincronizan `ModuleGrant` y `StationGrant` y se revocan los reemplazados, para que un grant viejo no re-otorgue permisos.
- [x] 5.5 Migración de datos: retira grupos y grants de `Observaciones` y normaliza a un `StationGrant` activo por usuario.
- [x] 5.6 `migrate_role_groups_to_grants` resuelve la estación múltiple con el rol más alto y avisa; `check_station_membership` reporta conflictos.
- [x] 5.7 Tests de alta por credenciales, tutoría del creador, rol de estación, una sola estación y campos protegidos.
- [x] 5.9 Card «Cliente del portal» solo para superusuario: crea el `Customer` vía `cliente_create_for_user` o enlaza el existente; `Clientes` no se ofrece como permiso.
- [x] 5.8 Verificación final y prueba manual/visual con base limpia.
