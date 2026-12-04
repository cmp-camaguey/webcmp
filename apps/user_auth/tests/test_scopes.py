"""Pruebas de la interfaz de alcance de delegación (`apps.user_auth.scopes`)."""

from io import StringIO

from django.contrib.auth.models import AnonymousUser, Group, Permission, User
from django.core.management import call_command
from django.test import TestCase

from apps.meteo.station_roles import (
    ROLE_CHIEF,
    ROLE_OBSERVER,
    ROLE_PERMISSION_CODES,
    ROLE_REVIEWER,
)
from apps.meteo.station_roles import (
    group_name as station_group_name,
)
from apps.user_auth import scopes
from apps.user_auth.roles import group_name


def _role_group(module, level):
    return Group.objects.get(name=group_name(module, level))


def _station_group(number, role):
    group, _ = Group.objects.get_or_create(name=station_group_name(number, role))
    group.permissions.set(
        Permission.objects.filter(
            content_type__app_label='meteo',
            codename__in=ROLE_PERMISSION_CODES[role],
        )
    )
    return group


class ScopeTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('create_role_groups', stdout=StringIO())


class ModuleGrantTests(ScopeTestCase):
    def test_highest_level_wins(self):
        user = User.objects.create_user('levels', password='x')
        user.groups.add(_role_group('Comercial', 'Ver'), _role_group('Comercial', 'Gestionar'))

        self.assertEqual(scopes.module_grants(user), {'Comercial': 'Gestionar'})

    def test_delegable_modules_require_manage(self):
        view = User.objects.create_user('view', password='x')
        view.groups.add(_role_group('Comercial', 'Ver'))
        edit = User.objects.create_user('edit', password='x')
        edit.groups.add(_role_group('Comercial', 'Editar'))
        manage = User.objects.create_user('manage', password='x')
        manage.groups.add(_role_group('Comercial', 'Gestionar'))

        self.assertEqual(scopes.delegable_modules(view), set())
        self.assertEqual(scopes.delegable_modules(edit), set())
        self.assertEqual(scopes.delegable_modules(manage), {'Comercial'})

    def test_usuarios_is_never_delegable(self):
        user = User.objects.create_user('root', password='x')
        user.groups.add(_role_group('Usuarios', 'Gestionar'))

        self.assertEqual(scopes.delegable_modules(user), set())
        self.assertFalse(scopes.can_delegate_module(user, 'Usuarios'))


class StationGrantTests(ScopeTestCase):
    def test_chief_delegates_only_his_station(self):
        chief = User.objects.create_user('chief', password='x')
        chief.groups.add(_station_group(12345, ROLE_CHIEF))

        self.assertEqual(scopes.delegable_station_numbers(chief), {12345})
        self.assertTrue(scopes.can_delegate_station(chief, 12345))
        self.assertFalse(scopes.can_delegate_station(chief, 54321))
        self.assertEqual(scopes.delegable_modules(chief), set())

    def test_observer_and_reviewer_do_not_delegate(self):
        for role in (ROLE_OBSERVER, ROLE_REVIEWER):
            user = User.objects.create_user(f'user-{role}', password='x')
            user.groups.add(_station_group(12345, role))

            self.assertEqual(scopes.delegable_station_numbers(user), set(), role)


class GrantedPermissionsTests(ScopeTestCase):
    def test_matches_django_permissions_for_role_groups(self):
        user = User.objects.create_user('role', password='x')
        user.groups.add(_role_group('Comercial', 'Gestionar'), _role_group('Meteorologia', 'Ver'))

        self.assertEqual(scopes.granted_permissions(user), user.get_all_permissions())

    def test_matches_django_permissions_for_station_groups(self):
        user = User.objects.create_user('station', password='x')
        user.groups.add(_station_group(12345, ROLE_CHIEF))

        self.assertEqual(scopes.granted_permissions(user), user.get_all_permissions())

    def test_anonymous_has_no_scope(self):
        anonymous = AnonymousUser()

        self.assertEqual(scopes.module_grants(anonymous), {})
        self.assertEqual(scopes.granted_station_numbers(anonymous), set())
        self.assertEqual(scopes.delegable_modules(anonymous), set())
        self.assertFalse(scopes.can_delegate_station(anonymous, 12345))


class ManageUserTests(ScopeTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.manager = User.objects.create_user('manager', password='x')
        cls.manager.groups.add(_role_group('Comercial', 'Gestionar'))
        cls.commercial = User.objects.create_user('commercial', password='x')
        cls.commercial.groups.add(_role_group('Comercial', 'Ver'))
        cls.meteo = User.objects.create_user('meteo', password='x')
        cls.meteo.groups.add(_role_group('Meteorologia', 'Ver'))
        cls.mixed = User.objects.create_user('mixed', password='x')
        cls.mixed.groups.add(_role_group('Comercial', 'Ver'), _station_group(12345, ROLE_OBSERVER))
        cls.superuser = User.objects.create_superuser('root', 'root@example.com', 'x')
        cls.staff = User.objects.create_user('staff', password='x', is_staff=True)
        cls.staff.groups.add(_role_group('Comercial', 'Ver'))

    def test_manager_manages_his_scope(self):
        self.assertTrue(scopes.can_manage_user(self.manager, self.commercial))

    def test_manager_cannot_manage_other_module(self):
        self.assertFalse(scopes.can_manage_user(self.manager, self.meteo))

    def test_manager_cannot_manage_superuser_or_staff(self):
        self.assertFalse(scopes.can_manage_user(self.manager, self.superuser))
        self.assertFalse(scopes.can_manage_user(self.manager, self.staff))

    def test_full_manage_requires_whole_scope(self):
        self.assertTrue(scopes.can_fully_manage_user(self.manager, self.commercial))
        self.assertFalse(scopes.can_fully_manage_user(self.manager, self.mixed))
        self.assertFalse(scopes.can_fully_manage_user(self.manager, self.meteo))


class StationManageUserTests(ScopeTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.chief = User.objects.create_user('chief', password='x')
        cls.chief.groups.add(_station_group(12345, ROLE_CHIEF))
        cls.observer = User.objects.create_user('observer', password='x')
        cls.observer.groups.add(_station_group(12345, ROLE_OBSERVER))
        cls.other = User.objects.create_user('other', password='x')
        cls.other.groups.add(_station_group(54321, ROLE_OBSERVER))

    def test_chief_manages_his_station(self):
        self.assertTrue(scopes.can_manage_user(self.chief, self.observer))
        self.assertTrue(scopes.can_fully_manage_user(self.chief, self.observer))

    def test_chief_cannot_manage_other_station(self):
        self.assertFalse(scopes.can_manage_user(self.chief, self.other))
        self.assertFalse(scopes.can_fully_manage_user(self.chief, self.other))
