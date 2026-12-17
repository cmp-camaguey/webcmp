"""Boton de actualizacion del panel (change 025-update-web-deploy).

Lo que se prueba aca es el contrato que el ejecutor privilegiado (`deploy`) y
el proceso web (`webcmp`) comparten a traves de archivos:

- el panel NUNCA escribe el estado, solo lo lee;
- la peticion se crea con ``O_EXCL``, asi que dos clics no encolan dos deploys;
- sin commit desplegado no se afirma que hay actualizacion;
- el archivo de estado lo escribe otro usuario, asi que su contenido no se
  reenvia tal cual al navegador.
"""

import json
import os
import re
import tempfile
import urllib.error
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.dashboard.views.dashboard import update as update_module

APERTURA_MODAL = re.compile(
    r'<div\s+class="modal[^"]*fade"[^>]*>(.*?)'
    r'(?=<div\s+class="modal[^"]*fade"|\Z)',
    re.DOTALL,
)
HEADER_MODAL = re.compile(
    r'<(?:div|header)[^>]*class="[^"]*(?:modal-header|card-header)[^"]*"[^>]*>'
)

SHA_DEPLOYED = 'a' * 40
SHA_LATEST = 'b' * 40


class UpdateTestCase(TestCase):
    """Aisla los tres archivos en un directorio temporal por test."""

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmpdir = tmp.name

        self.deployed_file = os.path.join(self.tmpdir, 'deployed')
        self.status_file = os.path.join(self.tmpdir, 'deploy-status.json')
        self.request_file = os.path.join(self.tmpdir, 'deploy-request')
        self.progress_file = os.path.join(self.tmpdir, 'deploy-progress.json')
        self.log_file = os.path.join(self.tmpdir, 'deploy.log')
        self.sync_file = os.path.join(self.tmpdir, 'deploy-sync.json')

        override = override_settings(
            UPDATE_DEPLOYED_SHA_FILE=self.deployed_file,
            UPDATE_STATUS_FILE=self.status_file,
            UPDATE_REQUEST_FILE=self.request_file,
            UPDATE_PROGRESS_FILE=self.progress_file,
            UPDATE_LOG_FILE=self.log_file,
            UPDATE_LOG_MAX_BYTES=1024,
            UPDATE_SYNC_FILE=self.sync_file,
        )
        override.enable()
        self.addCleanup(override.disable)

        # Nombre y apellido obligatorios: `CheckUserProfileMiddleware` redirige a
        # completar el perfil cuando faltan, y un 302 en un test de permisos se ve
        # como otro problema.
        self.admin = User.objects.create_superuser(
            'admin', 'admin@example.com', 'x', first_name='Admin', last_name='Prueba'
        )
        # `is_staff` sin `is_superuser`: el dashboard es accesible para staff, el
        # boton de actualizacion no.
        self.plain = User.objects.create_user(
            'plain',
            'plain@example.com',
            'x',
            is_staff=True,
            first_name='Staff',
            last_name='Prueba',
        )

        self.status_url = reverse('dashboard:update_status')
        self.request_url = reverse('dashboard:update_request')
        self.log_url = reverse('dashboard:update_log')

    def write(self, path, content):
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write(content)

    def set_deployed(self, sha=SHA_DEPLOYED):
        self.write(self.deployed_file, sha + '\n')

    def set_run_status(self, **payload):
        self.write(self.status_file, json.dumps(payload))

    def set_remote(self, sha=SHA_LATEST, error=None, tags=None):
        patcher = mock.patch.object(
            update_module,
            '_ls_remote',
            return_value={'sha': sha, 'error': error, 'tags': tags or {}},
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def set_sync(
        self,
        sha=SHA_DEPLOYED,
        installed_at=None,
        installed=3,
        status='ok',
        failed_at=None,
    ):
        payload = {'sha': sha, 'installed': installed, 'from': 'refs/heads/main'}
        if installed_at is not None:
            payload['installed_at'] = installed_at
        if status == 'failed':
            payload['status'] = 'failed'
            if failed_at is not None:
                payload['failed_at'] = failed_at
        else:
            payload['status'] = 'ok'
        self.write(self.sync_file, json.dumps(payload))


class UpdateStatusViewTest(UpdateTestCase):
    def test_anonimo_recibe_403_y_no_un_redirect(self):
        # Las vistas son JSON: un redirect al login en un `fetch` se ve como un
        # 200 con HTML. `raise_exception` convierte la negativa en 403.
        response = self.client.get(self.status_url)
        self.assertEqual(response.status_code, 403)

    def test_no_superusuario_recibe_403(self):
        self.client.force_login(self.plain)
        self.assertEqual(self.client.get(self.status_url).status_code, 403)

    def test_al_dia(self):
        self.set_deployed()
        self.set_remote(sha=SHA_DEPLOYED)
        self.client.force_login(self.admin)

        payload = self.client.get(self.status_url).json()

        self.assertEqual(payload['state'], 'up_to_date')
        self.assertEqual(payload['deployed_short'], SHA_DEPLOYED[:7])
        self.assertIsNone(payload['check_error'])

    def test_hay_actualizacion(self):
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        payload = self.client.get(self.status_url).json()

        self.assertEqual(payload['state'], 'available')
        self.assertEqual(payload['latest'], SHA_LATEST)
        self.assertEqual(payload['deployed'], SHA_DEPLOYED)

    def test_el_sync_de_artefactos_va_en_el_estado(self):
        # El sync de artefactos root escribe su ultima corrida buena aparte del
        # deploy. Sin exponerlo, un timer roto dejaba el panel diciendo "al dia".
        self.set_deployed()
        self.set_remote(sha=SHA_DEPLOYED)
        self.set_sync(installed_at=datetime.now(UTC).isoformat())
        self.client.force_login(self.admin)

        sync = self.client.get(self.status_url).json()['sync']

        self.assertEqual(sync['sha'], SHA_DEPLOYED)
        self.assertEqual(sync['sha_short'], SHA_DEPLOYED[:7])
        self.assertEqual(sync['installed'], 3)
        self.assertFalse(sync['stale'])
        self.assertTrue(sync['matches_deployed'])

    def test_un_sync_que_no_completa_una_corrida_se_avisa(self):
        # Sin fallo registrado pero con la fecha vieja: el timer no esta
        # completando sus corridas. La antiguedad es lo unico que queda cuando
        # no hay fallo escrito, y a las 36 h ya es una corrida diaria perdida.
        self.set_deployed()
        self.set_remote(sha=SHA_DEPLOYED)
        self.set_sync(installed_at=(datetime.now(UTC) - timedelta(days=3)).isoformat())
        self.client.force_login(self.admin)

        sync = self.client.get(self.status_url).json()['sync']

        self.assertTrue(sync['stale'])
        self.assertGreater(sync['age_seconds'], 36 * 3600)

    def test_un_sync_fallido_se_anuncia_como_fallo(self):
        # El helper escribe su fallo. Sin esto el panel solo podia decir que el
        # sync no completa corridas, que es cierto pero lejos de la causa.
        self.set_deployed()
        self.set_remote(sha=SHA_DEPLOYED)
        self.set_sync(
            status='failed',
            failed_at=datetime.now(UTC).isoformat(),
            installed_at=(datetime.now(UTC) - timedelta(days=1)).isoformat(),
        )
        self.client.force_login(self.admin)

        sync = self.client.get(self.status_url).json()['sync']

        self.assertTrue(sync['failed'])
        self.assertEqual(sync['status'], 'failed')
        self.assertFalse(sync['stale'])
        self.assertLess(sync['failed_age_seconds'], 3600)

    def test_un_sync_fallido_conserva_el_sha_que_quedo_instalado(self):
        # El fallo no borra el estado anterior: el panel puede decir que
        # artefactos siguen sirviendo mientras tanto. Un primer intento que
        # nunca termino no tiene con que decirlo.
        self.set_deployed()
        self.set_remote(sha=SHA_DEPLOYED)
        self.set_sync(
            sha=SHA_DEPLOYED,
            status='failed',
            failed_at=datetime.now(UTC).isoformat(),
            installed_at=(datetime.now(UTC) - timedelta(hours=2)).isoformat(),
        )
        self.client.force_login(self.admin)

        sync = self.client.get(self.status_url).json()['sync']

        self.assertEqual(sync['sha'], SHA_DEPLOYED)
        self.assertTrue(sync['matches_deployed'])

    def test_el_error_del_sync_no_sale_al_navegador(self):
        # El detalle vive en el journal. El estado no lo reenvia tal cual, igual
        # que el stderr de git en el fallo de deploy: el archivo lo escribe
        # root y su texto no es una entrada confiable.
        self.set_deployed()
        self.set_remote(sha=SHA_DEPLOYED)
        self.write(
            self.sync_file,
            json.dumps(
                {
                    'status': 'failed',
                    'failed_at': datetime.now(UTC).isoformat(),
                    'error': 'No se pudo extraer /etc/shadow',
                }
            ),
        )
        self.client.force_login(self.admin)

        payload = self.client.get(self.status_url).json()

        self.assertNotIn('shadow', json.dumps(payload))

    def test_sin_archivo_de_sync_no_se_inventa_un_estado(self):
        # En un servidor sin el sync instalado no hay nada que decir. `None` se
        # distingue de "sync sano": el panel esconde la linea.
        self.set_deployed()
        self.set_remote(sha=SHA_DEPLOYED)
        self.client.force_login(self.admin)

        self.assertIsNone(self.client.get(self.status_url).json()['sync'])

    def test_un_sync_con_fecha_ilegible_no_se_anuncia_atrasado(self):
        # Una fecha que no se entiende no prueba nada: avisar "atrasado" con
        # ella seria inventar el motivo.
        self.set_deployed()
        self.set_remote(sha=SHA_DEPLOYED)
        self.set_sync(installed_at='ayer por la tarde')
        self.client.force_login(self.admin)

        sync = self.client.get(self.status_url).json()['sync']

        self.assertIsNone(sync['installed_at'])
        self.assertIsNone(sync['age_seconds'])
        self.assertFalse(sync['stale'])

    def test_el_sync_no_reenvia_un_sha_que_no_lo_es(self):
        # El archivo lo escribe otro proceso: su contenido no se reenvia tal cual
        # al navegador, igual que el SHA del intento de deploy.
        self.set_deployed()
        self.set_remote(sha=SHA_DEPLOYED)
        self.set_sync(sha='no-es-un-sha', installed_at=datetime.now(UTC).isoformat())
        self.client.force_login(self.admin)

        sync = self.client.get(self.status_url).json()['sync']

        self.assertIsNone(sync['sha'])
        self.assertIsNone(sync['sha_short'])
        self.assertFalse(sync['matches_deployed'])

    def test_sin_commit_desplegado_no_afirma_actualizacion(self):
        self.set_remote()
        self.client.force_login(self.admin)

        payload = self.client.get(self.status_url).json()

        self.assertEqual(payload['state'], 'unknown')
        self.assertIsNone(payload['deployed'])
        # El motivo tiene que distinguir "falta el archivo" de "el remoto no
        # responde": son dos diagnosticos opuestos y antes decian lo mismo.
        self.assertIn('no registra', payload['reason'])

    def test_remoto_inalcanzable(self):
        self.set_deployed()
        self.set_remote(sha=None, error='No se pudo consultar el repositorio.')
        self.client.force_login(self.admin)

        payload = self.client.get(self.status_url).json()

        self.assertEqual(payload['state'], 'unknown')
        self.assertEqual(payload['check_error'], 'No se pudo consultar el repositorio.')
        self.assertEqual(payload['reason'], 'No se pudo consultar el repositorio.')

    def test_archivo_desplegado_manipulado_se_ignora(self):
        # El archivo lo escribe deploy.sh, pero igual se valida: un contenido
        # raro no debe llegar al navegador ni cambiar el estado.
        self.write(self.deployed_file, '../../etc/passwd')
        self.set_remote()
        self.client.force_login(self.admin)

        payload = self.client.get(self.status_url).json()

        self.assertEqual(payload['state'], 'unknown')
        self.assertIsNone(payload['deployed'])

    def test_despliegue_en_curso(self):
        self.set_deployed()
        self.set_remote()
        self.set_run_status(status='running', sha=SHA_LATEST)
        self.client.force_login(self.admin)

        payload = self.client.get(self.status_url).json()

        self.assertEqual(payload['state'], 'running')
        self.assertEqual(payload['last_run']['status'], 'running')

    def test_intento_fallido_sobre_el_commit_pendiente_no_se_anuncia_como_disponible(self):
        # El caso que rompio produccion el 2026-11-11: el deploy murio antes de
        # escribir /etc/webcmp/deployed, asi que el commit siguio pendiente y el
        # panel lo anunciaba como "actualizacion disponible". Con `available` de
        # por medio el admin no ve nunca que el intento fallo: clica, el
        # despliegue vuelve a fallar y el aviso reaparece identico. El fallo
        # tiene que ser el estado, no una rama que el navegador nunca alcanza.
        self.set_deployed()
        self.set_remote()
        self.set_run_status(
            status='failed',
            sha=SHA_LATEST,
            started_at='2026-11-11T22:52:52+00:00',
            finished_at='2026-11-11T22:53:06+00:00',
        )
        self.client.force_login(self.admin)

        payload = self.client.get(self.status_url).json()

        self.assertEqual(payload['state'], 'failed')
        self.assertEqual(payload['last_run']['status'], 'failed')
        # Sin rango que comparar: el commit pendiente es el que acaba de fallar.
        # Pedir los mensajes seria una salida de red que no cambia nada.
        self.assertIsNone(payload['commits'])

    def test_intento_fallido_de_otro_commit_sigue_siendo_actualizacion_disponible(self):
        # Un fallo viejo no mancha un commit nuevo: si main avanzo despues del
        # intento fallido, lo pendiente no se intento todavia y el boton tiene
        # que ofrecer la actualizacion.
        self.set_deployed()
        self.set_remote()
        self.set_run_status(status='failed', sha='c' * 40)
        self.client.force_login(self.admin)

        with mock.patch.object(update_module, '_fetch_compare', return_value=None):
            payload = self.client.get(self.status_url).json()

        self.assertEqual(payload['state'], 'available')
        self.assertEqual(payload['latest'], SHA_LATEST)

    def test_estado_ilegible_se_ignora(self):
        self.set_deployed()
        self.set_remote(sha=SHA_DEPLOYED)
        self.write(self.status_file, '{no es json')
        self.client.force_login(self.admin)

        payload = self.client.get(self.status_url).json()

        self.assertIsNone(payload['last_run'])
        # Un estado roto no convierte el panel en una mentira: sigue informando.
        self.assertEqual(payload['state'], 'up_to_date')

    def test_estado_con_claves_desconocidas_no_se_reenvia(self):
        self.set_deployed()
        self.set_remote()
        self.set_run_status(
            status='failed',
            sha='../../etc/shadow',
            finished_at='2026-11-03T10:00:00+00:00',
            stderr='/srv/webcmp/secreto',
        )
        self.client.force_login(self.admin)

        payload = self.client.get(self.status_url).json()
        run = payload['last_run']

        self.assertEqual(run['status'], 'failed')
        self.assertIsNone(run['sha'])
        self.assertEqual(set(run), {'status', 'message', 'sha', 'started_at', 'finished_at'})
        self.assertNotIn('secreto', json.dumps(payload))

    def test_finished_at_invalido_se_ignora(self):
        self.set_deployed()
        self.set_remote()
        self.set_run_status(status='failed', finished_at='ayer por la tarde')
        self.client.force_login(self.admin)

        self.assertIsNone(self.client.get(self.status_url).json()['last_run']['finished_at'])

    def test_despliegue_reciente_bloquea_el_panel(self):
        # El limite no puede ser "todo running es huerfano": mientras el deploy
        # esta de verdad en curso, el boton tiene que seguir sin aparecer.
        self.set_deployed()
        self.set_remote()
        started = datetime.now(UTC) - timedelta(minutes=5)
        self.set_run_status(status='running', sha=SHA_LATEST, started_at=started.isoformat())
        self.client.force_login(self.admin)

        self.assertEqual(self.client.get(self.status_url).json()['state'], 'running')

    def test_despliegue_huerfano_no_deja_el_panel_pegado(self):
        # Un `systemctl stop` a mitad de un despliegue deja `running` escrito y
        # nunca llega a escribir el final. Pasada la hora, el panel tiene que
        # volver a comparar commits en vez de decir "Desplegando…" para siempre.
        self.set_deployed()
        self.set_remote()
        started = datetime.now(UTC) - timedelta(hours=2)
        self.set_run_status(status='running', sha=SHA_LATEST, started_at=started.isoformat())
        self.client.force_login(self.admin)

        payload = self.client.get(self.status_url).json()

        self.assertEqual(payload['state'], 'available')
        # El estado huerfano se sigue reportando: es informacion, no se borra.
        self.assertEqual(payload['last_run']['status'], 'running')


class UpdateProgressTest(UpdateTestCase):
    """Barra de progreso del despliegue en curso.

    El contrato es el mismo que el del estado: el archivo lo escribe otro
    usuario, asi que solo su CLAVE de paso sobrevive; etiqueta y porcentaje los
    pone el panel.
    """

    def set_progress(self, **payload):
        self.write(self.progress_file, json.dumps(payload))

    def running(self, **kwargs):
        self.set_deployed()
        self.set_remote()
        self.set_run_status(status='running', sha=SHA_LATEST, **kwargs)
        self.client.force_login(self.admin)
        return self.client.get(self.status_url).json()

    def test_paso_en_curso_con_su_porcentaje(self):
        self.set_progress(step='apply', updated_at='2026-11-11T10:00:00+00:00')

        payload = self.running()

        # 15 (codigo) + 30 (dependencias) + 10 (checks) + 10 (respaldo): lo que
        # ya se hizo, no lo que se esta haciendo.
        self.assertEqual(
            payload['progress'],
            {
                'step': 'apply',
                'message': 'Aplicando migraciones, grupos y estáticos',
                'percent': 65,
            },
        )

    def test_cada_paso_da_el_porcentaje_de_la_tabla(self):
        # La tabla es el contrato con deploy.sh: si un peso se toca, la barra deja
        # de corresponder con los pasos reales y nada mas lo detecta.
        esperado = {
            'code': 0,
            'deps': 15,
            'checks': 45,
            'backup': 55,
            'apply': 65,
            'restart': 90,
            'healthcheck': 95,
        }
        for step, percent in esperado.items():
            with self.subTest(step=step):
                self.set_progress(step=step)
                self.assertEqual(self.running()['progress']['percent'], percent)

    def test_sin_archivo_la_barra_es_indeterminada(self):
        # Ventana real entre que el ejecutor escribe `running` y el primer paso
        # de deploy.sh: la barra no puede quedarse en 0% mintiendo.
        payload = self.running()

        self.assertEqual(
            payload['progress'],
            {'step': None, 'message': 'Preparando el despliegue…', 'percent': None},
        )

    def test_archivo_ilegible_es_preparacion(self):
        self.write(self.progress_file, '{no es json')
        self.assertIsNone(self.running()['progress']['percent'])

    def test_paso_desconocido_no_llega_al_navegador(self):
        self.set_progress(step='<img src=x onerror=alert(1)>', percent=99, message='mia')

        payload = self.running()
        progress = payload['progress']

        self.assertIsNone(progress['step'])
        self.assertIsNone(progress['percent'])
        self.assertNotIn('onerror', json.dumps(payload))
        self.assertNotIn('mia', json.dumps(payload))

    def test_porcentaje_del_archivo_se_ignora(self):
        # El porcentaje lo calcula el panel: un archivo manipulado no puede
        # pintar la barra al 99% para siempre.
        self.set_progress(step='apply', percent=99)
        self.assertEqual(self.running()['progress']['percent'], 65)

    def test_la_clave_coincide_solo_exacta(self):
        # Una clave con espacios o en mayusculas no es "casi" el paso: si se
        # aceptara por parecido, un archivo mal escrito daria un porcentaje
        # creible y equivocado.
        for step in (' apply ', 'APPLY', 'apply\n'):
            with self.subTest(step=step):
                self.set_progress(step=step)
                self.assertEqual(
                    self.running()['progress'],
                    {'step': None, 'message': 'Preparando el despliegue…', 'percent': None},
                )

    def test_la_ruta_del_archivo_no_llega_al_navegador(self):
        # El navegador no tiene por que saber donde vive el archivo de progreso:
        # es infraestructura del servidor, no un dato del panel.
        self.set_progress(step='apply')

        body = json.dumps(self.running())

        self.assertNotIn(self.tmpdir, body)
        self.assertNotIn('deploy-progress.json', body)

    def test_rollback_es_indeterminado(self):
        # Revertir no avanza hacia el final: un porcentaje ahi mentiria.
        self.set_progress(step='rollback')

        progress = self.running()['progress']

        self.assertEqual(progress['percent'], None)
        self.assertEqual(progress['message'], 'Revirtiendo el código')

    def test_fuera_de_running_no_se_envia_progreso(self):
        # Un archivo que quedo de un intento anterior no pinta nada en un panel
        # que ya dice "al dia".
        self.set_progress(step='apply')
        self.set_deployed()
        self.set_remote(sha=SHA_DEPLOYED)
        self.client.force_login(self.admin)

        payload = self.client.get(self.status_url).json()

        self.assertEqual(payload['state'], 'up_to_date')
        self.assertIsNone(payload['progress'])

    def test_progreso_huerfano_no_acompana_el_reintento(self):
        # `running` viejo: el panel vuelve a ofrecer la actualizacion, asi que
        # tampoco hay despliegue en curso que ilustrar.
        self.set_progress(step='apply')
        started = datetime.now(UTC) - timedelta(hours=2)

        payload = self.running(started_at=started.isoformat())

        self.assertEqual(payload['state'], 'available')
        self.assertIsNone(payload['progress'])


class UpdateRequestViewTest(UpdateTestCase):
    def test_no_superusuario_no_puede_pedir(self):
        self.client.force_login(self.plain)
        self.assertEqual(self.client.post(self.request_url).status_code, 403)

    def test_get_no_permitido(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.request_url).status_code, 405)

    def test_pide_el_despliegue(self):
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        response = self.client.post(self.request_url)

        self.assertEqual(response.status_code, 202)
        self.assertTrue(os.path.exists(self.request_file))
        with open(self.request_file, encoding='utf-8') as handle:
            payload = json.load(handle)
        self.assertEqual(payload['requested_by'], 'admin')
        self.assertEqual(payload['expected_sha'], SHA_LATEST)

    def test_al_dia_no_encola_nada(self):
        self.set_deployed()
        self.set_remote(sha=SHA_DEPLOYED)
        self.client.force_login(self.admin)

        response = self.client.post(self.request_url)

        self.assertEqual(response.status_code, 409)
        self.assertFalse(os.path.exists(self.request_file))

    def test_no_encola_dos_veces(self):
        # Segunda peticion con la primera todavia en disco: se rechaza en vez de
        # sobrescribirla, que es lo que haria un write normal.
        self.set_deployed()
        self.set_remote()
        self.write(self.request_file, '{"requested_by": "otro"}')
        self.client.force_login(self.admin)

        response = self.client.post(self.request_url)

        self.assertEqual(response.status_code, 409)
        with open(self.request_file, encoding='utf-8') as handle:
            self.assertEqual(json.load(handle)['requested_by'], 'otro')

    def test_despliegue_en_curso_no_acepta_otro(self):
        self.set_deployed()
        self.set_remote()
        self.set_run_status(status='running', sha=SHA_LATEST)
        self.client.force_login(self.admin)

        response = self.client.post(self.request_url)

        self.assertEqual(response.status_code, 409)
        self.assertFalse(os.path.exists(self.request_file))

    def test_estado_fallido_permite_reintentar(self):
        # Si el panel dice "el despliegue fallo" y el boton no hace nada, el
        # unico camino que queda es SSH. Reintentar es justo lo que hace falta
        # despues de arreglar la causa, y el estado `failed` sigue siendo "hay
        # un commit pendiente": lo que cambio es que ya se intento.
        self.set_deployed()
        self.set_remote()
        self.set_run_status(status='failed', sha=SHA_LATEST)
        self.client.force_login(self.admin)

        response = self.client.post(self.request_url)

        self.assertEqual(response.status_code, 202)
        self.assertTrue(os.path.exists(self.request_file))
        with open(self.request_file, encoding='utf-8') as handle:
            self.assertEqual(json.load(handle)['expected_sha'], SHA_LATEST)

    def test_sin_commit_desplegado_explica_el_motivo(self):
        # En desarrollo no existe el archivo del commit desplegado. El 409 tiene
        # que decir eso, no "no se pudo comprobar" a secas: lo segundo manda a
        # revisar la red cuando el problema es otro.
        self.set_remote()
        self.client.force_login(self.admin)

        response = self.client.post(self.request_url)

        self.assertEqual(response.status_code, 409)
        self.assertIn('no registra', response.json()['reason'])
        self.assertFalse(os.path.exists(self.request_file))

    def test_sin_permiso_de_escritura_avisa(self):
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        with mock.patch.object(update_module.os, 'open', side_effect=PermissionError):
            response = self.client.post(self.request_url)

        self.assertEqual(response.status_code, 503)
        self.assertIn('no acepta peticiones', response.json()['reason'])


