"""Pruebas de la interfaz de alcance de delegación (`apps.user_auth.scopes`)."""

from io import StringIO

from django.contrib.auth.models import AnonymousUser, Group, Permission, User
from django.core.management import call_command
from django.test import TestCase

from apps.meteo.models import Station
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
from apps.user_auth.models import ModuleGrant, StationGrant
from apps.user_auth.roles import MODULES, group_name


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


def _station(number):
    return Station.objects.create(
        name=f'Estacion {number}',
        number=number,
        latitude=21.0,
        longitude=-77.0,
    )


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
        user = User.objects.create_user('admin', password='x')
        user.groups.add(_role_group('Usuarios', 'Gestionar'))

        self.assertEqual(scopes.delegable_modules(user), set())
        self.assertFalse(scopes.can_delegate_module(user, 'Usuarios'))

    def test_superuser_sees_every_module_except_usuarios(self):
        root = User.objects.create_superuser('root', 'root@example.com', 'x')

        self.assertEqual(scopes.delegable_modules(root), set(MODULES) - {'Usuarios'})
        self.assertFalse(scopes.can_delegate_module(root, 'Usuarios'))


class StationGrantTests(ScopeTestCase):
    def test_chief_delegates_only_his_station(self):
        chief = User.objects.create_user('chief', password='x')
        chief.groups.add(_station_group(12345, ROLE_CHIEF))

        self.assertEqual(scopes.delegable_station_numbers(chief), {12345})
        self.assertTrue(scopes.can_delegate_station(chief, 12345))
        self.assertFalse(scopes.can_delegate_station(chief, 54321))
        self.assertEqual(scopes.delegable_modules(chief), set())

    def test_chief_cannot_create_another_chief(self):
        chief = User.objects.create_user('chief', password='x')
        chief.groups.add(_station_group(12345, ROLE_CHIEF))

        self.assertEqual(
            scopes.delegable_station_roles(chief, 12345),
            {ROLE_OBSERVER, ROLE_REVIEWER},
        )
        self.assertEqual(scopes.delegable_station_roles(chief, 54321), set())

    def test_observer_and_reviewer_do_not_delegate(self):
        for role in (ROLE_OBSERVER, ROLE_REVIEWER):
            user = User.objects.create_user(f'user-{role}', password='x')
            user.groups.add(_station_group(12345, role))

            self.assertEqual(scopes.delegable_station_numbers(user), set(), role)
            self.assertEqual(scopes.delegable_station_roles(user, 12345), set(), role)

    def test_superuser_delegates_every_station_and_role(self):
        _station(12345)
        _station(54321)
        root = User.objects.create_superuser('root', 'root@example.com', 'x')

        self.assertEqual(scopes.delegable_station_numbers(root), {12345, 54321})
        self.assertEqual(
            scopes.delegable_station_roles(root, 12345),
            {ROLE_CHIEF, ROLE_OBSERVER, ROLE_REVIEWER},
        )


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
        self.assertEqual(scopes.delegable_station_numbers(anonymous), set())
        self.assertEqual(scopes.delegable_station_roles(anonymous, 12345), set())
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

    def test_manager_edits_grants_in_his_scope(self):
        self.assertTrue(scopes.can_manage_grants(self.manager, self.commercial))
        self.assertTrue(scopes.can_manage_grants(self.manager, self.mixed))

    def test_manager_cannot_touch_other_module(self):
        self.assertFalse(scopes.can_manage_grants(self.manager, self.meteo))
        self.assertFalse(scopes.can_manage_profile(self.manager, self.meteo))

    def test_manager_cannot_touch_superuser_or_staff(self):
        self.assertFalse(scopes.can_manage_grants(self.manager, self.superuser))
        self.assertFalse(scopes.can_manage_profile(self.manager, self.superuser))
        self.assertFalse(scopes.can_manage_grants(self.manager, self.staff))
        self.assertFalse(scopes.can_manage_profile(self.manager, self.staff))

    def test_profile_requires_whole_scope(self):
        self.assertTrue(scopes.can_manage_profile(self.manager, self.commercial))
        self.assertFalse(scopes.can_manage_profile(self.manager, self.mixed))

    def test_delete_requires_profile_control(self):
        self.assertTrue(scopes.can_delete_user(self.manager, self.commercial))
        self.assertFalse(scopes.can_delete_user(self.manager, self.mixed))
        self.assertFalse(scopes.can_delete_user(self.manager, self.meteo))

    def test_nobody_deletes_self(self):
        self.assertFalse(scopes.can_manage_grants(self.manager, self.manager))
        self.assertFalse(scopes.can_manage_profile(self.manager, self.manager))
        self.assertFalse(scopes.can_delete_user(self.manager, self.manager))

    def test_superuser_manages_anyone_but_not_self_delete(self):
        self.assertTrue(scopes.can_manage_grants(self.superuser, self.meteo))
        self.assertTrue(scopes.can_manage_profile(self.superuser, self.mixed))
        self.assertTrue(scopes.can_delete_user(self.superuser, self.mixed))
        self.assertFalse(scopes.can_delete_user(self.superuser, self.superuser))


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
        self.assertTrue(scopes.can_manage_grants(self.chief, self.observer))
        self.assertTrue(scopes.can_manage_profile(self.chief, self.observer))
        self.assertTrue(scopes.can_delete_user(self.chief, self.observer))

    def test_chief_cannot_manage_other_station(self):
        self.assertFalse(scopes.can_manage_grants(self.chief, self.other))
        self.assertFalse(scopes.can_manage_profile(self.chief, self.other))
        self.assertFalse(scopes.can_delete_user(self.chief, self.other))


