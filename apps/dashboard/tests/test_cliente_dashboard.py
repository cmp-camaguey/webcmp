"""Dashboard del cliente: sus certificados, y solo los suyos (050)."""

import shutil
import tempfile
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.commercial.models import Certificate, Service, ServiceSubscription
from apps.commercial.tests.factories import make_user, natural_customer
from apps.core.models import SiteConfiguration

MEDIA_ROOT = tempfile.mkdtemp(prefix='webcmp-certs-')


def _service(owner, code):
    return Service.objects.create(
        user=owner,
        title=f'Servicio {code}',
        summary='S',
        service_type='commercial',
        code=code,
        price=Decimal('10.00'),
    )


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class ClientDashboardCertificatesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        SiteConfiguration.objects.get_or_create(defaults={'maintenance_mode': False})
        cls.owner = make_user('duenio')
        cls.customer = natural_customer(username='titular')
        cls.service = _service(cls.owner, 'CERT1')
        cls.subscription = ServiceSubscription.objects.create(
            payment_method='transfer',
            customer=cls.customer,
            service=cls.service,
            start_date=timezone.now(),
            payment_status='paid',
            quantity=1,
        )
        cls.certificate = Certificate.objects.create(
            subscription=cls.subscription,
            pdf=SimpleUploadedFile('certificado.pdf', b'%PDF-1.4', content_type='application/pdf'),
        )

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def test_dashboard_lists_the_owner_certificate(self):
        self.client.force_login(self.customer.user)

        response = self.client.get(reverse('dashboard:cliente'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['client_certificates']), [self.certificate])

    def test_dashboard_of_another_client_does_not_list_it(self):
        other = natural_customer(username='otro-cliente')
        self.client.force_login(other.user)

        response = self.client.get(reverse('dashboard:cliente'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['client_certificates']), [])

    def test_owner_reaches_the_pdf_by_ownership(self):
        self.client.force_login(self.customer.user)

        response = self.client.get(
            reverse('commercial:certificado_pdf', args=[self.certificate.uuid])
        )

        # Sin `commercial.view_certificate`: el cliente entra por ser el titular
        # de la suscripción del certificado.
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')

    def test_stranger_is_denied(self):
        stranger = make_user('ajeno')
        self.client.force_login(stranger)

        response = self.client.get(
            reverse('commercial:certificado_pdf', args=[self.certificate.uuid])
        )

        self.assertEqual(response.status_code, 403)
