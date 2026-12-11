# 048-gestion-usuarios-por-alcance — diseño

## Contexto

- `apps/user_auth/roles.py` define 7 módulos × 3 niveles acumulativos (`Ver`/`Editar`/`Gestionar`) y grupos `<Módulo> - <Nivel>`. `create_role_groups` los crea con `permissions.add`, no `set`, así que un grupo puede acumular permisos agregados a mano.
- `apps/meteo/station_roles.py` define grupos `Estacion NNNNN - <Jefe|Revisor|Observador>` y traduce el rol a permisos de `Observation`.
- `scoped_observations` es el único filtro por estación (`views/observation.py`); `StationListView` no filtra y `StationUpdateView.test_func` referencia `station.user`, campo que `Station` no tiene.
- `UserUpdateForm.groups` usa `Group.objects.all()` y `ModelForm.save()` reemplaza todas las membresías.
- `AUTHENTICATION_BACKENDS` solo se define cuando `LDAP_ENABLED`; `LDAP3Backend` hereda de `BaseBackend` y no otorga permisos.

## Decisión

Los grupos siguen siendo el mecanismo de **entrega** de permisos. Los grants son la fuente de verdad de **delegación y alcance**, con procedencia y revocación.

No se reemplaza el modelo de permisos de Django: `ModelBackend` siempre honra los permisos de grupo, y pelear con eso obliga a bifurcarlo. El backend nuevo solo agrega la capa de grants.

## Fase 0 — `apps/user_auth/scopes.py`

Interfaz estable, implementada sobre los grupos actuales:

```python
module_grants(user)  # {'Comercial': 'Gestionar'}
station_grants(user)  # {12345: {'Jefe'}}
granted_permissions(user)  # {'commercial.view_customer', ...}
granted_station_numbers(user)  # {12345}
delegable_modules(user)  # {'Comercial'} (Gestionar, sin 'Usuarios')
delegable_station_numbers(user)  # {12345} (solo Jefe)
delegable_station_roles(user, number)  # {'Observador', 'Revisor'}
can_delegate_module(user, module)
can_delegate_station(user, number)
can_manage_grants(actor, target)
can_manage_profile(actor, target)
can_delete_user(actor, target)
```

Reglas:

- `delegable_modules` exige `Gestionar` completo y excluye `Usuarios`. El superusuario ve todos los módulos delegables salvo `Usuarios`, para que el formulario no necesite un branch especial.
- `delegable_station_numbers` exige `Jefe`; el superusuario ve todas las estaciones.
- `delegable_station_roles` devuelve `Observador` y `Revisor`: un jefe no crea jefes. El superusuario puede otorgar cualquiera.
- `can_manage_grants`: el destino no es superusuario ni staff, no es el propio actor y comparte al menos un alcance. Habilita editar permisos dentro del alcance.
- `can_manage_profile`: todo el alcance del destino está dentro del alcance del actor. Habilita `username`, `email`, nombres e `is_active`.
- `can_delete_user`: `can_manage_profile` y el destino no es el propio actor.

Los nombres son parte del contrato: `can_manage_grants` no autoriza el perfil y `can_manage_profile` no autoriza un alcance parcial. Un predicado único llamado `can_manage_user` invita a usarlo para el campo `email`, que es el vector de toma de cuenta por reset de contraseña.

Consumidores de fase 0: `scoped_observations` y `ObservationForm` usan `granted_station_numbers`. El resultado es idéntico al de `user_station_numbers`.

Contrato de la fase: para un usuario con grupos de rol/estación, `granted_permissions(user) == user.get_all_permissions()`. Ese test debe seguir pasando en la fase 2.

## Fase 1 — datos y backend

```python
class GrantBase(models.Model):
    grantee = models.ForeignKey(User, related_name='+')
    granted_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)


class ModuleGrant(GrantBase):
    module = models.CharField(choices=MODULES)
    level = models.CharField(choices=LEVELS)


class StationGrant(GrantBase):
    station = models.ForeignKey(Station, on_delete=models.CASCADE)
    role = models.CharField(choices=STATION_ROLES)
```

Restricciones: un grant activo por `(grantee, module)` y por `(grantee, station)`. En PostgreSQL los `NULL` no colisionan, así que se usan índices únicos parciales con `condition=Q(revoked_at__isnull=True)`.

`GrantBackend`:

- `authenticate` y `get_user` devuelven `None`.
- `get_all_permissions` devuelve `scopes.granted_permissions(user)`, cacheado en la instancia del usuario por request.
- `has_perm` consulta ese conjunto.
- Se agrega en **ambas** ramas de `AUTHENTICATION_BACKENDS` (con y sin LDAP).

