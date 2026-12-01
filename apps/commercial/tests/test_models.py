from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase
from django.utils import timezone

from apps.commercial.models import (
    Certificate,
    Customer,
    Invoice,
    InvoiceItem,
    Service,
    ServiceSubscription,
)
from apps.commercial.tests.factories import (
    IncompleteCustomerDataError,
    make_user,
    natural_customer,
    valid_natural_customer,
)
from apps.commercial.tests.test_views import disable_maintenance_mode
from apps.core.tests.base import FileHandlingTestCase
from apps.legal.models import Contract


def _make_user(username='testuser', **kwargs):
    data = {
        'first_name': 'Test',
        'last_name': 'User',
        'email': f'{username}@example.com',
    }
    data.update(kwargs)
    return User.objects.create_user(username, **data)


class CustomerModelTests(TestCase):
    def test_create_natural_customer(self):
        user = _make_user('nat')
        customer = natural_customer(
            user,
            address='Calle 1 #123',
            phone='12345678',
            account='1234567890123456',
        )
        self.assertEqual(str(customer), user.get_full_name())
        self.assertIsNotNone(customer.uuid)
        self.assertTrue(customer.record_active)

    def test_create_juridica_customer(self):
        user = _make_user('jur')
        customer = Customer.objects.create(
            client_type='juridica',
            user=user,
            company_name='Empresa Test',
            reeup='123.4.5678',
            nit='12345678901',
            account='1234567890123456',
            address='Calle 2 #456',
            phone='87654321',
        )
        self.assertEqual(str(customer), 'Empresa Test')
        self.assertIsNotNone(customer.uuid)

    def test_custom_permissions(self):
        meta = Customer._meta
        perms = {p[0] for p in meta.permissions}
        expected = {
            'view_customer',
            'add_customer',
            'change_customer',
            'delete_customer',
        }
        self.assertEqual(perms, expected)
        self.assertEqual(meta.default_permissions, ())

    def test_soft_delete(self):
        user = _make_user('softdel')
        customer = natural_customer(
            user, address='Test', phone='12345678', account='1234567890123456'
        )
        customer.delete()
        customer.refresh_from_db()
        self.assertFalse(customer.record_active)
        self.assertIsNotNone(customer.deleted_at)

    def test_hard_delete(self):
        user = _make_user('harddel')
        customer = natural_customer(
            user, address='Test', phone='12345678', account='1234567890123456'
        )
        pk = customer.pk
        customer.hard_delete()
        self.assertFalse(Customer.objects.filter(pk=pk).exists())

    def test_unique_account(self):
        user1 = _make_user('u1')
        user2 = _make_user('u2')
        natural_customer(user1, address='Addr1', phone='11111111', account='1111111111111111')
        with self.assertRaises(IntegrityError):
            natural_customer(user2, address='Addr2', phone='22222222', account='1111111111111111')


class CustomerDisplayNameTests(TestCase):
    """`display_name` es lo que muestran los listados. Antes las plantillas leían
    `company_name` directo, que es NULL en toda persona natural: el listado
    imprimía la palabra `None` en lugar del nombre de la persona."""

    def test_natural_usa_el_nombre_del_usuario(self):
        customer = natural_customer(
            make_user('natnombre', first_name='Ana', last_name='Norte'),
        )
        self.assertEqual(customer.display_name, 'Ana Norte')

    def test_natural_sin_nombres_cae_al_username(self):
        customer = natural_customer(
            make_user('sinnombres', first_name='', last_name=''),
        )
        self.assertEqual(customer.display_name, 'sinnombres')

    def test_juridica_usa_el_nombre_de_la_empresa(self):
        customer = Customer.objects.create(
            client_type='juridica',
            user=make_user('jurnombre', first_name='Ana', last_name='Norte'),
            company_name='Empresa Test',
            reeup='123.4.5678',
            nit='12345678901',
            account='1234567890123456',
            address='Calle 2 #456',
            phone='87654321',
        )
        self.assertEqual(customer.display_name, 'Empresa Test')

    def test_juridica_sin_razon_social_cae_al_nombre_del_usuario(self):
        # El caso que se prueba es justamente una jurídica sin razón social,
        # que la validación de `save()` rechazaría; acá el objetivo es el
        # fallback de `display_name`.
        customer = Customer(
            client_type='juridica',
            user=make_user('jur.sin.razon', first_name='Ana', last_name='Norte'),
            company_name='',
            reeup='123.4.5679',
            nit='12345678902',
            account='1234567890123457',
            address='Calle 3 #789',
            phone='87654322',
        )
        customer.save(run_validators=False)
        self.assertEqual(customer.display_name, 'Ana Norte')

    def test_natural_sin_usuario_devuelve_placeholder_y_no_none(self):
        customer = Customer(
            client_type='natural',
            identity_document='34111234567',
            account='1234567890123458',
            address='Calle 4 #111',
            phone='87654323',
        )
        self.assertEqual(customer.display_name, '—')
        self.assertIsNotNone(customer.display_name)

    def test_str_usa_display_name(self):
        customer = natural_customer(make_user('strcheck', first_name='Ana', last_name='Norte'))
        self.assertEqual(str(customer), customer.display_name)


