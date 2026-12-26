// static/dist/js/select-init.js
// Inicializa Tom Select (select con búsqueda) sobre los <select> simples del
// sitio. El <select> original queda en el DOM (oculto) y sigue siendo la fuente
// de verdad para FormData, envíos sin JS y listeners 'change' existentes.
(function () {
  'use strict';

  function isTomSelectable(select) {
    if (!select || select.tagName !== 'SELECT') return false;
    if (select.tomselect) return false;
    if (select.multiple) return false;
    if (select.hasAttribute('size')) return false;
    if (select.hasAttribute('data-select-native')) return false;
    if (select.classList.contains('dt-input')) return false;
    if (select.closest('.dt-container')) return false;
    return true;
  }

  function placeholderFor(select) {
    var placeholder = (
      select.getAttribute('data-placeholder') ||
      select.getAttribute('placeholder') ||
      ''
    ).trim();
    var empty = select.querySelector('option[value=""]');
    if (!placeholder && empty) placeholder = empty.textContent.trim();
    if (placeholder === '- Select an option -' || placeholder === '---------') {
      return 'Seleccione una opción';
    }
    return placeholder || null;
  }

  function enhance(select, settings) {
    if (!window.TomSelect || !isTomSelectable(select)) return null;

    // Los selects legados con .form-control se muestran como .form-select para
    // que el wrapper copiado tenga el mismo borde, caret y foco de Tabler.
    if (select.classList.contains('form-control')) {
      select.classList.remove('form-control');
    }
    if (!select.classList.contains('form-select')) {
      select.classList.add('form-select');
    }

    // El <option value=""> es solo el placeholder: si Tom Select lo tratara
    // como opcion seleccionable, lo pintaria como item seleccionado y
    // ocultaria el input de busqueda hasta borrar ese texto.
    var config = {
      copyClassesToDropdown: false,
      dropdownParent: 'body',
      maxOptions: null,
      allowEmptyOption: false,
      placeholder: placeholderFor(select),
      render: {
        no_results: function () {
          return '<div class="no-results">Sin resultados</div>';
        }
      }
    };
    if (settings) Object.assign(config, settings);

    var ts = new window.TomSelect(select, config);

    // Refleja cambios programáticos a `select.disabled` hechos por scripts
    // existentes (tipo de servicio, offset horario, etc.), que no pueden
    // conocer la API de Tom Select.
    if (window.MutationObserver) {
      var observer = new MutationObserver(function () {
        // Solo actúa si el estado de Tom Select quedó desincronizado: volver a
        // llamar a disable()/enable() reasigna `select.disabled` (Tom Select
        // escribe sobre el <select> original) y reintroduciría el observer en
        // un bucle infinito.
        if (select.disabled) {
          if (!ts.isDisabled) ts.disable();
        } else if (ts.isDisabled) {
          ts.enable();
        }
      });
      observer.observe(select, { attributes: true, attributeFilter: ['disabled'] });
      ts._disabledObserver = observer;
    }

    return ts;
  }

  function readOptionData(select, ts) {
    var options = [];
    var groups = [];
    var groupElements = [];

    function groupValue(group) {
      var index = groupElements.indexOf(group);
      if (index !== -1) return groups[index].value;
      var value = String(groups.length + 1);
      groupElements.push(group);
      groups.push({
        label: group.label || group.textContent.trim(),
        value: value,
        disabled: group.disabled
      });
      return value;
    }

    Array.prototype.forEach.call(select.options, function (option) {
      // Las opciones ocultas no se muestran en el desplegable; en cambio se
      // releen al volver a agregarse desde el <select> original.
      if (option.hidden) return;
      if (option.value === '' && !ts.settings.allowEmptyOption) return;
      var data = {};
      if (option.dataset) {
        Object.keys(option.dataset).forEach(function (key) {
          data[key] = option.dataset[key];
        });
      }
      data[ts.settings.valueField] = option.value;
      data[ts.settings.labelField] = option.textContent.trim();
      data[ts.settings.disabledField] = option.disabled;
      data.$option = option;
      if (option.parentElement && option.parentElement.tagName === 'OPTGROUP') {
        data[ts.settings.optgroupField] = groupValue(option.parentElement);
      }
      options.push(data);
    });

    return { options: options, groups: groups };
  }

  // Relee las opciones del <select> original después de que un script las
  // reconstruyó o cambió su atributo hidden/disabled.
  function refreshOptions(select) {
    var ts = select && select.tomselect;
    if (!ts) return;

    var value = select.value;
    var parsed = readOptionData(select, ts);

    ts.clear(true);
    ts.clearOptions();
    ts.setupOptions(parsed.options, parsed.groups);

    if (value !== '' && Object.prototype.hasOwnProperty.call(ts.options, value)) {
      ts.setValue(value, true);
    } else if (value !== '') {
      // El valor actual ya no existe entre las nuevas opciones.
      select.value = '';
      ts.clear(true);
      ts.updateOriginalInput({ silent: true });
    } else {
      ts.updateOriginalInput({ silent: true });
    }
    ts.refreshState();
    ts.inputState();
  }

  // Cambia el valor desde código y mantiene sincronizada la UI de Tom Select.
  function setValue(select, value) {
    if (!select) return;
    var nextValue = value === null || value === undefined ? '' : String(value);
    select.value = nextValue;
    var ts = select.tomselect;
    if (!ts) return;

    var actual = select.value;
    if (actual === '') {
      ts.clear(true);
    } else if (ts.options && Object.prototype.hasOwnProperty.call(ts.options, actual)) {
      if (ts.getValue() !== actual) {
        ts.setValue(actual, true);
      }
    } else {
      refreshOptions(select);
    }
  }

  function setDisabled(select, disabled) {
    if (!select) return;
    var next = !!disabled;
    if (select.disabled !== next) {
      select.disabled = next;
    }
    if (select.tomselect) {
      if (next) {
        if (!select.tomselect.isDisabled) select.tomselect.disable();
      } else if (select.tomselect.isDisabled) {
        select.tomselect.enable();
      }
    }
  }

  function destroy(select) {
    if (!select || !select.tomselect) return;
    var ts = select.tomselect;
    if (ts._disabledObserver) {
      ts._disabledObserver.disconnect();
      ts._disabledObserver = null;
    }
    ts.destroy();
  }

  // Prepara un <select> clonado por un formset (p. ej. las líneas de factura)
  // para volver a inicializarlo: quita el wrapper Tom Select copiado.
  function resetCloned(select) {
    if (!select) return;
    var next = select.nextElementSibling;
    if (next && next.classList.contains('ts-wrapper')) {
      next.remove();
    }
    select.classList.remove('tomselected', 'ts-hidden-accessible');
    select.removeAttribute('tabindex');
  }

  function replacePrefix(value, oldPrefix, newPrefix) {
    if (typeof value === 'string' && value.indexOf(oldPrefix) === 0) {
      return newPrefix + value.slice(oldPrefix.length);
    }
    return value;
  }

  function updatePrefixedAttrs(node, oldId, newId, attrs) {
    if (!node || !node.getAttribute) return;
    attrs.forEach(function (attr) {
      var val = node.getAttribute(attr);
      if (val && val.indexOf(oldId) === 0) {
        node.setAttribute(attr, replacePrefix(val, oldId, newId));
      }
    });
  }

  // Actualiza los IDs internos de Tom Select cuando el formset renumera filas.
  // Tom Select deriva los ids de control/dropdown/label del id del <select>,
  // así que hay que renombrarlos junto con el select.
  function rename(select, oldId, newId) {
    var ts = select && select.tomselect;
    if (!ts || !oldId || !newId || oldId === newId) return;
    var attrs = ['id', 'for', 'aria-controls', 'aria-labelledby', 'aria-describedby'];

    [ts.wrapper, ts.dropdown].forEach(function (root) {
      if (!root) return;
      updatePrefixedAttrs(root, oldId, newId, attrs);
      Array.prototype.forEach.call(root.querySelectorAll('*'), function (node) {
        updatePrefixedAttrs(node, oldId, newId, attrs);
      });
    });

    Array.prototype.forEach.call(document.querySelectorAll('label'), function (label) {
      updatePrefixedAttrs(label, oldId, newId, ['for', 'id']);
    });

    ts.inputId = newId;
  }

  function enhanceAll(root) {
    var scope = root && root.querySelectorAll ? root : document;
    var selects = scope.tagName === 'SELECT' ? [scope] : scope.querySelectorAll('select');
    Array.prototype.forEach.call(selects, function (select) {
      enhance(select);
    });
  }

  window.SelectUI = {
    enhance: enhance,
    enhanceAll: enhanceAll,
    setValue: setValue,
    setDisabled: setDisabled,
    refreshOptions: refreshOptions,
    destroy: destroy,
    resetCloned: resetCloned,
    rename: rename
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () {
      enhanceAll(document);
    });
  } else {
    enhanceAll(document);
  }
})();
