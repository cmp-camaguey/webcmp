// Filtros AJAX para la auditoría de actividad: al enviar el form (o limpiar),
// se recarga solo la tabla vía un partial (?partial=1) sin recargar la página.
// La URL refleja los filtros aplicados (history.pushState) para que recargar o
// compartir conserve el estado; atrás/adelante repuebla form y tabla.
document.addEventListener('DOMContentLoaded', function () {
  var form = document.getElementById('activity-log-filters');
  if (!form) return;

  var tableEl = document.getElementById(form.getAttribute('data-table-target') || 'example');
  if (!tableEl) return;
  var clearLink = document.getElementById('activity-log-clear');
  var baseAction = form.getAttribute('action') || window.location.pathname;

  // `partial` es un detalle de transporte: nunca debe quedar en la barra de
  // direcciones ni viajar al historial. Los campos vacíos tampoco se escriben.
  function cleanParams(params) {
    var clean = new URLSearchParams();
    params.forEach(function (value, key) {
      if (key === 'partial') return;
      if (value === null || value === undefined || value === '') return;
      clean.append(key, value);
    });
    return clean;
  }

  function buildUrl(params) {
    var query = cleanParams(params).toString();
    return query ? baseAction + '?' + query : baseAction;
  }

  function buildPartialUrl(params) {
    var copy = cleanParams(params);
    copy.set('partial', '1');
    return baseAction + '?' + copy.toString();
  }

  function fetchTable(params) {
    return fetch(buildPartialUrl(params), { headers: { 'X-Requested-With': 'XMLHttpRequest' } })
      .then(function (response) {
        if (!response.ok) throw new Error('Error al filtrar');
        return response.text();
      })
      .then(function (html) {
        var doc = new DOMParser().parseFromString(html, 'text/html');
        // El partial (?partial=1) devuelve <table><tbody>...</tbody></table>;
        // extraemos el tbody (DOMParser descarta un tbody suelto sin table).
        var newTbody = doc.querySelector('tbody');
        if (!newTbody) throw new Error('Respuesta inválida');
        replaceTableBody(newTbody);
        return true;
      })
      .catch(function (err) {
        console.error('[activity-log] No se pudo filtrar la tabla:', err);
        return false;
      });
  }

  // Refresca solo el contenido de la tabla: se mantiene la misma instancia de
  // DataTables (orden, búsqueda y paginación intactos) y solo se reemplazan los
  // datos. Cada celda se inyecta como HTML (badges, truncados, etc.).
  function replaceTableBody(newTbody) {
    var table = window.dataTableInstances && window.dataTableInstances[tableEl.id];
    if (!table) return;

    var rows = Array.prototype.map.call(newTbody.querySelectorAll('tr'), function (tr) {
      return Array.prototype.map.call(tr.querySelectorAll('td'), function (td) {
        return td.innerHTML;
      });
    });

    table.clear();
    table.rows.add(rows);
    table.draw();
  }

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var params = new URLSearchParams(new FormData(form));
    fetchTable(params).then(function (ok) {
      if (!ok) return;
      window.history.pushState({}, '', buildUrl(params));
    });
  });

  if (clearLink) {
    clearLink.addEventListener('click', function (e) {
      e.preventDefault();
      // Limpiar = estado inicial: vaciar campos y quitar filtros de la tabla.
      form.reset();
      clearPickers();
      form.querySelectorAll('input, select').forEach(function (field) {
        if (field.type === 'hidden') return;
        if (field.tagName === 'SELECT' && window.SelectUI) {
          window.SelectUI.setValue(field, '');
        } else {
          field.value = '';
        }
      });
      fetchTable(new URLSearchParams()).then(function (ok) {
        if (!ok) return;
        window.history.pushState({}, '', baseAction);
      });
    });
  }

  // El reset del form vacía los inputs; también sincronizamos el estado interno
  // del picker Tempus para que no conserve la fecha seleccionada.
  function clearPickers() {
    var pickers = window.tempusDominus && window.tempusDominus._instances;
    if (!pickers) return;
    form.querySelectorAll('[data-tempus]').forEach(function (input) {
      var picker = pickers[input.id];
      if (picker && typeof picker.clear === 'function') {
        picker.clear();
      }
    });
  }

  // Vuelca en los campos (y en los widgets) los parámetros de la URL.
  function syncFormFromParams(params) {
    form.querySelectorAll('input, select').forEach(function (field) {
      if (!field.name || field.type === 'hidden') return;
      var value = params.get(field.name) || '';
      if (field.tagName === 'SELECT' && window.SelectUI) {
        window.SelectUI.setValue(field, value);
      } else {
        field.value = value;
      }
    });
    syncPickersFromParams(params);
  }

  function syncPickersFromParams(params) {
    var pickers = window.tempusDominus && window.tempusDominus._instances;
    if (!pickers) return;
    form.querySelectorAll('[data-tempus]').forEach(function (input) {
      var picker = pickers[input.id];
      if (!picker) return;
      var raw = params.get(input.name) || '';
      var iso = window.pickerDateToIso ? window.pickerDateToIso(raw) : '';
      try {
        if (iso) {
          var parts = iso.split('-');
          picker.dates.setValue(
            new Date(parseInt(parts[0], 10), parseInt(parts[1], 10) - 1, parseInt(parts[2], 10))
          );
        } else if (typeof picker.clear === 'function') {
          picker.clear();
        }
      } catch (e) {
        // El input conserva el valor de la URL aunque el picker no lo parsee.
      }
    });
  }

  // Volver atrás o adelante repinta la tabla y el formulario con el estado de
  // la URL, sin volver a escribir el historial.
  window.addEventListener('popstate', function () {
    var params = new URLSearchParams(window.location.search);
    syncFormFromParams(params);
    fetchTable(params);
  });
});
