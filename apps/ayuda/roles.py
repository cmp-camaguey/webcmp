"""Roles de la ayuda: qué guía corresponde a cada usuario.

La ayuda del panel se organiza por área de trabajo, alineada con los módulos
de permisos de ``apps.user_auth.roles`` y con el alcance de estaciones de
``apps.meteo.station_roles``. El cliente del portal tiene su propia guía
pública y el visitante sin cuenta usa la ayuda pública general.

Este módulo es la única interfaz que responde «¿qué guías puede ver este
usuario?» y «¿en qué nivel?»; las vistas y plantillas de ayuda no interpretan
nombres de grupo ni comparan permisos a mano.
"""

from __future__ import annotations

from apps.commercial.scope import is_client
from apps.user_auth import scopes

# Clave de la guía -> módulo de permisos (apps.user_auth.roles.MODULES).
ROLE_MODULES = {
    'meteorologia': 'Meteorologia',
    'comercial': 'Comercial',
    'publicaciones': 'Publicaciones',
    'legal': 'Legal',
    'configuracion': 'Configuracion',
    'usuarios': 'Usuarios',
    'sistema': 'Configuracion',
}

# Permisos que abren cada guía, los mismos que usan los menús y dashboards.
ROLE_PERMISSIONS = {
    'meteorologia': (
        'meteo.view_province',
        'meteo.view_town',
        'meteo.view_station',
        'meteo.view_forecast',
        'meteo.view_observation',
        'meteo.view_weather_report',
        'meteo.view_warning',
    ),
    'comercial': (
        'commercial.view_customer',
        'commercial.view_service',
        'commercial.view_subscription',
        'commercial.view_invoice',
        'commercial.view_certificate',
    ),
    'publicaciones': ('publications.view_scientific_publication',),
    'legal': (
        'legal.view_contract',
        'core.view_datasubjectrequest',
        'core.view_publicinformationrequest',
        'core.view_termschangenotice',
        'core.view_budgetperiod',
        'core.view_accountabilityreport',
        'core.view_complianceprocedure',
        'core.view_institutionalpage',
    ),
    'configuracion': (
        'core.change_companysettings',
        'core.change_siteconfiguration',
        'core.view_emailrecipientlist',
    ),
    'usuarios': ('auth.view_user',),
    'sistema': ('core.view_activitylog',),
}

ROLES = {
    'meteorologia': {
        'title': 'Meteorología',
        'role_label': 'Meteorólogo',
        'icon': 'ti-cloud',
        'summary': 'Estaciones, observaciones, pronósticos, reportes del tiempo y avisos.',
    },
    'comercial': {
        'title': 'Comercial',
        'role_label': 'Comercial',
        'icon': 'ti-building-store',
        'summary': 'Clientes, servicios, suscripciones, facturación y certificados.',
    },
    'publicaciones': {
        'title': 'Publicaciones',
        'role_label': 'Publicador',
        'icon': 'ti-article',
        'summary': 'Publicaciones científicas, autores y sus archivos PDF.',
    },
    'legal': {
        'title': 'Legal',
        'role_label': 'Legal',
        'icon': 'ti-scale',
        'summary': 'Contratos, solicitudes, avisos legales, presupuestos y rendición de cuentas.',
    },
    'configuracion': {
        'title': 'Configuración',
        'role_label': 'Configurador',
        'icon': 'ti-settings',
        'summary': 'Datos de la empresa, configuración del sitio y listados de correo.',
    },
    'usuarios': {
        'title': 'Usuarios',
        'role_label': 'Administrador de usuarios',
        'icon': 'ti-users',
        'summary': 'Usuarios, grupos, perfiles de permisos y contraseñas.',
    },
    'sistema': {
        'title': 'Sistema',
        'role_label': 'Administrador del sistema',
        'icon': 'ti-server-cog',
        'summary': 'Auditoría, tareas, monitoreo, respaldos, entorno y actualizaciones.',
    },
}

# Orden estable de presentación en el panel.
ROLE_ORDER = tuple(ROLES)


def staff_gate(user) -> bool:
    """La ayuda del panel es solo para cuentas staff autenticadas."""
    return bool(getattr(user, 'is_authenticated', False) and getattr(user, 'is_staff', False))


def has_role(user, role_key: str) -> bool:
    """¿El usuario puede abrir la guía del área ``role_key``?"""
    if not staff_gate(user) or role_key not in ROLES:
        return False
    if user.is_superuser:
        return True
    if role_key == 'meteorologia' and scopes.station_grants(user):
        return True
    if any(user.has_perm(perm) for perm in ROLE_PERMISSIONS.get(role_key, ())):
        return True
    if role_key == 'usuarios':
        return scopes.is_user_viewer(user)
    return False


def role_level(user, role_key: str) -> str:
    """Texto corto con el nivel efectivo del usuario en esa área."""
    if user.is_superuser:
        return 'Acceso total'
    module = ROLE_MODULES.get(role_key)
    if module:
        level = scopes.module_grants(user).get(module)
        if level:
            return level
    if role_key == 'meteorologia' and scopes.station_grants(user):
        return 'Rol de estación'
    return 'Permiso directo'


def role_cards(user) -> list[dict]:
    """Guías de área que el usuario puede ver, en orden estable."""
    cards = []
    for key in ROLE_ORDER:
        if not has_role(user, key):
            continue
        meta = ROLES[key]
        cards.append(
            {
                'key': key,
                'title': meta['title'],
                'role_label': meta['role_label'],
                'icon': meta['icon'],
                'summary': meta['summary'],
                'level': role_level(user, key),
                'url_name': 'ayuda:panel_rol',
            }
        )
    return cards


def access_summary(user) -> dict:
    """Resumen legible del alcance guardado para la portada del panel."""
    if user.is_superuser:
        return {'is_admin': True, 'module_grants': [], 'station_roles': []}

    module_grants = [
        {'module': module, 'level': level} for module, level in scopes.module_grants(user).items()
    ]
    station_roles = [
        {'number': number, 'roles': ', '.join(sorted(roles))}
        for number, roles in sorted(scopes.station_grants(user).items())
    ]
    return {
        'is_admin': False,
        'module_grants': module_grants,
        'station_roles': station_roles,
    }


def viewer_role(user) -> str:
    """Rol público del visitante: ``cliente`` si tiene perfil comercial."""
    return 'cliente' if is_client(user) else 'visitante'