class UpdateLogViewTest(UpdateTestCase):
    """Cola del log del despliegue, tras «Ver log del despliegue».

    Mismo contrato que el estado: un archivo que escribe otro usuario. La
    diferencia es que el log NO se filtra —son rutas absolutas del servidor—,
    y por eso el publico se limita al superusuario que ya dispara los deploys.
    """

    def test_anonimo_recibe_403_y_no_un_redirect(self):
        response = self.client.get(self.log_url)
        self.assertEqual(response.status_code, 403)

    def test_no_superusuario_recibe_403(self):
        self.client.force_login(self.plain)
        response = self.client.get(self.log_url)
        self.assertEqual(response.status_code, 403)

    def test_sin_archivo_avisa_que_no_hay_log(self):
        # En desarrollo no existe el archivo. No es un error: el panel lo dice
        # con palabras en vez de un 404 que el JS convierte en "No se pudo
        # leer".
        self.client.force_login(self.admin)
        response = self.client.get(self.log_url)

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertFalse(payload['available'])
        self.assertEqual(payload['log'], '')

    def test_devuelve_el_log_completo(self):
        self.write(self.log_file, '==> Instalando requirements\n==> Desplegado abc1234.\n')
        self.client.force_login(self.admin)

        payload = self.client.get(self.log_url).json()

        self.assertTrue(payload['available'])
        self.assertFalse(payload['truncated'])
        self.assertIn('==> Desplegado abc1234.', payload['log'])

    def test_devuelve_la_cola_y_lo_marca(self):
        # El tope es de bytes: una sola linea de `pip install` puede pesar mas
        # que la pantalla. Se devuelve la cola (donde esta la causa del fallo)
        # y se avisa de que el inicio se corto.
        lineas = ''.join(f'linea {i:04d} de relleno del log del deploy\n' for i in range(200))
        self.write(self.log_file, lineas + 'ERROR: el sitio responde 503\n')
        self.client.force_login(self.admin)

        payload = self.client.get(self.log_url).json()

        self.assertTrue(payload['available'])
        self.assertTrue(payload['truncated'])
        self.assertIn('ERROR: el sitio responde 503', payload['log'])
        # Con el tope de 1024 bytes no cabe ni la primera linea.
        self.assertNotIn('linea 0000', payload['log'])

    def test_un_archivo_ilegible_no_revienta_el_panel(self):
        # Mismo trato que el estado: un OSError se registra y se responde como
        # "no hay log", nunca con un 500 en el modal.
        with mock.patch('builtins.open', side_effect=OSError):
            payload = update_module.deploy_log()

        self.assertIsNone(payload)

    def test_el_mensaje_de_fallo_apunta_al_log(self):
        # El estado no puede reenviar el detalle (stderr con rutas absolutas),
        # asi que el mensaje fijo tiene que mandar al usuario al modal.
        self.assertIn('log', update_module.RUN_MESSAGES['failed'])


