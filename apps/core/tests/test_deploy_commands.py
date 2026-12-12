"""Pruebas de los comandos deploy_check y deploy_apply."""

import io
from unittest.mock import patch

from django.apps import apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

# Los modelos de test de `test_file_handling` tienen que estar registrados
# cuando este modulo corre solo: `deploy_check` se prueba contra un registry
# sucio a proposito, y sin este import el caso depende del orden de discovery.
from apps.core.tests import test_file_handling  # noqa: F401

# El runner de tests reemplaza `MAILERS` por locmem en todos los alias
# (`setup_test_environment`) y el check de deploy `mail.E001` de Django 6.1
# rechaza backends de desarrollo. El gate se prueba como en producción: con el
# backend SMTP que el perfil real usa.
PRODUCTION_MAILERS = {'default': {'BACKEND': 'django.core.mail.backends.smtp.EmailBackend'}}


class DeployCheckTests(TestCase):
    """deploy_check ejecuta los dos gates y falla con mensaje nombrado."""

    @override_settings(
        DEBUG=False,
        SESSION_COOKIE_SECURE=True,
        CSRF_COOKIE_SECURE=True,
        SECURE_HSTS_SECONDS=31536000,
        SECURE_HSTS_INCLUDE_SUBDOMAINS=True,
        SECURE_HSTS_PRELOAD=True,
        MAILERS=PRODUCTION_MAILERS,
    )
    def test_deploy_check_clean(self):
        """Sin cambios de modelo y con configuracion valida, el comando pasa."""
        call_command('deploy_check')

    def test_deploy_check_only_makemigrations(self):
        """--check-dry-run ejecuta solo el gate de migraciones."""
        call_command('deploy_check', check_dry_run=True)

    @override_settings(
        DEBUG=False,
        SESSION_COOKIE_SECURE=True,
        CSRF_COOKIE_SECURE=True,
        SECURE_HSTS_SECONDS=31536000,
        SECURE_HSTS_INCLUDE_SUBDOMAINS=True,
        SECURE_HSTS_PRELOAD=True,
        MAILERS=PRODUCTION_MAILERS,
    )
    def test_deploy_check_only_deploy(self):
        """--check-deploy ejecuta solo check --deploy."""
        call_command('deploy_check', check_deploy=True)

    @patch('apps.core.management.commands.deploy_check.call_command')
    def test_deploy_check_migraciones_faltantes(self, mock_call):
        """Si makemigrations --check sale 2, el error nombra el gate."""

        def _side_effect(cmd, *args, **kwargs):
            if cmd == 'makemigrations':
                raise SystemExit(2)

        mock_call.side_effect = _side_effect
        with self.assertRaisesRegex(CommandError, 'migraciones faltantes'):
            call_command('deploy_check')

    @patch('apps.core.management.commands.deploy_check.call_command')
    def test_deploy_check_modelos_de_test_no_gatean(self, mock_call):
        """Los modelos de apps/*/tests/ no fallan el gate.

        Registra SimpleFileModel y SoftDeleteFileModel (definidos en
        test_file_handling, sin migracion) y verifica que deploy_check
        siga pasando: el registry queda limpio al terminar.
        """

        # El registro de apps incluye el modelo de test mientras el modulo
        # este importado; deploy_check debe desregistrarlo y restaurarlo.
        self.assertIn('simplefilemodel', apps.all_models['core'])
        call_command('deploy_check')  # no lanza
        self.assertIn('simplefilemodel', apps.all_models['core'])

    @patch('apps.core.management.commands.deploy_check.call_command')
    def test_deploy_check_check_deploy_falla(self, mock_call):
        """Si check --deploy falla, el error nombra ese gate."""

        def _side_effect(cmd, *args, **kwargs):
            if cmd == 'check':
                raise CommandError('problema de configuracion')

        mock_call.side_effect = _side_effect
        with self.assertRaisesRegex(CommandError, 'check --deploy'):
            call_command('deploy_check')


