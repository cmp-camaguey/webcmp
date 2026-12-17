/*
 * Panel de actualizaciones del servidor en el offcanvas de acciones moviles.
 *
 * Vive en `mobile_actions_offcanvas.html` y se muestra solo debajo de 992px.
 * En escritorio el panel de actualizaciones esta en el header y lo pinta
 * `dashboard-update.js`; aca no hace nada si el nodo no existe.
 *
 * Sin bundler y sin dependencias: JS vanilla, como el resto del proyecto.
 */
(function () {
  'use strict';

  var POLL_IDLE_MS = 60000; // el estado cambia como mucho una vez por release
  var POLL_BUSY_MS = 2000; // mientras el servidor esta desplegando

  var root = document.getElementById('offcanvas-update');
  if (!root) {
    return;
  }

  var title = document.getElementById('offcanvas-update-title');
  var version = document.getElementById('offcanvas-update-version');
  var text = document.getElementById('offcanvas-update-text');
  var progressBox = document.getElementById('offcanvas-update-progress');
  var progressBar = document.getElementById('offcanvas-update-progress-bar');
  var progressStep = document.getElementById('offcanvas-update-progress-step');

  var statusUrl = root.getAttribute('data-status-url');
  var requestUrl = root.getAttribute('data-request-url');
  var logUrl = root.getAttribute('data-log-url');
  var csrfToken = root.getAttribute('data-csrf-token');

  var timer = null;
  var updateInFlight = false;

  function schedule(delay) {
    window.clearTimeout(timer);
    timer = window.setTimeout(load, delay);
  }

  function load() {
    if (updateInFlight) {
      schedule(POLL_IDLE_MS);
      return;
    }
    updateInFlight = true;
    fetch(statusUrl, {
      headers: { 'X-Requested-With': 'XMLHttpRequest' },
      credentials: 'same-origin',
    })
      .then(function (response) {
        if (!response.ok) {
          throw new Error('Estado ' + response.status);
        }
        return response.json();
      })
      .then(paint)
      .catch(function () {
        text.textContent = 'Sin conexión al servidor';
        schedule(POLL_IDLE_MS);
      })
      .finally(function () {
        updateInFlight = false;
      });
  }

  function requestUpdate() {
    if (updateInFlight) {
      return;
    }
    updateInFlight = true;
    fetch(requestUrl, {
      method: 'POST',
      headers: {
        'X-CSRFToken': csrfToken,
        'X-Requested-With': 'XMLHttpRequest',
      },
      credentials: 'same-origin',
    })
      .then(function (response) {
        if (!response.ok) {
          text.textContent = 'No se pudo solicitar el despliegue';
        }
        return response.json();
      })
      .then(function (state) {
        paint(state || {});
        schedule(POLL_BUSY_MS);
      })
      .catch(function () {
        text.textContent = 'Error al solicitar el despliegue';
      })
      .finally(function () {
        updateInFlight = false;
      });
  }

  function hace(iso) {
    if (!iso) {
      return '';
    }
    var fecha = new Date(iso);
    if (isNaN(fecha.getTime())) {
      return '';
    }
    var minutos = Math.floor((Date.now() - fecha.getTime()) / 60000);
    if (minutos < 1) {
      return 'hace un momento';
    }
    if (minutos < 60) {
      return 'hace ' + minutos + ' min';
    }
    var horas = Math.floor(minutos / 60);
    if (horas < 24) {
      return 'hace ' + horas + ' h';
    }
    var dias = Math.floor(horas / 24);
    return 'hace ' + dias + (dias === 1 ? ' día' : ' días');
  }

  function chipVersion(state) {
    if (state.state === 'available' || state.state === 'running') {
      return state.version || state.deployed_version || state.deployed_short || '';
    }
    return state.deployed_version || state.deployed_short || '';
  }

  function paintProgress(progress) {
    if (!progressBar) {
      return;
    }
    var percent =
      progress && typeof progress.percent === 'number'
        ? Math.max(0, Math.min(100, progress.percent))
        : null;
    var indeterminate = percent === null;

    progressBar.classList.toggle('progress-bar-indeterminate', indeterminate);
    progressBar.style.width = indeterminate ? '' : percent + '%';

    if (indeterminate) {
      progressBar.removeAttribute('aria-valuenow');
      progressBar.setAttribute('aria-valuetext', 'En curso');
    } else {
      progressBar.setAttribute('aria-valuenow', String(percent));
      progressBar.removeAttribute('aria-valuetext');
    }

    if (progressStep) {
      progressStep.textContent = (progress && progress.message) || 'Desplegando…';
    }
  }

  function paint(state) {
    var run = state.last_run || {};
    var chip = chipVersion(state);

    if (state.state === 'running') {
      title.textContent = 'Desplegando';
      text.textContent = run.message || 'Desplegando…';
      version.textContent = chip || '';
      version.classList.toggle('d-none', !chip);
      progressBox.classList.remove('d-none');
      text.classList.add('d-none');
      paintProgress(state.progress || null);
      schedule(POLL_BUSY_MS);
      return;
    }

    if (state.state === 'available') {
      title.textContent = 'Actualización disponible';
      text.textContent =
        'Hay un cambio pendiente en main: ' + (state.version || state.latest_short || '');
      version.textContent = chip || '';
      version.classList.toggle('d-none', !chip);
      progressBox.classList.add('d-none');
      text.classList.remove('d-none');
      schedule(POLL_IDLE_MS);
      return;
    }

    // estado 'ok' o similar: servidor al dia
    title.textContent = 'Actualizaciones';
    text.textContent =
      'Servidor al día (' + hace(run.finished_at || run.started_at) + ').';
    version.textContent = chip || '';
    version.classList.toggle('d-none', !chip);
    progressBox.classList.add('d-none');
    text.classList.remove('d-none');
    schedule(POLL_IDLE_MS);
  }

  load();

  // Boton de desplegar dentro del offcanvas (si el template lo incluye).
  var deployBtn = document.getElementById('offcanvas-update-button');
  if (deployBtn) {
    deployBtn.addEventListener('click', function (event) {
      event.preventDefault();
      requestUpdate();
    });
  }
})();
