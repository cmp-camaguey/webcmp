"""El cliente del portal se define por su `Customer`, no por un grupo.

Cubre el predicado `is_client`, el acceso a suscripciones por titularidad y el
acceso al dashboard de cliente sin pertenecer a ningún grupo.
"""

from decimal import Decimal
from importlib import import_module

from django.apps import apps as django_apps
from django.contrib.auth.models import Group, User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.commercial.models import Service, ServiceSubscription
from apps.commercial.scope import client_customer, is_client
from apps.commercial.tests.factories import make_user, natural_customer
from apps.core.models import SiteConfiguration


def _disable_maintenance_mode():
    SiteConfiguration.objects.get_or_create(defaults={'maintenance_mode': False})


def _service(owner, code):
    return Service.objects.create(
        user=owner,
        title=f'Servicio {code}',
        summary='S',
        service_type='commercial',
        code=code,
        price=Decimal('10.00'),
    )


def _subscription(customer, service, *, payment_status='pending', record_active=True):
    return ServiceSubscription.objects.create(
        payment_method='transfer',
        customer=customer,
        service=service,
        start_date=timezone.now(),
        payment_status=payment_status,
        quantity=1,
        record_active=record_active,
    )


class ClientScopePredicateTests(TestCase):
    def test_user_without_customer_is_not_a_client(self):
        user = make_user('noclient')
        self.assertIsNone(client_customer(user))
        self.assertFalse(is_client(user))

    def test_user_with_customer_is_a_client(self):
        user = make_user('withclient')
        customer = natural_customer(user=user)
        self.assertEqual(client_customer(user), customer)
        self.assertTrue(is_client(user))

    def test_deactivated_customer_keeps_the_condition(self):
        user = make_user('inactiveclient')
        customer = natural_customer(user=user)
        customer.record_active = False
        customer.save(update_fields=['record_active'])
        self.assertTrue(is_client(user))

    def test_anonymous_and_missing_user_are_not_clients(self):
        self.assertFalse(is_client(None))
        self.assertFalse(is_client(User()))
        self.assertFalse(is_client(User(is_active=False)))


class SubscriptionAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _disable_maintenance_mode()
        cls.staff = make_user('substaff', is_staff=True)
        cls.owner = make_user('subowner')
        cls.other = make_user('subother')
        cls.customer = natural_customer(cls.owner)
        cls.other_customer = natural_customer(cls.other)
        cls.service = _service(cls.staff, 'SCOPE1')
        cls.other_service = _service(cls.staff, 'SCOPE2')
        cls.sub = _subscription(cls.customer, cls.service)
        cls.other_sub = _subscription(cls.other_customer, cls.other_service)
        cls.list_url = reverse('commercial:suscripcion_list')
        cls.status_url = reverse('commercial:ajax_subscription_status')

    def _grant_view_subscription(self, user):
        ct = ContentType.objects.get_for_model(ServiceSubscription)
        user.user_permissions.add(ct.permission_set.get(codename='view_subscription'))
        return user

    def test_owner_without_group_sees_only_own_subscriptions(self):
        self.assertFalse(self.owner.groups.exists())
        self.client.force_login(self.owner)
        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn(self.service.title, html)
        self.assertNotIn(self.other_service.title, html)

    def test_owner_without_group_receives_only_own_status_rows(self):
        self.client.force_login(self.owner)
        response = self.client.get(
            self.status_url, {'uuids': f'{self.sub.uuid},{self.other_sub.uuid}'}
        )

        self.assertEqual(response.status_code, 200)
        uuids = [row['uuid'] for row in response.json()['rows']]
        self.assertIn(str(self.sub.uuid), uuids)
        self.assertNotIn(str(self.other_sub.uuid), uuids)

    def test_user_without_customer_is_forbidden(self):
        self.client.force_login(make_user('outsider'))
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.assertEqual(self.client.get(self.status_url).status_code, 403)

    def test_permission_without_staff_is_forbidden(self):
        # El permiso llega por el grupo, pero sin staff el backend no lo
        # proyecta: no existe el usuario con permiso y sin staff.
        user = self._grant_view_subscription(make_user('permnocustomer'))
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.assertEqual(self.client.get(self.status_url).status_code, 403)

    def test_staff_with_permission_sees_every_subscription(self):
        self._grant_view_subscription(self.staff)
        self.client.force_login(self.staff)
        response = self.client.get(self.list_url)
        html = response.content.decode()
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.service.title, html)
        self.assertIn(self.other_service.title, html)

    def test_group_named_clientes_grants_no_access(self):
        group, _ = Group.objects.get_or_create(name='Clientes')
        ct = ContentType.objects.get_for_model(ServiceSubscription)
        group.permissions.add(ct.permission_set.get(codename='view_subscription'))
        user = make_user('grouponly')
        user.groups.add(group)
        self.client.force_login(user)

        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.assertEqual(self.client.get(self.status_url).status_code, 403)


class ClientDashboardAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _disable_maintenance_mode()
        cls.staff = make_user('dashstaff', is_staff=True)
        cls.owner = make_user('dashowner')
        cls.customer = natural_customer(cls.owner)
        cls.service = _service(cls.staff, 'DASH1')
        _subscription(cls.customer, cls.service, payment_status='paid')

    def test_client_without_group_redirects_to_client_dashboard(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse('dashboard:index'))
        self.assertRedirects(response, reverse('dashboard:cliente'), fetch_redirect_response=False)

    def test_client_without_group_opens_client_dashboard_and_menu(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse('dashboard:cliente'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Mis Suscripciones')
        self.assertContains(response, reverse('commercial:suscripcion_list'))

    def test_user_without_customer_and_without_staff_is_forbidden(self):
        self.client.force_login(make_user('dashnobody'))
        self.assertEqual(self.client.get(reverse('dashboard:index')).status_code, 403)


class ClientesGroupRemovalMigrationTests(TestCase):
    def test_migration_removes_the_group_and_its_memberships(self):
        group, _ = Group.objects.get_or_create(name='Clientes')
        member = make_user('legacyclient')
        member.groups.add(group)

        migration = import_module('apps.commercial.migrations.0005_remove_clientes_group')
        migration.remove_clientes_group(django_apps, None)

        self.assertFalse(Group.objects.filter(name='Clientes').exists())
        self.assertFalse(member.groups.filter(name='Clientes').exists())

    def test_migration_keeps_users_with_a_customer(self):
        group, _ = Group.objects.get_or_create(name='Clientes')
        user = make_user('legacyrealclient')
        natural_customer(user=user)
        user.groups.add(group)

        migration = import_module('apps.commercial.migrations.0005_remove_clientes_group')
        migration.remove_clientes_group(django_apps, None)

        self.assertTrue(User.objects.filter(pk=user.pk).exists())
        self.assertTrue(is_client(user))
