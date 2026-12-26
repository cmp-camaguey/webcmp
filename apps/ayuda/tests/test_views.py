from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.ayuda import roles
from apps.commercial.tests.factories import make_user, natural_customer
from apps.user_auth.roles import group_name, role_permissions

AYUDA_TEMPLATES = Path(settings.BASE_DIR) / 'apps/ayuda/templates/pages/ayuda'

PUBLIC_PAGES = (
    ('ayuda:index', 'pages/ayuda/index.html'),
    ('ayuda:comenzando', 'pages/ayuda/comenzando.html'),
    ('ayuda:portal', 'pages/ayuda/portal.html'),
    ('ayuda:servicios', 'pages/ayuda/servicios.html'),
    ('ayuda:cliente', 'pages/ayuda/cliente.html'),
    ('ayuda:preguntas', 'pages/ayuda/preguntas.html'),
)

# Qué grupo de módulo abre cada guía de área.
ROLE_GROUP_MAP = {
    'meteorologia': ('Meteorologia', 'Ver'),
    'comercial': ('Comercial', 'Ver'),
    'publicaciones': ('Publicaciones', 'Ver'),
    'legal': ('Legal', 'Ver'),
    'configuracion': ('Configuracion', 'Ver'),
    'usuarios': ('Usuarios', 'Ver'),
    'sistema': ('Configuracion', 'Ver'),
}


def grant_module(user, module, level='Ver'):
    """Asigna al usuario el grupo de rol del módulo con sus permisos del nivel."""
    group, _ = Group.objects.get_or_create(name=group_name(module, level))
    permission_map = {
        (permission.content_type.app_label, permission.codename): permission
        for permission in Permission.objects.select_related('content_type')
    }
    selected = [
        permission_map[key] for key in role_permissions(module, level) if key in permission_map
    ]
    group.permissions.set(selected)
    user.groups.add(group)
    return user


def role_user(username, module, level='Ver'):
    return grant_module(make_user(username, is_staff=True), module, level)