class ClienteNaturalSinNoneEnStrTests(FileHandlingTestCase):
    """Ningún `__str__` imprime el literal `None` donde va el nombre del cliente.

    `company_name` sólo existe para personas jurídicas: en una natural es NULL, y
    los cuatro `__str__` que lo leían directo imprimían la palabra `None` en vez
    del nombre de la persona, que vive en el User.
    """

    @classmethod
    def setUpTestData(cls):
        cls.user = make_user('natural.str', first_name='Ana', last_name='Norte')
        cls.customer = natural_customer(cls.user)
        cls.service = Service.objects.create(
            user=cls.user,
            title='Servicio Str',
            summary='S',
            service_type='commercial',
            code='STR1',
            price=Decimal('25.00'),
        )
        cls.subscription = ServiceSubscription.objects.create(
            payment_method='transfer',
            customer=cls.customer,
            service=cls.service,
            start_date=timezone.now(),
        )

    def test_suscripcion_muestra_el_nombre_del_cliente(self):
        texto = str(self.subscription)
        self.assertNotIn('None', texto)
        self.assertIn('Ana Norte', texto)

    def test_factura_muestra_el_nombre_del_cliente(self):
        invoice = Invoice.objects.create(
            customer=self.customer,
            subscription=self.subscription,
            number='STR-001',
            amount=Decimal('25.00'),
        )
        texto = str(invoice)
        self.assertNotIn('None', texto)
        self.assertIn('Ana Norte', texto)

    def test_contrato_muestra_el_nombre_del_cliente(self):
        contract = Contract.objects.create(
            customer=self.customer,
            number='STR-CONT-001',
            start_date=date.today(),
        )
        texto = str(contract)
        self.assertNotIn('None', texto)
        self.assertIn('Ana Norte', texto)

    def test_certificado_muestra_el_nombre_del_cliente(self):
        pdf = SimpleUploadedFile(
            'cert.pdf',
            b'PDF content',
            content_type='application/pdf',
        )
        cert = Certificate.objects.create(
            subscription=self.subscription,
            pdf=pdf,
        )
        texto = str(cert)
        self.assertNotIn('None', texto)
        self.assertIn('Ana Norte', texto)


