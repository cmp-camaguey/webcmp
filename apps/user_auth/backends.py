import logging
import os

import ldap3
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import BaseBackend, ModelBackend
from django.core.exceptions import ObjectDoesNotExist
from ldap3.core.exceptions import LDAPException

from apps.user_auth.models import Profile

logger = logging.getLogger(__name__)


def str2bool(v):
    return v.lower() in ('yes', 'true', 't', '1') if isinstance(v, str) else v


class LDAP3Backend(BaseBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        logger.debug(f'🔑 Iniciando autenticación LDAP para: {username}')
        if password is None or password == '':
            logger.debug('🔑 Contraseña vacía, abortando autenticación LDAP.')
            return None

        server_uri = os.getenv('LDAP_SERVER_URI')
        start_tls = str2bool(os.getenv('LDAP_START_TLS', 'True'))
        bind_dn = os.getenv('LDAP_BIND_DN')
        bind_password = os.getenv('LDAP_BIND_PASSWORD')
        user_search_base = os.getenv('LDAP_USER_SEARCH_BASE')
        group_search_base = os.getenv('LDAP_GROUP_SEARCH_BASE')
        staff_group = os.getenv('LDAP_STAFF_GROUP')
        superuser_group = os.getenv('LDAP_SUPERUSER_GROUP')

        if not server_uri:
            logger.error('❌ LDAP_SERVER_URI no configurado')
            return None

        try:
            server = ldap3.Server(server_uri, get_info=ldap3.ALL)
            conn = ldap3.Connection(server, user=bind_dn, password=bind_password, auto_bind=True)

            if start_tls:
                conn.start_tls()

            user_filter = f'(sAMAccountName={username})'
            conn.search(
                search_base=user_search_base,
                search_filter=user_filter,
                search_scope=ldap3.SUBTREE,
                attributes=['*'],
            )

            if not conn.entries:
                logger.warning(f'⚠️ Usuario no encontrado en LDAP: {username}')
                return None

            user_entry = conn.entries[0]
            user_dn = user_entry.entry_dn

            _user_conn = ldap3.Connection(server, user=user_dn, password=password, auto_bind=True)

            user = self.get_or_create_user(
                username, user_entry, group_search_base, staff_group, superuser_group, conn
            )

            user.backend = self.__module__ + '.' + self.__class__.__name__
            return user

        except LDAPException as e:
            logger.error(f'❌ Error de LDAP: {str(e)}')
            return None
        except Exception as e:
            logger.exception(f'❌ Error inesperado durante autenticación LDAP: {str(e)}')
            return None

    def get_or_create_user(
        self, username, user_entry, group_search_base, staff_group, superuser_group, conn
    ):
        user_model = get_user_model()
        user_attrs = self.get_user_attributes(user_entry)

        try:
            user = user_model.objects.get(username=username)
            logger.debug(f'🔄 Usuario existente en Django: {username}')

            changes = False

            for field, value in user_attrs.items():
                current_value = getattr(user, field, None)
                if current_value != value and value is not None:
                    logger.debug(f"🔄 Actualizando campo {field} de '{current_value}' a '{value}'")
                    setattr(user, field, value)
                    changes = True

            if group_search_base:
                new_staff = self.is_member_of(conn, user_entry, staff_group, group_search_base)
                new_superuser = self.is_member_of(
                    conn, user_entry, superuser_group, group_search_base
                )

                if user.is_staff != new_staff:
                    user.is_staff = new_staff
                    changes = True
                    logger.debug(f'🔄 Actualizando is_staff a {new_staff}')

                if user.is_superuser != new_superuser:
                    user.is_superuser = new_superuser
                    changes = True
                    logger.debug(f'🔄 Actualizando is_superuser a {new_superuser}')

            if changes:
                user.save()
                logger.info(f'💾 Usuario actualizado: {username}')
            else:
                logger.debug(f'✅ Usuario sin cambios: {username}')

            try:
                profile, created = Profile.objects.get_or_create(
                    user=user, defaults={'is_ldap': True}
                )

                if not created and not profile.is_ldap:
                    profile.is_ldap = True
                    profile.save()
                    logger.info(f'🔄 Perfil actualizado a is_ldap=True para {username}')

                logger.debug(f'🏁 Estado final is_ldap para {username}: {profile.is_ldap}')

            except Exception as e:
                logger.error(f'❌ Error al actualizar perfil para usuario existente: {str(e)}')
                if hasattr(user, 'profile'):
                    user.profile.is_ldap = True
                    user.profile.save()

            return user

        except user_model.DoesNotExist:
            logger.debug(f'➕ Creando nuevo usuario: {username}')
            user = user_model(username=username)
            user.set_unusable_password()

            user.first_name = user_attrs.get('first_name', '')
            user.last_name = user_attrs.get('last_name', '')
            user.email = user_attrs.get('email', '')

            user._is_ldap_user = True

            if group_search_base:
                user.is_staff = self.is_member_of(conn, user_entry, staff_group, group_search_base)
                user.is_superuser = self.is_member_of(
                    conn, user_entry, superuser_group, group_search_base
                )

            user.save()
            logger.info(f'✅ Nuevo usuario creado: {username}')

            try:
                Profile.objects.create(user=user, is_ldap=True)
                logger.info(f'✅ Perfil LDAP creado para {username}')
            except Exception as e:
                logger.error(f'❌ Error al crear perfil LDAP: {str(e)}')
                Profile.objects.get_or_create(user=user, defaults={'is_ldap': True})
                logger.warning('⚠️ Perfil LDAP creado en modo fallback')

            try:
                user.refresh_from_db()

                if hasattr(user, 'profile'):
                    if user.profile.is_ldap:
                        logger.debug(f'✔️ Confirmado: is_ldap=True para {username}')
                    else:
                        logger.error(f'❌ ERROR CRÍTICO: is_ldap=False para {username}')
                        user.profile.is_ldap = True
                        user.profile.save()
                else:
                    Profile.objects.create(user=user, is_ldap=True)

            except Exception as e:
                logger.error(f'🚨 Error fatal en verificación de perfil: {str(e)}')

            return user

    def get_user_attributes(self, user_entry):
        return {
            'first_name': self.get_attr_value(user_entry, 'givenName'),
            'last_name': self.get_attr_value(user_entry, 'sn'),
            'email': self.get_attr_value(user_entry, 'mail'),
        }

    def get_attr_value(self, entry, attr_name):
        if hasattr(entry, attr_name):
            value = getattr(entry, attr_name).value
            return value[0] if isinstance(value, list) and value else value
        return None

    def is_member_of(self, conn, user_entry, group_dn, group_search_base):
        if not group_dn:
            logger.debug(f'👥 Grupo no configurado: {group_dn}')
            return False
        try:
            user_dn = user_entry.entry_dn
            conn.search(
                search_base=group_search_base,
                search_filter=f'(&(distinguishedName={group_dn})(member={user_dn}))',
                search_scope=ldap3.SUBTREE,
                attributes=['dn'],
            )
            result = bool(conn.entries)
            return result
        except LDAPException as e:
            logger.error(f'❌ Error al verificar membresía en grupo {group_dn}: {str(e)}')
            return False

    def get_user(self, user_id):
        user_model = get_user_model()
        try:
            return user_model.objects.get(pk=user_id)
        except ObjectDoesNotExist:
            return None


class StaffModelBackend(ModelBackend):
    """``ModelBackend`` que no concede permisos a quien no es staff.

    ``create_role_groups`` escribe ``Permission`` reales en los grupos de módulo
    y de estación, así que sin esta guarda un usuario con el grupo
    ``Comercial - Ver`` y ``is_staff=False`` abría las listas del panel por URL:
    ``is_staff`` solo se consultaba en el dashboard y en el login.

    ``is_staff`` decide permisos, no la posibilidad de iniciar sesión: el
    ``authenticate`` heredado queda intacto.
    """

    def _is_staff(self, user_obj) -> bool:
        return bool(getattr(user_obj, 'is_staff', False))

    def get_all_permissions(self, user_obj, obj=None):
        if not self._is_staff(user_obj):
            return set()
        return super().get_all_permissions(user_obj, obj)

    def get_group_permissions(self, user_obj, obj=None):
        if not self._is_staff(user_obj):
            return set()
        return super().get_group_permissions(user_obj, obj)


class GrantBackend(BaseBackend):
    """Proyecta los grants de alcance sobre ``has_perm``.

    Solo resuelve permisos: ``authenticate`` y ``get_user`` devuelven ``None``
    para no competir con ``ModelBackend`` ni con LDAP. Se suma al backend que ya
    exista; Django une los permisos de todos los backends configurados, así que
    un grant nunca quita un permiso que un grupo ya otorgaba.

    El alcance interno existe solo para trabajadores: sin ``is_staff`` no hay
    permiso de módulo ni de estación, ni siquiera con el grant guardado.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        return None

    def get_user(self, user_id):
        return None

    def get_all_permissions(self, user_obj, obj=None):
        if not getattr(user_obj, 'is_active', False):
            return set()
        if not getattr(user_obj, 'is_staff', False):
            return set()

        cached = getattr(user_obj, '_grant_perm_cache', None)
        if cached is None:
            from apps.user_auth import scopes

            cached = scopes.granted_permissions(user_obj)
            user_obj._grant_perm_cache = cached
        return cached