class AyudaPublicaViewsTest(TestCase):
    """La ayuda pública responde sin sesión y no mezcla contenido del panel."""

    def test_paginas_publicas(self):
        for url_name, template in PUBLIC_PAGES:
            with self.subTest(page=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, template)
                self.assertNotContains(response, reverse('ayuda:panel'))

    def test_plantillas_no_duplican_el_contenedor(self):
        # Los layouts ya envuelven el contenido en .container-xl; abrir otro
        # desalinea la página respecto del resto del sitio.
        for template in sorted(AYUDA_TEMPLATES.glob('*.html')):
            with self.subTest(template=template.name):
                content = template.read_text(encoding='utf-8')
                self.assertNotIn('container-xl', content)

    def test_visitante_ve_la_guia_publica_del_visitante(self):
        response = self.client.get(reverse('ayuda:index'))
        self.assertEqual(response.context['viewer_role'], 'visitante')
        self.assertFalse(response.context['viewer_is_client'])
        self.assertContains(response, '¿Primera vez en el portal?')
        self.assertNotContains(response, 'Estás en la guía de cliente.')
        self.assertContains(response, reverse('ayuda:cliente'))

    def test_cliente_ve_la_guia_de_cliente(self):
        customer = natural_customer(username='clienteayuda')
        self.client.force_login(customer.user)
        response = self.client.get(reverse('ayuda:index'))
        self.assertEqual(response.context['viewer_role'], 'cliente')
        self.assertTrue(response.context['viewer_is_client'])
        self.assertContains(response, 'Estás en la guía de cliente.')
        self.assertNotContains(response, '¿Primera vez en el portal?')

    def test_guia_de_cliente_es_publica(self):
        response = self.client.get(reverse('ayuda:cliente'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('home:services_commercial'))


class AyudaPanelAccessTest(TestCase):
    """La ayuda del panel es solo para trabajadores con cuenta staff."""

    url = reverse('ayuda:panel')

    def test_anonimo_redirige_al_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('user_auth:login'), response.url)

    def test_cliente_recibe_403(self):
        customer = natural_customer(username='clientepanel')
        self.client.force_login(customer.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_staff_sin_roles_ve_el_panel_sin_guias(self):
        staff = make_user('trabajadorsinroles', is_staff=True)
        self.client.force_login(staff)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'pages/ayuda/panel.html')
        self.assertEqual(response.context['role_cards'], [])
        self.assertContains(response, 'Sin roles asignados')

    def test_staff_con_un_modulo_solo_ve_su_guia(self):
        staff = role_user('trabajadorcomercial', 'Comercial', 'Ver')
        self.client.force_login(staff)
        response = self.client.get(self.url)
        cards = response.context['role_cards']
        self.assertEqual([card['key'] for card in cards], ['comercial'])
        self.assertEqual(cards[0]['level'], 'Ver')
        self.assertEqual(
            response.context['access_summary']['module_grants'],
            [{'module': 'Comercial', 'level': 'Ver'}],
        )
        self.assertContains(response, reverse('ayuda:panel_rol', args=['comercial']))
        self.assertNotContains(response, reverse('ayuda:panel_rol', args=['meteorologia']))

    def test_superusuario_ve_todas_las_guias(self):
        admin = make_user('adminayuda', is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        response = self.client.get(self.url)
        keys = [card['key'] for card in response.context['role_cards']]
        self.assertEqual(keys, list(roles.ROLE_ORDER))
        self.assertTrue(response.context['access_summary']['is_admin'])
        self.assertContains(response, 'Acceso total')


class AyudaPanelRolViewsTest(TestCase):
    """Cada guía de área exige staff y acceso al área correspondiente."""

    def _url(self, role_key):
        return reverse('ayuda:panel_rol', args=[role_key])

    def test_anonimo_redirige_al_login_en_todas_las_guias(self):
        for role_key in roles.ROLES:
            with self.subTest(role=role_key):
                response = self.client.get(self._url(role_key))
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse('user_auth:login'), response.url)

    def test_cliente_recibe_403_en_todas_las_guias(self):
        customer = natural_customer(username='clienteroles')
        self.client.force_login(customer.user)
        for role_key in roles.ROLES:
            with self.subTest(role=role_key):
                self.assertEqual(self.client.get(self._url(role_key)).status_code, 403)

    def test_staff_sin_permisos_recibe_403(self):
        staff = make_user('staffsinpermisos', is_staff=True)
        self.client.force_login(staff)
        for role_key in roles.ROLES:
            with self.subTest(role=role_key):
                self.assertEqual(self.client.get(self._url(role_key)).status_code, 403)

    def test_rol_desconocido_responde_404(self):
        admin = make_user('admin404', is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        response = self.client.get(self._url('inexistente'))
        self.assertEqual(response.status_code, 404)

    def test_superusuario_abre_todas_las_guias(self):
        admin = make_user('adminroles', is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        for role_key in roles.ROLES:
            with self.subTest(role=role_key):
                response = self.client.get(self._url(role_key))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, f'pages/ayuda/panel_{role_key}.html')
                self.assertEqual(response.context['role_level'], 'Acceso total')

    def test_cada_grupo_de_modulo_abre_su_guia(self):
        for index, (role_key, (module, level)) in enumerate(ROLE_GROUP_MAP.items()):
            with self.subTest(role=role_key):
                staff = role_user(f'staffrol{index}', module, level)
                self.client.force_login(staff)
                response = self.client.get(self._url(role_key))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context['role_level'], level)

    def test_permiso_directo_abre_la_guia_de_meteorologia(self):
        staff = make_user('staffdirecto', is_staff=True)
        permission = Permission.objects.get(
            content_type__app_label='meteo', codename='view_forecast'
        )
        staff.user_permissions.add(permission)
        self.client.force_login(staff)
        response = self.client.get(self._url('meteorologia'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['role_level'], 'Permiso directo')

    def test_rol_de_estacion_abre_la_guia_de_meteorologia(self):
        staff = make_user('staffestacion', is_staff=True)
        group, _ = Group.objects.get_or_create(name='Estacion 12345 - Observador')
        staff.groups.add(group)
        self.client.force_login(staff)
        response = self.client.get(self._url('meteorologia'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['role_level'], 'Rol de estación')
        self.assertContains(response, reverse('meteo:observacion_list'))
        self.assertNotContains(response, reverse('dashboard:meteorologia'))
        summary = response.context['role_cards']  # la guía usa el mismo resolvedor
        self.assertTrue(summary)

    def test_solo_se_ofrecen_las_guias_con_acceso(self):
        staff = role_user('staffsololectura', 'Comercial', 'Ver')
        cards = roles.role_cards(staff)
        self.assertEqual([card['key'] for card in cards], ['comercial'])

    def test_guia_de_publicaciones_gatea_crear_segun_permiso(self):
        staff = role_user('staffpublicaver', 'Publicaciones', 'Ver')
        self.client.force_login(staff)
        response = self.client.get(self._url('publicaciones'))
        self.assertContains(response, reverse('publications:list'))
        self.assertNotContains(response, reverse('publications:create'))

        admin = make_user('adminpublica', is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        response = self.client.get(self._url('publicaciones'))
        self.assertContains(response, reverse('publications:create'))

    def test_guia_de_configuracion_gatea_edicion_segun_permiso(self):
        staff = role_user('staffconfigver', 'Configuracion', 'Ver')
        self.client.force_login(staff)
        response = self.client.get(self._url('configuracion'))
        self.assertContains(response, reverse('core:email_recipient_list'))
        self.assertNotContains(response, reverse('core:site_configuration'))
        self.assertNotContains(response, reverse('core:company_settings'))

    def test_guia_de_usuarios_gatea_alta_segun_alcance(self):
        staff = role_user('staffusuariosver', 'Usuarios', 'Ver')
        self.client.force_login(staff)
        response = self.client.get(self._url('usuarios'))
        self.assertContains(response, reverse('user_auth:users_list'))
        self.assertNotContains(response, reverse('user_auth:user_create'))

        admin = make_user('adminusuarios', is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        response = self.client.get(self._url('usuarios'))
        self.assertContains(response, reverse('user_auth:user_create'))


class AyudaMenuTest(TestCase):
    """Cada menú enlaza a la ayuda de su audiencia."""

    def _render_menu(self, user):
        request = RequestFactory().get('/dashboard/')
        request.user = user
        return render_to_string(
            'includes/dashboard/menu/_ayuda.html',
            {'request': request, 'segment': ''},
        )

    def test_menu_dashboard_staff_enlaza_al_panel(self):
        staff = make_user('staffmenu', is_staff=True)
        html = self._render_menu(staff)
        self.assertIn(reverse('ayuda:panel'), html)
        self.assertNotIn(f'href="{reverse("ayuda:index")}"', html)

    def test_menu_dashboard_cliente_enlaza_a_la_guia_de_cliente(self):
        customer = natural_customer(username='clientemenu')
        html = self._render_menu(customer.user)
        self.assertIn(reverse('ayuda:cliente'), html)
        self.assertNotIn(f'href="{reverse("ayuda:panel")}"', html)

    def test_menu_dashboard_usuario_sin_cliente_enlaza_a_la_ayuda_publica(self):
        user = make_user('usuariomenu')
        html = self._render_menu(user)
        self.assertIn(reverse('ayuda:index'), html)
        self.assertNotIn(f'href="{reverse("ayuda:panel")}"', html)
