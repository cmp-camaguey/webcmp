"""Alcance de delegación de usuarios y permisos.

Una sola interfaz para responder quién puede crear usuarios, qué permisos
puede repartir y sobre qué estación. El resto del código no debe interpretar
nombres de grupo ni comparar permisos a mano.

Fase 0: el alcance se resuelve desde los grupos existentes
(``apps.user_auth.roles`` y ``apps.meteo.station_roles``). Cuando el alcance
pase a vivir en tablas propias, solo cambia este módulo.
"""

from __future__ import annotations

from django.contrib.auth.models import Permission

from apps.meteo.station_roles import (
    ROLE_CHIEF,
    ROLE_PERMISSION_CODES,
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
# recibe puede tocar superusuarios. No se delega nunca.
NON_DELEGABLE_MODULES = ('Usuarios',)


def module_grants(user) -> dict[str, str]:
    """Nivel más alto que el usuario tiene en cada módulo."""
    if not getattr(user, 'is_authenticated', False):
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
    if not getattr(user, 'is_authenticated', False):
        return {}
    return user_station_roles(user)


def granted_permissions(user) -> set[str]:
    """Permisos que otorgan los grupos de rol y estación del usuario.

    Se contrastan con las filas de ``Permission`` que existen: ``roles.py`` se
    deriva de ``Model._meta`` e incluye modelos que solo viven en las pruebas.
    """
    if not getattr(user, 'is_authenticated', False):
        return set()

    pairs = set()
    for module, level in module_grants(user).items():
        pairs.update(role_permissions(module, level))
    for roles in station_grants(user).values():
        for role in roles:
            pairs.update(('meteo', code) for code in ROLE_PERMISSION_CODES[role])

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


def granted_station_numbers(user) -> set[int]:
    """Estaciones a las que pertenece el usuario, para filtrar datos."""
    return set(station_grants(user))


def delegable_modules(user) -> set[str]:
    """Módulos que el usuario puede administrar (``Gestionar`` completo)."""
    return {
        module
        for module, level in module_grants(user).items()
        if level == LEVEL_MANAGE and module not in NON_DELEGABLE_MODULES
    }


def can_delegate_module(user, module: str) -> bool:
    """¿El usuario puede repartir permisos de ese módulo?"""
    return module in delegable_modules(user)


def delegable_station_numbers(user) -> set[int]:
    """Estaciones donde el usuario es jefe y puede repartir roles."""
    return {number for number, roles in station_grants(user).items() if ROLE_CHIEF in roles}


def can_delegate_station(user, station_number) -> bool:
    """¿El usuario puede repartir roles de esa estación?"""
    return int(station_number) in delegable_station_numbers(user)


def _scopes(modules: dict[str, str], stations: dict[int, set[str]]) -> set[tuple[str, str]]:
    return {('module', module) for module in modules} | {
        ('station', str(number)) for number in stations
    }


def _delegable_scopes(user) -> set[tuple[str, str]]:
    return {('module', module) for module in delegable_modules(user)} | {
        ('station', str(number)) for number in delegable_station_numbers(user)
    }


def can_manage_user(actor, target) -> bool:
    """¿El actor puede editar el perfil y los grants del destino?"""
    if actor.is_superuser:
        return True
    if target.is_superuser or target.is_staff:
        return False
    target_scopes = _scopes(module_grants(target), station_grants(target))
    return bool(target_scopes & _delegable_scopes(actor))


def can_fully_manage_user(actor, target) -> bool:
    """¿El actor controla *todo* el alcance del destino?

    Habilita las operaciones destructivas (``is_active`` y borrado). Un manager
    que solo cubre una parte no puede desactivar ni borrar a alguien que también
    opera otro módulo o estación.
    """
    if actor.is_superuser:
        return True
    if target.is_superuser or target.is_staff:
        return False
    target_scopes = _scopes(module_grants(target), station_grants(target))
    return bool(target_scopes) and target_scopes <= _delegable_scopes(actor)
