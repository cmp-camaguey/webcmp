"""Alcance de delegación de usuarios y permisos.

Una sola interfaz para responder quién puede crear usuarios, qué permisos
puede repartir y sobre qué estación. El resto del código no debe interpretar
nombres de grupo ni comparar permisos a mano.

Fase 0: el alcance se resuelve desde los grupos existentes
(``apps.user_auth.roles`` y ``apps.meteo.station_roles``). La fase 1 sumó los
grants activos como segunda fuente de permisos y la fase 3 los sumó al alcance:
``module_grants`` y ``station_grants`` leen grupos y grants activos, y el grant
más alto manda. Los grupos siguen entregando permisos; retirarlos es una
operación aparte (``retire_role_groups``) que solo quita membresías ya cubiertas
por un grant.

Los nombres distinguen lo que autorizan: ``can_manage_grants`` habilita tocar
permisos dentro del alcance; ``can_manage_profile`` exige controlar *todo* el
alcance del destino y habilita el perfil completo, ``is_active`` y el borrado.
Mezclar ambas cosas en un solo predicado es cómo se termina habilitando el
cambio de email de un usuario que también opera otro módulo.
"""

from __future__ import annotations

from django.contrib.auth.models import Permission

from apps.meteo.station_roles import (
    ROLE_CHIEF,
    ROLE_OBSERVER,
    ROLE_PERMISSION_CODES,
    ROLE_REVIEWER,
    parse_group_name,
    user_station_roles,
)
from apps.meteo.station_roles import (
    group_name as station_group_name,
)
from apps.user_auth.roles import (
    LEVEL_MANAGE,
    LEVELS,
    MODULES,
    group_name,
    role_permissions,
)
from apps.user_auth.roles import (
    module_group_names as _module_group_names,
)

# El módulo ``Usuarios`` cubre ``auth`` y ``user_auth`` completos: quien lo
# recibe puede tocar superusuarios. No se delega nunca, ni siquiera al
# superusuario desde este formulario.
NON_DELEGABLE_MODULES = ('Usuarios',)

# Un jefe reparte trabajo operativo, no jerarquía: puede sumar observadores y
# revisores, no otro jefe. Nombrar jefe es una decisión del superusuario.
CHIEF_DELEGABLE_ROLES = (ROLE_OBSERVER, ROLE_REVIEWER)


def _is_authenticated(user) -> bool:
    return bool(getattr(user, 'is_authenticated', False))


def staff_gate(user) -> bool:
    """¿La cuenta pasa la compuerta de ``is_staff``?

    En 050 el alcance interno solo existe para trabajadores. ``has_perm`` ya lo
    respeta por backend; esta es la misma compuerta para las decisiones de
    alcance que no pasan por un permiso: menús, filtros de lista, jefatura de
    estación y administración de usuarios.
    """
    return _is_authenticated(user) and bool(getattr(user, 'is_staff', False))


def _group_module_grants(user) -> dict[str, str]:
    """Nivel más alto que otorgan los grupos de rol del usuario."""
    if not _is_authenticated(user):
        return {}

    names = set(user.groups.values_list('name', flat=True))
    grants = {}
    for module in MODULES:
        for level in reversed(LEVELS):
            if group_name(module, level) in names:
                grants[module] = level
                break
    return grants


def _group_station_grants(user) -> dict[int, set[str]]:
    """Roles que otorgan los grupos de estación del usuario."""
    if not _is_authenticated(user):
        return {}
    return user_station_roles(user)


def module_grants(user) -> dict[str, str]:
    """Nivel más alto del usuario en cada módulo, bajo la compuerta de staff.

    Sin ``is_staff`` no hay alcance: la misma regla que aplica ``has_perm``
    decide acá, para que la UI no ofrezca un permiso que el backend no concede.
    """
    if not staff_gate(user):
        return {}
    return stored_module_grants(user)


def stored_module_grants(user) -> dict[str, str]:
    """Nivel más alto guardado en grupos y grants, sin mirar ``is_staff``.

    Lo usan la integridad de datos y los mensajes que nombran lo que hay que
    revocar: describen lo guardado, no lo concedido.
    """
    if not _is_authenticated(user):
        return {}

    grants = _group_module_grants(user)
    from apps.user_auth.models import ModuleGrant

    for module, level in ModuleGrant.objects.filter(
        grantee=user, revoked_at__isnull=True
    ).values_list('module', 'level'):
        current = grants.get(module)
        if current is None or LEVELS.index(level) > LEVELS.index(current):
            grants[module] = level
    return grants


def station_grants(user) -> dict[int, set[str]]:
    """Estaciones del usuario con los roles que tiene en cada una.

    Bajo la compuerta de staff, igual que ``module_grants``.
    """
    if not staff_gate(user):
        return {}
    return stored_station_grants(user)


