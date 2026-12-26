"""Contratos de UI de la fase 4 (componentes Tabler en core y dashboard)."""

import re
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import Permission, User
from django.template import Context, Template
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.models import (
    ActivityLog,
    ComplianceProcedure,
    Notification,
    SiteConfiguration,
    TaskExecutionLog,
)
from apps.core.utils import log_action


def _disable_maintenance():
    obj, _ = SiteConfiguration.objects.get_or_create(defaults={'maintenance_mode': False})
    if obj.maintenance_mode:
        obj.maintenance_mode = False
        obj.save()


def _superuser(username='ui_admin'):
    return User.objects.create_superuser(
        username,
        f'{username}@example.com',
        'pass',
        first_name='Ui',
        last_name='Admin',
    )


def _navbar_html(user):
    request = RequestFactory().get('/dashboard/')
    request.user = user
    template = Template(
        '{% load notification_tags %}{% notifications_navbar %}{% notifications_offcanvas %}'
    )
    return template.render(Context({'request': request}))


class ActivityLogTimelineTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _disable_maintenance()
        cls.admin = _superuser()
        log_action(cls.admin, cls.admin, 1, 'Alta de prueba UI')

    def setUp(self):
        self.client.force_login(self.admin)
        self.url = reverse('core:activity_log')

    def test_vista_por_defecto_sigue_siendo_tabla(self):
        response = self.client.get(self.url)
        html = response.content.decode()

        self.assertEqual(response.context['current_view'], 'table')
        self.assertIn('<table id="example"', html)
        self.assertNotIn('timeline-event', html)
        self.assertIn('activity-log-filters.js', html)

    def test_vista_timeline_renderiza_componente_y_datos(self):
        response = self.client.get(self.url, {'view': 'timeline'})
        html = response.content.decode()

        self.assertEqual(response.context['current_view'], 'timeline')
        self.assertIn('class="timeline"', html)
        self.assertIn('timeline-event', html)
        self.assertIn('Alta de prueba UI', html)
        self.assertIn('ti-circle-plus', html)
        self.assertNotIn('<table id="example"', html)

    def test_timeline_muestra_estado_vacio(self):
        ActivityLog.objects.all().delete()
        response = self.client.get(self.url, {'view': 'timeline'})
        html = response.content.decode()

        self.assertIn('empty empty-compact', html)
        self.assertIn('Sin registros', html)

    def test_selector_de_vista_conserva_filtros_activos(self):
        response = self.client.get(self.url, {'action_flag': '1', 'view': 'timeline'})
        html = response.content.decode()

        # El enlace a tabla conserva el filtro y quita la vista.
        self.assertIn('href="?action_flag=1"', html)
        # El enlace a timeline conserva el filtro activo.
        self.assertIn('href="?action_flag=1&amp;view=timeline"', html)
        # El formulario conserva la vista al filtrar dentro de la línea de tiempo.
        self.assertIn('name="view" value="timeline"', html)

    def test_partial_siempre_devuelve_la_tabla(self):
        response = self.client.get(self.url, {'partial': '1', 'view': 'timeline'})
        html = response.content.decode()

        self.assertTemplateUsed(response, 'pages/core/activity_log_table.html')
        self.assertIn('<table>', html)
        self.assertNotIn('timeline-event', html)


class ActivityLogFiltersOffcanvasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _disable_maintenance()
        cls.admin = _superuser()

    def setUp(self):
        self.client.force_login(self.admin)
        self.url = reverse('core:activity_log')

    def test_filtros_en_offcanvas_responsive(self):
        html = self.client.get(self.url).content.decode()

        self.assertIn('offcanvas-lg offcanvas-start', html)
        self.assertIn('id="activity-log-filters-panel"', html)
        self.assertIn('aria-labelledby="activity-log-filters-title"', html)
        self.assertIn('id="activity-log-filters-title"', html)
        self.assertIn('data-bs-toggle="offcanvas"', html)
        self.assertIn('data-bs-target="#activity-log-filters-panel"', html)
        self.assertIn('id="activity-log-filters"', html)
        self.assertRegex(
            html,
            r'<div class="d-lg-none[^"]*">\s*<button[^>]*data-bs-toggle="offcanvas"',
        )

    def test_formulario_conserva_campos_y_limpiar(self):
        html = self.client.get(self.url).content.decode()

        for field_id in (
            'filter-user',
            'filter-action',
            'filter-date-from',
            'filter-date-to',
        ):
            self.assertIn(f'id="{field_id}"', html)
        self.assertIn('id="activity-log-clear"', html)


