"""Contract tests for the shared empty-state UI component (Fase 3b)."""

import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.urls import reverse


class EmptyStateComponentTests(SimpleTestCase):
    def test_component_renders_tabler_empty_structure(self):
        html = render_to_string(
            'includes/empty_state.html',
            {
                'icon': 'cloud-off',
                'title': 'Sin pronóstico',
                'message': 'No hay pronósticos disponibles.',
                'action_url': '/servicios/',
                'action_label': 'Ver servicios',
                'compact': True,
            },
        )
        self.assertIn('class="empty empty-compact"', html)
        self.assertIn('empty-icon', html)
        self.assertIn('ti-cloud-off', html)
        self.assertIn('<p class="empty-title">Sin pronóstico</p>', html)
        self.assertIn('No hay pronósticos disponibles.', html)
        self.assertIn('href="/servicios/"', html)
        self.assertIn('>Ver servicios<', html)

    def test_component_defaults_and_image_variant(self):
        html = render_to_string('includes/empty_state.html', {})
        self.assertIn('class="empty"', html)
        self.assertIn('ti-database-off', html)
        self.assertIn('<p class="empty-title">No hay datos</p>', html)

        html = render_to_string(
            'includes/empty_state.html',
            {
                'image': 'dist/img/webp/boy-refresh.webp',
                'title': 'Sin publicaciones',
                'message': 'Nada por aquí.',
            },
        )
        self.assertIn('empty-img', html)
        self.assertNotIn('empty-icon', html)
        self.assertIn('alt=""', html)
        self.assertNotIn('alt="No hay publicaciones"', html)

    def test_component_icon_is_decorative(self):
        html = render_to_string('includes/empty_state.html', {})
        icon = re.search(r'<i class="icon[^"]*"[^>]*>', html).group(0)
        self.assertIn('aria-hidden="true"', icon)


class EmptyStateTemplateContractTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.base = Path(settings.BASE_DIR)

    def _templates(self):
        roots = (self.base / 'templates', *(self.base / 'apps').glob('*/templates'))
        return [
            path for root in roots for path in root.rglob('*.html') if 'emails/' not in str(path)
        ]

    def test_old_ad_hoc_partial_is_gone(self):
        self.assertFalse((self.base / 'templates/includes/home/empty_state.html').exists())
        offenders = [
            str(path.relative_to(self.base))
            for path in self._templates()
            if 'includes/home/empty_state.html' in path.read_text(encoding='utf-8')
        ]
        self.assertEqual(offenders, [])

    def test_public_empty_pages_use_the_component(self):
        offenders = [
            str(path.relative_to(self.base))
            for path in self._templates()
            if 'Nada que mostrar...' in path.read_text(encoding='utf-8')
        ]
        self.assertEqual(offenders, [])

    def test_data_tables_empties_render_through_the_component(self):
        source = (self.base / 'templates/layouts/list.html').read_text(encoding='utf-8')
        self.assertIn("include 'includes/empty_state.html'", source)
        self.assertIn('id="{{ list_id|default:\'example\' }}-empty"', source)
        for attr in ('data-empty-title', 'data-empty-icon', 'data-empty-message'):
            self.assertIn(attr, source)
        self.assertIn('cfg.language.emptyTable = emptyNode.outerHTML;', source)

    def test_compact_variant_is_defined_in_theme_css(self):
        css = (self.base / 'static/dist/css/theme.css').read_text(encoding='utf-8')
        self.assertIn('.empty.empty-compact', css)
        self.assertIn('.empty-compact .empty-icon', css)
        self.assertIn('.empty-compact .empty-title', css)


class RenderedEmptyStateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_superuser(
            'su_empty',
            'su_empty@example.com',
            'pass',
            first_name='Su',
            last_name='Empty',
        )

    def test_dashboard_notifications_empty_uses_component(self):
        self.client.force_login(self.superuser)
        response = self.client.get(reverse('dashboard:notifications'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('class="empty empty-compact"', html)
        self.assertIn('Sin notificaciones', html)
        self.assertIn('No hay notificaciones.', html)

    def test_public_services_empty_uses_component(self):
        response = self.client.get(reverse('home:services_public'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('class="empty"', html)
        self.assertIn('Sin servicios', html)
        self.assertIn('No se han encontrado servicios para mostrar en este momento.', html)