def stored_station_grants(user) -> dict[int, set[str]]:
    """Estaciones guardadas en grupos y grants, sin mirar ``is_staff``."""
    if not _is_authenticated(user):
        return {}

    stations = _group_station_grants(user)
    from apps.user_auth.models import StationGrant

    for number, role in StationGrant.objects.filter(
        grantee=user, revoked_at__isnull=True
    ).values_list('station__number', 'role'):
        stations.setdefault(number, set()).add(role)
    return stations


def _existing_permissions(pairs: set[tuple[str, str]]) -> set[str]:
    """Filtra pares ``(app_label, codename)`` a los que existen en la base.

    ``roles.py`` se deriva de ``Model._meta`` e incluye modelos que solo viven en
    las pruebas: sin este filtro, un permiso inexistente entraría al conjunto y
    ``has_perm`` lo rechazaría igual, pero el contrato de fase 0 dejaría de
    coincidir con ``get_all_permissions()``.
    """
    if not pairs:
        return set()

    existing = Permission.objects.filter(
        content_type__app_label__in={app_label for app_label, _ in pairs},
        codename__in={codename for _, codename in pairs},
    ).values_list('content_type__app_label', 'codename')
    return {
        f'{app_label}.{codename}'
        for app_label, codename in existing
        if (app_label, codename) in pairs
    }


def _group_permissions(user) -> set[tuple[str, str]]:
    """Pares que otorgan los grupos de rol y estación del usuario."""
    pairs = set()
    for module, level in _group_module_grants(user).items():
        pairs.update(role_permissions(module, level))
    for roles in _group_station_grants(user).values():
        for role in roles:
            pairs.update(('meteo', code) for code in ROLE_PERMISSION_CODES[role])
    return pairs


def _grant_permissions(user) -> set[tuple[str, str]]:
    """Pares que otorgan los grants activos."""
    from apps.user_auth.models import ModuleGrant, StationGrant

    pairs = set()
    active_modules = ModuleGrant.objects.filter(grantee=user, revoked_at__isnull=True)
    for module, level in active_modules.values_list('module', 'level'):
        pairs.update(role_permissions(module, level))
    active_stations = StationGrant.objects.filter(grantee=user, revoked_at__isnull=True)
    for role in active_stations.values_list('role', flat=True):
        pairs.update(('meteo', code) for code in ROLE_PERMISSION_CODES[role])
    return pairs


def granted_permissions(user) -> set[str]:
    """Permisos que otorgan los grupos y los grants activos del usuario.

    Mientras dure la transición se suman las dos fuentes: un grant nunca quita
    acceso, y retirar los grupos de rol no deja a nadie afuera.
    """
    if not _is_authenticated(user):
        return set()
    return _existing_permissions(_group_permissions(user) | _grant_permissions(user))


def granted_station_numbers(user) -> set[int]:
    """Estaciones a las que pertenece el usuario, para filtrar datos."""
    return set(station_grants(user))


def delegable_modules(user) -> set[str]:
    """Módulos cuyos permisos el usuario puede repartir.

    El superusuario ve todos los módulos delegables: el formulario de fase 2 no
    necesita un branch especial y ``Usuarios`` queda fuera en ambos casos.
    """
    if not _is_authenticated(user):
        return set()

    if user.is_superuser:
        modules = set(MODULES)
    else:
        modules = {module for module, level in module_grants(user).items() if level == LEVEL_MANAGE}
    return modules - set(NON_DELEGABLE_MODULES)


def can_delegate_module(user, module: str) -> bool:
    """¿El usuario puede repartir permisos de ese módulo?"""
    return module in delegable_modules(user)


def delegable_station_numbers(user) -> set[int]:
    """Estaciones donde el usuario puede repartir roles."""
    if not _is_authenticated(user):
        return set()

    if user.is_superuser:
        # Import diferido: `user_auth` no debe depender del app registry al
        # cargarse, y este branch solo se ejecuta en el panel.
        from apps.meteo.models import Station

        return set(Station.objects.values_list('number', flat=True))
    return {number for number, roles in station_grants(user).items() if ROLE_CHIEF in roles}


def can_delegate_station(user, station_number) -> bool:
    """¿El usuario puede repartir roles de esa estación?"""
    return int(station_number) in delegable_station_numbers(user)


def delegable_station_roles(user, station_number) -> set[str]:
    """Roles que el usuario puede otorgar en esa estación.

    Un jefe no crea jefes: solo observadores y revisores. El superusuario puede
    otorgar cualquiera, porque ya puede hacerlo por la pantalla de Grupos.
    """
    if not _is_authenticated(user):
        return set()
    if user.is_superuser:
        return {ROLE_CHIEF, *CHIEF_DELEGABLE_ROLES}
    if not can_delegate_station(user, station_number):
        return set()
    return set(CHIEF_DELEGABLE_ROLES)


