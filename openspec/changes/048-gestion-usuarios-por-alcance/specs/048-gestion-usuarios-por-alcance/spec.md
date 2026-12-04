# 048-gestion-usuarios-por-alcance — requisitos

## S1 - Interfaz de alcance

- `apps/user_auth/scopes.py` es la única interfaz para resolver alcance de delegación.
- Ninguna vista ni formulario interpreta nombres de grupo ni compara permisos a mano.
- El contrato separa `can_manage_grants` (permisos dentro del alcance) de `can_manage_profile` (todo el alcance: perfil e `is_active`) y `can_delete_user`.
- En fase 0 el alcance se resuelve desde los grupos existentes y el comportamiento observable no cambia.

## S2 - Delegación por módulo

- Un usuario con `Gestionar` completo de un módulo puede crear usuarios y otorgar `Ver`, `Editar` o `Gestionar` de ese módulo.
- No puede otorgar permisos de otro módulo.
- El módulo `Usuarios` no se delega nunca.
- Un usuario con `Ver` o `Editar` no administra usuarios.

## S3 - Delegación por estación

- Un usuario `Jefe` de la estación N puede crear usuarios y otorgar `Observador` o `Revisor` de N.
- No puede otorgar roles de otra estación ni permisos de módulo.
- No puede crear otro `Jefe` (default acordado): `delegable_station_roles` devuelve solo `Observador` y `Revisor`.
- Un `Revisor` u `Observador` no administra usuarios.
- El superusuario puede repartir cualquier rol en cualquier estación.

## S4 - Administración de usuarios

- Un manager delegado ve solo usuarios que comparten su alcance.
- Puede editar los grants dentro de su alcance; el perfil completo requiere `can_manage_profile`.
- No puede editar superusuarios ni usuarios staff.
- `is_active` y borrado requieren controlar todo el alcance del destino.
- Nadie se edita ni se borra a sí mismo por esta vía; el superusuario puede administrar a cualquiera pero no borrarse.
- Tener `Usuarios - Editar` o `Usuarios - Gestionar` sin alcance delegado no habilita a editar a otros: solo el superusuario administra sin límite de alcance.
- Cada alta y cada otorgamiento queda auditado con actor, destino, alcance y nivel.

## S5 - Alcance cruzado

- Un usuario con alcance en varios módulos o estaciones puede ser editado por cualquiera de sus managers en la parte que le corresponde.
- Ningún manager puede desactivar ni borrar a un usuario con alcance fuera del suyo.
- Un manager parcial no puede cambiar `username`, `email`, `first_name`, `last_name` ni `is_active` de un usuario con alcance fuera del suyo: el reset de contraseña por email permitiría tomar la cuenta.
- Solo el superusuario administra usuarios staff o superusuarios y cambia contraseñas ajenas.

## S6 - Preservación de alcance ajeno

- Guardar el formulario de un usuario no elimina grupos o grants fuera del alcance del actor.
- Un id de módulo, estación o grupo enviado por POST fuera de alcance se rechaza en el servidor.
- Los campos `is_staff` e `is_superuser` siguen siendo exclusivos del superusuario.

## S7 - UI

- Autenticación → Usuarios aparece para superusuario, `Usuarios - Ver` o actor con alcance de delegación.
- El formulario solo muestra los módulos y estaciones que el actor puede repartir.
- Grupos y Perfiles de permisos siguen siendo superusuario-only.
- Las acciones no permitidas no se ofrecen y, si se intentan, responden 403/404.

## S8 - Grants y grupos durante la transición

- `module_grants` y `station_grants` leen grupos y grants activos; el nivel o rol más alto gana.
- Un grant activo otorga alcance aunque el usuario no tenga el grupo correspondiente.
- Un grant revocado no otorga alcance.
- `granted_permissions` suma grupos y grants: un grant nunca quita acceso.
- `retire_role_groups` verifica paridad y, con `--apply`, quita solo las membresías que un grant activo ya cubre; sin `--apply` no escribe nada.
- `regenerate_role_groups_from_grants` reconstruye las membresías desde los grants activos (rollback).

## S9 - Propiedad de estación

- Quien tiene `meteo.change_station` o es superusuario edita cualquier estación.
- Un `Jefe` de la estación N edita solo la ficha de N.
- `StationListView` muestra todas las estaciones a quien tiene `meteo.view_station` o es superusuario; el resto ve solo las estaciones de su alcance.
- Las acciones de editar y eliminar se ofrecen solo a quien puede ejecutarlas.

## S10 - Verificación

- `granted_permissions(user)` coincide con `user.get_all_permissions()` para usuarios con grupos de rol.
- `scoped_observations` conserva su comportamiento actual.
- `check`, suite completa, `ruff`, `djlint` y `makemigrations --check --dry-run` en verde.
