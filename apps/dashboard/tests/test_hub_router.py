from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from apps.commercial.models import ServiceSubscription
from apps.core.models import SiteConfiguration
from apps.meteo.models import Forecasts


def disable_maintenance_mode():
    SiteConfiguration.objects.update_or_create(defaults={'maintenance_mode': False})


def _grant(model, user, codename):
    from django.contrib.contenttypes.models import ContentType

    ct = ContentType.objects.get_for_model(model)
    perm = ct.permission_set.get(codename=codename)
    user.user_permissions.add(perm)


class DashboardHubRouterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        disable_maintenance_mode()
        cls.url = reverse('dashboard:index')

    def test_superuser_redirects_to_sistema(self):
        user = User.objects.create_superuser(
            'hsu', 'hsu@x.com', 'pass', first_name='A', last_name='B'
        )
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse('dashboard:sistema'), fetch_redirect_response=False)

    def test_client_redirects_to_client_dashboard(self):
        user = User.objects.create_user('hcli', 'hcli@x.com', 'pass', first_name='A', last_name='B')
        group, _ = Group.objects.get_or_create(name='Clientes')
        user.groups.add(group)
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse('dashboard:cliente'), fetch_redirect_response=False)

    def test_single_profile_redirects(self):
        user = User.objects.create_user(
            'hmet', 'hmet@x.com', 'pass', first_name='A', last_name='B', is_staff=True
        )
        _grant(Forecasts, user, 'view_forecast')
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertRedirects(
            response, reverse('dashboard:meteorologia'), fetch_redirect_response=False
        )

    def test_multi_profile_renders_hub(self):
        user = User.objects.create_user(
            'hmulti', 'hmulti@x.com', 'pass', first_name='A', last_name='B', is_staff=True
        )
        _grant(Forecasts, user, 'view_forecast')
        _grant(ServiceSubscription, user, 'view_subscription')
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        names = [d['name'] for d in response.context['available_dashboards']]
        self.assertIn('Comercial', names)
        self.assertIn('Meteorología', names)

    def test_no_profile_renders_empty_hub(self):
        user = User.objects.create_user(
            'hempty', 'hempty@x.com', 'pass', first_name='A', last_name='B', is_staff=True
        )
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['available_dashboards'], [])
