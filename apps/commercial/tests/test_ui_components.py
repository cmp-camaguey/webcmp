"""Contrato de los componentes Tabler de la Fase 4 en `apps.commercial`.

Fija las piezas que sólo se pueden comprobar sobre el HTML renderizado:

- Suscripciones: stepper `.steps` con el paso actual marcado (`S1`) y píldora
  `.status.status-danger` para canceladas.
- Facturas: píldora `.status` con `.status-dot`, barra `.progress` de entrega
  (`S2`) y `<details>` intacto para facturas multi-línea.
- Actividad: timeline filtrado por cliente/suscripción (`S3`) sin filtrar
  entradas de otro cliente.
- Fichas de cliente y suscripción: tabs «Datos»/«Actividad» con «Datos» activo
  también tras un error de validación (`S4`).
- Listados: acciones de fila agrupadas en `.dropdown` con `ti-dots-vertical`,
  popper `fixed` y presentes también en las celdas que refresca el AJAX (`S5`).
"""

import re
from decimal import Decimal
from html.parser import HTMLParser

from django.contrib.auth.models import User
from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.commercial.activity import customer_activity_log, subscription_activity_log
from apps.commercial.models import (
    Invoice,
    InvoiceItem,
    Service,
    ServiceSubscription,
)
from apps.commercial.tests.factories import make_user, natural_customer
from apps.core.models import ActivityLog, SiteConfiguration
from apps.core.utils import log_action


def _disable_maintenance_mode():
    SiteConfiguration.objects.get_or_create(defaults={'maintenance_mode': False})


def _superuser(username='uicompadmin'):
    return User.objects.create_superuser(
        username, f'{username}@example.com', 'pass', first_name='Admin', last_name='Super'
    )


def _service(owner, code='UICOMP'):
    return Service.objects.create(
        user=owner,
        title=f'Servicio {code}',
        summary='s',
        service_type=Service.COMMERCIAL,
        price=Decimal('25.00'),
        service_category='agrometeo',
        code=code,
    )


def _subscription(customer, service, payment_status='pending', record_active=True):
    return ServiceSubscription.objects.create(
        payment_method='transfer',
        customer=customer,
        service=service,
        start_date=timezone.now(),
        payment_status=payment_status,
        quantity=1,
        record_active=record_active,
    )


def _invoice(
    customer,
    *,
    subscription=None,
    number='UI-COMP-1',
    amount='25.00',
    pdf='',
    pdf_status=Invoice.PdfStatus.PENDING,
    email_status=Invoice.EmailStatus.PENDING,
    is_cancelled=False,
    pdf_error='',
):
    return Invoice.objects.create(
        customer=customer,
        subscription=subscription,
        number=number,
        amount=Decimal(amount),
        pdf=pdf or None,
        pdf_status=pdf_status,
        email_status=email_status,
        is_cancelled=is_cancelled,
        pdf_error=pdf_error or None,
    )


def _item(invoice, subscription, amount='25.00'):
    return InvoiceItem.objects.create(
        invoice=invoice,
        subscription=subscription,
        codigo='UICOMP',
        descripcion='Servicio UI',
        cantidad=Decimal('1'),
        unidad_medida='U',
        precio=Decimal(amount),
        importe=Decimal(amount),
    )


class _PaneContentParser(HTMLParser):
    """Recolecta nombres, ids y clases dentro del `div` con el id indicado."""

    def __init__(self, pane_id):
        super().__init__()
        self.pane_id = pane_id
        self.depth = 0
        self.pane_depth = None
        self.found = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'div':
            self.depth += 1
            if attrs.get('id') == self.pane_id:
                self.pane_depth = self.depth
        if self.pane_depth is None:
            return
        for key in ('name', 'id'):
            value = attrs.get(key)
            if value:
                self.found.add(f'{key}={value}')
        for cls in (attrs.get('class') or '').split():
            self.found.add(f'class={cls}')

    def handle_endtag(self, tag):
        if tag != 'div':
            return
        if self.pane_depth is not None and self.depth == self.pane_depth:
            self.pane_depth = None
        self.depth -= 1


