"""Contratos de la integracion de Dropzone (Tabler) en campos de imagen y PDF."""

from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

BASE_DIR = Path(settings.BASE_DIR)


class DropzoneAssetContractTests(SimpleTestCase):
    def test_assets_present(self):
        for relative in [
            'static/dist/js/file-dropzone.js',
            'static/dist/css/dropzone.css',
        ]:
            self.assertTrue((BASE_DIR / relative).is_file(), relative)
        self.assertFalse((BASE_DIR / 'static/dist/libs/dropzone').exists())

    def test_layout_includes_assets(self):
        head = (BASE_DIR / 'templates/includes/base/head.html').read_text(encoding='utf-8')
        scripts = (BASE_DIR / 'templates/includes/base/scripts.html').read_text(encoding='utf-8')
        self.assertIn('dist/css/dropzone.css', head)
        self.assertIn('dist/js/file-dropzone.js', scripts)
        self.assertNotIn('libs/dropzone/', head)
        self.assertNotIn('libs/dropzone/', scripts)

    def test_component_is_tabler_markup_port(self):
        source = (BASE_DIR / 'static/dist/js/file-dropzone.js').read_text(encoding='utf-8')
        for token in [
            'data-bs-toggle="dropzone"',
            'DataTransfer',
            'dropzone-list',
            'dropzone-item',
            'dropzone-dragover',
            'file-icon file-icon-sm',
            'aria-live',
        ]:
            self.assertIn(token, source)
        self.assertIn('window.FileDropzone', source)

    def test_styles_define_tabler_dropzone_and_file_icon(self):
        source = (BASE_DIR / 'static/dist/css/dropzone.css').read_text(encoding='utf-8')
        for token in [
            '.dropzone-area',
            '.dropzone-input',
            '.dropzone-item',
            '.dropzone-dragover',
            '.file-icon',
        ]:
            self.assertIn(token, source)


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
            self.assertIn('class="dropzone-area"', source, relative)
            self.assertIn('class="dropzone-input"', source, relative)
            self.assertNotIn('pdf_avatar.html', source, relative)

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