def module_group_names() -> set[str]:
    """Nombres de los grupos de módulo del contrato vigente."""
    return _module_group_names()


def assignable_module_group_names(user) -> set[str]:
    """Grupos de módulo que el actor puede repartir.

    El superusuario ve todos, incluido ``Usuarios``: es el mismo poder que ya
    tiene por la pantalla de Grupos. Un manager delegado ve solo los niveles de
    los módulos que administra.
    """
    if not _is_authenticated(user):
        return set()
    if is_user_admin(user):
        return module_group_names()
    return {group_name(module, level) for module in delegable_modules(user) for level in LEVELS}


def can_assign_station(actor, target) -> bool:
    """¿El actor puede elegir la estación del destino?

    Solo el superusuario mueve de estación a alguien que ya pertenece a una.
    Un jefe de estación puede sumar a un usuario sin estación a la suya; para
    cambiar el rol de su propio personal no necesita moverlo, y el formulario
    deja la estación fija mientras permite editar el rol.
    """
    if not _is_authenticated(actor):
        return False
    if actor.is_superuser:
        return True
    if station_grants(target):
        return False
    return bool(delegable_station_numbers(actor))


def can_edit_station(user, station) -> bool:
    """¿Puede editar la ficha de la estación?

    El superusuario y quien tiene ``meteo.change_station`` administran todas;
    un jefe edita la suya. Observadores y revisores operan observaciones, no la
    ficha de la estación.
    """
    if not _is_authenticated(user):
        return False
    if user.is_superuser or user.has_perm('meteo.change_station'):
        return True
    return ROLE_CHIEF in station_grants(user).get(station.number, set())


def editable_station_numbers(user) -> set[int]:
    """Estaciones que el usuario edita como jefe (sin contar el permiso global)."""
    if not _is_authenticated(user):
        return set()
    return {number for number, roles in station_grants(user).items() if ROLE_CHIEF in roles}


def is_user_admin(user) -> bool:
    """¿Administra usuarios sin límite de alcance? Solo el superusuario.

    ``Usuarios`` no se delega: tener ``auth.change_user`` no alcanza para
    repartir permisos ni para tocar el perfil de otro usuario. Quien no es
    superusuario administra solo dentro del alcance que recibió.
    """
    return bool(_is_authenticated(user) and user.is_superuser)


def can_create_users(user) -> bool:
    """¿Puede dar de alta usuarios? El superusuario o alguien con alcance."""
    if not _is_authenticated(user):
        return False
    return is_user_admin(user) or bool(delegable_modules(user) or delegable_station_numbers(user))


def is_user_viewer(user) -> bool:
    """¿Puede entrar al listado de usuarios?"""
    if not _is_authenticated(user):
        return False
    return bool(user.has_perm('auth.view_user') or can_create_users(user))


def can_view_all_users(user) -> bool:
    """¿Ve el padrón completo, sin filtro de alcance?

    Es el superusuario o quien tiene ``Usuarios - Ver``. Ese grupo existe para
    consultar sin editar; limitarlo a los grupos que puede repartir lo dejaría
    viendo una lista vacía.
    """
    if not _is_authenticated(user):
        return False
    return is_user_admin(user) or bool(user.has_perm('auth.view_user'))


def scope_group_names() -> set[str]:
    """Nombres de los grupos que representan alcance (módulo o estación).

    Un grupo ajeno al esquema no reparte permisos de un módulo ni pertenece a
    una estación: se conserva al editar, pero no cuenta como alcance ajeno.
    """
    from django.contrib.auth.models import Group

    names = {group_name(module, level) for module in MODULES for level in LEVELS}
    for name in Group.objects.values_list('name', flat=True):
        if parse_group_name(name):
            names.add(name)
    return names


def assignable_group_names(user) -> set[str]:
    """Nombres de grupo que el actor puede repartir.

    El administrador ve todos: es el mismo poder que ya tiene sobre la pantalla
    de Grupos. Un manager delegado ve solo los niveles de sus módulos y los
    roles que puede otorgar en sus estaciones.
    """
    if not _is_authenticated(user):
        return set()
    if is_user_admin(user):
        from django.contrib.auth.models import Group

        return set(Group.objects.values_list('name', flat=True))

    names = {group_name(module, level) for module in delegable_modules(user) for level in LEVELS}
    for number in delegable_station_numbers(user):
        for role in delegable_station_roles(user, number):
            names.add(station_group_name(number, role))
    return names


def _shared_scope(actor, target) -> bool:
    """¿El actor comparte al menos un alcance con el destino?"""
    for module in module_grants(target):
        if module in delegable_modules(actor):
            return True
    for number, roles in station_grants(target).items():
        if roles & delegable_station_roles(actor, number):
            return True
    return False