class DelegationHelpersTests(ScopeTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.manager = User.objects.create_user('manager', password='x')
        cls.manager.groups.add(_role_group('Comercial', 'Gestionar'))
        cls.chief = User.objects.create_user('chief', password='x')
        cls.chief.groups.add(_station_group(12345, ROLE_CHIEF))
        cls.viewer = User.objects.create_user('viewer', password='x')
        cls.viewer.groups.add(_role_group('Usuarios', 'Ver'))
        cls.editor = User.objects.create_user('editor', password='x')
        cls.editor.groups.add(_role_group('Usuarios', 'Editar'))
        cls.plain = User.objects.create_user('plain', password='x')

    def test_module_manager_assigns_every_level_of_his_module(self):
        names = scopes.assignable_group_names(self.manager)

        self.assertIn(group_name('Comercial', 'Ver'), names)
        self.assertIn(group_name('Comercial', 'Editar'), names)
        self.assertIn(group_name('Comercial', 'Gestionar'), names)
        self.assertNotIn(group_name('Meteorologia', 'Ver'), names)
        self.assertNotIn(group_name('Usuarios', 'Ver'), names)

    def test_chief_assigns_only_observer_and_reviewer_of_his_station(self):
        names = scopes.assignable_group_names(self.chief)

        self.assertEqual(
            names,
            {
                station_group_name(12345, ROLE_OBSERVER),
                station_group_name(12345, ROLE_REVIEWER),
            },
        )

    def test_viewer_sees_everyone_but_creates_nobody(self):
        self.assertTrue(scopes.is_user_viewer(self.viewer))
        self.assertTrue(scopes.can_view_all_users(self.viewer))
        self.assertFalse(scopes.can_create_users(self.viewer))

    def test_manager_creates_and_sees_only_his_scope(self):
        self.assertTrue(scopes.is_user_viewer(self.manager))
        self.assertTrue(scopes.can_create_users(self.manager))
        self.assertFalse(scopes.can_view_all_users(self.manager))

    def test_plain_user_has_no_user_scope(self):
        self.assertFalse(scopes.is_user_viewer(self.plain))
        self.assertFalse(scopes.can_create_users(self.plain))
        self.assertFalse(scopes.can_view_all_users(self.plain))
        self.assertEqual(scopes.assignable_group_names(self.plain), set())

    def test_usuarios_editor_is_not_a_global_admin(self):
        self.assertTrue(scopes.can_view_all_users(self.editor))
        self.assertFalse(scopes.can_create_users(self.editor))
        self.assertFalse(scopes.can_manage_grants(self.editor, self.manager))
        self.assertFalse(scopes.can_manage_profile(self.editor, self.manager))
        self.assertFalse(scopes.can_delete_user(self.editor, self.manager))


class GrantScopeTests(ScopeTestCase):
    """Fase 3: los grants suman alcance sin depender de los grupos."""

    def test_module_grant_adds_scope_without_group(self):
        user = User.objects.create_user('grantonly', password='x')
        ModuleGrant.objects.create(grantee=user, module='Comercial', level='Gestionar')

        self.assertEqual(scopes.module_grants(user), {'Comercial': 'Gestionar'})
        self.assertEqual(scopes.delegable_modules(user), {'Comercial'})

    def test_station_grant_adds_scope_without_group(self):
        station = _station(12345)
        user = User.objects.create_user('stationgrant', password='x')
        StationGrant.objects.create(grantee=user, station=station, role=ROLE_CHIEF)

        self.assertEqual(scopes.station_grants(user), {12345: {ROLE_CHIEF}})
        self.assertEqual(scopes.delegable_station_numbers(user), {12345})

    def test_grant_and_group_take_highest_level(self):
        user = User.objects.create_user('mixedlevel', password='x')
        user.groups.add(_role_group('Comercial', 'Ver'))
        ModuleGrant.objects.create(grantee=user, module='Comercial', level='Gestionar')

        self.assertEqual(scopes.module_grants(user), {'Comercial': 'Gestionar'})

    def test_revoked_grant_does_not_add_scope(self):
        user = User.objects.create_user('revokedscope', password='x')
        grant = ModuleGrant.objects.create(grantee=user, module='Comercial', level='Gestionar')
        grant.revoked_at = grant.created_at
        grant.save(update_fields=['revoked_at'])

        self.assertEqual(scopes.module_grants(user), {})


class CanEditStationTests(ScopeTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.station = _station(12345)
        cls.other = _station(54321)
        cls.chief = User.objects.create_user('chief', password='x')
        cls.chief.groups.add(_station_group(12345, ROLE_CHIEF))
        cls.observer = User.objects.create_user('observer', password='x')
        cls.observer.groups.add(_station_group(12345, ROLE_OBSERVER))
        cls.manager = User.objects.create_user('manager', password='x')
        cls.manager.groups.add(_role_group('Meteorologia', 'Editar'))
        cls.superuser = User.objects.create_superuser('root', 'root@example.com', 'x')

    def test_superuser_edits_any_station(self):
        self.assertTrue(scopes.can_edit_station(self.superuser, self.station))
        self.assertTrue(scopes.can_edit_station(self.superuser, self.other))

    def test_meteo_manager_edits_any_station(self):
        self.assertTrue(scopes.can_edit_station(self.manager, self.station))
        self.assertTrue(scopes.can_edit_station(self.manager, self.other))

    def test_chief_edits_only_his_station(self):
        self.assertTrue(scopes.can_edit_station(self.chief, self.station))
        self.assertFalse(scopes.can_edit_station(self.chief, self.other))

    def test_observer_cannot_edit_station(self):
        self.assertFalse(scopes.can_edit_station(self.observer, self.station))

    def test_anonymous_cannot_edit_station(self):
        self.assertFalse(scopes.can_edit_station(AnonymousUser(), self.station))