def _pane_markers(html, pane_id):
    parser = _PaneContentParser(pane_id)
    parser.feed(html)
    return parser.found


class SubscriptionStatusCellTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = _superuser()
        cls.customer = natural_customer(username='stepscliente')
        cls.service = _service(cls.admin, 'STEPS')

    def _render(self, subscription):
        return render_to_string(
            'includes/commercial/subscription/status_cell.html',
            {'subscription': subscription},
        )

    def _assert_active_step(self, html, label):
        self.assertIn('<ul class="steps"', html)
        self.assertEqual(html.count('step-item'), 3)
        self.assertEqual(len(re.findall(r'class="step-item\s+active"', html)), 1)
        self.assertEqual(html.count('aria-current="step"'), 1)
        self.assertRegex(
            html,
            rf'<li class="step-item\s+active"[\s\S]*?aria-current="step"[\s\S]*?>{label}</li>',
        )

    def test_requested_marks_first_step_active(self):
        self._assert_active_step(
            self._render(_subscription(self.customer, self.service, 'requested')),
            'Solicitado',
        )

    def test_pending_marks_second_step_active(self):
        self._assert_active_step(
            self._render(_subscription(self.customer, self.service, 'pending')),
            'Pendiente',
        )

    def test_paid_marks_third_step_active(self):
        self._assert_active_step(
            self._render(_subscription(self.customer, self.service, 'paid')),
            'Pagado',
        )

    def test_cancelled_renders_danger_status_pill_without_steps(self):
        cancelled = _subscription(self.customer, self.service, 'pending', record_active=False)

        html = self._render(cancelled)

        self.assertIn('status status-danger', html)
        self.assertIn('status-dot', html)
        self.assertIn('>Cancelada<', html)
        self.assertNotIn('<ul class="steps"', html)
        self.assertNotIn('aria-current="step"', html)

    def test_client_dashboard_reuses_the_same_steps_partial(self):
        _subscription(self.customer, self.service, 'paid')
        self.client.force_login(self.customer.user)

        html = self.client.get(reverse('dashboard:cliente')).content.decode()

        self.assertIn('<ul class="steps"', html)
        self.assertRegex(
            html,
            r'<li class="step-item\s+active"[\s\S]*?aria-current="step"[\s\S]*?>Pagado</li>',
        )
        self.assertNotIn('badge bg-green-lt">Activa<', html)


class InvoiceStatusCellTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = _superuser('invcelladmin')
        cls.customer = natural_customer(username='invcellcliente')
        cls.service = _service(cls.admin, 'INVCELL')

    def _render(self, invoice, *, with_annotations=False):
        if with_annotations:
            invoice = Invoice.objects.with_display_status().get(pk=invoice.pk)
        return render_to_string(
            'includes/commercial/invoice/status_cell.html',
            {'invoice': invoice},
        )

    def test_pending_invoice_has_orange_status_pill_and_zero_progress(self):
        html = self._render(_invoice(self.customer))

        self.assertIn('status status-orange', html)
        self.assertIn('status-dot status-dot-animated', html)
        self.assertIn('>Pendiente<', html)
        self.assertIn('aria-valuenow="0"', html)
        self.assertIn('width: 0%', html)
        self.assertIn('PDF pendiente', html)
        self.assertIn('Correo pendiente', html)

    def test_ready_pdf_with_pending_email_is_fifty_percent(self):
        html = self._render(
            _invoice(
                self.customer,
                pdf='facturas/ui.pdf',
                pdf_status=Invoice.PdfStatus.READY,
            )
        )

        self.assertIn('aria-valuenow="50"', html)
        self.assertIn('width: 50%', html)
        self.assertIn('PDF listo', html)
        self.assertIn('Correo', html)
        self.assertIn('pendiente', html)

    def test_ready_pdf_and_sent_email_complete_progress(self):
        html = self._render(
            _invoice(
                self.customer,
                pdf='facturas/ui.pdf',
                pdf_status=Invoice.PdfStatus.READY,
                email_status=Invoice.EmailStatus.SENT,
            )
        )

        self.assertIn('aria-valuenow="100"', html)
        self.assertIn('width: 100%', html)
        self.assertRegex(html, r'progress-bar\s+bg-green')
        self.assertIn('PDF listo', html)
        self.assertIn('Correo', html)
        self.assertIn('enviado', html)

    def test_failed_email_is_reported_as_fallo(self):
        html = self._render(
            _invoice(
                self.customer,
                pdf='facturas/ui.pdf',
                pdf_status=Invoice.PdfStatus.READY,
                email_status=Invoice.EmailStatus.FAILED,
            )
        )

        self.assertIn('aria-valuenow="50"', html)
        self.assertRegex(html, r'Correo\s+falló')

    def test_cancelled_invoice_shows_danger_pill_without_progress(self):
        html = self._render(_invoice(self.customer, is_cancelled=True))

        self.assertIn('status status-danger', html)
        self.assertIn('status-dot', html)
        self.assertIn('>Cancelada<', html)
        self.assertNotIn('progress', html)
        self.assertNotIn('aria-valuenow', html)

    def test_paid_invoice_shows_green_pill(self):
        sub = _subscription(self.customer, self.service, 'paid')
        invoice = _invoice(self.customer, subscription=sub, number='UI-PAG')
        _item(invoice, sub)

        html = self._render(invoice, with_annotations=True)

        self.assertIn('status status-green', html)
        self.assertIn('status-dot', html)
        self.assertIn('>Pagada<', html)

    def test_multiline_invoice_keeps_details_breakdown_inside_status_cell(self):
        paid = _subscription(self.customer, self.service, 'paid')
        pending = _subscription(self.customer, self.service, 'pending')
        invoice = _invoice(
            self.customer,
            number='UI-LOTE',
            pdf='facturas/lote.pdf',
            pdf_status=Invoice.PdfStatus.READY,
        )
        _item(invoice, paid, '10.00')
        _item(invoice, pending, '15.00')

        html = self._render(invoice, with_annotations=True)

        self.assertIn('<details', html)
        self.assertIn('1/2 cobradas', html)
        self.assertIn('por cobrar', html)
        self.assertIn('cobrada', html)

    def test_delivery_progress_sums_pdf_and_email(self):
        invoice = _invoice(self.customer)
        cases = [
            (dict(pdf='', pdf_status='pending', email_status='pending'), 0),
            (dict(pdf='facturas/ui.pdf', pdf_status='ready', email_status='pending'), 50),
            (dict(pdf='', pdf_status='pending', email_status='sent'), 50),
            (dict(pdf='facturas/ui.pdf', pdf_status='ready', email_status='sent'), 100),
        ]
        for changes, expected in cases:
            with self.subTest(**changes):
                for field, value in changes.items():
                    setattr(invoice, field, value)
                self.assertEqual(invoice.delivery_progress, expected)


