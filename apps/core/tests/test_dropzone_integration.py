"""Contratos de la integracion de Dropzone (Tabler) en campos de imagen y PDF."""

from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

BASE_DIR = Path(settings.BASE_DIR)


class DropzoneAssetContractTests(SimpleTestCase):
    def test_native_assets_replace_custom_port(self):
        self.assertFalse((BASE_DIR / 'static/dist/js/file-dropzone.js').exists())
        self.assertFalse((BASE_DIR / 'static/dist/css/dropzone.css').exists())
        self.assertFalse((BASE_DIR / 'static/dist/libs/dropzone').exists())
        self.assertTrue((BASE_DIR / 'static/dist/js/tabler.min.js').is_file())
        self.assertTrue((BASE_DIR / 'static/dist/css/tabler.min.css').is_file())

    def test_layout_does_not_load_dropzone_port(self):
        head = (BASE_DIR / 'templates/includes/base/head.html').read_text(encoding='utf-8')
        scripts = (BASE_DIR / 'templates/includes/base/scripts.html').read_text(encoding='utf-8')
        self.assertNotIn('dist/css/dropzone.css', head)
        self.assertNotIn('dist/js/file-dropzone.js', scripts)
        self.assertNotIn('libs/dropzone/', head)
        self.assertNotIn('libs/dropzone/', scripts)

    def test_native_bundle_provides_dropzone_component(self):
        source = (BASE_DIR / 'static/dist/js/tabler.min.js').read_text(encoding='utf-8')
        for token in [
            '[data-bs-toggle="dropzone"]',
            'DataTransfer',
            'dropzone-dragover',
            'dropzone-list',
            'dropzone-item',
            'file-icon file-icon-sm',
            'Dropzone',
        ]:
            self.assertIn(token, source)

    def test_native_styles_define_dropzone_and_file_icon(self):
        source = (BASE_DIR / 'static/dist/css/tabler.min.css').read_text(encoding='utf-8')
        for token in [
            '.dropzone-area',
            '.dropzone-input',
            '.dropzone-item',
            '.dropzone-dragover',
            '.file-icon',
        ]:
            self.assertIn(token, source)

    def test_theme_css_keeps_invalid_dropzone_border(self):
        source = (BASE_DIR / 'static/dist/css/theme.css').read_text(encoding='utf-8')
        self.assertIn('.dropzone.is-invalid', source)


class DropzoneTemplatesContractTests(SimpleTestCase):
    def test_pdf_avatar_partial_removed(self):
        self.assertFalse((BASE_DIR / 'templates/includes/partials/pdf_avatar.html').exists())

    def test_file_fields_use_tabler_dropzone(self):
        templates = [
            'apps/commercial/templates/pages/commercial/service/create.html',
            'apps/commercial/templates/pages/commercial/service/update.html',
            'apps/commercial/templates/pages/commercial/certificate/create.html',
            'apps/commercial/templates/pages/commercial/subscription/upload_certificate.html',
            'apps/publications/templates/pages/publications/create.html',
            'apps/publications/templates/pages/publications/update.html',
            'apps/meteo/templates/pages/meteo/warning/_form.html',
            'apps/meteo/templates/pages/meteo/weather_report/_form.html',
            'apps/user_auth/templates/pages/user_auth/profile/update.html',
            'apps/core/templates/pages/core/site/settings.html',
        ]
        for relative in templates:
            source = (BASE_DIR / relative).read_text(encoding='utf-8')
            self.assertIn('data-bs-toggle="dropzone"', source, relative)
            self.assertIn('data-bs-text-remove="Quitar archivo"', source, relative)
            self.assertIn(
                'data-bs-text-invalid-type="Este tipo de archivo no está permitido"',
                source,
                relative,
            )
            self.assertIn('class="dropzone-area"', source, relative)
            self.assertIn('class="dropzone-input"', source, relative)
            self.assertNotIn('pdf_avatar.html', source, relative)

    def test_settings_uses_native_dropzone_instance(self):
        source = (BASE_DIR / 'apps/core/templates/pages/core/site/settings.html').read_text(
            encoding='utf-8'
        )
        self.assertNotIn('window.FileDropzone', source)
        self.assertIn('window.tabler', source)
        self.assertIn('window.tabler.Dropzone', source)
        self.assertIn('event.file', source)

    def test_excel_and_dump_are_native(self):
        forecast = (BASE_DIR / 'apps/meteo/templates/pages/meteo/forecast/form.html').read_text(
            encoding='utf-8'
        )
        database = (BASE_DIR / 'apps/dashboard/templates/pages/dashboard/database.html').read_text(
            encoding='utf-8'
        )
        self.assertIn('accept=".xlsx, .xls"', forecast)
        self.assertIn('data-file-native', forecast)
        self.assertIn('accept=".dump"', database)
        self.assertIn('data-file-native', database)