class ServiceModelTests(FileHandlingTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = _make_user('svcuser')

    def test_service_category_defaults_to_pronostico(self):
        service = Service.objects.create(
            user=self.user,
            title='Default Cat',
            summary='Sum',
            service_type='commercial',
        )
        self.assertEqual(service.service_category, 'pronostico')

    def test_period_days_alias_is_one(self):
        self.assertEqual(Service.PERIOD_DAYS, 1)

    def test_get_billing_period_display_pronostico(self):
        service = Service(
            user=self.user,
            title='P',
            summary='S',
            service_type='commercial',
            service_category='pronostico',
        )
        self.assertEqual(service.get_billing_period_display(), 'día')

    def test_get_billing_period_display_agrometeo(self):
        service = Service(
            user=self.user,
            title='A',
            summary='S',
            service_type='commercial',
            service_category='agrometeo',
        )
        self.assertEqual(service.get_billing_period_display(), 'mes')

    def test_get_price_per_period_display_pronostico(self):
        service = Service(
            user=self.user,
            title='P',
            summary='S',
            service_type='commercial',
            service_category='pronostico',
            price=Decimal('10.00'),
        )
        self.assertIn('10.00', service.get_price_per_period_display())
        self.assertIn('día', service.get_price_per_period_display())

    def test_get_price_per_period_display_agrometeo(self):
        service = Service(
            user=self.user,
            title='A',
            summary='S',
            service_type='commercial',
            service_category='agrometeo',
            price=Decimal('120.00'),
        )
        self.assertIn('120.00', service.get_price_per_period_display())
        self.assertIn('mes', service.get_price_per_period_display())

    def test_create_public_service(self):
        service = Service.objects.create(
            user=self.user,
            title='Test Service',
            summary='A summary',
            service_type='public',
        )
        self.assertEqual(str(service), 'Test Service')
        self.assertIsNotNone(service.uuid)

    def test_custom_permissions(self):
        meta = Service._meta
        perms = {p[0] for p in meta.permissions}
        expected = {
            'view_service',
            'add_service',
            'change_service',
            'delete_service',
        }
        self.assertEqual(perms, expected)
        self.assertEqual(meta.default_permissions, ())

    def test_get_image_url_without_image(self):
        service = Service.objects.create(
            user=self.user,
            title='No Image',
            summary='No image test',
            service_type='public',
        )
        self.assertTrue(service.get_image_url().endswith('dist/img/default.svg'))

    def test_get_image_url_with_image(self):
        image = SimpleUploadedFile(
            'test.png',
            b'PNG content',
            content_type='image/png',
        )
        service = Service.objects.create(
            user=self.user,
            title='With Image',
            summary='With image test',
            service_type='commercial',
            image=image,
            code='SV001',
            price=Decimal('100.00'),
        )
        self.assertIn('test.png', service.get_image_url())

    def test_soft_delete(self):
        service = Service.objects.create(
            user=self.user,
            title='To Delete',
            summary='Delete test',
            service_type='public',
        )
        service.delete()
        service.refresh_from_db()
        self.assertFalse(service.record_active)
        self.assertIsNotNone(service.deleted_at)

    def test_hard_delete(self):
        service = Service.objects.create(
            user=self.user,
            title='Hard Delete',
            summary='Hard del',
            service_type='public',
        )
        pk = service.pk
        service.hard_delete()
        self.assertFalse(Service.objects.filter(pk=pk).exists())

    def test_file_fields_defined(self):
        self.assertEqual(Service.file_fields, ['pdf', 'image'])


class ServiceSubscriptionModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = _make_user('subuser')
        cls.customer = natural_customer(
            cls.user, address='Addr', phone='12345678', account='1234567890123456'
        )
        cls.service = Service.objects.create(
            user=cls.user,
            title='Comm Service',
            summary='Comm',
            service_type='commercial',
            code='C001',
            price=Decimal('50.00'),
        )

    def test_create_subscription(self):
        sub = ServiceSubscription.objects.create(
            payment_method='transfer',
            customer=self.customer,
            service=self.service,
            start_date=timezone.now(),
        )
        self.assertIsNotNone(sub.uuid)
        self.assertIn(self.service.title, str(sub))

    def test_quantity_defaults_to_one(self):
        sub = ServiceSubscription.objects.create(
            payment_method='transfer',
            customer=self.customer,
            service=self.service,
            start_date=timezone.now(),
        )
        self.assertEqual(sub.quantity, 1)

    def test_quantity_rejects_zero(self):
        sub = ServiceSubscription(
            customer=self.customer,
            service=self.service,
            quantity=0,
            start_date=timezone.now(),
        )
        with self.assertRaises(ValidationError):
            sub.full_clean()

    def test_get_quantity_period_display_pronostico(self):
        sub = ServiceSubscription(
            customer=self.customer,
            service=self.service,
            quantity=30,
            start_date=timezone.now(),
        )
        self.assertEqual(sub.get_quantity_period_display(), '30 días')

    def test_get_quantity_period_display_agrometeo(self):
        agrometeo = Service.objects.create(
            user=self.user,
            title='Agro',
            summary='A',
            service_type='commercial',
            service_category='agrometeo',
        )
        sub = ServiceSubscription(
            customer=self.customer,
            service=agrometeo,
            quantity=3,
            start_date=timezone.now(),
        )
        self.assertEqual(sub.get_quantity_period_display(), '3 meses')

    def test_get_quantity_period_display_singular(self):
        sub = ServiceSubscription(
            customer=self.customer,
            service=self.service,
            quantity=1,
            start_date=timezone.now(),
        )
        self.assertEqual(sub.get_quantity_period_display(), '1 día')

    def test_custom_permissions(self):
        meta = ServiceSubscription._meta
        perms = {p[0] for p in meta.permissions}
        expected = {
            'view_subscription',
            'add_subscription',
            'change_subscription',
            'delete_subscription',
        }
        self.assertEqual(perms, expected)
        self.assertEqual(meta.default_permissions, ())

    def test_is_active_property(self):
        sub = ServiceSubscription.objects.create(
            payment_method='transfer',
            customer=self.customer,
            service=self.service,
            start_date=timezone.now(),
            payment_status='paid',
        )
        self.assertTrue(sub.is_active)
        self.assertEqual(sub.status_display, 'pagado')

    def test_is_active_solo_exige_pago_y_no_estar_anulada(self):
        """La vigencia no tiene componente temporal: sólo pago aprobado y baja viva.

        Antes `is_active` miraba `end_date` y una suscripción pagada con el
        período terminado se leía como inactiva. La suscripción ya no vence, así
        que las dos condiciones que quedan son las que se combinan en la tabla.
        """
        for estado in ('requested', 'pending', 'paid'):
            for activa in (True, False):
                with self.subTest(payment_status=estado, record_active=activa):
                    sub = ServiceSubscription.objects.create(
                        payment_method='transfer',
                        customer=self.customer,
                        service=self.service,
                        start_date=timezone.now(),
                        payment_status=estado,
                        record_active=activa,
                    )
                    self.assertEqual(sub.is_active, estado == 'paid' and activa)

    def test_is_active_expired(self):
        """Sin `end_date` no hay vencimiento: lo único que apaga es la anulación.

        El nombre histórico se conserva porque es el caso que se sigue
        vigilando, pero lo que afirma es la regla nueva: una suscripción pagada
        sigue activa aunque su período haya pasado, y se apaga en cuanto se
        anula, esté pagada o no.
        """
        pagada = ServiceSubscription.objects.create(
            payment_method='transfer',
            customer=self.customer,
            service=self.service,
            start_date=timezone.now() - timedelta(days=60),
            payment_status='paid',
        )
        self.assertTrue(pagada.is_active)

        pagada.delete()
        self.assertFalse(pagada.is_active)

    def test_status_display_values(self):
        sub = ServiceSubscription(
            customer=self.customer,
            service=self.service,
            payment_status='requested',
        )
        self.assertEqual(sub.status_display, 'solicitado')
        sub.payment_status = 'pending'
        self.assertEqual(sub.status_display, 'pendiente')
        sub.payment_status = 'paid'
        self.assertEqual(sub.status_display, 'pagado')

    def test_status_display_is_cancelled_by_soft_delete(self):
        """La baja lógica es lo que cancela, no un valor de `payment_status`.

        Anular ya marca `record_active=False`; llevar además un 'cancelled' en
        `payment_status` sería el mismo dato en dos campos, y la forma más
        segura de que se contradigan.
        """
        sub = ServiceSubscription.objects.create(
            payment_method='transfer',
            customer=self.customer,
            service=self.service,
            payment_status='paid',
        )
        self.assertEqual(sub.status_display, 'pagado')
        sub.delete()
        self.assertEqual(sub.status_display, 'cancelada')

    def test_status_display_ignores_the_elapsed_period(self):
        """`status_display` es el estado del pago y nada más.

        No queda ninguna fecha que consultar: la suscripción no tiene
        vencimiento, así que el rótulo sale sólo de `record_active` y de
        `payment_status`. La pasada del período no puede volver a cambiarlo.
        """
        sub = ServiceSubscription.objects.create(
            payment_method='transfer',
            customer=self.customer,
            service=self.service,
            start_date=timezone.now() - timedelta(days=60),
            payment_status='paid',
        )
        self.assertEqual(sub.status_display, 'pagado')

    def test_expired_is_not_a_valid_payment_status(self):
        from django.core.exceptions import ValidationError

        sub = ServiceSubscription(
            customer=self.customer,
            service=self.service,
            payment_status='expired',
        )
        with self.assertRaises(ValidationError):
            sub.full_clean()

    def test_soft_delete(self):
        sub = ServiceSubscription.objects.create(
            payment_method='transfer',
            customer=self.customer,
            service=self.service,
            start_date=timezone.now(),
        )
        sub.delete()
        sub.refresh_from_db()
        self.assertFalse(sub.record_active)
        self.assertIsNotNone(sub.deleted_at)


class InvoiceModelTests(FileHandlingTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = _make_user('invuser')
        cls.customer = natural_customer(
            cls.user, address='Addr', phone='12345678', account='1234567890123456'
        )

    def test_create_invoice(self):
        invoice = Invoice.objects.create(
            customer=self.customer,
            number='INV-001',
            amount=Decimal('100.00'),
        )
        self.assertIn('INV-001', str(invoice))
        self.assertIsNotNone(invoice.uuid)
        self.assertFalse(invoice.is_cancelled)

    def test_custom_permissions(self):
        meta = Invoice._meta
        perms = {p[0] for p in meta.permissions}
        expected = {
            'view_invoice',
            'add_invoice',
            'change_invoice',
            'delete_invoice',
        }
        self.assertEqual(perms, expected)
        self.assertEqual(meta.default_permissions, ())

    def test_clean_rejects_zero_amount(self):
        invoice = Invoice(
            customer=self.customer,
            number='INV-002',
            amount=Decimal('0.00'),
        )
        with self.assertRaises(ValidationError):
            invoice.clean()

    def test_soft_delete(self):
        invoice = Invoice.objects.create(
            customer=self.customer,
            number='INV-003',
            amount=Decimal('50.00'),
        )
        invoice.delete()
        invoice.refresh_from_db()
        self.assertFalse(invoice.record_active)
        self.assertIsNotNone(invoice.deleted_at)

    def test_hard_delete(self):
        invoice = Invoice.objects.create(
            customer=self.customer,
            number='INV-004',
            amount=Decimal('75.00'),
        )
        pk = invoice.pk
        invoice.hard_delete()
        self.assertFalse(Invoice.objects.filter(pk=pk).exists())

    def test_file_fields_defined(self):
        self.assertEqual(Invoice.file_fields, ['pdf'])

    def test_unique_number(self):
        Invoice.objects.create(
            customer=self.customer,
            number='UNIQUE',
            amount=Decimal('10.00'),
        )
        with self.assertRaises(IntegrityError):
            Invoice.objects.create(
                customer=self.customer,
                number='UNIQUE',
                amount=Decimal('20.00'),
            )


class InvoiceItemModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = _make_user('itemuser')
        cls.customer = natural_customer(
            cls.user, address='Addr', phone='12345678', account='1234567890123456'
        )
        cls.invoice = Invoice.objects.create(
            customer=cls.customer,
            number='INV-010',
            amount=Decimal('0.00'),
        )

    def test_create_item(self):
        item = InvoiceItem.objects.create(
            invoice=self.invoice,
            descripcion='Test item',
            cantidad=Decimal('2'),
            precio=Decimal('25.50'),
        )
        self.assertIsNotNone(item.uuid)
        self.assertEqual(item.importe, Decimal('51.00'))

    def test_custom_permissions(self):
        meta = InvoiceItem._meta
        perms = {p[0] for p in meta.permissions}
        expected = {
            'view_invoice_item',
            'add_invoice_item',
            'change_invoice_item',
            'delete_invoice_item',
        }
        self.assertEqual(perms, expected)
        self.assertEqual(meta.default_permissions, ())

    def test_save_computes_importe(self):
        item = InvoiceItem(
            invoice=self.invoice,
            descripcion='Compute test',
            cantidad=Decimal('3'),
            precio=Decimal('10.00'),
        )
        item.save()
        self.assertEqual(item.importe, Decimal('30.00'))

    def test_clean_rejects_zero_cantidad(self):
        item = InvoiceItem(
            invoice=self.invoice,
            descripcion='Bad qty',
            cantidad=Decimal('0'),
            precio=Decimal('10.00'),
        )
        with self.assertRaises(ValidationError):
            item.clean()

    def test_clean_rejects_zero_precio(self):
        item = InvoiceItem(
            invoice=self.invoice,
            descripcion='Bad price',
            cantidad=Decimal('1'),
            precio=Decimal('0'),
        )
        with self.assertRaises(ValidationError):
            item.clean()


class ContractModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = _make_user('contuser')
        cls.customer = natural_customer(
            cls.user, address='Addr', phone='12345678', account='1234567890123456'
        )
        cls.service = Service.objects.create(
            user=cls.user,
            title='Svc',
            summary='Svc',
            service_type='commercial',
            code='C002',
            price=Decimal('30.00'),
        )
        cls.subscription = ServiceSubscription.objects.create(
            payment_method='transfer',
            customer=cls.customer,
            service=cls.service,
            start_date=timezone.now(),
        )

    def test_create_contract(self):
        contract = Contract.objects.create(
            customer=self.customer,
            number='CONT-001',
            start_date=date.today(),
        )
        self.assertIn('CONT-001', str(contract))
        self.assertIsNotNone(contract.uuid)

    def test_custom_permissions(self):
        meta = Contract._meta
        perms = {p[0] for p in meta.permissions}
        expected = {
            'view_contract',
            'add_contract',
            'change_contract',
            'delete_contract',
        }
        self.assertEqual(perms, expected)
        self.assertEqual(meta.default_permissions, ())

    def test_soft_delete(self):
        contract = Contract.objects.create(
            customer=self.customer,
            number='CONT-002',
            start_date=date.today(),
        )
        contract.delete()
        contract.refresh_from_db()
        self.assertFalse(contract.record_active)
        self.assertIsNotNone(contract.deleted_at)


class CertificateModelTests(FileHandlingTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = _make_user('certuser')
        cls.customer = natural_customer(
            cls.user, address='Addr', phone='12345678', account='1234567890123456'
        )
        cls.service = Service.objects.create(
            user=cls.user,
            title='Svc',
            summary='Svc',
            service_type='commercial',
            code='C003',
            price=Decimal('40.00'),
        )
        cls.subscription = ServiceSubscription.objects.create(
            payment_method='transfer',
            customer=cls.customer,
            service=cls.service,
            start_date=timezone.now(),
        )

    def test_create_certificate(self):
        pdf = SimpleUploadedFile(
            'cert.pdf',
            b'PDF content',
            content_type='application/pdf',
        )
        cert = Certificate.objects.create(
            subscription=self.subscription,
            pdf=pdf,
        )
        self.assertIn(self.service.title, str(cert))
        self.assertIsNotNone(cert.uuid)
        self.assertIsNotNone(cert.issued_date)

    def test_custom_permissions(self):
        meta = Certificate._meta
        perms = {p[0] for p in meta.permissions}
        expected = {
            'view_certificate',
            'add_certificate',
            'change_certificate',
            'delete_certificate',
        }
        self.assertEqual(perms, expected)
        self.assertEqual(meta.default_permissions, ())

    def test_soft_delete(self):
        pdf = SimpleUploadedFile(
            'cert2.pdf',
            b'PDF content',
            content_type='application/pdf',
        )
        cert = Certificate.objects.create(
            subscription=self.subscription,
            pdf=pdf,
        )
        cert.delete()
        cert.refresh_from_db()
        self.assertFalse(cert.record_active)
        self.assertIsNotNone(cert.deleted_at)

    def test_file_fields_defined(self):
        self.assertEqual(Certificate.file_fields, ['pdf'])


class InvoiceDerivedStatusTests(TestCase):
    """La factura no tiene campo de estado: el pago se deriva de las líneas.

    El lote agrupa suscripciones y cada una se aprueba por separado, así que un
    campo propio en la factura sería una segunda fuente de verdad capaz de
    contradecir a la real.
    """

    def setUp(self):
        disable_maintenance_mode()
        customer = natural_customer(
            User.objects.create_user(
                username='invstatus',
                email='invstatus@example.com',
                first_name='Ana',
                last_name='Sur',
            )
        )
        provider = User.objects.create_user(username='invprov', email='invprov@example.com')
        self.service = Service.objects.create(
            user=provider,
            title='S',
            summary='S',
            service_type='commercial',
            code='INV1',
            price=Decimal('10.00'),
        )
        self.customer = customer
        self.invoice = Invoice.objects.create(
            customer=customer, subscription=None, number='2026-7001', amount=20
        )

    def _sub(self, code, status):
        sub = ServiceSubscription.objects.create(
            payment_method='transfer',
            customer=self.customer,
            service=Service.objects.create(
                user=self.service.user,
                title=f'S {code}',
                summary='S',
                service_type='commercial',
                code=code,
                price=Decimal('10.00'),
            ),
            payment_status=status,
        )
        InvoiceItem.objects.create(
            invoice=self.invoice,
            subscription=sub,
            codigo=code,
            descripcion=sub.service.title,
            cantidad=1,
            precio=Decimal('10.00'),
            importe=Decimal('10.00'),
        )
        return sub

    def test_invoice_without_subscriptions_is_pending(self):
        self.assertEqual(self.invoice.status_display, 'pendiente')

    def test_invoice_is_pending_while_any_subscription_is_unpaid(self):
        self._sub('S1', 'paid')
        self._sub('S2', 'pending')
        self.assertEqual(self.invoice.status_display, 'pendiente')

    def test_invoice_is_paid_when_every_subscription_is_paid(self):
        self._sub('S3', 'paid')
        self._sub('S4', 'paid')
        self.assertEqual(self.invoice.status_display, 'pagada')

    def test_cancelled_invoice_wins_over_paid_subscriptions(self):
        self._sub('S5', 'paid')
        self.invoice.is_cancelled = True
        self.invoice.save(update_fields=['is_cancelled'])
        self.assertEqual(self.invoice.status_display, 'cancelada')

    def test_annotation_matches_the_property_without_extra_queries(self):
        self._sub('S6', 'paid')
        self._sub('S7', 'paid')
        annotated = Invoice.objects.with_display_status().get(pk=self.invoice.pk)
        with self.assertNumQueries(0):
            self.assertEqual(annotated.status_display, 'pagada')


class CustomerFactoryTests(TestCase):
    """La factory tiene que fallar ruidosamente: un cliente a medio construir
    llegaba a la base y el `None` aparecía tres pantallas más abajo."""

    def test_cliente_natural_nace_completo(self):
        customer = natural_customer()
        self.assertEqual(customer.client_type, Customer.ClientType.NATURAL)
        self.assertTrue(customer.identity_document)
        self.assertTrue(customer.agency_bank)
        self.assertTrue(customer.address)
        self.assertTrue(customer.phone)
        self.assertTrue(customer.user.first_name)
        self.assertTrue(customer.user.last_name)
        # Completo = mostrable: el listado no puede imprimir `None`.
        self.assertNotIn('None', customer.display_name)

    def test_error_dice_que_falta(self):
        with self.assertRaises(IncompleteCustomerDataError) as ctx:
            natural_customer(identity_document='', agency_bank='')
        mensaje = str(ctx.exception)
        self.assertIn('identity_document', mensaje)
        self.assertIn('agency_bank', mensaje)

    def test_error_dice_el_formato_invalido(self):
        with self.assertRaises(IncompleteCustomerDataError) as ctx:
            natural_customer(phone='1234')
        self.assertIn('phone', str(ctx.exception))

    def test_reutiliza_un_cliente_valido_existente(self):
        existente = natural_customer()
        self.assertEqual(valid_natural_customer().pk, existente.pk)

    def test_crea_cliente_si_no_hay_ninguno_valido(self):
        self.assertIsNotNone(valid_natural_customer().identity_document)


class CustomerCleanValidationTests(TestCase):
    def test_natural_requiere_identity_document_en_full_clean(self):
        user = _make_user('nat_clean')
        customer = Customer(
            client_type=Customer.ClientType.NATURAL,
            user=user,
            account='1234567890123456',
            agency_bank='BANDEC',
            address='Calle 1',
            phone='71234567',
        )
        with self.assertRaises(ValidationError) as ctx:
            customer.full_clean()
        self.assertIn('identity_document', ctx.exception.message_dict)

    def test_juridica_requiere_reeup_nit_compania_en_full_clean(self):
        user = _make_user('jur_clean')
        customer = Customer(
            client_type=Customer.ClientType.JURIDICA,
            user=user,
            account='1234567890123456',
            agency_bank='BANDEC',
            address='Calle 1',
            phone='71234567',
        )
        with self.assertRaises(ValidationError) as ctx:
            customer.full_clean()
        self.assertIn('reeup', ctx.exception.message_dict)
        self.assertIn('nit', ctx.exception.message_dict)
        self.assertIn('company_name', ctx.exception.message_dict)

    def test_natural_valido_pasa_full_clean(self):
        user = _make_user('nat_clean_ok')
        customer = Customer(
            client_type=Customer.ClientType.NATURAL,
            user=user,
            identity_document='34111234567',
            account='1234567890123456',
            agency_bank='BANDEC',
            address='Calle 1',
            phone='71234567',
        )
        customer.full_clean()

    def test_juridica_valida_pasa_full_clean(self):
        user = _make_user('jur_clean_ok')
        customer = Customer(
            client_type=Customer.ClientType.JURIDICA,
            user=user,
            company_name='Empresa OK',
            reeup='123.4.5678',
            nit='12345678901',
            account='1234567890123456',
            agency_bank='BANDEC',
            address='Calle 1',
            phone='71234567',
        )
        customer.full_clean()
