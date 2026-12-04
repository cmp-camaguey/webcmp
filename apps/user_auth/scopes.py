"""Alcance de delegación de usuarios y permisos.

Una sola interfaz para responder quién puede crear usuarios, qué permisos
puede repartir y sobre qué estación. El resto del código no debe interpretar
nombres de grupo ni comparar permisos a mano.

Fase 0: el alcance se resuelve desde los grupos existentes
(``apps.user_auth.roles`` y ``apps.meteo.station_roles``). Cuando el alcance
pase a vivir en tablas propias, solo cambia este módulo.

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
    user_station_roles,
)
from apps.user_auth.roles import (
    LEVEL_MANAGE,
    LEVELS,
    MODULES,
    group_name,
    role_permissions,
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


def module_grants(user) -> dict[str, str]:
    """Nivel más alto que el usuario tiene en cada módulo."""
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


def station_grants(user) -> dict[int, set[str]]:
    """Estaciones del usuario con los roles que tiene en cada una."""
    if not _is_authenticated(user):
        return {}
    return user_station_roles(user)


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
    for module, level in module_grants(user).items():
        pairs.update(role_permissions(module, level))
    for roles in station_grants(user).values():
        for role in roles:
            pairs.update(('meteo', code) for code in ROLE_PERMISSION_CODES[role])
    return pairs


def _grant_permissions(user) -> set[tuple[str, str]]:
    """Pares que otorgan los grants activos, todavía en sombra de los grupos."""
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


def _target_scopes(user) -> set[tuple[str, str]]:
    return {('module', module) for module in module_grants(user)} | {
        ('station', str(number)) for number in station_grants(user)
    }


def _delegable_scopes(user) -> set[tuple[str, str]]:
    return {('module', module) for module in delegable_modules(user)} | {
        ('station', str(number)) for number in delegable_station_numbers(user)
    }


def _out_of_reach(target) -> bool:
    """Destinos que ningún manager delegado administra."""
    return target.is_superuser or target.is_staff


def can_manage_grants(actor, target) -> bool:
    """¿El actor puede editar los permisos del destino dentro de su alcance?

    Basta con compartir un alcance. El formulario de fase 2 es responsable de
    dejar el perfil de solo lectura cuando ``can_manage_profile`` es falso.
    """
    if getattr(actor, 'is_superuser', False):
        return True
    if actor == target or not _is_authenticated(actor):
        return False
    if _out_of_reach(target):
        return False
    return bool(_target_scopes(target) & _delegable_scopes(actor))


def can_manage_profile(actor, target) -> bool:
    """¿El actor controla *todo* el alcance del destino?

    Habilita ``username``, ``email``, nombres e ``is_active``. Un manager
    parcial no puede tocar el email de alguien que también opera otro módulo:
    el reset de contraseña permitiría tomar esa cuenta.
    """
    if getattr(actor, 'is_superuser', False):
        return True
    if actor == target or not _is_authenticated(actor):
        return False
    if _out_of_reach(target):
        return False
    scopes = _target_scopes(target)
    return bool(scopes) and scopes <= _delegable_scopes(actor)


def can_delete_user(actor, target) -> bool:
    """¿El actor puede borrar al destino? Nadie se borra a sí mismo."""
    return actor != target and can_manage_profile(actor, target)