class DevDemoLogFixtureTest(UpdateTestCase):
    """El log de ejemplo que hace visible el modal en el perfil `dev`.

    Es el mismo codigo de produccion leyendo otros datos: si el fixture deja
    de ejercitar una rama del render, el modal en dev deja de ser una
    previsualizacion fiel y este test lo detecta.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.fixture = Path(settings.BASE_DIR) / 'deploy' / 'examples' / 'deploy-demo.log.example'

    def test_el_fixture_ejerce_todo_el_render_del_modal(self):
        contenido = self.fixture.read_text(encoding='utf-8')
        # ESC real y el glifo ␛ que deja el copiado; secciones, OK/ERROR y
        # lineas de journal son las seis ramas de `logLineKind`.
        for marca in ('\x1b[', '␛[', '==>', 'OK', 'ERROR', 'autodeploy:'):
            with self.subTest(marca=marca):
                self.assertIn(marca, contenido)

    def test_deploy_log_sirve_el_fixture_como_log_real(self):
        # El backend NO limpia ANSI: eso lo hace el JS con textContent. Aca se
        # comprueba que el archivo de ejemplo entra por el mismo camino que el
        # log del servidor, sin logica de simulacion en la vista.
        with override_settings(UPDATE_LOG_FILE=str(self.fixture), UPDATE_LOG_MAX_BYTES=64 * 1024):
            self.client.force_login(self.admin)
            payload = self.client.get(self.log_url).json()

        self.assertTrue(payload['available'])
        self.assertFalse(payload['truncated'])
        self.assertIn('==>', payload['log'])
        self.assertIn('\x1b[', payload['log'])
        self.assertIn('␛[', payload['log'])


class LsRemoteTest(TestCase):
    """El parseo de ``git ls-remote``: es la unica salida de red del panel."""

    def test_parsea_el_sha(self):
        completed = mock.Mock(returncode=0, stdout=f'{SHA_LATEST}\trefs/heads/main\n', stderr='')
        with mock.patch.object(update_module.subprocess, 'run', return_value=completed):
            self.assertEqual(
                update_module._ls_remote(), {'sha': SHA_LATEST, 'error': None, 'tags': {}}
            )

    def test_pide_tambien_los_tags(self):
        # Una sola llamada para la rama y los tags: mismo costo de red, mismo
        # cache. Sin `refs/tags/*` el panel no puede nombrar versiones.
        completed = mock.Mock(returncode=0, stdout=f'{SHA_LATEST}\trefs/heads/main\n', stderr='')
        with mock.patch.object(update_module.subprocess, 'run', return_value=completed) as run:
            update_module._ls_remote()

        args = run.call_args.args[0]
        self.assertIn(settings.UPDATE_BRANCH_REF, args)
        self.assertIn('refs/tags/*', args)

    def test_parsea_los_tags_con_su_peeled(self):
        # Un tag anotado trae dos lineas: el objeto y el commit al que apunta
        # (`^{}`). El que sirve para comparar es el peeled; el de un tag
        # ligero es su unica linea.
        stdout = (
            f'{SHA_LATEST}\trefs/heads/main\n'
            f'{"c" * 40}\trefs/tags/v0.8.0\n'
            f'{SHA_DEPLOYED}\trefs/tags/v0.8.0^{{}}\n'
            f'{SHA_LATEST}\trefs/tags/aviso\n'
        )
        completed = mock.Mock(returncode=0, stdout=stdout, stderr='')
        with mock.patch.object(update_module.subprocess, 'run', return_value=completed):
            payload = update_module._ls_remote()

        self.assertEqual(payload['tags'], {'v0.8.0': SHA_DEPLOYED, 'aviso': SHA_LATEST})

    def test_git_ausente(self):
        with mock.patch.object(update_module.subprocess, 'run', side_effect=FileNotFoundError):
            payload = update_module._ls_remote()

        self.assertIsNone(payload['sha'])
        self.assertIn('git', payload['error'])

    def test_timeout(self):
        timeout = update_module.subprocess.TimeoutExpired('git', 8)
        with mock.patch.object(update_module.subprocess, 'run', side_effect=timeout):
            payload = update_module._ls_remote()

        self.assertIsNone(payload['sha'])
        self.assertIn('tiempo', payload['error'])

    def test_fallo_del_comando(self):
        completed = mock.Mock(returncode=128, stdout='', stderr='fatal: no such repo')
        with mock.patch.object(update_module.subprocess, 'run', return_value=completed):
            payload = update_module._ls_remote()

        self.assertIsNone(payload['sha'])
        self.assertEqual(payload['error'], 'No se pudo consultar el repositorio.')

    def test_salida_inesperada(self):
        completed = mock.Mock(returncode=0, stdout='no-es-un-sha refs/heads/main\n', stderr='')
        with mock.patch.object(update_module.subprocess, 'run', return_value=completed):
            payload = update_module._ls_remote()

        self.assertIsNone(payload['sha'])

    def test_no_hay_prompt_de_credenciales(self):
        # Sin terminal, un remoto que empiece a pedir auth no debe colgar la
        # peticion del dashboard hasta el timeout.
        completed = mock.Mock(returncode=0, stdout=f'{SHA_LATEST}\trefs/heads/main\n', stderr='')
        with mock.patch.object(update_module.subprocess, 'run', return_value=completed) as run:
            update_module._ls_remote()

        self.assertEqual(run.call_args.kwargs['env']['GIT_TERMINAL_PROMPT'], '0')


class VersionForTest(TestCase):
    """La regla del tag exacto: version es solo un tag que apunte al commit."""

    def test_devuelve_el_tag_que_apunta_exacto(self):
        self.assertEqual(
            update_module._version_for(SHA_DEPLOYED, {'v0.8.0': SHA_DEPLOYED}), 'v0.8.0'
        )

    def test_sin_tag_exacto_no_hay_version(self):
        # Un tag aproximado mentiria: en un hotfix sin tag diria que una
        # version vieja sigue pendiente, y tras un revert diria una que ya no
        # se sirve. Sin evidencia, no se afirma.
        self.assertIsNone(update_module._version_for(SHA_DEPLOYED, {'v0.8.0': SHA_LATEST}))
        self.assertIsNone(update_module._version_for(SHA_DEPLOYED, {}))
        self.assertIsNone(update_module._version_for(None, {'v0.8.0': SHA_DEPLOYED}))

    def test_prefiere_v_sobre_otro_nombre(self):
        tags = {'nota-interna': SHA_DEPLOYED, 'v0.8.0': SHA_DEPLOYED}
        self.assertEqual(update_module._version_for(SHA_DEPLOYED, tags), 'v0.8.0')

    def test_prefiere_estable_sobre_prerelease(self):
        tags = {'v0.8.0-rc.1': SHA_DEPLOYED, 'v0.8.0': SHA_DEPLOYED}
        self.assertEqual(update_module._version_for(SHA_DEPLOYED, tags), 'v0.8.0')

    def test_sin_estable_se_queda_con_el_prerelease(self):
        # Es el tag exacto que existe: decir "no hay version" ocultaria el
        # release que el operador acaba de publicar.
        tags = {'v0.8.0-rc.1': SHA_DEPLOYED}
        self.assertEqual(update_module._version_for(SHA_DEPLOYED, tags), 'v0.8.0-rc.1')

    def test_desempate_deterministico(self):
        # Dos tags no-v apuntando al mismo commit: el orden tiene que ser
        # estable entre corridas, o el chip parpadearia entre nombres.
        tags = {'zzz': SHA_DEPLOYED, 'aaa': SHA_DEPLOYED}
        self.assertEqual(update_module._version_for(SHA_DEPLOYED, tags), 'aaa')


class BuildStateVersionTest(UpdateTestCase):
    """Los dos campos de version que consume el chip y el boton."""

    def test_version_del_remoto_y_del_desplegado(self):
        tags = {'v0.7.3': SHA_DEPLOYED, 'v0.8.0': SHA_LATEST}
        self.set_deployed()
        self.set_remote(tags=tags)

        payload = update_module.build_state()

        self.assertEqual(payload['deployed_version'], 'v0.7.3')
        self.assertEqual(payload['version'], 'v0.8.0')

    def test_sin_tag_exacto_llegan_en_none(self):
        self.set_deployed()
        self.set_remote(tags={'v0.9.0': 'f' * 40})

        payload = update_module.build_state()

        self.assertIsNone(payload['deployed_version'])
        self.assertIsNone(payload['version'])


class DashboardNavbarTest(UpdateTestCase):
    def test_el_dashboard_incluye_el_aviso(self):
        # Regresion: el aviso vive en el navbar y el navbar tiene que estar en la
        # pagina, que ademas tiene que seguir renderizando sin datos.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        response = self.client.get(reverse('dashboard:sistema'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'update-navbar')
        self.assertContains(response, 'dashboard-update.js')

    def test_el_aviso_aparece_en_cualquier_pagina_del_dashboard(self):
        # Esta en el layout, no en el index: si alguien lo vuelve a mover a una
        # sola pagina, este test lo delata.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        response = self.client.get(reverse('dashboard:tasks'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'update-navbar')

    def test_la_barra_movil_solo_muestra_la_campana_y_el_avatar(self):
        # Regresion: una hilera de cuatro iconos compitia por la misma atencion
        # que el avatar. En movil solo quedan la campana (con su conteo) y el
        # menu de usuario; actualizacion y tema pasan a la ficha del usuario.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        html = self.client.get(reverse('dashboard:sistema')).content.decode()
        header = re.search(r'<header class="[^"]+".*?</header>', html, re.DOTALL).group(0)
        sidebar = re.search(r'<aside class="[^"]+".*?</aside>', html, re.DOTALL).group(0)

        clases = re.search(r'<header class="([^"]+)"', header).group(1).split()
        self.assertIn('d-none', clases)
        self.assertIn('d-lg-flex', clases)

        # Un solo nodo por control: el script los mueve, no los clona.
        self.assertEqual(html.count('id="notifications-navbar"'), 1)
        self.assertEqual(html.count('id="update-navbar"'), 1)
        self.assertIn('id="dashboard-controls"', header)
        self.assertIn('Habilitar el modo oscuro', header)
        self.assertIn('Habilitar el modo claro', header)

        # La fila del sidebar solo reserva el lugar de la campana, antes del avatar.
        fila = re.search(
            r'<div class="navbar-nav flex-row d-lg-none[^"]*">(.*?)'
            r'(?=<div class="collapse navbar-collapse")',
            sidebar,
            re.DOTALL,
        ).group(1)
        self.assertIn('id="dashboard-notifications-slot"', fila)
        self.assertLess(
            fila.index('id="dashboard-notifications-slot"'),
            fila.index('aria-label="Open user menu"'),
        )
        self.assertNotIn('id="update-navbar"', fila)

        # La ficha del usuario trae las dos acciones con etiqueta visible.
        self.assertIn('id="dashboard-mobile-extras"', sidebar)
        self.assertIn('data-bs-target="#update-navbar-sheet"', sidebar)
        self.assertIn('id="update-navbar-sheet-slot"', sidebar)
        self.assertIn('id="update-mobile-version"', sidebar)
        self.assertIn('Actualizaciones del servidor', sidebar)
        self.assertIn('>Apariencia<', sidebar)
        self.assertIn('>Claro</a>', sidebar)
        self.assertIn('>Oscuro</a>', sidebar)

    def test_la_ficha_reubica_el_panel_de_actualizacion_segun_el_ancho(self):
        # El panel de actualizacion y la campana siguen siendo un unico nodo: el
        # script los saca del header en movil y los devuelve en escritorio.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-controls.js').read_text(
            encoding='utf-8'
        )

        self.assertIn("getElementById('dashboard-notifications-slot')", source)
        self.assertIn("getElementById('update-navbar-sheet-slot')", source)
        self.assertIn("matchMedia('(min-width: 992px)')", source)
        self.assertIn('appendChild(notificaciones)', source)
        self.assertIn('appendChild(panel)', source)
        self.assertIn("window.addEventListener('resize', place)", source)

        # La hoja del usuario necesita el mismo chip de version que el header.
        update_js = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )
        self.assertIn("getElementById('update-mobile-version')", update_js)

    def test_el_estilo_movil_separa_la_campana_de_la_ficha(self):
        css = (Path(settings.BASE_DIR) / 'static/dist/css/theme.css').read_text(encoding='utf-8')

        # La campana se abre como hoja anclada al viewport.
        self.assertIn('#dashboard-notifications-slot .dropdown-menu', css)
        self.assertIn('position: fixed !important;', css)

        # El panel dentro de la ficha es contenido, no otro desplegable.
        self.assertIn('#update-navbar-sheet .dropdown-menu', css)
        self.assertIn('position: static;', css)

        # Cada icono lleva el mismo recuadro cuadrado que el avatar, con el
        # glifo centrado en los dos ejes.
        self.assertIn('#dashboard-notifications-slot .nav-link', css)
        self.assertIn('width: 40px;', css)
        self.assertIn('height: 40px;', css)
        self.assertIn('align-items: center;', css)
        self.assertIn('justify-content: center;', css)

        # El margin automatico de Tabler gana en cascada: sin !important el logo
        # seguia centrado y los iconos quedaban despegados del borde.
        self.assertIn('aside.navbar .navbar-brand', css)
        self.assertIn('margin-left: 0 !important;', css)

        self.assertIn('@media (max-width: 359.98px)', css)
        self.assertIn('aside.navbar .navbar-brand svg', css)

    def test_el_update_no_repite_la_etiqueta_del_icono(self):
        # El enlace llevaba un `aria-label` fijo con el mismo texto del `title`
        # del icono. Ademas anulaba el `aria-label` dinamico que el JS escribe en
        # #update-navbar, asi que el lector de pantalla nunca anunciaba el estado
        # del despliegue. El `title` del icono se conserva: es lo que Bootstrap
        # lee para el tooltip.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        html = self.client.get(reverse('dashboard:sistema')).content.decode()
        update = re.search(r'<div[^>]*id="update-navbar".*?</div>', html, re.DOTALL).group(0)

        link = re.search(r'<a\b[^>]*>', update).group(0)
        self.assertNotIn('aria-label=', link)
        icon = re.search(r'<i\b[^>]*id="update-navbar-icon"[^>]*>', update).group(0)
        self.assertIn('title="Actualizaciones del servidor"', icon)

    def test_el_aviso_no_imprime_comentarios_literales(self):
        # Django solo entiende `{# ... #}` cuando cabe en una linea; uno de
        # varias se imprime tal cual en el HTML. Ya paso una vez en este repo,
        # y este widget es justo donde volvio a colarse.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        html = self.client.get(reverse('dashboard:sistema')).content.decode()

        self.assertNotIn('{#', html)

    def test_el_punto_de_aviso_usa_color_pleno(self):
        # El light variant `-lt` mezcla solo un 10% del color. El badge de
        # notificaciones lo lleva a proposito porque tiene el conteo encima; el
        # punto de actualizaciones va vacio, y ahi el `-lt` dejaba un punto de
        # 8px casi blanco sobre el navbar claro.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        html = self.client.get(reverse('dashboard:sistema')).content.decode()

        # Se mira la clase del elemento exacto: el resto de la pagina tiene
        # otros badge `-lt` que no son parte de este cambio.
        antes, _, _ = html.partition('id="update-navbar-badge"')
        clase = antes.rsplit('class="', 1)[-1].split('"', 1)[0]

        self.assertIn('update-dot-red', clase)
        self.assertNotIn('-lt', clase)

        # Y el color tiene que estar definido en el bloque de estilos.
        self.assertIn('background-color: var(--tblr-red)', html)
        self.assertIn('box-shadow: 0 0 0 2px var(--tblr-bg-surface)', html)

    def test_el_desplegable_tiene_el_contenedor_de_mensajes(self):
        # El JS busca `#update-navbar-commits`; si el contenedor desaparece del
        # template, la lista se queda sin donde pintarse y falla en silencio.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        response = self.client.get(reverse('dashboard:sistema'))

        self.assertContains(response, 'update-navbar-commits')

    def test_el_desplegable_tiene_la_barra_de_progreso_de_tabler(self):
        # El JS pinta el progreso sobre estos nodos y con la clase de Tabler. Si
        # desaparecen, la barra no se dibuja y no hay error: el admin vuelve a
        # ver el texto "Desplegando…" sin saber que el panel dejo de informar.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        html = self.client.get(reverse('dashboard:sistema')).content.decode()

        self.assertIn('id="update-navbar-progress"', html)
        self.assertIn('id="update-navbar-progress-bar"', html)
        self.assertIn('id="update-navbar-progress-step"', html)
        # La barra arranca oculta: fuera de `running` no se muestra.
        self.assertIn('progress progress-sm', html)

    def test_el_desplegable_tiene_el_chip_de_version(self):
        # El JS pinta la versión en `#update-navbar-version`; sin ese nodo el
        # chip no aparece y nadie se entera (no hay error en consola).
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        html = self.client.get(reverse('dashboard:sistema')).content.decode()

        self.assertIn('id="update-navbar-version"', html)

    def test_el_aviso_tiene_el_spinner_de_tabler(self):
        # Mientras el servidor despliega, el icono del navbar se sustituye por
        # este spinner. Si el nodo desaparece del template, el JS cae al
        # `ti-loader` y el admin pierde la senal de que algo esta corriendo.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        html = self.client.get(reverse('dashboard:sistema')).content.decode()

        self.assertIn('id="update-navbar-spinner"', html)
        self.assertIn('spinner-border spinner-border-sm', html)
        # Arranca oculto: solo se muestra en `running`.
        self.assertIn('spinner-border spinner-border-sm text-blue d-none', html)

    def test_el_modal_del_log_no_tiene_footer_con_botones(self):
        # El modal se cierra con la X del header y el log se recarga solo
        # mientras despliega (polling a 2 s mas una lectura final al salir de
        # `running`). El footer con «Actualizar» y «Cerrar» solo estorbaba y
        # tapaba las ultimas lineas, que es donde esta el resultado.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        html = self.client.get(reverse('dashboard:sistema')).content.decode()
        # Hasta el modal siguiente: el de confirmacion si lleva footer, y es
        # otro modal, no el del log.
        modal = html.split('id="update-log-modal"', 1)[1].split('id="update-confirm-modal"', 1)[0]

        self.assertNotIn('modal-footer', modal)
        self.assertNotIn('update-log-refresh', modal)
        self.assertNotIn('>Cerrar</button>', modal)

    def test_la_consola_respeta_el_tema_del_sitio(self):
        # El `<pre>` no puede imponer `bg-dark`: el sitio define `data-bs-theme`
        # y la consola tiene que seguirlo. Las variables `--tblr-*` cambian con
        # el tema; una clase `bg-dark text-light` no.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        html = self.client.get(reverse('dashboard:sistema')).content.decode()
        modal = html.split('id="update-log-modal"', 1)[1].split('<!-- Tema Claro|Oscuro -->', 1)[0]

        self.assertNotIn('bg-dark text-light', modal)
        self.assertIn('update-console-body', modal)
        self.assertIn('ti-terminal-2', modal)
        # El bloque de estilos vive antes del modal; se busca en la pagina.
        self.assertIn('var(--tblr-code-bg)', html)
        self.assertIn('var(--tblr-heading-color)', html)

    def test_el_modal_del_log_no_se_cierra_con_click_fuera_ni_con_esc(self):
        # El log del deploy solo se cierra con la X del header: un click
        # accidental en el backdrop o un Escape borraría la lectura del log.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        html = self.client.get(reverse('dashboard:sistema')).content.decode()
        modal = html.split('id="update-log-modal"', 1)[1].split('id="update-confirm-modal"', 1)[0]

        self.assertIn('data-bs-backdrop="static"', modal)
        self.assertIn('data-bs-keyboard="false"', modal)

    def test_el_modal_identifica_el_intento_del_log(self):
        # La barra del terminal dice de que intento es el log que se va a leer;
        # el JS lo pinta con textContent, nunca con innerHTML.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        html = self.client.get(reverse('dashboard:sistema')).content.decode()

        self.assertIn('id="update-log-attempt"', html)
        self.assertIn('update-console-attempt', html)

    def test_el_desplegable_tiene_la_linea_del_sync(self):
        # Lo que el panel muestra del sync: una linea propia, oculta hasta que
        # el JS la pinta con el estado real.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        html = self.client.get(reverse('dashboard:sistema')).content.decode()

        self.assertIn('id="update-navbar-sync"', html)
        self.assertIn('id="update-navbar-sync-text"', html)

    def test_desplegar_pide_confirmacion(self):
        # Un clic en el navbar no puede mandar a produccion: el boton abre un
        # modal con lo que se va a instalar y el ejecutor revierte si falla.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        html = self.client.get(reverse('dashboard:sistema')).content.decode()

        self.assertIn('id="update-confirm-modal"', html)
        self.assertIn('id="update-confirm-deploy"', html)
        self.assertIn('id="update-confirm-target"', html)
        self.assertIn('Desplegar en producción', html)

    def test_el_aviso_no_se_renderiza_para_no_superusuario(self):
        self.client.force_login(self.plain)

        response = self.client.get(reverse('dashboard:index'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'update-navbar')


class FakeResponse:
    """Respuesta minima de `urlopen`: solo lo que `_fetch_compare` usa."""

    def __init__(self, payload):
        self._payload = payload

    def read(self, size=None):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class CompareFetchTest(TestCase):
    """El parseo de `compare`: segunda y ultima salida de red del panel."""

    def payload(self, **overrides):
        body = {
            'total_commits': 2,
            'commits': [
                {
                    'sha': 'c' * 40,
                    'commit': {
                        'message': 'feat(commercial): arreglar facturacion\n\nCuerpo que no cabe.',
                        'author': {'name': 'Yoelvis'},
                    },
                },
                {
                    'sha': 'd' * 40,
                    'commit': {'message': 'chore: pin', 'author': {'name': 'Yoelvis'}},
                },
            ],
        }
        body.update(overrides)
        return json.dumps(body).encode('utf-8')

    def fetch(self, payload):
        with mock.patch.object(
            update_module.urllib.request, 'urlopen', return_value=FakeResponse(payload)
        ) as urlopen:
            return update_module._fetch_compare(SHA_DEPLOYED, SHA_LATEST), urlopen

    def test_rechaza_un_esquema_que_no_sea_https(self):
        # `UPDATE_REPO_API` sale de la configuracion, pero una variable de
        # entorno mal puesta podria apuntar a `file:///etc/shadow` y el panel
        # leeria del disco del servidor. Se exige https antes de abrir nada, y
        # asi la excepcion de Bandit (B310) tiene una razon real detras.
        with (
            mock.patch.object(
                update_module.urllib.request, 'urlopen', return_value=FakeResponse(b'{}')
            ) as urlopen,
            mock.patch.object(update_module.settings, 'UPDATE_REPO_API', 'file:///etc/shadow'),
        ):
            parsed = update_module._fetch_compare(SHA_DEPLOYED, SHA_LATEST)

        self.assertIsNone(parsed)
        urlopen.assert_not_called()

    def test_parsea_mensaje_sha_y_autor(self):
        parsed, _ = self.fetch(self.payload())

        first = parsed['commits'][0]
        self.assertEqual(first['sha'], 'c' * 7)
        # Solo la primera linea: el cuerpo de un commit no va al desplegable.
        self.assertEqual(first['subject'], 'feat(commercial): arreglar facturacion')
        self.assertEqual(first['author'], 'Yoelvis')
        self.assertFalse(parsed['truncated'])
        self.assertEqual(parsed['total'], 2)

    def test_recorta_y_marca_los_que_sobran(self):
        many = [{'sha': 'e' * 40, 'commit': {'message': f'commit {i}'}} for i in range(15)]
        parsed, _ = self.fetch(self.payload(total_commits=15, commits=many))

        self.assertEqual(len(parsed['commits']), update_module.COMPARE_MAX_COMMITS)
        self.assertTrue(parsed['truncated'])
        self.assertEqual(parsed['total'], 15)

    def test_sha_invalido_no_se_reenvia(self):
        body = {
            'commits': [
                {'sha': '../../etc/passwd', 'commit': {'message': 'x', 'author': {'name': 'y'}}}
            ]
        }
        parsed, _ = self.fetch(json.dumps(body).encode('utf-8'))

        self.assertIsNone(parsed['commits'][0]['sha'])

    def test_json_invalido(self):
        parsed, _ = self.fetch(b'<html>no es json</html>')

        self.assertIsNone(parsed)

    def test_respuesta_sin_commits(self):
        # La API responde `{"message": "Not Found"}` cuando el rango no existe
        # (force push, commit expirado). Eso no es una lista vacia.
        parsed, _ = self.fetch(b'{"message": "Not Found"}')

        self.assertIsNone(parsed)

    def test_limite_anonimo_agotado(self):
        error = urllib.error.HTTPError('https://api.github.com', 403, 'rate limit', {}, None)
        with mock.patch.object(update_module.urllib.request, 'urlopen', side_effect=error):
            self.assertIsNone(update_module._fetch_compare(SHA_DEPLOYED, SHA_LATEST))

    def test_red_caida(self):
        error = urllib.error.URLError('sin ruta al host')
        with mock.patch.object(update_module.urllib.request, 'urlopen', side_effect=error):
            self.assertIsNone(update_module._fetch_compare(SHA_DEPLOYED, SHA_LATEST))

    def test_manda_user_agent(self):
        # Sin User-Agent la API responde 403 y el panel perderia los mensajes
        # por un motivo que no tiene nada que ver con el repositorio.
        _, urlopen = self.fetch(self.payload())

        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_header('User-agent'), 'webcmp-dashboard')


class PendingCommitsTest(UpdateTestCase):
    """Contrato del panel: los mensajes son un extra, nunca un requisito."""

    COMMITS = {
        'commits': [{'sha': 'b' * 7, 'subject': 'fix: algo', 'author': 'Yoelvis'}],
        'total': 1,
        'truncated': False,
    }

    def test_hay_actualizacion_incluye_los_mensajes(self):
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        with mock.patch.object(update_module, '_fetch_compare', return_value=self.COMMITS):
            payload = self.client.get(self.status_url).json()

        self.assertEqual(payload['commits']['commits'][0]['subject'], 'fix: algo')

    def test_al_dia_no_consulta_la_api(self):
        # Con la misma version desplegada no hay rango que comparar: una
        # peticion por carga del panel solo gastaria el limite anonimo.
        self.set_deployed()
        self.set_remote(sha=SHA_DEPLOYED)
        self.client.force_login(self.admin)

        with mock.patch.object(update_module, '_fetch_compare') as fetch:
            payload = self.client.get(self.status_url).json()

        fetch.assert_not_called()
        self.assertIsNone(payload['commits'])

    def test_sin_commit_desplegado_no_consulta_la_api(self):
        self.set_remote()
        self.client.force_login(self.admin)

        with mock.patch.object(update_module, '_fetch_compare') as fetch:
            self.client.get(self.status_url)

        fetch.assert_not_called()

    def test_fallo_de_la_api_no_rompe_el_estado(self):
        # Lo que decide si actualizar son los SHA, no los mensajes. Si GitHub
        # limita o esta caido, el aviso sigue siendo cierto.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        with mock.patch.object(update_module, '_fetch_compare', return_value=None):
            payload = self.client.get(self.status_url).json()

        self.assertEqual(payload['state'], 'available')
        self.assertIsNone(payload['commits'])
        self.assertIsNone(payload['check_error'])

    def test_pedir_el_despliegue_no_consulta_los_mensajes(self):
        # El POST decide con los SHA. La llamada a compare sobra, y con GitHub
        # lento el clic esperaria hasta el timeout antes de encolar nada.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        with mock.patch.object(update_module, '_fetch_compare') as fetch:
            response = self.client.post(self.request_url)

        self.assertEqual(response.status_code, 202)
        fetch.assert_not_called()

    def test_cachea_el_rango(self):
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        with mock.patch.object(update_module, '_fetch_compare', return_value=self.COMMITS) as fetch:
            self.client.get(self.status_url)
            self.client.get(self.status_url)

        self.assertEqual(fetch.call_count, 1)

    def test_el_cache_no_sobrevive_a_un_despliegue(self):
        # La clave lleva los dos SHA: despues de desplegar, el rango viejo ya no
        # describe nada y no puede servirse de cache.
        self.set_deployed()
        self.set_remote()
        self.client.force_login(self.admin)

        with mock.patch.object(update_module, '_fetch_compare', return_value=self.COMMITS) as fetch:
            self.client.get(self.status_url)
            self.set_deployed('f' * 40)
            self.client.get(self.status_url)

        self.assertEqual(fetch.call_count, 2)


class DashboardUpdateScriptTest(TestCase):
    def test_el_script_no_asigna_html_crudo(self):
        # Un mensaje de commit lo escribe cualquiera que pueda pushear a main.
        # Asignar `innerHTML` ahi seria XSS almacenado en el panel del
        # administrador; la lista se construye con `createElement` y
        # `textContent`. Se busca la asignacion, no la palabra: el comentario
        # que explica la decision la nombra a proposito.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )

        self.assertNotRegex(source, r'\.innerHTML\s*=')
        self.assertNotIn('insertAdjacentHTML', source)

    def test_el_punto_del_navbar_no_usa_el_light_variant(self):
        # Regresion: con `bg-<color>-lt` el punto se mezclaba al 10% y no se
        # veia sobre el navbar claro. El color pleno lo resuelve desde el JS.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )

        self.assertIn("' update-dot-' + options.badge", source)
        self.assertNotIn("'bg-' + options.badge + '-lt'", source)

    def test_el_titulo_lo_decide_el_estado_y_no_el_ultimo_intento(self):
        # `deploy-status.json` conserva el ultimo `ok` o `failed` hasta el
        # intento siguiente. Usarlo de titulo dejaba el desplegable en
        # "Despliegue completado" —o en "el despliegue fallo"— para siempre,
        # aunque el servidor ya estuviera sirviendo otro commit.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )
        render_body = source.split('function render(')[1]

        # Ninguna rama del render se decide por el ultimo intento.
        self.assertNotIn('if (run.status', render_body)
        self.assertIn("if (state.state === 'failed')", render_body)
        # El intento pasa a ser detalle del estado, que es lo que se ve.
        self.assertIn('detail: ultimoIntento(run)', render_body)
        self.assertNotIn('Despliegue completado', source)
        self.assertNotIn('Ahora se está sirviendo', source)
        # Y solo se usa para armar ese texto de contexto.
        helper = source.split('function ultimoIntento')[1].split('function render')[0]
        self.assertIn("run.status === 'failed'", helper)
        self.assertIn("run.status === 'ok'", helper)

    def test_el_ultimo_intento_no_inventa_una_fecha(self):
        # El detalle del intento se resume en tiempo relativo, y un ISO que el
        # ejecutor no escribio bien no puede aparecer como "Invalid Date".
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )

        self.assertIn('function hace(iso)', source)
        self.assertIn('isNaN(fecha.getTime())', source)
        self.assertIn("'hace ' + minutos + ' min'", source)

    def test_solo_el_fallo_se_anuncia_en_rojo(self):
        # `available` es una accion pendiente, no una alarma: el punto azul lo
        # separa del rojo de `failed`. Antes los dos eran rojos y el navbar
        # gritaba error cuando solo habia algo por actualizar.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )
        render_body = source.split('function render(')[1]

        self.assertEqual(render_body.count("badge: 'red'"), 1)
        self.assertIn("badge: 'blue'", render_body)

    def test_la_version_del_desplegable_se_muestra_una_sola_vez(self):
        # La version estaba en el chip, en el rango, en el detalle y en el
        # boton. Queda el chip (y el boton, que es la accion); el rango pasa a
        # ser solo de SHA.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )

        self.assertNotIn("' · ' + target", source)
        self.assertNotIn("'El servidor está al día ('", source)
        self.assertNotIn("'Instala ' + target", source)

    def test_el_modal_dice_de_que_intento_es_el_log(self):
        # El archivo del log es del ultimo intento, no necesariamente del
        # commit pendiente. Sin identificarlo, el lector cree que esta viendo el
        # despliegue que todavia no corrio.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )

        self.assertIn('function paintAttempt(state)', source)
        self.assertIn('attemptLabel.textContent', source)
        self.assertIn("'sin intento registrado'", source)
        # La version solo se deduce cuando el intento es del commit servido.
        self.assertIn('run.sha === state.deployed', source)

    def test_el_boton_no_despliega_sin_confirmacion(self):
        # S8: un clic en el navbar no puede disparar un deploy a produccion. El
        # listener abre el modal; el POST sale del boton del modal.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )

        self.assertIn("button.addEventListener('click', openConfirm)", source)
        self.assertNotIn("button.addEventListener('click', requestUpdate)", source)
        self.assertIn("confirmDeploy.addEventListener('click'", source)
        # Sin el nodo del modal (template viejo en cache) el guardia sigue: un
        # confirm nativo, nunca el POST directo.
        self.assertIn('window.confirm(', source)

    def test_el_panel_pinta_el_sync_estancado(self):
        # El sync no tiene estado de fallo: se avisa cuando no completa una
        # corrida. El color lo decide el estado, no una clase fija en el HTML.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )
        render_body = source.split('function render(')[1]

        self.assertIn('paintSync(state.sync)', render_body)
        self.assertIn('El sync de artefactos no completa una corrida', source)
        self.assertIn("syncLine.classList.toggle('text-red', atencion)", source)
        self.assertIn('syncText.textContent', source)
        self.assertNotIn('syncText.innerHTML', source)
        # Sin archivo de sync no se muestra nada: no hay estado que contar.
        self.assertIn("syncLine.classList.add('d-none')", source)

    def test_el_panel_anuncia_un_sync_fallido(self):
        # El helper escribe su fallo: el panel puede decir que el intento fallo
        # y no solo que no completa corridas. Tiene prioridad sobre el aviso de
        # antiguedad, que describe el mismo sintoma de lejos.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )

        self.assertIn('if (sync.failed)', source)
        self.assertIn('El último intento del sync falló', source)

    def test_el_aviso_del_navbar_se_anuncia(self):
        # El punto del navbar es `aria-hidden`: sin esto el lector de pantalla
        # escucha "actualizaciones del servidor" y nada mas, aunque el estado
        # sea "el despliegue fallo". Se anuncia con `aria-label`: un `title` en
        # el mismo nodo heredaba el tooltip nativo al icono y se veia el texto
        # duplicado encima del tooltip de Bootstrap.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )

        self.assertIn("root.setAttribute('aria-label', etiqueta)", source)
        self.assertNotIn("root.setAttribute('title', etiqueta)", source)
        # Con la barra de progreso el mensaje esta oculto (la barra ocupa su
        # lugar): duplicarlo en la etiqueta seria decirlo dos veces.
        self.assertIn('if (options.message && !options.progress)', source)
        self.assertIn('createElement', source)

    def test_el_script_no_revienta_si_falta_la_lista(self):
        # El proyecto no tiene runner de JS (sin Node, sin bundler), asi que la
        # unica comprobacion posible es sobre el fuente. `commitsBox` se resuelve
        # fuera del render: si el template viejo sigue en cache y el JS ya es el
        # nuevo, la lista no existe. Sin guarda, `clearCommits` lanzaria
        # `TypeError` y el aviso de actualizacion dejaria de pintarse entero.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )

        self.assertIn('if (!commitsBox)', source)

    def test_el_detalle_no_expone_la_simulacion_interna(self):
        # `UPDATE_DEPLOYED_SHA_FILE` es una variable de configuracion: no
        # pertenece en el desplegable de un panel que abre un administrador.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )

        self.assertNotIn('UPDATE_DEPLOYED_SHA_FILE', source)
        self.assertIn("detail.classList.toggle('d-none', !text)", source)
        self.assertIn('setDetail(', source)

    def test_la_consola_tiene_un_gutter_de_terminal(self):
        # La numeracion va en una columna propia con separador, no en margenes
        # de un `span` dentro de un `<pre>`. Las clases de linea son las que
        # eligen el color segun el tipo de linea y el tema.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )

        self.assertIn("'update-console-line update-console-' + logLineKind(raw)", source)
        self.assertIn("'update-console-line-no'", source)
        self.assertIn("'update-console-text'", source)
        self.assertNotIn('text-white-50 pe-3', source)

    def test_el_modal_de_confirmacion_no_usa_bootstrap_global_a_secas(self):
        # Tabler 1.5.1 expone el bootstrap como `window.tabler.bootstrap`; un
        # `window.bootstrap.Modal` a secas es `undefined` y el boton de
        # desplegar no abre la confirmacion. El resto del proyecto abre modales
        # con el patron `(window.tabler && window.tabler.bootstrap) || window.bootstrap`.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )

        self.assertNotIn('window.bootstrap.Modal(', source)
        self.assertIn(
            '(window.tabler && window.tabler.bootstrap) || window.bootstrap',
            source,
        )

    def test_ningun_script_accede_a_window_bootstrap_a_secas(self):
        # Tabler 1.5.1 expone el bootstrap como `window.tabler.bootstrap`: un
        # acceso a `window.bootstrap.Modal` a secas es `undefined` y tira
        # TypeError, que mata el script ahi (fue el boton Actualizar roto en
        # produccion). El test del archivo del panel cubre solo ese archivo;
        # este mira todos los scripts y templates propios, porque el mismo bug
        # en otro script nuevo romperia el panel de la misma forma. Los
        # comentarios que nombran `window.bootstrap` no cuentan: solo el
        # acceso a una propiedad o el constructor rompen.
        base = Path(settings.BASE_DIR)
        offenders = []
        for path in sorted((base / 'static/dist/js').glob('*.js')):
            source = path.read_text(encoding='utf-8')
            if 'window.bootstrap.' in source or 'new window.bootstrap' in source:
                offenders.append(path.name)
        for path in sorted((base / 'templates').rglob('*.html')):
            source = path.read_text(encoding='utf-8')
            if 'window.bootstrap.' in source or 'new window.bootstrap' in source:
                offenders.append(str(path.relative_to(base)))

        self.assertEqual(
            offenders,
            [],
            'window.bootstrap a secas (usar el patron de window.tabler.bootstrap) en: '
            + ', '.join(offenders),
        )

    def test_el_estado_se_pide_al_recuperar_la_pestana_el_foco(self):
        # Un timer en segundo plano se congela o se estrangula: una pestaña
        # dormida horas se despierta con el estado viejo y recien se corrige
        # cuando vence el `setTimeout` (o nunca, si el navegador lo perdio).
        # Al volver a visible hay que pedir el estado ya, cancelando el timer
        # pendiente para no disparar dos fetches, y con una guarda de
        # in-flight para que un evento repetido no gane la carrera del render.
        source = (Path(settings.BASE_DIR) / 'static/dist/js/dashboard-update.js').read_text(
            encoding='utf-8'
        )

        self.assertIn("document.addEventListener('visibilitychange'", source)
        self.assertIn("document.visibilityState === 'visible'", source)
        self.assertIn("window.addEventListener('focus', refresh)", source)
        self.assertIn(
            'function refresh() {\n    window.clearTimeout(timer);\n    load();\n  }',
            source,
        )
        self.assertIn('if (updateInFlight) {\n      return;\n    }', source)
        self.assertIn('updateInFlight = true;', source)
        self.assertIn('updateInFlight = false;', source)

    def test_el_script_del_panel_lleva_cache_buster(self):
        # Sin la version, un despliegue que cambia el JS sirve al admin el
        # codigo viejo desde la cache hasta que haga un hard refresh.
        html = (Path(settings.BASE_DIR) / 'templates/layouts/dashboard.html').read_text(
            encoding='utf-8'
        )

        self.assertIn("dist/js/dashboard-update.js' %}?v=6", html)

    def test_todos_los_modales_ignoran_escape_y_clic_fuera(self):
        # Un Escape o un clic en el backdrop cierra un modal de confirmacion
        # sin que nadie confirme nada. La X sigue siendo la salida explicita:
        # todos los modales del sitio llevan la data API de cierre.
        base = Path(settings.BASE_DIR)
        raices = (base / 'templates', *(base / 'apps').glob('*/templates'))
        apertura = re.compile(r'<div\s+class="modal[^"]*fade"[^>]*>', re.DOTALL)
        ofensores = []
        for raiz in raices:
            for path in raiz.rglob('*.html'):
                for match in apertura.finditer(path.read_text(encoding='utf-8')):
                    tag = match.group(0)
                    if (
                        'data-bs-backdrop="static"' not in tag
                        or 'data-bs-keyboard="false"' not in tag
                    ):
                        ofensores.append(str(path.relative_to(base)))

        self.assertEqual(
            sorted(set(ofensores)),
            [],
            'modales sin backdrop static / keyboard false en: ' + ', '.join(sorted(set(ofensores))),
        )

    def test_el_modal_de_confirmacion_sigue_el_estilo_del_dashboard(self):
        # Mismo lenguaje visual que los modales de confirmacion del panel:
        # blur, roles ARIA y header con color. El aviso de despliegue no es
        # destructivo (el ejecutor revierte), asi que usa warning, no danger.
        # Ademas solo se cierra con la X: sin Cancelar y sin Escape/backdrop.
        html = (
            Path(settings.BASE_DIR) / 'templates/includes/dashboard/update_navbar.html'
        ).read_text(encoding='utf-8')
        modal = html.split('id="update-confirm-modal"', 1)[1]
        apertura = re.compile(r'<div\s+class="modal[^"]*fade"[^>]*>', re.DOTALL)
        tag = next(t for t in apertura.findall(html) if 'id="update-confirm-modal"' in t)

        self.assertIn('class="modal modal-blur fade"', tag)
        self.assertIn('role="dialog"', tag)
        self.assertIn('data-bs-backdrop="static"', tag)
        self.assertIn('data-bs-keyboard="false"', tag)
        self.assertIn('role="document"', modal)
        self.assertIn('class="modal-header bg-warning text-dark"', modal)
        self.assertIn('aria-label="Cerrar"', modal)
        self.assertIn('>Cancelar</button>', modal)
        self.assertIn('id="update-confirm-deploy"', modal)

    def test_todos_los_modales_comparten_el_mismo_patron_visual(self):
        # Un solo lenguaje visual en todo el sitio: blur, roles ARIA, X con
        # etiqueta en espanol y header con color segun el proposito.
        base = Path(settings.BASE_DIR)
        raices = (base / 'templates', *(base / 'apps').glob('*/templates'))
        ofensores = []
        for raiz in raices:
            for path in raiz.rglob('*.html'):
                texto = path.read_text(encoding='utf-8')
                for match in APERTURA_MODAL.finditer(texto):
                    bloque = match.group(0)
                    tag = bloque.split('>', 1)[0]
                    fallos = []
                    if 'modal-blur' not in tag or 'role="dialog"' not in tag:
                        fallos.append('blur/role')
                    dialog = re.search(r'<div\s+class="modal-dialog[^"]*"[^>]*>', bloque)
                    if not dialog or 'role="document"' not in dialog.group(0):
                        fallos.append('role=document')
                    header = HEADER_MODAL.search(bloque)
                    if not header or not re.search(
                        r'bg-(?:danger|warning|primary|dark)\b', header.group(0)
                    ):
                        fallos.append('header sin color')
                    if 'aria-label="Cerrar"' not in bloque:
                        fallos.append('X sin etiqueta')
                    if fallos:
                        ofensores.append(f'{path.relative_to(base)}: ' + ', '.join(fallos))

        self.assertEqual(ofensores, [], '\n'.join(ofensores))

    def test_los_modales_de_accion_conservan_el_boton_cancelar(self):
        # El usuario pidio conservar Cancelar en todos los modales de accion.
        # Los informativos (PDF, log, KPIs, traceback) solo llevan la X.
        base = Path(settings.BASE_DIR)
        raices = (base / 'templates', *(base / 'apps').glob('*/templates'))
        con_cancelar = set()
        for raiz in raices:
            for path in raiz.rglob('*.html'):
                texto = path.read_text(encoding='utf-8')
                for match in APERTURA_MODAL.finditer(texto):
                    bloque = match.group(0)
                    if '>Cancelar</button>' in bloque:
                        ident = re.search(r'id="([^"]+)"', bloque.split('>', 1)[0])
                        con_cancelar.add((str(path.relative_to(base)), ident.group(1)))

        esperados = {
            ('templates/includes/dashboard/modal_delete.html', 'confirmDeleteModal'),
            ('templates/includes/dashboard/update_navbar.html', 'update-confirm-modal'),
            (
                'apps/dashboard/templates/pages/dashboard/notifications.html',
                'notification-delete-modal',
            ),
            ('apps/dashboard/templates/pages/dashboard/tasks.html', 'confirmTaskDeleteModal'),
            (
                'apps/dashboard/templates/pages/dashboard/database.html',
                'db-restore-modal',
            ),
            (
                'apps/dashboard/templates/pages/dashboard/database.html',
                'db-download-modal',
            ),
            (
                'apps/dashboard/templates/pages/dashboard/database.html',
                'db-upload-modal',
            ),
            ('apps/core/templates/pages/core/site/environment.html', 'apply-changes-modal'),
            ('apps/core/templates/pages/core/site/settings.html', 'reset-theme-modal'),
            (
                'apps/commercial/templates/pages/commercial/certificate/list.html',
                'confirmDeleteModal',
            ),
            ('apps/legal/templates/pages/legal/contract/detail.html', 'confirmDeleteModal'),
            ('apps/legal/templates/pages/legal/contract/detail.html', 'confirmHardDeleteModal'),
            ('apps/legal/templates/pages/legal/contract/list.html', 'confirmDeleteModal'),
            ('apps/commercial/templates/pages/commercial/customer/list.html', 'confirmDeleteModal'),
            (
                'apps/commercial/templates/pages/commercial/invoice/create.html',
                'modal-company-settings',
            ),
            (
                'apps/commercial/templates/pages/commercial/invoice/list.html',
                'confirmInvoiceActionModal',
            ),
            ('apps/commercial/templates/pages/commercial/service/list.html', 'confirmDeleteModal'),
            (
                'apps/commercial/templates/pages/commercial/subscription/confirm_delete.html',
                'hardDeleteModal',
            ),
            (
                'apps/commercial/templates/pages/commercial/subscription/confirm_delete.html',
                'softDeleteModal',
            ),
            (
                'apps/commercial/templates/pages/commercial/subscription/list.html',
                'confirmSubscriptionActionModal',
            ),
        }
        self.assertEqual(con_cancelar, esperados)

    def test_todos_los_cancelares_de_modales_usan_el_mismo_patron(self):
        base = Path(settings.BASE_DIR)
        raices = (base / 'templates', *(base / 'apps').glob('*/templates'))
        ofensores = []
        for raiz in raices:
            for path in raiz.rglob('*.html'):
                texto = path.read_text(encoding='utf-8')
                for match in APERTURA_MODAL.finditer(texto):
                    bloque = match.group(0)
                    if '>Cancelar</button>' not in bloque:
                        continue
                    if 'class="btn btn-link link-secondary me-auto"' in bloque:
                        continue
                    ident = re.search(r'id="([^"]+)"', bloque.split('>', 1)[0])
                    ofensores.append(f'{path.relative_to(base)}: {ident.group(1)}')

        self.assertEqual(ofensores, [], '\n'.join(ofensores))

    def test_el_modal_de_suscripciones_no_tiene_footer(self):
        # El modal solo muestra la tabla de suscripciones: la X del header
        # es la unica salida, sin un boton gris repetido al pie.
        html = (
            Path(settings.BASE_DIR) / 'templates/includes/dashboard/resumen_comercial.html'
        ).read_text(encoding='utf-8')
        modal = html.split('id="subscriptionsModal"', 1)[1]

        self.assertNotIn('<div class="modal-footer">', modal)
        self.assertNotIn('data-bs-dismiss="modal">Cerrar</button>', modal)
        self.assertIn('aria-label="Cerrar"', modal)
