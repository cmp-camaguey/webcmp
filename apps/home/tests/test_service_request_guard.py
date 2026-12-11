"""Un cliente dado de baja consulta su historial, pero no contrata (050).

`Customer.record_active=False` es baja comercial. La relación sigue existiendo,
así que preguntar «¿tiene `Customer`?» no alcanza: hay que distinguir entre ver
lo que ya es suyo y pedir algo nuevo.
"""

from datetime import timedelta
from decimal import Decimal

from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.commercial.models import Service, ServiceSubscription
from apps.commercial.tests.factories import make_user, natural_customer
from apps.core.models import SiteConfiguration


class DisabledClientRequestTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        SiteConfiguration.objects.get_or_create(defaults={'maintenance_mode': False})
        cls.customer = natural_customer(username='cliente-de-baja')
        cls.service = Service.objects.create(
            user=make_user('proveedor-baja'),
            title='Servicio de baja',
            summary='Sum',
            service_type='commercial',
            code='BAJA01',
            price=Decimal('25.00'),
        )
        cls.detail_url = reverse('home:services_commercial_detail', args=[cls.service.uuid])

    def setUp(self):
        self.client.force_login(self.customer.user)

    def _disable(self):
        self.customer.record_active = False
        self.customer.save(update_fields=['record_active'])

    def _post_request(self):
        return self.client.post(
            self.detail_url,
            {
                'payment_method': 'transfer',
                'start_date': (timezone.now() + timedelta(days=1)).strftime('%Y-%m-%d'),
                'quantity': '1',
            },
        )

    def test_disabled_client_cannot_request_a_service(self):
        self._disable()

        response = self._post_request()

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('commercial:suscripcion_list'))
        self.assertFalse(ServiceSubscription.objects.filter(customer=self.customer).exists())
        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(
            any('dado de baja' in message for message in messages),
            messages,
        )

    def test_active_client_still_requests_a_service(self):
        response = self._post_request()

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            ServiceSubscription.objects.filter(
                customer=self.customer, payment_status='requested'
            ).exists()
        )

    def test_disabled_client_still_sees_his_subscriptions(self):
        ServiceSubscription.objects.create(
            payment_method='transfer',
            customer=self.customer,
            service=self.service,
            start_date=timezone.now() - timedelta(days=1),
            payment_status='paid',
            quantity=1,
        )
        self._disable()

        response = self.client.get(reverse('commercial:suscripcion_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.service.title)

    def test_disabled_client_still_opens_the_detail_page(self):
        self._disable()

        response = self.client.get(self.detail_url)

        self.assertEqual(response.status_code, 200)
