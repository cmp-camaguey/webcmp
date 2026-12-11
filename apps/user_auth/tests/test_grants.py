"""Pruebas de los grants de alcance: backend de permisos y comando de migración."""

from io import StringIO

from django.contrib.auth.models import Group, Permission, User
from django.core.management import call_command
from django.test import TestCase

from apps.meteo.models import Station
from apps.meteo.station_roles import (
    ROLE_CHIEF,
    ROLE_OBSERVER,
    ROLE_REVIEWER,
)
from apps.meteo.station_roles import (
    group_name as station_group_name,
)
from apps.user_auth.backends import GrantBackend
from apps.user_auth.models import ModuleGrant, StationGrant
from apps.user_auth.roles import group_name


def _role_group(module, level):
    return Group.objects.get(name=group_name(module, level))


def _station(number):
    return Station.objects.create(
        name=f'Estacion {number}',
        number=number,
        latitude=21.0,
        longitude=-77.0,
    )


class BackendTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('create_role_groups', stdout=StringIO())
        cls.station = _station(12345)

    def _fresh(self, username):
        return User.objects.get(username=username)


class GrantBackendTests(BackendTestCase):
    def test_authenticate_and_get_user_are_no_ops(self):
        backend = GrantBackend()

        self.assertIsNone(backend.authenticate(None, username='x', password='x'))
        self.assertIsNone(backend.get_user(1))

    def test_module_grant_grants_permissions_without_group(self):
        user = User.objects.create_user('solo-grant', password='x', is_staff=True)
        ModuleGrant.objects.create(grantee=user, module='Comercial', level='Ver')

        self.assertTrue(self._fresh('solo-grant').has_perm('commercial.view_customer'))

    def test_station_grant_grants_observation_permissions(self):
        user = User.objects.create_user('station-grant', password='x', is_staff=True)
        StationGrant.objects.create(grantee=user, station=self.station, role=ROLE_CHIEF)

        fresh = self._fresh('station-grant')
        self.assertTrue(fresh.has_perm('meteo.delete_observation'))
        self.assertTrue(fresh.has_perm('meteo.view_observation'))

    def test_revoked_grant_grants_nothing(self):
        user = User.objects.create_user('revoked', password='x', is_staff=True)
        grant = ModuleGrant.objects.create(grantee=user, module='Comercial', level='Ver')
        grant.revoked_at = grant.created_at
        grant.save(update_fields=['revoked_at'])

        self.assertFalse(self._fresh('revoked').has_perm('commercial.view_customer'))

    def test_inactive_user_gets_nothing_from_grants(self):
        user = User.objects.create_user('inactive', password='x', is_staff=True, is_active=False)
        ModuleGrant.objects.create(grantee=user, module='Comercial', level='Gestionar')

        self.assertEqual(GrantBackend().get_all_permissions(self._fresh('inactive')), set())

    def test_group_and_grant_are_added(self):
        user = User.objects.create_user('mixed', password='x', is_staff=True)
        user.groups.add(_role_group('Comercial', 'Ver'))
        ModuleGrant.objects.create(grantee=user, module='Meteorologia', level='Ver')

        fresh = self._fresh('mixed')
        self.assertTrue(fresh.has_perm('commercial.view_customer'))
        self.assertTrue(fresh.has_perm('meteo.view_forecast'))

    def test_superuser_keeps_all_permissions_without_grants(self):
        root = User.objects.create_superuser('root', 'root@example.com', 'x')

        self.assertTrue(root.has_perm('commercial.delete_customer'))
        self.assertEqual(GrantBackend().get_all_permissions(root), set())

    def test_staff_is_not_special_for_grants(self):
        staff = User.objects.create_user('staff', password='x', is_staff=True)

        self.assertFalse(staff.has_perm('commercial.view_customer'))


class MigrateRoleGroupsTests(BackendTestCase):
    def _run(self, *args):
        stdout, stderr = StringIO(), StringIO()
        call_command(
            'migrate_role_groups_to_grants',
            *args,
            stdout=stdout,
            stderr=stderr,
        )
        return stdout.getvalue(), stderr.getvalue()

    def test_dry_run_does_not_write(self):
        user = User.objects.create_user('dry', password='x')
        user.groups.add(_role_group('Comercial', 'Editar'))
        user.groups.add(
            Group.objects.get_or_create(name=station_group_name(12345, ROLE_OBSERVER))[0]
        )

        stdout, _ = self._run('--dry-run')

        self.assertIn('usuario', stdout)
        self.assertEqual(ModuleGrant.objects.count(), 0)
        self.assertEqual(StationGrant.objects.count(), 0)

    def test_creates_highest_module_level(self):
        user = User.objects.create_user('levels', password='x')
        user.groups.add(_role_group('Comercial', 'Ver'), _role_group('Comercial', 'Gestionar'))

        self._run()

        grant = ModuleGrant.objects.get(grantee=user, module='Comercial')
        self.assertEqual(grant.level, 'Gestionar')

    def test_creates_highest_station_role(self):
        user = User.objects.create_user('station', password='x')
        user.groups.add(
            Group.objects.get_or_create(name=station_group_name(12345, ROLE_OBSERVER))[0],
            Group.objects.get_or_create(name=station_group_name(12345, ROLE_CHIEF))[0],
        )

        self._run()

        grant = StationGrant.objects.get(grantee=user, station__number=12345)
        self.assertEqual(grant.role, ROLE_CHIEF)

    def test_keeps_group_memberships(self):
        user = User.objects.create_user('keep', password='x')
        group = _role_group('Comercial', 'Ver')
        user.groups.add(group)

        self._run()

        self.assertTrue(user.groups.filter(pk=group.pk).exists())

    def test_is_idempotent(self):
        user = User.objects.create_user('twice', password='x')
        user.groups.add(_role_group('Comercial', 'Ver'))

        self._run()
        self._run()

        self.assertEqual(ModuleGrant.objects.filter(grantee=user).count(), 1)

    def test_reports_group_divergence(self):
        group = _role_group('Comercial', 'Ver')
        extra = Permission.objects.get(
            content_type__app_label='commercial', codename='delete_customer'
        )
        group.permissions.add(extra)

        _, stderr = self._run('--dry-run')

        self.assertIn('no coincide', stderr)
        self.assertIn('extra', stderr)

    def test_skips_station_group_without_station(self):
        user = User.objects.create_user('ghost', password='x')
        user.groups.add(
            Group.objects.get_or_create(name=station_group_name(99999, ROLE_REVIEWER))[0]
        )

        _, stderr = self._run()

        self.assertIn('no existe', stderr)
        self.assertEqual(StationGrant.objects.count(), 0)