class ActivityLogFiltersUrlTests(SimpleTestCase):
    def test_js_refleja_filtros_en_la_url_y_restaura_en_popstate(self):
        js = (Path(settings.BASE_DIR) / 'static/dist/js/activity-log-filters.js').read_text(
            encoding='utf-8'
        )

        self.assertIn('history.pushState', js)
        self.assertIn("'popstate'", js)
        self.assertIn('syncFormFromParams', js)
        self.assertIn("key === 'partial'", js)
        self.assertIn('buildUrl(params)', js)


class DashboardHeaderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _disable_maintenance()
        cls.admin = _superuser()

    def setUp(self):
        self.client.force_login(self.admin)

    def test_hub_muestra_dashboard_como_titulo_sin_migaja(self):
        staff = User.objects.create_user(
            'hub_staff',
            'hub_staff@example.com',
            'pass',
            first_name='Hub',
            last_name='Staff',
            is_staff=True,
        )
        self.client.force_login(staff)
        response = self.client.get(reverse('dashboard:index'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Ruta de navegación')
        self.assertNotContains(response, 'page-pretitle')
        self.assertContains(response, '<h2 class="page-title">Dashboard</h2>', html=True)

    def test_pagina_del_panel_muestra_pretitle_y_titulo_actual(self):
        response = self.client.get(reverse('core:activity_log'))
        html = response.content.decode()

        self.assertNotIn('Ruta de navegación', html)
        self.assertNotIn('breadcrumb', html)
        self.assertNotIn('>Inicio</a>', html)
        self.assertContains(response, '<div class="page-pretitle">Sistema</div>', html=True)
        self.assertContains(response, '<h2 class="page-title">Auditoría</h2>', html=True)

    def test_dashboard_sistema_muestra_pretitle_y_pagina_actual(self):
        response = self.client.get(reverse('dashboard:sistema'))
        html = response.content.decode()

        self.assertNotIn('Ruta de navegación', html)
        self.assertContains(response, '<div class="page-pretitle">Dashboard</div>', html=True)
        self.assertContains(response, '<h2 class="page-title">Sistema</h2>', html=True)

    def test_layout_y_paginas_del_panel_ya_no_incluyen_migajas(self):
        base = Path(settings.BASE_DIR)
        layout = (base / 'templates/layouts/dashboard.html').read_text(encoding='utf-8')
        self.assertNotIn('includes/dashboard/breadcrumbs.html', layout)
        self.assertFalse((base / 'templates/includes/dashboard/breadcrumbs.html').exists())

        dashboard_templates = list((base / 'apps/dashboard/templates').rglob('*.html'))
        dashboard_templates.append(
            base / 'apps/user_auth/templates/pages/user_auth/profile/profile.html'
        )
        for path in dashboard_templates:
            source = path.read_text(encoding='utf-8')
            with self.subTest(template=str(path.relative_to(base))):
                self.assertNotIn('includes/dashboard/breadcrumbs.html', source)


class SiteConfigurationTabsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _disable_maintenance()
        cls.admin = _superuser()

    def setUp(self):
        self.client.force_login(self.admin)
        self.url = reverse('core:site_configuration')

    def test_tabs_con_accesibilidad_y_primera_activa(self):
        response = self.client.get(self.url)
        html = response.content.decode()

        self.assertIn('nav nav-tabs', html)
        self.assertIn('role="tablist"', html)
        self.assertIn('id="site-tab-theme"', html)
        self.assertIn('aria-selected="true"', html)
        self.assertIn('role="tab"', html)
        self.assertIn('aria-controls="site-tab-panel-theme"', html)
        self.assertIn('id="site-tab-panel-theme"', html)
        self.assertIn('role="tabpanel"', html)
        self.assertIn('aria-labelledby="site-tab-theme"', html)
        self.assertIn('tab-pane show active', html)
        # Las cuatro pestañas están para el superusuario.
        for panel in ('theme', 'identity', 'schedule', 'maintenance'):
            self.assertIn(f'id="site-tab-panel-{panel}"', html)

    def test_formulario_conserva_estructura_y_campos(self):
        response = self.client.get(self.url)
        html = response.content.decode()

        self.assertIn('enctype="multipart/form-data"', html)
        self.assertIn('novalidate', html)
        for field_id in (
            'id_primary_color',
            'id_theme_base',
            'id_theme_font',
            'id_theme_radius',
            'id_brand_logo',
            'id_favicon',
            'id="maintenance_mode"',
        ):
            self.assertIn(field_id, html)

    def test_mantenimiento_solo_para_superusuario(self):
        user = User.objects.create_user(
            'site_editor',
            'site_editor@example.com',
            'pass',
            first_name='Site',
            last_name='Editor',
            is_staff=True,
        )
        perm = Permission.objects.get(
            content_type__app_label='core', codename='change_siteconfiguration'
        )
        user.user_permissions.add(perm)
        self.client.force_login(user)

        html = self.client.get(self.url).content.decode()

        self.assertIn('id="site-tab-panel-theme"', html)
        self.assertIn('id="site-tab-panel-identity"', html)
        self.assertIn('id="site-tab-panel-schedule"', html)
        self.assertNotIn('site-tab-maintenance', html)
        self.assertNotIn('site-tab-panel-maintenance', html)


class LegalAccordionTests(TestCase):
    def test_procedimiento_usa_acordeon_con_segundo_item_colapsado(self):
        procedure, _ = ComplianceProcedure.objects.get_or_create(
            procedure_type=ComplianceProcedure.ProcedureType.BACKUP_RESTORE,
            defaults={'title': 'Respaldo', 'body': 'Detalle'},
        )
        procedure.title = 'Respaldo y restauración'
        procedure.body = 'Detalle del respaldo'
        procedure.is_published = True
        procedure.save()

        response = self.client.get(reverse('home:institution_backup_restore'))
        html = response.content.decode()

        self.assertIn('class="accordion"', html)
        self.assertIn('accordion-button', html)
        self.assertIn('aria-expanded="true"', html)
        self.assertIn('collapse show', html)
        self.assertIn('Respaldo y restauración', html)
        self.assertIn('Detalle del respaldo', html)
        self.assertIn('Solicitar información adicional', html)
        self.assertIn('aria-expanded="false"', html)
        self.assertIn(reverse('home:institution_public_information'), html)

    def test_indice_legal_se_envuelve_en_acordeon_abierto(self):
        for name in ('home:institution_privacy_policy', 'home:institution_cookie_policy'):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                html = response.content.decode()

                self.assertIn('institution-toc-accordion', html)
                self.assertIn('institution-toc institution-toc--rail', html)
                self.assertIn('aria-label="En esta página"', html)
                self.assertIn('collapse show', html)
                self.assertIn('aria-expanded="true"', html)
                anchors = re.findall(r'href="#([^"]+)"', html)
                self.assertGreaterEqual(len(anchors), 7)
                for anchor in anchors:
                    self.assertIn(f'id="{anchor}"', html)

    def test_css_ajusta_el_acordeon_al_tema_institucional(self):
        css = (Path(settings.BASE_DIR) / 'static/dist/css/institution-pages.css').read_text(
            encoding='utf-8'
        )

        self.assertIn('.section-institutional .accordion-item', css)
        self.assertIn('.section-institutional .accordion-button', css)
        self.assertIn(
            '[data-bs-theme="light"] .section-institutional .accordion-button::after', css
        )


class NotificationsOffcanvasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _disable_maintenance()
        cls.admin = _superuser()

    def test_campana_abre_offcanvas_derecho(self):
        Notification.objects.create(
            recipient=self.admin,
            severity='error',
            source='test',
            title='Aviso visible',
            dedupe_key='ui-admin:visible',
        )
        html = _navbar_html(self.admin)

        self.assertIn('offcanvas offcanvas-end', html)
        self.assertIn('id="notifications-offcanvas"', html)
        self.assertIn('aria-labelledby="notifications-offcanvas-title"', html)
        self.assertIn('id="notifications-offcanvas-title"', html)
        self.assertIn('data-bs-toggle="offcanvas"', html)
        self.assertIn('data-bs-target="#notifications-offcanvas"', html)
        self.assertIn('id="notifications-navbar"', html)
        self.assertIn('id="notifications-navbar-badge"', html)
        self.assertIn('Aviso visible', html)
        self.assertIn('Ver todas', html)
        self.assertNotIn('dropdown-menu', html)
        self.assertNotIn('Avisos', html)

    def test_offcanvas_sin_avisos_muestra_estado_vacio(self):
        html = _navbar_html(self.admin)

        self.assertIn('Sin notificaciones', html)
        self.assertIn('empty empty-compact', html)


class TaskTimelineTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _disable_maintenance()
        cls.admin = _superuser()
        cls.url = reverse('dashboard:tasks')

    def setUp(self):
        self.client.force_login(self.admin)

    def test_vista_por_defecto_sigue_siendo_tabla(self):
        response = self.client.get(self.url)
        html = response.content.decode()

        self.assertEqual(response.context['current_view'], 'table')
        self.assertIn('id="tasks-table"', html)
        self.assertIn('tasks-monitor.js', html)
        self.assertNotIn('timeline-event', html)

    def test_timeline_lista_ejecuciones_con_estado_y_acciones(self):
        execution = TaskExecutionLog.objects.create(
            task_id='timeline-err',
            task_name='generate_invoice_pdf_and_email_task',
            status=TaskExecutionLog.STATUS_ERROR,
            enqueued_at=timezone.now() - timedelta(minutes=3),
            traceback='Traceback (most recent call last): ...',
            func_name='apps.core.tasks.generate_invoice_pdf_and_email_task',
            func_args='{"args": []}',
            args_repr='args=()',
        )
        TaskExecutionLog.objects.create(
            task_id='timeline-ok',
            task_name='send_email_task',
            status=TaskExecutionLog.STATUS_SUCCESS,
        )

        response = self.client.get(self.url, {'view': 'timeline'})
        html = response.content.decode()

        self.assertEqual(response.context['current_view'], 'timeline')
        self.assertTemplateUsed(response, 'pages/dashboard/tasks_timeline.html')
        self.assertIn('class="timeline"', html)
        self.assertIn('timeline-event', html)
        self.assertIn('generate_invoice_pdf_and_email_task', html)
        self.assertIn('ti-alert-triangle', html)
        self.assertIn('bg-danger-lt', html)
        self.assertIn(f'data-bs-target="#tb-{execution.uuid}"', html)
        self.assertIn(f'form="retry-{execution.uuid}"', html)
        self.assertIn(f'id="retry-{execution.uuid}"', html)
        self.assertIn('data-action="eliminar"', html)
        self.assertIn('Sistema', html)
        self.assertIn('Sin registrar', html)
        self.assertIn('Argumentos', html)
        self.assertNotIn('id="tasks-table"', html)

    def test_timeline_muestra_estado_vacio(self):
        TaskExecutionLog.objects.all().delete()

        response = self.client.get(self.url, {'view': 'timeline'})
        html = response.content.decode()
        self.assertIn('empty empty-compact', html)
        self.assertIn('Sin tareas', html)
        self.assertIn('No hay tareas registradas.', html)

        response = self.client.get(self.url, {'view': 'timeline', 'status': 'ERROR'})
        html = response.content.decode()
        self.assertIn('No hay tareas que coincidan con el filtro.', html)

    def test_enlaces_conservan_estado_y_vista(self):
        response = self.client.get(self.url, {'status': 'ERROR', 'view': 'timeline'})
        html = response.content.decode()

        self.assertIn('href="?status=ERROR"', html)
        self.assertIn('href="?status=ERROR&amp;view=timeline"', html)

    def test_partial_siempre_devuelve_la_tabla(self):
        TaskExecutionLog.objects.create(
            task_id='partial-timeline',
            task_name='send_email_task',
            status=TaskExecutionLog.STATUS_SUCCESS,
        )

        response = self.client.get(self.url, {'partial': '1', 'view': 'timeline'})

        self.assertTemplateUsed(response, 'pages/dashboard/tasks_table.html')
        self.assertIn('id="tasks-table"', response.content.decode())
