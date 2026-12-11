"""Alcance del cliente del portal.

Ser cliente no es un permiso: es tener un perfil comercial (`Customer`). Este
módulo es la única interfaz que responde esa pregunta, para que ningún camino
vuelva a interpretar nombres de grupo.
"""

from apps.commercial.models import Customer


def client_customer(user):
    """`Customer` del usuario, o `None` si no es cliente.

    `Customer.delete()` es lógico, así que un cliente desactivado sigue siendo
    cliente y conserva el acceso a su historial.
    """
    if user is None or not getattr(user, 'is_authenticated', False):
        return None
    try:
        return user.commercial_customer
    except Customer.DoesNotExist:
        return None


def is_client(user) -> bool:
    """True si el usuario tiene perfil comercial."""
    return client_customer(user) is not None
