"""El superusuario de desarrollo que siembra el stack Docker (`ensure_dev_admin`)."""

import os
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase


class EnsureDevAdminTests(TestCase):
    def _run(self, **env):
        stdout = StringIO()
        with patch.dict(os.environ, {'RUN_DEV_SEED': '1', **env}):
            call_command('ensure_dev_admin', stdout=stdout)
        return stdout.getvalue()

    def test_crea_el_superusuario_desde_el_entorno(self):
        output = self._run(
            DJANGO_SUPERUSER_USERNAME='admin',
            DJANGO_SUPERUSER_EMAIL='admin@webcmp.local',
            DJANGO_SUPERUSER_PASSWORD='clave-de-prueba',  # pragma: allowlist secret
        )

        user = get_user_model().objects.get(username='admin')
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)
        self.assertEqual(user.email, 'admin@webcmp.local')
        self.assertTrue(user.check_password('clave-de-prueba'))
        self.assertIn('admin creado como superusuario', output)

    def test_segunda_corrida_no_toca_la_contrasena(self):
        self._run(
            DJANGO_SUPERUSER_USERNAME='admin',
            DJANGO_SUPERUSER_PASSWORD='la-primera',  # pragma: allowlist secret
        )

        output = self._run(
            DJANGO_SUPERUSER_USERNAME='admin',
            DJANGO_SUPERUSER_PASSWORD='la-segunda',  # pragma: allowlist secret
        )

        user = get_user_model().objects.get(username='admin')
        self.assertTrue(user.check_password('la-primera'))
        self.assertEqual(get_user_model().objects.filter(username='admin').count(), 1)
        self.assertIn('ya existe', output)

    def test_exige_la_variable_de_sembrado(self):
        # El perfil no alcanza como discriminador: el stack local corre
        # production.py a proposito. La unica señal valida es que el operador
        # declare el entorno como desechable.
        with (
            patch.dict(
                os.environ,
                {
                    'RUN_DEV_SEED': '',
                    'DJANGO_SUPERUSER_USERNAME': 'admin',
                    'DJANGO_SUPERUSER_PASSWORD': 'clave-de-prueba',  # pragma: allowlist secret
                },
            ),
            self.assertRaisesMessage(CommandError, 'RUN_DEV_SEED=1'),
        ):
            call_command('ensure_dev_admin', stdout=StringIO())

        self.assertFalse(get_user_model().objects.filter(username='admin').exists())

    def test_exige_contrasena(self):
        with self.assertRaisesMessage(CommandError, 'DJANGO_SUPERUSER_PASSWORD'):
            self._run(
                DJANGO_SUPERUSER_USERNAME='admin',
                DJANGO_SUPERUSER_PASSWORD='',
            )