class DeployCheckDatabaseVersionTests(TestCase):
    """El gate traduce el rechazo del motor a un mensaje del paso.

    `deploy_check` ya tocaba la base antes de este cambio: `makemigrations
    --check` consulta el historial de migraciones (`check_consistent_history`),
    que abre un cursor. Contra un motor por debajo del mínimo, Django levanta
    `NotSupportedError` ahi adentro. El gate no evita ese viaje: lo convierte en
    `deploy_check fallo: ...` en vez de un traceback.
    """

    @patch('apps.core.management.commands.deploy_check.call_command')
    def test_motor_viejo_falla_con_el_paso_nombrado(self, mock_call):
        """`NotSupportedError` sale de `get_database_version()`: no hay tupla
        que comparar, y el operador tiene que leer el paso, no un traceback."""
        from django.db import connections
        from django.db.utils import NotSupportedError

        conn = connections['default']
        error = NotSupportedError('PostgreSQL 15.0 or later is required (found 14.6).')

        with (
            patch.object(type(conn), 'get_database_version', side_effect=error),
            self.assertRaisesRegex(CommandError, r'PostgreSQL 15 o superior') as ctx,
        ):
            call_command('deploy_check')

        self.assertIn('deploy_check fallo', str(ctx.exception))
        self.assertIn('14.6', str(ctx.exception))
        mock_call.assert_not_called()

    @patch('apps.core.management.commands.deploy_check.call_command')
    @patch('apps.core.management.commands.deploy_check.connection')
    def test_el_minimo_sale_de_django(self, mock_conn, mock_call):
        """`Django` sube el piso y el gate sube con él: no hay 15 hardcodeado."""
        mock_conn.display_name = 'PostgreSQL'
        mock_conn.features.minimum_database_version = (20,)
        mock_conn.get_database_version.return_value = (18, 7)

        with self.assertRaisesRegex(CommandError, r'PostgreSQL 20 o superior'):
            call_command('deploy_check')

    @patch('apps.core.management.commands.deploy_check.call_command')
    @patch('apps.core.management.commands.deploy_check.connection')
    def test_motor_sin_piso_declarado_no_gatea(self, mock_conn, mock_call):
        """Un backend sin `minimum_database_version` no puede bloquear el deploy."""
        mock_conn.display_name = 'SQLite'
        mock_conn.features.minimum_database_version = None

        call_command('deploy_check')

        mock_conn.get_database_version.assert_not_called()

    def test_gate_lee_la_version_real_del_servidor(self):
        """Sin mocks de valor: el gate consulta el servidor y no bloquea uno al día."""
        from django.db import connections

        conn = connections['default']
        original = type(conn).get_database_version
        consultas = []

        def spy(self_conn):
            valor = original(self_conn)
            consultas.append(valor)
            return valor

        with patch.object(type(conn), 'get_database_version', spy):
            call_command('deploy_check', check_dry_run=True)

        self.assertTrue(consultas, 'el gate no consultó la versión del servidor')
        self.assertGreaterEqual(consultas[0], conn.features.minimum_database_version)

    def test_extrae_la_version_del_mensaje_real_de_django(self):
        """El regex lee el formato real de Django, no un mensaje de ejemplo."""
        from django.db import connections
        from django.db.utils import NotSupportedError

        from apps.core.management.commands.deploy_check import _FOUND_IN_ERROR

        conn = connections['default']
        sentinel = object()
        original = conn.__dict__.get('pg_version', sentinel)
        conn.__dict__['pg_version'] = 140006  # 14.6, sin abrir conexion
        try:
            with self.assertRaises(NotSupportedError) as ctx:
                conn.check_database_version_supported()
        finally:
            if original is sentinel:
                conn.__dict__.pop('pg_version', None)
            else:
                conn.__dict__['pg_version'] = original

        self.assertRegex(str(ctx.exception), r'\(found 14\.6\)')
        self.assertEqual(_FOUND_IN_ERROR.search(str(ctx.exception)).group(1), '14.6')


class DeployApplyTests(TestCase):
    """deploy_apply ejecuta los cuatro pasos en orden y aborta en el primero que falla."""

    def test_deploy_apply_dry_run(self):
        """--dry-run imprime el plan sin ejecutar."""
        out = io.StringIO()
        call_command('deploy_apply', dry_run=True, stdout=out)
        output = out.getvalue()
        self.assertIn('migraciones', output)
        self.assertIn('grupos de rol', output)
        self.assertIn('estaticos', output)

    @patch('apps.core.management.commands.deploy_apply.call_command')
    def test_deploy_apply_orden(self, mock_call):
        """Los pasos se ejecutan en el orden especificado."""
        call_command('deploy_apply')
        calls = [c[0][0] for c in mock_call.call_args_list]
        self.assertEqual(
            calls,
            ['migrate', 'migrate', 'create_role_groups', 'collectstatic'],
        )

    @patch('apps.core.management.commands.deploy_apply.call_command')
    def test_deploy_apply_migrate_check_falla(self, mock_call):
        """Si migrate --check falla, el error nombra ese paso."""

        def _side_effect(cmd, *args, **kwargs):
            if cmd == 'migrate' and kwargs.get('check_unapplied'):
                raise SystemExit(1)
            return None

        mock_call.side_effect = _side_effect
        with self.assertRaisesRegex(CommandError, 'migrate --check'):
            call_command('deploy_apply')

    @patch('apps.core.management.commands.deploy_apply.call_command')
    def test_deploy_apply_create_role_groups_falla(self, mock_call):
        """Si create_role_groups falla, el error nombra ese paso."""

        def _side_effect(cmd, *args, **kwargs):
            if cmd == 'create_role_groups':
                raise CommandError('falta un permiso')
            return None

        mock_call.side_effect = _side_effect
        with self.assertRaisesRegex(CommandError, 'create_role_groups'):
            call_command('deploy_apply')
