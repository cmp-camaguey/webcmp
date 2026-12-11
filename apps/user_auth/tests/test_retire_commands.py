"""Comandos de paridad, retiro y rollback de grupos de rol/estación (fase 3)."""

from io import StringIO

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import TestCase

from apps.meteo.models import Station
from apps.meteo.station_roles import ROLE_CHIEF, ROLE_OBSERVER
from apps.meteo.station_roles import (
    group_name as station_group_name,
)
from apps.user_auth import scopes
from apps.user_auth.models import ModuleGrant, StationGrant
from apps.user_auth.roles import group_name


def _role_group(module, level):
    return Group.objects.get(name=group_name(module, level))


def _station_group(number, role):
    group, _ = Group.objects.get_or_create(name=station_group_name(number, role))
    return group


def _station(number):
    return Station.objects.create(
        name=f'Estacion {number}',
        number=number,
        latitude=21.0,
        longitude=-77.0,
    )


class RetireRoleGroupsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('create_role_groups', stdout=StringIO())
        cls.station = _station(12345)

    def _run(self, *args):
        stdout, stderr = StringIO(), StringIO()
        call_command('retire_role_groups', *args, stdout=stdout, stderr=stderr)
        return stdout.getvalue(), stderr.getvalue()

    def test_dry_run_keeps_memberships(self):
        user = User.objects.create_user('covered', password='x')
        group = _role_group('Comercial', 'Ver')
        user.groups.add(group)
        ModuleGrant.objects.create(grantee=user, module='Comercial', level='Ver')

        stdout, _ = self._run()

        self.assertIn('Cubiertas', stdout)
        self.assertTrue(user.groups.filter(pk=group.pk).exists())

    def test_apply_removes_covered_memberships(self):
        user = User.objects.create_user('covered', password='x')
        module_group = _role_group('Comercial', 'Ver')
        station_group = _station_group(12345, ROLE_OBSERVER)
        user.groups.add(module_group, station_group)
        ModuleGrant.objects.create(grantee=user, module='Comercial', level='Gestionar')
        StationGrant.objects.create(grantee=user, station=self.station, role=ROLE_CHIEF)

        stdout, _ = self._run('--apply')

        self.assertIn('Retiradas', stdout)
        self.assertFalse(user.groups.filter(pk=module_group.pk).exists())
        self.assertFalse(user.groups.filter(pk=station_group.pk).exists())
        # El alcance sobrevive porque los grants siguen activos. Se mira lo
        # guardado: el usuario no es staff y la proyección no concede nada.
        self.assertEqual(scopes.stored_module_grants(user), {'Comercial': 'Gestionar'})
        self.assertEqual(scopes.stored_station_grants(user), {12345: {ROLE_CHIEF}})

    def test_apply_keeps_membership_without_grant(self):
        user = User.objects.create_user('uncovered', password='x')
        group = _role_group('Comercial', 'Ver')
        user.groups.add(group)

        stdout, stderr = self._run('--apply')

        self.assertTrue(user.groups.filter(pk=group.pk).exists())
        self.assertIn('sin grant', stderr)
        self.assertIn('sin grant: 1', stdout)

    def test_lower_grant_does_not_cover_higher_membership(self):
        user = User.objects.create_user('lower', password='x')
        group = _role_group('Comercial', 'Gestionar')
        user.groups.add(group)
        ModuleGrant.objects.create(grantee=user, module='Comercial', level='Ver')

        self._run('--apply')

        self.assertTrue(user.groups.filter(pk=group.pk).exists())


class RegenerateRoleGroupsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('create_role_groups', stdout=StringIO())
        cls.station = _station(12345)

    def _run(self, *args):
        stdout, stderr = StringIO(), StringIO()
        call_command('regenerate_role_groups_from_grants', *args, stdout=stdout, stderr=stderr)
        return stdout.getvalue(), stderr.getvalue()

    def test_dry_run_adds_nothing(self):
        user = User.objects.create_user('grantsonly', password='x')
        ModuleGrant.objects.create(grantee=user, module='Comercial', level='Ver')

        self._run('--dry-run')

        self.assertFalse(user.groups.exists())

    def test_rebuilds_module_and_station_memberships(self):
        user = User.objects.create_user('grantsonly', password='x')
        ModuleGrant.objects.create(grantee=user, module='Comercial', level='Ver')
        StationGrant.objects.create(grantee=user, station=self.station, role=ROLE_CHIEF)

        self._run()

        names = set(user.groups.values_list('name', flat=True))
        self.assertIn(group_name('Comercial', 'Ver'), names)
        self.assertIn(station_group_name(12345, ROLE_CHIEF), names)
