/*
 * Theme switcher: one button that cycles light -> dark -> auto.
 *
 * The upstream tabler-theme.min.js loaded in <head> resolves light/dark and
 * persists the choice in localStorage["tabler-theme"]. The link keeps its
 * ?theme=... href and reuses the same storage contract; "auto" follows the
 * operating system preference through matchMedia.
 */
(function () {
  var STORAGE_KEY = 'tabler-theme';
  var MODES = ['light', 'dark', 'auto'];
  var LABELS = {
    light: 'claro',
    dark: 'oscuro',
    auto: 'automático',
  };
  var media = window.matchMedia('(prefers-color-scheme: dark)');

  function readMode() {
    var stored = null;
    try {
      stored = window.localStorage.getItem(STORAGE_KEY);
    } catch (error) {
      stored = null;
    }
    return MODES.indexOf(stored) === -1 ? 'auto' : stored;
  }

  function nextMode(mode) {
    return MODES[(MODES.indexOf(mode) + 1) % MODES.length];
  }

  function resolve(mode) {
    if (mode === 'auto') {
      return media.matches ? 'dark' : 'light';
    }
    return mode;
  }

  function syncLinks(mode) {
    var next = nextMode(mode);
    var labels = 'Tema ' + LABELS[mode] + ' · clic para cambiar a ' + LABELS[next];
    var toggles = document.querySelectorAll('[data-theme-toggle]');
    Array.prototype.forEach.call(toggles, function (toggle) {
      toggle.setAttribute('data-theme-current', mode);
      toggle.setAttribute('href', '?theme=' + next);
      toggle.setAttribute('data-bs-original-title', labels);
      toggle.setAttribute('aria-label', labels);
    });
  }

  function syncUrl(mode) {
    if (!window.history || !window.history.replaceState) {
      return;
    }
    var url = new URL(window.location.href);
    if (!url.searchParams.has('theme')) {
      return;
    }
    url.searchParams.set('theme', mode);
    window.history.replaceState(null, '', url.toString());
  }

  function tooltipFor(toggle) {
    var Bootstrap = (window.tabler && window.tabler.bootstrap) || window.bootstrap;
    if (!Bootstrap || !Bootstrap.Tooltip) {
      return null;
    }
    return Bootstrap.Tooltip.getInstance(toggle);
  }

  /* Al cambiar de tema los iconos intercambian su display bajo el puntero:
     Chrome emite mouseleave/mouseenter y el trigger hover reabre el tooltip.
     Se oculta y deshabilita un instante para que no reaparezca tras el clic. */
  function hideTooltip(toggle) {
    var tooltip = tooltipFor(toggle);
    if (!tooltip) {
      return;
    }
    tooltip.hide();
    tooltip.disable();
    window.clearTimeout(toggle._themeTooltipTimer);
    toggle._themeTooltipTimer = window.setTimeout(function () {
      tooltip.enable();
    }, 300);
  }

  function applyMode(mode) {
    try {
      window.localStorage.setItem(STORAGE_KEY, mode);
    } catch (error) {
      /* Storage blocked: the chosen mode still applies to this page. */
    }
    document.documentElement.setAttribute('data-bs-theme', resolve(mode));
    syncUrl(mode);
    syncLinks(mode);
  }

  document.addEventListener('click', function (event) {
    if (event.defaultPrevented || event.button !== 0) {
      return;
    }
    var target = event.target;
    var toggle = target && target.closest ? target.closest('[data-theme-toggle]') : null;
    if (!toggle || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    event.preventDefault();
    applyMode(nextMode(readMode()));
    /* El tooltip se ancla al foco del enlace; sin ocultarlo queda abierto
       después del clic porque el enlace conserva el foco. */
    hideTooltip(toggle);
  });

  syncLinks(readMode());
})();