class CommercialActivityTests(TestCase):
    """El timeline no filtra entradas de otro cliente ni de otro objeto."""

    @classmethod
    def setUpTestData(cls):
        _disable_maintenance_mode()
        cls.admin = _superuser('activityadmin')
        cls.customer = natural_customer(username='activitycli')
        cls.other = natural_customer(username='activityotro')
        cls.service = _service(cls.admin, 'ACT1')
        cls.sub = _subscription(cls.customer, cls.service, 'pending')
        cls.other_sub = _subscription(cls.other, cls.service, 'pending')

        cls.invoice = _invoice(cls.customer, subscription=cls.sub, number='ACT-1')
        _item(cls.invoice, cls.sub)
        # Factura de lote: no cuelga de `Invoice.subscription`, sólo de la línea.
        cls.batch_invoice = _invoice(cls.customer, number='ACT-LOTE')
        _item(cls.batch_invoice, cls.sub)
        cls.other_invoice = _invoice(cls.other, subscription=cls.other_sub, number='ACT-OTRO')
        _item(cls.other_invoice, cls.other_sub)

        cls.matriz = cls.other = cls.other  # no-op para dejar claros los nombres
        cls.logs = {}

        def _log(key, obj, message):
            log_action(
                user=cls.admin,
                obj=obj,
                action_flag=ActivityLog.ACTIVITY_ADDITION,
                message=message,
            )
            cls.logs[key] = ActivityLog.objects.order_by('-id').first()

        _log('customer', cls.customer, 'Movimiento del cliente propio')
        _log('sub', cls.sub, 'Movimiento de la suscripción propia')
        _log('invoice', cls.invoice, 'Movimiento de la factura propia')
        _log('batch', cls.batch_invoice, 'Movimiento de la factura por lote')
        _log('other_customer', cls.other, 'Movimiento del cliente ajeno')
        _log('other_sub', cls.other_sub, 'Movimiento de la suscripción ajena')
        _log('other_invoice', cls.other_invoice, 'Movimiento de la factura ajena')

    def _messages(self, entries):
        return [entry.message for entry in entries]

    def test_customer_log_includes_own_objects_only(self):
        entries = list(customer_activity_log(self.customer))
        messages = self._messages(entries)

        self.assertIn('Movimiento del cliente propio', messages)
        self.assertIn('Movimiento de la suscripción propia', messages)
        self.assertIn('Movimiento de la factura propia', messages)
        self.assertIn('Movimiento de la factura por lote', messages)
        self.assertNotIn('Movimiento del cliente ajeno', messages)
        self.assertNotIn('Movimiento de la suscripción ajena', messages)
        self.assertNotIn('Movimiento de la factura ajena', messages)

    def test_subscription_log_includes_invoices_linked_by_item_only(self):
        entries = list(subscription_activity_log(self.sub))
        messages = self._messages(entries)

        self.assertIn('Movimiento de la suscripción propia', messages)
        self.assertIn('Movimiento de la factura propia', messages)
        self.assertIn('Movimiento de la factura por lote', messages)
        self.assertNotIn('Movimiento del cliente propio', messages)
        self.assertNotIn('Movimiento de la suscripción ajena', messages)
        self.assertNotIn('Movimiento de la factura ajena', messages)

    def test_log_limit_returns_the_most_recent_entries(self):
        entries = list(customer_activity_log(self.customer, limit=2))

        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].message, 'Movimiento de la factura por lote')

    def test_customer_update_shows_timeline_inside_activity_tab(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('commercial:cliente_update', args=[self.customer.uuid]))
        html = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('Movimiento del cliente propio', html)
        self.assertNotIn('Movimiento del cliente ajeno', html)
        self.assertIn('class="timeline"', html)
        self.assertIn('timeline-event-icon', html)
        self.assertIn('timeline-event-card', html)
        self.assertRegex(html, r'<i class="icon ti [^"]*" aria-hidden="true"></i>')
        # El timeline vive en el tab «Actividad», no en el de «Datos».
        self.assertLess(html.index('id="cliente-datos"'), html.index('name="first_name"'))
        self.assertLess(html.index('name="first_name"'), html.index('id="cliente-actividad"'))
        self.assertLess(html.index('id="cliente-actividad"'), html.index('class="timeline"'))

    def test_subscription_update_shows_timeline_inside_activity_tab(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('commercial:suscripcion_update', args=[self.sub.uuid]))
        html = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('Movimiento de la suscripción propia', html)
        self.assertIn('Movimiento de la factura por lote', html)
        self.assertNotIn('Movimiento de la factura ajena', html)
        self.assertIn('class="timeline"', html)
        self.assertLess(html.index('id="suscripcion-datos"'), html.index('name="payment_method"'))
        self.assertLess(
            html.index('name="payment_method"'), html.index('id="suscripcion-actividad"')
        )
        self.assertLess(html.index('id="suscripcion-actividad"'), html.index('class="timeline"'))

    def test_client_dashboard_shows_recent_activity_card(self):
        self.client.force_login(self.customer.user)
        response = self.client.get(reverse('dashboard:cliente'))
        html = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('Actividad reciente', html)
        self.assertIn('class="timeline"', html)
        self.assertIn('Movimiento del cliente propio', html)
        self.assertNotIn('Movimiento del cliente ajeno', html)
        messages = [entry.message for entry in response.context['client_activity']]
        self.assertIn('Movimiento del cliente propio', messages)
        self.assertNotIn('Movimiento del cliente ajeno', messages)

    def test_timeline_without_entries_renders_compact_empty_state(self):
        sin_actividad = natural_customer(username='activityvacio')
        self.client.force_login(self.admin)
        response = self.client.get(reverse('commercial:cliente_update', args=[sin_actividad.uuid]))
        html = response.content.decode()

        self.assertIn('empty empty-compact', html)
        self.assertNotIn('class="timeline"', html)


class UpdateFormTabsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _disable_maintenance_mode()
        cls.admin = _superuser('tabsadmin')
        cls.customer = natural_customer(username='tabscliente')
        cls.service = _service(cls.admin, 'TABS')
        cls.sub = _subscription(cls.customer, cls.service, 'pending')

    def _assert_datos_active(self, html, prefix):
        self.assertIn('nav nav-tabs', html)
        self.assertRegex(
            html,
            rf'<button class="nav-link active"[\s\S]*?id="{prefix}-datos-tab"'
            r'[\s\S]*?aria-selected="true"',
        )
        self.assertRegex(
            html,
            rf'<button class="nav-link"[\s\S]*?id="{prefix}-actividad-tab"'
            r'[\s\S]*?aria-selected="false"',
        )
        self.assertRegex(
            html,
            rf'<div class="tab-pane fade show active"[\s\S]*?id="{prefix}-datos"',
        )
        self.assertRegex(
            html,
            rf'<div class="tab-pane fade"[\s\S]*?id="{prefix}-actividad"',
        )

    def test_customer_update_has_datos_and_actividad_tabs(self):
        self.client.force_login(self.admin)
        html = self.client.get(
            reverse('commercial:cliente_update', args=[self.customer.uuid])
        ).content.decode()

        self._assert_datos_active(html, 'cliente')
        self.assertIn('name="first_name"', html)
        self.assertIn('Datos', html)
        self.assertIn('Actividad', html)
        datos = _pane_markers(html, 'cliente-datos')
        self.assertIn('name=first_name', datos)
        self.assertIn('name=address', datos)
        self.assertIn('name=phone', datos)
        self.assertIn('class=alert-info', datos)
        self.assertNotIn('class=timeline', datos)
        self.assertNotIn('name=phone', _pane_markers(html, 'cliente-actividad'))

    def test_customer_update_invalid_post_keeps_datos_tab_active(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('commercial:cliente_update', args=[self.customer.uuid]), {}
        )

        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertTrue(response.context['form'].errors)
        self._assert_datos_active(html, 'cliente')

    def test_subscription_update_has_datos_and_actividad_tabs(self):
        self.client.force_login(self.admin)
        html = self.client.get(
            reverse('commercial:suscripcion_update', args=[self.sub.uuid])
        ).content.decode()

        self._assert_datos_active(html, 'suscripcion')
        self.assertIn('name="payment_method"', html)
        datos = _pane_markers(html, 'suscripcion-datos')
        self.assertIn('name=quantity', datos)
        self.assertIn('name=payment_method', datos)
        self.assertNotIn('class=timeline', datos)
        self.assertNotIn('name=payment_method', _pane_markers(html, 'suscripcion-actividad'))

    def test_subscription_update_invalid_post_keeps_datos_tab_active(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('commercial:suscripcion_update', args=[self.sub.uuid]), {}
        )

        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertTrue(response.context['form'].errors)
        self._assert_datos_active(html, 'suscripcion')


class RowActionsDropdownTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _disable_maintenance_mode()
        cls.admin = _superuser('dropadmin')
        cls.provider = make_user('dropprovider', is_staff=True)
        cls.customer = natural_customer(username='dropcliente')
        cls.service = _service(cls.provider, 'DROP1')
        cls.requested_sub = _subscription(cls.customer, cls.service, 'requested')
        cls.pending_sub = _subscription(cls.customer, cls.service, 'pending')
        cls.invoice = _invoice(
            cls.customer,
            subscription=cls.pending_sub,
            number='DROP-INV-1',
            pdf='facturas/drop.pdf',
            pdf_status=Invoice.PdfStatus.READY,
            email_status=Invoice.EmailStatus.PENDING,
        )
        _item(cls.invoice, cls.pending_sub)

    def _assert_dropdown_contract(self, html):
        self.assertIn('data-bs-toggle="dropdown"', html)
        self.assertIn('ti-dots-vertical', html)
        self.assertIn('aria-label="Acciones"', html)
        self.assertIn('data-bs-popper-config=\'{"strategy":"fixed"}\'', html)
        self.assertIn('dropdown-menu dropdown-menu-end', html)

    def _all_menus(self, html):
        return re.findall(
            r'<div class="dropdown-menu dropdown-menu-end"'
            r'[\s\S]*?>\s*([\s\S]*?)</div>\s*</div>\s*</div>',
            html,
        )

    def _menu_content(self, html, occurrence=0):
        menus = self._all_menus(html)
        self.assertGreater(len(menus), occurrence)
        return menus[occurrence]

    def test_subscription_list_actions_are_in_dropdown(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse('commercial:suscripcion_list')).content.decode()

        self._assert_dropdown_contract(html)
        self.assertIn('d-flex flex-wrap justify-content-end gap-2', html)
        menus = self._all_menus(html)
        self.assertGreater(len(menus), 0)
        joined = '\n'.join(menus)
        self.assertIn('aria-label="Facturar"', joined)
        self.assertIn('aria-label="Editar"', joined)
        self.assertIn('aria-label="Anular suscripción"', joined)
        self.assertIn(
            reverse('commercial:suscripcion_update', args=[self.requested_sub.uuid]), joined
        )
        self.assertIn(
            reverse('commercial:suscripcion_update', args=[self.pending_sub.uuid]), joined
        )

    def test_invoice_list_actions_are_in_dropdown(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse('commercial:factura_list')).content.decode()

        self._assert_dropdown_contract(html)
        menu = self._menu_content(html)
        self.assertIn('aria-label="Descargar Factura"', menu)
        self.assertIn('aria-label="Ver Factura"', menu)
        self.assertIn('Reenviar correo', menu)
        self.assertIn('aria-label="Anular factura"', menu)
        self.assertIn(reverse('commercial:factura_download', args=[self.invoice.uuid]), menu)

    def test_invoice_payment_alert_stays_visible_outside_the_menu(self):
        sub = _subscription(self.customer, self.service, 'paid')
        invoice = _invoice(
            self.customer,
            subscription=sub,
            number='DROP-SIN-PDF',
            pdf_status=Invoice.PdfStatus.FAILED,
            pdf_error='sin Pango',
        )
        _item(invoice, sub)
        self.client.force_login(self.admin)
        html = self.client.get(reverse('commercial:factura_list')).content.decode()

        self.assertIn('Pagada sin PDF', html)
        self.assertLess(html.index('Pagada sin PDF'), html.index('aria-label="Acciones"'))

    def test_customer_list_actions_are_in_dropdown(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse('commercial:cliente_list')).content.decode()

        self._assert_dropdown_contract(html)
        menu = self._menu_content(html)
        self.assertIn('aria-label="Editar"', menu)
        self.assertIn('aria-label="Desactivar"', menu)
        self.assertIn('Desactivar cliente', menu)
        self.assertIn(reverse('commercial:cliente_update', args=[self.customer.uuid]), menu)

    def test_ajax_cells_keep_dropdown_markup_for_live_refresh(self):
        self.client.force_login(self.admin)

        sub_response = self.client.get(
            reverse('commercial:ajax_subscription_status'),
            {'uuids': f'{self.requested_sub.uuid},{self.pending_sub.uuid}'},
        )
        inv_response = self.client.get(
            reverse('commercial:ajax_invoice_status'), {'uuids': str(self.invoice.uuid)}
        )

        for payload in (sub_response.json(), inv_response.json()):
            for row in payload['rows']:
                self._assert_dropdown_contract(row['actions_html'])
                self.assertIn('aria-label="Acciones"', row['actions_html'])
