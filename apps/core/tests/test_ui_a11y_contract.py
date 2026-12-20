"""Accessibility contract tests for templates and base UI controls."""

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.urls import reverse


def _template_paths():
    base = Path(settings.BASE_DIR)
    roots = (base / 'templates', *(base / 'apps').glob('*/templates'))
    return [path for root in roots for path in root.rglob('*.html') if 'emails/' not in str(path)]


class TemplateA11yContractTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.base = Path(settings.BASE_DIR)
        cls.templates = _template_paths()

    def test_form_labels_associate_their_controls(self):
        offenders = []
        for path in self.templates:
            source = path.read_text(encoding='utf-8')
            for match in re.finditer(r'<label\b([^>]*)>(.*?)</label>', source, re.S):
                attrs = match.group(1)
                if 'for=' in attrs:
                    continue
                if any(token in attrs for token in ('dropzone', 'form-check', 'form-selectgroup')):
                    continue
                if 'form-label' not in attrs:
                    continue
                after = source[match.end() : match.end() + 400]
                control = re.search(r'<(input|select|textarea)\b', after)
                if not control:
                    continue
                before = after[: control.start()]
                if '<table' in before or 'form-control-plaintext' in before:
                    continue
                offenders.append(
                    f'{path.relative_to(self.base)}: {" ".join(match.group(2).split())[:50]}'
                )
        self.assertEqual(offenders, [])

    def test_table_headers_are_scoped(self):
        offenders = []
        for path in self.templates:
            source = path.read_text(encoding='utf-8')
            for match in re.finditer(r'<th\b[^>]*>', source):
                if 'scope=' not in match.group(0):
                    offenders.append(f'{path.relative_to(self.base)}: {match.group(0)}')
        self.assertEqual(offenders, [])

    def test_decorative_icons_are_hidden_from_assistive_tech(self):
        offenders = []
        for path in self.templates:
            source = path.read_text(encoding='utf-8')
            for match in re.finditer(r'<i\b[^>]*class="[^"]*\bicon\b[^"]*"[^>]*>', source):
                if 'aria-hidden' not in match.group(0):
                    offenders.append(f'{path.relative_to(self.base)}: {match.group(0)}')
        self.assertEqual(offenders, [])

    def test_icon_only_controls_have_accessible_names(self):
        offenders = []
        for path in self.templates:
            source = path.read_text(encoding='utf-8')
            for match in re.finditer(r'<(a|button)\b([^>]*)>(.*?)</\1>', source, flags=re.S):
                attrs, body = match.group(2), match.group(3)
                if 'aria-label' in attrs or 'aria-labelledby' in attrs:
                    continue
                text = re.sub(r'\{#.*?#\}', '', body, flags=re.S)
                text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
                text = re.sub(r'<[^>]+>', '', text).strip()
                if text:
                    continue
                if not re.search(r'<(i|svg)\b', body):
                    continue
                offenders.append(
                    f'{path.relative_to(self.base)}: {" ".join(match.group(0).split())[:80]}'
                )
        self.assertEqual(offenders, [])

    def test_modals_have_accessible_names(self):
        offenders = []
        for path in self.templates:
            source = path.read_text(encoding='utf-8')
            for match in re.finditer(r'<div\b([^>]*\bclass="[^"]*"[^>]*)>', source):
                class_match = re.search(r'class="([^"]*)"', match.group(1))
                classes = class_match.group(1).split() if class_match else []
                if 'modal' not in classes:
                    continue
                tag = match.group(0)
                if 'aria-labelledby' in tag or 'aria-label' in tag:
                    continue
                offenders.append(f'{path.relative_to(self.base)}: {tag[:90]}')
        self.assertEqual(offenders, [])

    def test_skip_link_is_present_in_base_layouts(self):
        skip = 'href="#main-content"'
        for relative in ('templates/layouts/base.html', 'templates/layouts/base-auth.html'):
            source = (self.base / relative).read_text(encoding='utf-8')
            with self.subTest(layout=relative):
                self.assertIn(skip, source)
        for relative in (
            'templates/layouts/dashboard.html',
            'templates/layouts/home.html',
            'templates/layouts/landing.html',
        ):
            source = (self.base / relative).read_text(encoding='utf-8')
            with self.subTest(layout=relative):
                self.assertIn('id="main-content"', source)

    def test_delete_modal_is_unified(self):
        modal = (self.base / 'templates/includes/dashboard/modal_delete.html').read_text(
            encoding='utf-8'
        )
        for marker in (
            'id="modalTitle"',
            'id="modalBody"',
            'id="confirmDeleteBtn"',
            'id="deleteForm"',
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, modal)

        dynamic_lists = (
            'apps/commercial/templates/pages/commercial/customer/list.html',
            'apps/commercial/templates/pages/commercial/certificate/list.html',
            'apps/commercial/templates/pages/commercial/service/list.html',
            'apps/legal/templates/pages/legal/contract/list.html',
        )
        for relative in dynamic_lists:
            source = (self.base / relative).read_text(encoding='utf-8')
            with self.subTest(list=relative):
                self.assertIn("include 'includes/dashboard/modal_delete.html'", source)
                self.assertNotIn('id="confirmDeleteModal"', source)

        static_includes = sum(
            "include 'includes/dashboard/modal_delete.html'" in path.read_text(encoding='utf-8')
            for path in self.templates
        )
        self.assertGreaterEqual(static_includes, 20)

    def test_templates_do_not_use_blocking_alert(self):
        offenders = [
            str(path.relative_to(self.base))
            for path in self.templates
            if re.search(r'\balert\(', path.read_text(encoding='utf-8'))
        ]
        self.assertEqual(offenders, [])

    def test_focus_visible_rules_exist(self):
        css = (self.base / 'static/dist/css/theme.css').read_text(encoding='utf-8')
        for selector in (
            'a:focus-visible',
            'button:focus-visible',
            '.form-control:focus-visible',
            '.form-select:focus-visible',
        ):
            with self.subTest(selector=selector):
                self.assertIn(selector, css)

    def test_toast_feedback_has_text_and_accessible_icons(self):
        source = (self.base / 'static/dist/js/utils.js').read_text(encoding='utf-8')
        self.assertIn('role="alert"', source)
        for title in ('Éxito', 'Advertencia', 'Información', 'Error'):
            self.assertIn(title, source)
        for icon in re.finditer(r'<i class="icon ti [^"]*"[^>]*>', source):
            self.assertIn('aria-hidden="true"', icon.group(0))
        self.assertIn('aria-label="Cerrar"', source)


class RenderedA11yContractTests(TestCase):
    def test_public_and_auth_pages_expose_skip_target(self):
        for url_name in ('home:index', 'user_auth:login'):
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                html = response.content.decode()
                self.assertContains(response, 'href="#main-content"', status_code=200)
                self.assertIn('id="main-content"', html)
