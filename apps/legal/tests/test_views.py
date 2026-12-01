from datetime import date
from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.commercial.models import Service, ServiceSubscription
from apps.commercial.tests.factories import natural_customer
from apps.commercial.tests.test_views import _make_superuser, _make_user, disable_maintenance_mode
from apps.legal.models import Contract


class ContractListViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        disable_maintenance_mode()
        cls.user = _make_user('staffcon', is_staff=True)
        cls.url = reverse('legal:contrato_list')

    def test_staff_can_access(self):
        ct = ContentType.objects.get_for_model(Contract)
        perm = ct.permission_set.get(codename='view_contract')
        self.user.user_permissions.add(perm)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)


class ContractCreateViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        disable_maintenance_mode()
        cls.admin = _make_superuser('admin7')
        cls.customer = natural_customer(
            _make_user('conccust'),
            address='Addr',
            phone='12345678',
            account='1234567890123456',
        )
        service = Service.objects.create(
            user=cls.admin,
            title='Svc',
            summary='Svc',
            service_type='commercial',
            code='C100',
            price=Decimal('50.00'),
        )
        cls.sub = ServiceSubscription.objects.create(
            payment_method='transfer',
            customer=cls.customer,
            service=service,
            start_date=timezone.now(),
        )
        cls.url = reverse('legal:contrato_create')

    def test_post_creates_contract(self):
        self.client.force_login(self.admin)
        data = {
            'customer': self.customer.pk,
            'number': 'CONT-001',
            'start_date': date.today().isoformat(),
            'validity_years': '2',
        }
        self.client.post(self.url, data, follow=True)
        self.assertTrue(Contract.objects.filter(number='CONT-001').exists())

    def test_invalid_post_repopulates_values(self):
        self.client.force_login(self.admin)
        data = {
            'number': 'CONT-002',
            'start_date': date.today().isoformat(),
            'validity_years': '2',
        }
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="CONT-002"')
        self.assertContains(response, f'value="{date.today().strftime("%d/%m/%Y")}"')


class ContractDeleteViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        disable_maintenance_mode()
        cls.admin = _make_superuser('admin8')
        customer = natural_customer(
            _make_user('delcust'),
            address='Addr',
            phone='12345678',
            account='1234567890123456',
        )
        cls.contract = Contract.objects.create(
            customer=customer,
            number='CONT-DEL',
            start_date=date.today(),
        )

    def test_post_soft_deletes(self):
        self.client.force_login(self.admin)
        url = reverse('legal:contrato_delete', args=[self.contract.uuid])
        self.client.post(url, follow=True)
        self.contract.refresh_from_db()
        self.assertFalse(self.contract.record_active)
