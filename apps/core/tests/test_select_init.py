"""Contratos de Tom Select: placeholder sin item seleccionado que tape la busqueda."""

from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

BASE_DIR = Path(settings.BASE_DIR)
SELECT_INIT = BASE_DIR / 'static/dist/js/select-init.js'


class SelectInitContractTests(SimpleTestCase):
    def test_empty_option_is_placeholder_not_selected_item(self):
        source = SELECT_INIT.read_text(encoding='utf-8')
        self.assertIn('allowEmptyOption: false', source)
        self.assertNotIn('allowEmptyOption: allowEmpty', source)

    def test_django_default_blank_label_uses_spanish_placeholder(self):
        source = SELECT_INIT.read_text(encoding='utf-8')
        self.assertIn("placeholder === '- Select an option -'", source)
        self.assertIn("'Seleccione una opción'", source)