Durante la transición `granted_permissions` suma grupos y grants activos. Un
grant nunca quita acceso y retirar los grupos de rol no deja a nadie afuera.
La fase 3 suma los grants también al **alcance** (`module_grants` y
`station_grants` leen grupos y grants, y el nivel/rol más alto gana), de modo
que ambos describen el mismo acceso. Los grupos siguen entregando permisos; el
retiro es una operación aparte (`retire_role_groups`) que solo quita membresías
ya cubiertas por un grant.

Comando `migrate_role_groups_to_grants`:

- `--dry-run` obligatorio de probar antes de escribir.
- Deriva grants del nivel canónico del grupo, no de los permisos que el grupo tenga hoy.
- Reporta divergencias (grupos con permisos extra) para revisión manual.
- Aditivo: no quita membresías en la primera pasada.

## Fase 2 — admin de usuarios acotado

- `DelegatedUserAdminMixin` reemplaza `PermissionRequiredMixin` en `UserListView`, `UserCreateView` y `UserUpdateView`. Permite superusuario o actor con alcance no vacío. No otorga `auth.*`. El cambio de contraseña administrativo sigue siendo superusuario-only.
- `UserListView.get_queryset` filtra a usuarios que comparten alcance con el actor.
- `UserUpdateForm(actor=...)`: el queryset de `groups` limita los ids válidos al alcance; `save()` toca solo lo que el actor administra y preserva el resto.
- **Perfil y credenciales**: solo `can_manage_profile` habilita `username`, `email`, `first_name`, `last_name` e `is_active`. Un manager parcial solo edita grants dentro de su alcance. Sin esta regla, un manager comercial podría cambiarle el email a un usuario con acceso a Meteorología y tomar la cuenta por el reset de contraseña.
- `UserDeleteView` exige `can_delete_user`.
- El cambio de contraseña administrativo sigue siendo superusuario-only: un manager no necesita impersonar a nadie y el reset por email es un vector de toma de cuenta.
- Cada alta y cada otorgamiento escribe `log_action` con actor, destino y el grupo otorgado (que codifica módulo/estación y nivel).
- El menú Autenticación → Usuarios se muestra con `is_user_viewer` (alcance delegado o `Usuarios - Ver`); Grupos y Permisos siguen superusuario-only.

## Migración y retiro

1. Crear tablas y backend; nadie pierde acceso (los grants se suman a los grupos).
2. Migrar grupos → grants con `--dry-run`, revisar divergencias y ejecutar.
3. Sumar los grants al alcance (`module_grants`/`station_grants`); correr la suite completa. Los grupos siguen como respaldo y entrega de permisos.
4. `retire_role_groups` verifica paridad y, con `--apply`, quita solo las membresías que un grant activo ya cubre. Las que no tienen grant se informan y se conservan. `regenerate_role_groups_from_grants` es el rollback.
5. Arreglar la propiedad de estación: `StationGrant`/rol `Jefe` define quién edita la ficha; `StationListView` filtra por estación, la entrada «Estaciones» del menú usa `can_view_stations` y `StationUpdateView` deja de referenciar `station.user`.

Retirar los grupos mientras el admin de usuarios todavía asigna grupos deja el
formulario sin ver el alcance del usuario. El retiro es opt-in hasta que el
alcance se administre por grants.

Rollback: `regenerate_role_groups_from_grants` reconstruye las membresías desde
los grants activos.

## Riesgos

- **Seguridad**: es la superficie de administración de usuarios. Tests de escalada obligatorios (POST manipulado, alcance cruzado, superusuario/staff/inactivo). El cambio de email es un vector de toma de cuenta vía reset de contraseña: por eso el perfil completo exige `can_manage_profile` y nadie se borra a sí mismo.
- **Migración de datos**: un grupo con permisos extra puede otorgar más de lo que su nivel declara. El comando reporta y no borra nada en la primera pasada.
- **Rendimiento**: el backend debe cachear por request para no consultar grants en cada `has_perm`.
- **LDAP**: el backend nuevo no autentica; solo resuelve permisos. No debe alterar el login.

## Verificación

- `python manage.py check`
- `python manage.py test apps.user_auth apps.meteo`
- `python manage.py test` (suite completa antes de commit)
- `ruff check` y `djlint` sobre los archivos tocados.
- Fase 0: test de contrato `granted_permissions == get_all_permissions` y regresión de observaciones.
