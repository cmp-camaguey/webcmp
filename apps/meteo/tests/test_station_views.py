"""Vistas de estación acotadas por alcance (fase 3 de 048)."""

from io import StringIO

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.core.models import SiteConfiguration
from apps.meteo.models import Station
from apps.meteo.station_roles import ROLE_CHIEF, ROLE_OBSERVER
from apps.meteo.station_roles import (
    group_name as station_group_name,
)
from apps.user_auth.roles import group_name


def _disable_maintenance_mode():
    config, _ = SiteConfiguration.objects.get_or_create(defaults={'maintenance_mode': False})
    if config.maintenance_mode:
        config.maintenance_mode = False
        config.save(update_fields=['maintenance_mode'])


def _make_user(username):
    return User.objects.create_user(
        username,
        password='x',
        first_name='Test',
        last_name='User',
        email=f'{username}@example.com',
        # 050: el alcance de módulo y de estación sólo se proyecta con
        # `is_staff`; todo usuario de prueba que opera la panel lo lleva.
        is_staff=True,
    )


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


class StationScopeViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _disable_maintenance_mode()
        call_command('create_role_groups', stdout=StringIO())
        cls.station = _station(12345)
        cls.other = _station(54321)
        cls.superuser = User.objects.create_superuser(
            'root', 'root@example.com', 'x', first_name='Root', last_name='User'
        )
        cls.chief = _make_user('chief')
        cls.chief.groups.add(_station_group(12345, ROLE_CHIEF))
        cls.other_chief = _make_user('otherchief')
        cls.other_chief.groups.add(_station_group(54321, ROLE_CHIEF))
        cls.observer = _make_user('observer')
        cls.observer.groups.add(_station_group(12345, ROLE_OBSERVER))
        cls.viewer = _make_user('viewer')
        cls.viewer.groups.add(_role_group('Meteorologia', 'Ver'))
        cls.manager = _make_user('manager')
        cls.manager.groups.add(_role_group('Meteorologia', 'Gestionar'))

    def login(self, user):
        self.client.force_login(user)

    def update_url(self, station):
        return reverse('meteo:estacion_update', args=[station.uuid])

    def listed_numbers(self, response):
        return {station.number for station in response.context['objects']}

    def test_superuser_sees_all_stations(self):
        self.login(self.superuser)
        response = self.client.get(reverse('meteo:estacion_list'))
        self.assertEqual(self.listed_numbers(response), {12345, 54321})

    def test_meteo_viewer_sees_all_stations(self):
        self.login(self.viewer)
        response = self.client.get(reverse('meteo:estacion_list'))
        self.assertEqual(self.listed_numbers(response), {12345, 54321})

    def test_chief_sees_only_his_station(self):
        self.login(self.chief)
        response = self.client.get(reverse('meteo:estacion_list'))
        self.assertEqual(self.listed_numbers(response), {12345})

    def test_observer_sees_only_his_station(self):
        self.login(self.observer)
        response = self.client.get(reverse('meteo:estacion_list'))
        self.assertEqual(self.listed_numbers(response), {12345})

    def test_chief_can_open_his_station(self):
        self.login(self.chief)
        self.assertEqual(self.client.get(self.update_url(self.station)).status_code, 200)

    def test_chief_cannot_open_other_station(self):
        self.login(self.chief)
        self.assertEqual(self.client.get(self.update_url(self.other)).status_code, 403)

    def _without_staff(self, user):
        user.is_staff = False
        user.save(update_fields=['is_staff'])
        return User.objects.get(pk=user.pk)

    def test_non_staff_chief_cannot_list_or_edit_the_station(self):
        # 050: el rol de jefe solo se proyecta con staff. La compuerta tiene que
        # valer también para las vistas que deciden con `scopes`, no sólo para
        # `has_perm`.
        self.login(self._without_staff(self.chief))

        self.assertEqual(self.client.get(reverse('meteo:estacion_list')).status_code, 403)
        self.assertEqual(self.client.get(self.update_url(self.station)).status_code, 403)

    def test_menu_filter_hides_stations_without_staff(self):
        from apps.core.templatetags.perm_filters import can_view_stations

        self.assertTrue(can_view_stations(self.chief))
        self.assertFalse(can_view_stations(self._without_staff(self.chief)))

    def test_observer_cannot_edit_station(self):
        self.login(self.observer)
        self.assertEqual(self.client.get(self.update_url(self.station)).status_code, 403)

    def test_meteo_manager_edits_any_station(self):
        self.login(self.manager)
        self.assertEqual(self.client.get(self.update_url(self.station)).status_code, 200)
        self.assertEqual(self.client.get(self.update_url(self.other)).status_code, 200)

    def test_superuser_edits_any_station(self):
        self.login(self.superuser)
        self.assertEqual(self.client.get(self.update_url(self.station)).status_code, 200)
        self.assertEqual(self.client.get(self.update_url(self.other)).status_code, 200)

    def test_chief_sees_no_delete_button(self):
        self.login(self.chief)
        response = self.client.get(reverse('meteo:estacion_list'))
        self.assertNotContains(response, 'data-uuid="')

    def test_meteo_manager_sees_delete_button(self):
        self.login(self.manager)
        response = self.client.get(reverse('meteo:estacion_list'))
        self.assertContains(response, 'data-uuid="')

    def test_chief_sees_edit_link_for_his_station(self):
        self.login(self.chief)
        response = self.client.get(reverse('meteo:estacion_list'))
        self.assertContains(response, self.update_url(self.station))

    def test_viewer_without_scope_sees_no_edit_link(self):
        self.login(self.viewer)
        response = self.client.get(reverse('meteo:estacion_list'))
        self.assertNotContains(response, self.update_url(self.station))

    def test_menu_filter_allows_chief_and_module_viewer(self):
        from apps.core.templatetags.perm_filters import can_view_stations

        self.assertTrue(can_view_stations(self.chief))
        self.assertTrue(can_view_stations(self.viewer))
        self.assertTrue(can_view_stations(self.superuser))
        self.assertFalse(can_view_stations(User.objects.create_user('nobody', password='x')))
