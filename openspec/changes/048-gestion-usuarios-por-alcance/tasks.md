# 048-gestion-usuarios-por-alcance — tareas

## Fase 0 — interfaz de alcance (sin cambios de comportamiento)

- [x] 1.1 Crear `apps/user_auth/scopes.py` con `module_grants`, `station_grants`, `granted_permissions`, `granted_station_numbers`, `delegable_modules`, `delegable_station_numbers`, `delegable_station_roles`, `can_delegate_module`, `can_delegate_station`, `can_manage_grants`, `can_manage_profile`, `can_delete_user`.
- [x] 1.2 Migrar `scoped_observations` y `ObservationForm` a `granted_station_numbers`; quitar el uso directo de `user_station_numbers`.
- [x] 1.3 Tests de contrato (`granted_permissions == get_all_permissions`), niveles acumulativos, exclusión de `Usuarios`, jefe de estación y guardas de alcance.
- [x] 1.4 Verificación: `manage.py check`, `test apps.user_auth apps.meteo`, `ruff`.

## Fase 1 — datos y backend

- [ ] 2.1 Modelos `ModuleGrant` y `StationGrant` + migración + índices únicos parciales.
- [ ] 2.2 `GrantBackend` permissions-only y `AUTHENTICATION_BACKENDS` en ambas ramas.
- [ ] 2.3 Comando `migrate_role_groups_to_grants` con `--dry-run`, idempotente y con reporte de divergencias.
- [ ] 2.4 Tests de backend (superusuario, inactivo, staff, LDAP) y del comando.

## Fase 2 — admin de usuarios acotado

- [ ] 3.1 `DelegatedUserAdminMixin` + guardas de destino en listado, alta, edición, borrado y contraseña.
- [ ] 3.2 `UserUpdateForm` acotado que preserva el alcance ajeno; validación server-side de ids.
- [ ] 3.3 `is_active` y borrado solo con `can_manage_profile` / `can_delete_user`.
- [ ] 3.4 Auditoría con `log_action` de altas y otorgamientos.
- [ ] 3.5 Menú Autenticación → Usuarios por alcance; Grupos y Permisos siguen superusuario-only.
- [ ] 3.6 Tests de escalada: POST con módulo/estación fuera de alcance, superusuario, staff, usuario mixto.

## Fase 3 — retiro y propiedad de estación

- [ ] 4.1 Cambiar `scopes.py` a leer grants y correr la suite completa.
- [ ] 4.2 Verificar paridad grants/grupos y quitar membresías de rol/estación.
- [ ] 4.3 `StationGrant` define la edición de la ficha; `StationListView` filtra y `StationUpdateView` deja de usar `station.user`.
- [ ] 4.4 Verificación final: `check`, suite completa, `ruff`, `djlint`, `makemigrations --check --dry-run`.