def _covers_scope(actor, target) -> bool:
    """¿Todo el alcance guardado del destino entra en el alcance del actor?

    Se mide contra el alcance guardado (grupos y grants), no contra el
    proyectado: lo que una cuenta tiene dormido por falta de ``is_staff`` sigue
    siendo suyo, y quien lo administre tiene que cubrirlo también.
    """
    target_modules = set(stored_module_grants(target))
    if not target_modules <= delegable_modules(actor):
        return False

    target_stations = stored_station_grants(target)
    for number, roles in target_stations.items():
        if not roles <= delegable_station_roles(actor, number):
            return False

    return bool(target_modules or target_stations)


def has_internal_scope(user) -> bool:
    """¿La cuenta tiene alcance interno guardado, con o sin la compuerta?

    Mira grupos y grants sin pasar por ``is_staff``: un trabajador que perdió el
    switch conserva las filas y sigue siendo una cuenta de trabajo, no un
    cliente. Decide identidad —correo, borrado—, no permisos.
    """
    if not _is_authenticated(user):
        return False
    return bool(stored_module_grants(user) or stored_station_grants(user))


def _out_of_reach(target) -> bool:
    """Destinos que ningún manager delegado administra.

    Solo el superusuario queda fuera: `is_staff` dejó de ser una marca de
    protección en 050. Ahora `is_staff` es la compuerta del alcance interno, así
    que todo trabajador es staff; si staff protegiera del manager delegado,
    nadie con permisos podría ser administrado y el alcance compartido de 048
    quedaría sin uso. La frontera real es el alcance: `_shared_scope` decide.
    """
    return target.is_superuser


def is_managed_by_creator(actor, target) -> bool:
    """¿El actor creó al destino y este sigue sin alcance?

    El alta crea credenciales y deja los permisos para el paso de edición. El
    creador conserva la tutoría mientras el usuario no tenga ningún módulo ni
    estación; en cuanto recibe alcance manda la regla de alcance compartido.
    """
    if actor is None or target is None or actor == target:
        return False
    if not staff_gate(actor):
        return False
    if _out_of_reach(target):
        return False
    # Se mira el alcance guardado, no el proyectado: una cuenta que perdió el
    # staff conserva sus filas dormidas. Si el creador pudiera tocarla, al
    # asignarle un módulo el guardado encendería el staff y despertaría permisos
    # que nadie revisó en ese momento.
    if has_internal_scope(target):
        return False
    profile = getattr(target, 'profile', None)
    return profile is not None and profile.created_by_id == actor.pk


def can_manage_grants(actor, target) -> bool:
    """¿El actor puede editar los permisos del destino dentro de su alcance?

    Basta con compartir un alcance. El formulario de fase 2 es responsable de
    dejar el perfil de solo lectura cuando ``can_manage_profile`` es falso.
    """
    if getattr(actor, 'is_superuser', False):
        return True
    if actor == target or not staff_gate(actor):
        return False
    if is_managed_by_creator(actor, target):
        return True
    if _out_of_reach(target):
        return False
    return _shared_scope(actor, target)


def can_change_email(actor, target) -> bool:
    """¿El actor puede cambiar el correo del destino?

    Cambiarlo habilita el restablecimiento público de contraseña: el actor
    entraría como el otro y las acciones quedarían registradas a su nombre. Con
    alcance completo eso no da permisos nuevos, pero falsifica la auditoría, así
    que sobre una cuenta con alcance interno solo lo hace el superusuario.
    """
    if getattr(actor, 'is_superuser', False):
        return True
    if has_internal_scope(target):
        return False
    return can_manage_profile(actor, target)


def can_manage_profile(actor, target) -> bool:
    """¿El actor controla *todo* el alcance del destino?

    Habilita ``username``, ``email``, nombres e ``is_active``. Un manager
    parcial no puede tocar el email de alguien que también opera otro módulo:
    el reset de contraseña permitiría tomar esa cuenta.
    """
    if getattr(actor, 'is_superuser', False):
        return True
    if actor == target or not staff_gate(actor):
        return False
    if is_managed_by_creator(actor, target):
        return True
    if _out_of_reach(target):
        return False
    return _covers_scope(actor, target)


def can_delete_user(actor, target) -> bool:
    """¿El actor puede borrar al destino? Nadie se borra a sí mismo.

    Las cuentas superusuario quedan protegidas: se administran por shell, no
    desde el panel. Borrar a un trabajador no es administrar su alcance: lo deja
    sin cuenta y el registro pierde la autoría de lo que hizo. Por eso una cuenta
    con alcance interno solo la borra el superusuario; un manager con alcance
    completo sigue administrando niveles, estación e ``is_active``.
    """
    if target.is_superuser:
        return False
    if actor == target:
        return False
    if has_internal_scope(target) and not getattr(actor, 'is_superuser', False):
        return False
    return can_manage_profile(actor, target)
